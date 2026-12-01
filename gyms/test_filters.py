"""API tests for the gym filters (24/7, open now, max price, facilities) on list and spatial endpoints."""
from datetime import datetime, time
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.gis.geos import Point
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Facility, Gym

DUBLIN = ZoneInfo("Europe/Dublin")


def names(response):
    """Gym names from a GeoJSON response (list endpoint or spatial search)."""
    collection = response.data.get("gyms", response.data)
    return sorted(feature["properties"]["name"] for feature in collection["features"])


def at(hour, minute=0):
    """Pretend the current Dublin time is hour:minute (for the 'open now' filter)."""
    return patch("gyms.filters.timezone.localtime", return_value=datetime(2026, 12, 1, hour, minute, tzinfo=DUBLIN))


class GymFilterTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.pool = Facility.objects.create(name="Pool")
        cls.classes = Facility.objects.create(name="Classes")

        def gym(name, lng, **fields):
            return Gym.objects.create(name=name, location=Point(lng, 53.35, srid=4326), **fields)

        always_open = gym("Always Open", -6.260, is_24_hours_open=True, monthly_price=30)
        always_open.facilities.set([cls.pool, cls.classes])
        day_gym = gym("Day Gym", -6.262, opening_time=time(6), closing_time=time(22), monthly_price=50)
        day_gym.facilities.set([cls.pool])
        gym("Late Gym", -6.264, opening_time=time(17), closing_time=time(2))   # closes after midnight, no price
        gym("No Hours Gym", -6.266)

    def test_open_24_7(self):
        response = self.client.get("/api/gyms/", {"open_24_7": "true"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(names(response), ["Always Open"])

    def test_max_price_leaves_out_unlisted_prices(self):
        response = self.client.get("/api/gyms/", {"max_price": 40})
        self.assertEqual(names(response), ["Always Open"])

    def test_facilities_must_all_match(self):
        response = self.client.get("/api/gyms/", {"facilities": [self.pool.pk, self.classes.pk]})
        self.assertEqual(names(response), ["Always Open"])
        response = self.client.get("/api/gyms/", {"facilities": [self.pool.pk]})
        self.assertEqual(names(response), ["Always Open", "Day Gym"])

    def test_open_now_at_midday(self):
        with at(12):
            response = self.client.get("/api/gyms/", {"open_now": "true"})
        self.assertEqual(names(response), ["Always Open", "Day Gym"])

    def test_open_now_late_at_night_includes_overnight_gym(self):
        with at(23, 30):
            response = self.client.get("/api/gyms/", {"open_now": "true"})
        self.assertEqual(names(response), ["Always Open", "Late Gym"])

    def test_filters_combine_with_spatial_search(self):
        response = self.client.get(
            "/api/gyms/within-radius/", {"lat": 53.35, "lng": -6.26, "radius_km": 2, "facilities": [self.pool.pk], "max_price": 60}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(names(response), ["Always Open", "Day Gym"])

    def test_filters_work_on_nearest(self):
        response = self.client.get("/api/gyms/nearest/", {"lat": 53.35, "lng": -6.266, "limit": 1, "open_24_7": "true"})
        self.assertEqual(names(response), ["Always Open"])

    def test_invalid_filter_value(self):
        response = self.client.get("/api/gyms/within-radius/", {"lat": 53.35, "lng": -6.26, "max_price": -5})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", response.data)

    def test_unknown_facility(self):
        response = self.client.get("/api/gyms/nearest/", {"lat": 53.35, "lng": -6.26, "facilities": 99999})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
