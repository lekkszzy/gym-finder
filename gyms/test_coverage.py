"""API tests for the gym coverage ("gym deserts") endpoint. Needs PostGIS (runs in Docker)."""
from django.contrib.gis.geos import Point, Polygon
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Area, Gym

COVERAGE_URL = "/api/gyms/coverage/"


class CoverageAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        # Roughly a 2 km x 2 km square in Dublin city centre, with one gym in the middle
        cls.area = Area.objects.create(
            name="Test Square",
            boundary=Polygon.from_bbox((-6.28, 53.34, -6.25, 53.36)),
        )
        Gym.objects.create(name="Centre Gym", location=Point(-6.265, 53.35, srid=4326))

    def test_small_radius_leaves_gaps(self):
        response = self.client.get(COVERAGE_URL, {"radius_m": 500, "area": self.area.pk})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["study_area"], "Test Square")
        self.assertGreater(response.data["area_km2"], 0)
        # A 500 m circle covers only part of the square
        self.assertGreater(response.data["coverage_percent"], 0)
        self.assertLess(response.data["coverage_percent"], 100)
        self.assertIsNotNone(response.data["gaps"])

    def test_large_radius_covers_everything(self):
        response = self.client.get(COVERAGE_URL, {"radius_m": 5000, "area": self.area.pk})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["coverage_percent"], 100.0)
        self.assertIsNone(response.data["gaps"])

    def test_radius_out_of_range(self):
        response = self.client.get(COVERAGE_URL, {"radius_m": 50, "area": self.area.pk})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_radius_not_a_number(self):
        response = self.client.get(COVERAGE_URL, {"radius_m": "far"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_bad_area_id(self):
        response = self.client.get(COVERAGE_URL, {"area": "abc"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_unknown_area(self):
        response = self.client.get(COVERAGE_URL, {"area": 99999})
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_whole_city_needs_enough_gyms(self):
        # Only one gym exists, so no hull (study area) can be drawn around "all gyms"
        response = self.client.get(COVERAGE_URL)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)