import json
from io import StringIO

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase

from dss.engine.distance import haversine_km
from dss.models import DecisionRun, Gym


class HaversineDistance(SimpleTestCase):
    def test_one_degree_at_equator(self):
        self.assertAlmostEqual(haversine_km(0, 0, 0, 1), 111.195, places=3)

    def test_same_coordinates_have_zero_distance(self):
        self.assertEqual(haversine_km(21.03, 105.8, 21.03, 105.8), 0)

    def test_rejects_invalid_coordinates(self):
        with self.assertRaises(ValueError):
            haversine_km(91, 0, 0, 0)
        with self.assertRaises(ValueError):
            haversine_km(0, float("nan"), 0, 0)


class UserLocationDecision(TestCase):
    def setUp(self):
        call_command("seed_demo", stdout=StringIO())
        self.gyms = list(Gym.objects.order_by("id"))
        self.origin = self.gyms[0]

    def post(self, url, body):
        return self.client.post(url, json.dumps(body), content_type="application/json")

    def test_location_replaces_static_distance_without_persisting_user_coordinates(self):
        response = self.post("/api/decisions", {
            "gym_ids": [gym.id for gym in self.gyms],
            "weights": {"distance": 1},
            "user_location": {
                "latitude": float(self.origin.latitude),
                "longitude": float(self.origin.longitude),
            },
        })
        self.assertEqual(response.status_code, 201, response.content)
        run = DecisionRun.objects.get(pk=response.json()["id"])
        detail = self.client.get(f"/api/decisions/{run.id}").json()
        distances = [row[0] for row in detail["steps"]["raw"]]
        self.assertEqual(distances[0], 0.001)
        self.assertGreater(distances[1], distances[0])
        self.assertNotIn("user_location", run.params)
        snapshot = json.dumps(run.input_snapshot)
        self.assertNotIn("latitude", snapshot)
        self.assertNotIn("longitude", snapshot)
        Gym.objects.filter(pk=self.origin.id).update(latitude=20, longitude=105)
        updated_detail = self.client.get(f"/api/decisions/{run.id}").json()
        self.assertEqual(updated_detail["steps"]["raw"], detail["steps"]["raw"])

    def test_request_without_location_keeps_seeded_distance(self):
        response = self.post("/api/decisions", {
            "gym_ids": [gym.id for gym in self.gyms],
            "weights": {"distance": 1},
        })
        self.assertEqual(response.status_code, 201, response.content)
        detail = self.client.get(f"/api/decisions/{response.json()['id']}").json()
        self.assertEqual(detail["steps"]["raw"][0][0], 1.2)

    def test_location_requires_coordinates_for_each_selected_gym(self):
        Gym.objects.filter(pk=self.gyms[1].id).update(latitude=None, longitude=None)
        response = self.post("/api/decisions", {
            "gym_ids": [gym.id for gym in self.gyms],
            "weights": {"distance": 1},
            "user_location": {"latitude": 21.03, "longitude": 105.8},
        })
        self.assertEqual(response.status_code, 422)
        self.assertIn("Iron House chưa có tọa độ", response.content.decode())

    def test_compare_accepts_location_without_saving_a_run(self):
        response = self.post("/api/decisions/compare", {
            "gym_ids": [gym.id for gym in self.gyms],
            "weights": {"distance": 1},
            "user_location": {"latitude": 21.03, "longitude": 105.8},
        })
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(response.json()["methods"]), 6)
        self.assertEqual(DecisionRun.objects.count(), 0)

    def test_location_works_with_contextual_filters(self):
        response = self.post("/api/decisions", {
            "gym_ids": [gym.id for gym in self.gyms],
            "weights": {"price": 0.5, "distance": 0.5},
            "package_pref": {"duration_months": 3},
            "user_location": {"latitude": 21.03, "longitude": 105.8},
        })
        self.assertEqual(response.status_code, 201, response.content)
        run = DecisionRun.objects.get(pk=response.json()["id"])
        self.assertNotIn("user_location", run.params)
        self.assertEqual(len(run.input_snapshot["values"]), 4)

    def test_user_location_validation_and_gym_coordinate_endpoint(self):
        invalid = self.post("/api/decisions", {
            "gym_ids": [gym.id for gym in self.gyms],
            "weights": {"distance": 1},
            "user_location": {"latitude": 91, "longitude": 105.8},
        })
        self.assertEqual(invalid.status_code, 422)

        updated = self.client.put(
            f"/api/gyms/{self.origin.id}/coordinates",
            data=json.dumps({"latitude": 21.05, "longitude": 105.75}),
            content_type="application/json",
        )
        self.assertEqual(updated.status_code, 200, updated.content)
        self.assertEqual(updated.json()["latitude"], 21.05)
        self.assertEqual(updated.json()["longitude"], 105.75)

        partial = self.post("/api/gyms", {
            "name": "Thiếu kinh độ", "latitude": 21.03,
        })
        self.assertEqual(partial.status_code, 422)

    def test_database_rejects_partial_or_out_of_range_gym_coordinates(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Gym.objects.create(name="Thiếu tọa độ", latitude=21.03)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Gym.objects.create(name="Ngoài phạm vi", latitude=91, longitude=105.8)
