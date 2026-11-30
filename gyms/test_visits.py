"""API tests for gym check-ins (geofencing). Needs PostGIS (runs in Docker)."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.contrib.gis.geos import Point
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Gym, Visit

VISITS_URL = "/api/visits/"
NEARBY_URL = "/api/visits/nearby/"

# The test gym, a point about 22 m north of it, and one about 1.1 km north
GYM_LAT, GYM_LNG = 53.3500, -6.2600
NEAR_LAT = 53.3502
FAR_LAT = 53.3600


class CheckInTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="floyd", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="someone", password="test-pass-123")
        cls.gym = Gym.objects.create(name="Test Gym", location=Point(GYM_LNG, GYM_LAT, srid=4326))

    def check_in(self, lat, lng=GYM_LNG, gym_id=None):
        return self.client.post(
            VISITS_URL, {"gym_id": gym_id or self.gym.pk, "lat": lat, "lng": lng}, format="json"
        )

    def test_check_in_when_near_the_gym(self):
        self.client.force_authenticate(self.user)
        response = self.check_in(NEAR_LAT)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["gym_name"], "Test Gym")
        self.assertLess(response.data["distance_m"], Visit.CHECKIN_RADIUS_M)
        self.assertEqual(Visit.objects.filter(user=self.user).count(), 1)

    def test_check_in_rejected_when_too_far(self):
        self.client.force_authenticate(self.user)
        response = self.check_in(FAR_LAT)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", response.data)
        self.assertFalse(Visit.objects.exists())

    def test_second_check_in_within_an_hour_is_rejected(self):
        self.client.force_authenticate(self.user)
        self.assertEqual(self.check_in(NEAR_LAT).status_code, status.HTTP_201_CREATED)
        response = self.check_in(NEAR_LAT)
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Visit.objects.count(), 1)

    def test_check_in_allowed_again_after_cooldown(self):
        self.client.force_authenticate(self.user)
        self.check_in(NEAR_LAT)
        # Move the first visit back in time past the cooldown
        Visit.objects.update(visited_at=Visit.objects.get().visited_at - Visit.CHECKIN_COOLDOWN - timedelta(minutes=1))
        self.assertEqual(self.check_in(NEAR_LAT).status_code, status.HTTP_201_CREATED)

    def test_login_required(self):
        response = self.check_in(NEAR_LAT)
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    def test_unknown_gym(self):
        self.client.force_authenticate(self.user)
        response = self.check_in(NEAR_LAT, gym_id=99999)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_invalid_coordinates(self):
        self.client.force_authenticate(self.user)
        response = self.check_in(200)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("lat", response.data)

    def test_users_only_see_their_own_visits(self):
        Visit.objects.create(user=self.user, gym=self.gym, location=Point(GYM_LNG, NEAR_LAT, srid=4326), distance_m=22)
        Visit.objects.create(user=self.other_user, gym=self.gym, location=Point(GYM_LNG, NEAR_LAT, srid=4326), distance_m=22)
        self.client.force_authenticate(self.user)
        response = self.client.get(VISITS_URL)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)


class NearbyGymTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="floyd", password="test-pass-123")
        cls.gym = Gym.objects.create(name="Test Gym", location=Point(GYM_LNG, GYM_LAT, srid=4326))

    def setUp(self):
        self.client.force_authenticate(self.user)

    def test_gym_in_range(self):
        response = self.client.get(NEARBY_URL, {"lat": NEAR_LAT, "lng": GYM_LNG})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["gym"]["name"], "Test Gym")
        self.assertLessEqual(response.data["gym"]["distance_m"], Visit.CHECKIN_RADIUS_M)

    def test_no_gym_in_range(self):
        response = self.client.get(NEARBY_URL, {"lat": FAR_LAT, "lng": GYM_LNG})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["gym"])

    def test_bad_coordinates(self):
        response = self.client.get(NEARBY_URL, {"lat": "here", "lng": GYM_LNG})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
