import json
from io import StringIO

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase

from dss.models import DecisionRun, Gym, Package, Trainer


class ContextualBase(TestCase):
    def setUp(self):
        call_command("seed_demo", stdout=StringIO())
        self.gyms = {gym.name: gym for gym in Gym.objects.all()}
        self.ids = [gym.id for gym in self.gyms.values()]

    def post(self, url, body):
        return self.client.post(url, json.dumps(body), content_type="application/json")


class PackageAndTrainerEndpoints(ContextualBase):
    def test_package_and_trainer_crud(self):
        gym_id = self.gyms["FitZone Cầu Giấy"].id
        package = self.post(f"/api/gyms/{gym_id}/packages", {
            "name": "Gói sinh viên", "duration_months": 2, "price": 800,
            "benefits": ["Tủ đồ"],
        })
        self.assertEqual(package.status_code, 201, package.content)
        self.assertEqual(package.json()["monthly_price"], 400)
        self.assertIn(
            "Gói sinh viên",
            [item["name"] for item in self.client.get(f"/api/gyms/{gym_id}/packages").json()],
        )
        self.assertEqual(self.client.delete(f"/api/packages/{package.json()['id']}").status_code, 204)

        trainer = self.post(f"/api/gyms/{gym_id}/trainers", {
            "name": "PT mới", "years_experience": 4, "rating": 4.8,
            "specialty": "Sức mạnh", "hourly_rate": 250,
        })
        self.assertEqual(trainer.status_code, 201, trainer.content)
        self.assertIn(
            "PT mới",
            [item["name"] for item in self.client.get(f"/api/gyms/{gym_id}/trainers").json()],
        )
        self.assertEqual(self.client.delete(f"/api/trainers/{trainer.json()['id']}").status_code, 204)

    def test_endpoints_validate_and_report_missing_parents(self):
        bad = self.post(f"/api/gyms/{self.ids[0]}/trainers", {
            "name": "PT lỗi", "years_experience": 1, "rating": 5.1, "hourly_rate": 100,
        })
        self.assertEqual(bad.status_code, 422)
        self.assertEqual(self.post("/api/gyms/99999/packages", {
            "name": "Gói", "duration_months": 1, "price": 100,
        }).status_code, 404)

    def test_database_constraints_and_gym_cascade(self):
        gym = self.gyms["FitZone Cầu Giấy"]
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Trainer.objects.create(
                    gym=gym, name="Sai", years_experience=1, rating=6, hourly_rate=100
                )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Package.objects.create(gym=gym, name="Sai", duration_months=0, price=100)
        package_count = Package.objects.filter(gym=gym).count()
        trainer_count = Trainer.objects.filter(gym=gym).count()
        gym.delete()
        self.assertFalse(Package.objects.filter(gym_id=gym.id).exists())
        self.assertFalse(Trainer.objects.filter(gym_id=gym.id).exists())
        self.assertGreater(package_count, 0)
        self.assertGreater(trainer_count, 0)


class ContextualDecision(ContextualBase):
    def setUp(self):
        super().setUp()
        self.weights = {"price": 0.5, "trainer_quality": 0.3, "trainer_fee": 0.2}

    def test_package_and_trainer_prefilter_synthesizes_and_snapshots_matrix(self):
        response = self.post("/api/decisions", {
            "gym_ids": self.ids,
            "weights": self.weights,
            "package_pref": {"duration_months": 3, "max_monthly_budget": 500},
            "trainer_pref": {
                "required": True, "min_experience": 4, "min_rating": 4.5,
                "max_hourly_rate": 260,
            },
        })
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        self.assertEqual(
            {row["gym"]["name"] for row in body["ranking"]},
            {"FitZone Cầu Giấy", "Iron House"},
        )
        details = self.client.get(f"/api/decisions/{body['id']}").json()
        self.assertEqual(details["steps"]["raw"], [[450.0, 4.7, 250.0], [330.0, 4.6, 220.0]])
        fitzone = next(row for row in details["ranking"] if row["gym"]["name"] == "FitZone Cầu Giấy")
        self.assertEqual(fitzone["context"]["package"]["name"], "Gói 3 tháng")
        self.assertEqual(fitzone["context"]["trainers"][0]["name"], "PT mẫu 1")
        removed = {
            row["name"]
            for step in body["screening_log"]
            for row in step["removed"]
        }
        self.assertEqual(removed, {"Lotus Fitness", "City Gym 24h"})

    def test_prefilter_requires_at_least_two_gyms(self):
        response = self.post("/api/decisions", {
            "gym_ids": self.ids,
            "weights": self.weights,
            "package_pref": {"duration_months": 12, "max_monthly_budget": 300},
        })
        self.assertEqual(response.status_code, 422)
        self.assertIn("chỉ còn 1 phòng", response.content.decode())

    def test_package_preferences_require_a_filter(self):
        response = self.post("/api/decisions", {
            "gym_ids": self.ids,
            "weights": {"price": 1},
            "package_pref": {},
        })
        self.assertEqual(response.status_code, 422)

    def test_compare_applies_contextual_preferences_without_saving(self):
        response = self.post("/api/decisions/compare", {
            "gym_ids": self.ids,
            "weights": self.weights,
            "package_pref": {"duration_months": 3, "max_monthly_budget": 500},
            "trainer_pref": {"required": True, "min_rating": 4.5},
        })
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertTrue(all(len(method["ranking"]) == 2 for method in body["methods"]))
        self.assertEqual({row["name"] for step in body["screening_log"] for row in step["removed"]},
                         {"Lotus Fitness", "City Gym 24h"})
        self.assertEqual(DecisionRun.objects.count(), 0)

    def test_snapshot_keeps_selected_package_after_deletion(self):
        response = self.post("/api/decisions", {
            "gym_ids": self.ids,
            "weights": {"price": 1},
            "package_pref": {"duration_months": 1},
        })
        self.assertEqual(response.status_code, 201, response.content)
        run_id = response.json()["id"]
        gym = self.gyms["FitZone Cầu Giấy"]
        gym.delete()
        detail = self.client.get(f"/api/decisions/{run_id}").json()
        row = next(item for item in detail["ranking"] if item["gym"]["name"] == gym.name)
        self.assertIsNone(row["gym"]["id"])
        self.assertEqual(row["context"]["package"]["name"], "Gói 1 tháng")

    def test_context_response_rounds_monthly_price_to_four_places(self):
        package = Package.objects.get(
            gym=self.gyms["FitZone Cầu Giấy"], name="Gói 3 tháng"
        )
        Package.objects.filter(pk=package.pk).update(price=1000)
        response = self.post("/api/decisions", {
            "gym_ids": self.ids,
            "weights": {"price": 1},
            "package_pref": {"duration_months": 3},
        })
        self.assertEqual(response.status_code, 201, response.content)
        fitzone = next(
            row for row in response.json()["ranking"]
            if row["gym"]["name"] == "FitZone Cầu Giấy"
        )
        self.assertEqual(fitzone["context"]["package"]["monthly_price"], 333.3333)

    def test_seed_real_contextual_data_is_idempotent(self):
        from dss.management.commands.seed_real import GYMS

        call_command("seed_real", stdout=StringIO())
        call_command("seed_real", stdout=StringIO())
        real_ids = Gym.objects.filter(name__in=[row[0] for row in GYMS]).values_list("id", flat=True)
        self.assertEqual(Package.objects.filter(gym_id__in=real_ids).count(), 40)
        self.assertEqual(Trainer.objects.filter(gym_id__in=real_ids).count(), 10)

    def test_contextual_matrix_query_count_does_not_scale_with_gyms(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        payload = {"weights": {"trainer_quality": 1}}
        with CaptureQueriesContext(connection) as few:
            response = self.post("/api/decisions", {
                **payload, "gym_ids": self.ids[:2],
            })
        self.assertEqual(response.status_code, 201, response.content)
        with CaptureQueriesContext(connection) as many:
            response = self.post("/api/decisions", {
                **payload, "gym_ids": self.ids,
            })
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(len(few), len(many))
