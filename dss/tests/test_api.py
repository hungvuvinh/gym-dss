import json

from django.core.management import call_command
from django.test import TestCase

from dss.models import DecisionResult, DecisionRun, Gym, GymScore

WEIGHTS = {"price": 0.30, "distance": 0.25, "equipment": 0.20, "hours": 0.10, "rating": 0.15}


class ApiTestCase(TestCase):
    def setUp(self):
        call_command("seed_demo", stdout=open("/dev/null", "w"))
        self.ids = {g.name: g.id for g in Gym.objects.all()}

    def post(self, url, body):
        return self.client.post(url, json.dumps(body), content_type="application/json")

    def put(self, url, body):
        return self.client.put(url, json.dumps(body), content_type="application/json")


class DecisionEndpoint(ApiTestCase):
    def test_full_ranking_matches_design_doc(self):
        res = self.post("/api/decisions", {"gym_ids": list(self.ids.values()), "weights": WEIGHTS})
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual(
            [(r["rank"], r["gym"]["name"], r["closeness"]) for r in body["ranking"]],
            [
                (1, "FitZone Cầu Giấy", 0.7386),
                (2, "Lotus Fitness", 0.5515),
                (3, "City Gym 24h", 0.5063),
                (4, "Iron House", 0.4437),
            ],
        )
        # Lưu đúng 1 lần chạy và 4 kết quả.
        self.assertEqual(DecisionRun.objects.count(), 1)
        self.assertEqual(DecisionResult.objects.filter(run_id=body["id"]).count(), 4)

    def test_query_count_is_fixed(self):
        """Số truy vấn không tăng theo số phòng (không có N+1)."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        ids = list(self.ids.values())
        with CaptureQueriesContext(connection) as small:
            self.post("/api/decisions", {"gym_ids": ids[:2], "weights": WEIGHTS})
        with CaptureQueriesContext(connection) as large:
            self.post("/api/decisions", {"gym_ids": ids, "weights": WEIGHTS})
        self.assertEqual(len(small), len(large))

    def test_snapshot_survives_later_price_change(self):
        res = self.post("/api/decisions", {"gym_ids": list(self.ids.values()), "weights": WEIGHTS})
        run_id = res.json()["id"]
        GymScore.objects.filter(gym__name="Iron House", criterion__code="price").update(value=50)
        detail = self.client.get(f"/api/decisions/{run_id}").json()
        names = detail["steps"]["gyms"]
        self.assertEqual(detail["steps"]["raw"][names.index("Iron House")][0], 300.0)

    def test_detail_has_steps(self):
        run_id = self.post(
            "/api/decisions", {"gym_ids": list(self.ids.values()), "weights": WEIGHTS}
        ).json()["id"]
        steps = self.client.get(f"/api/decisions/{run_id}").json()["steps"]
        self.assertEqual(steps["codes"], ["price", "distance", "equipment", "hours", "rating"])
        self.assertEqual(steps["benefit"], [False, False, True, True, True])
        self.assertAlmostEqual(steps["best"][0], 0.0792, places=4)

    def test_history_list(self):
        self.post("/api/decisions", {"gym_ids": list(self.ids.values()), "weights": WEIGHTS})
        items = self.client.get("/api/decisions").json()
        self.assertEqual(items[0]["winner"], "FitZone Cầu Giấy")
        self.assertEqual(items[0]["n_gyms"], 4)

    def test_history_kept_after_gym_deleted(self):
        run_id = self.post(
            "/api/decisions", {"gym_ids": list(self.ids.values()), "weights": WEIGHTS}
        ).json()["id"]
        self.assertEqual(self.client.delete(f"/api/gyms/{self.ids['Iron House']}").status_code, 204)
        ranking = self.client.get(f"/api/decisions/{run_id}").json()["ranking"]
        last = ranking[-1]
        self.assertEqual((last["gym"]["id"], last["gym"]["name"]), (None, "Iron House"))


class ElectreCrossCheck(ApiTestCase):
    def test_no_note_when_topsis_top_two_not_both_in_kernel(self):
        res = self.post("/api/decisions", {"gym_ids": list(self.ids.values()), "weights": WEIGHTS})
        electre = res.json()["electre"]
        # ELECTRE (cột cost đảo 1/x như tài liệu) chọn Lotus, TOPSIS chọn FitZone: không ghi chú.
        self.assertEqual(electre, {"c_threshold": 0.5, "d_threshold": 0.5,
                                   "kernel": ["Lotus Fitness"], "note": None})

    def test_note_when_top_two_both_in_kernel(self):
        # Chi nhánh thứ hai, cùng mọi chỉ số với FitZone Cầu Giấy.
        clone = self.post("/api/gyms", {
            "name": "FitZone Hai Bà Trưng",
            "scores": {"price": 450, "distance": 1.2, "equipment": 7, "hours": 16, "rating": 4.2},
        }).json()["id"]
        ids = [self.ids["FitZone Cầu Giấy"], clone, self.ids["Iron House"]]
        run_id = self.post("/api/decisions", {"gym_ids": ids, "weights": WEIGHTS}).json()["id"]
        electre = self.client.get(f"/api/decisions/{run_id}").json()["electre"]
        self.assertEqual(sorted(electre["kernel"]), ["FitZone Cầu Giấy", "FitZone Hai Bà Trưng"])
        self.assertIn("đều nằm trong lõi ELECTRE", electre["note"])

    def test_cross_check_uses_snapshot(self):
        res = self.post("/api/decisions", {"gym_ids": list(self.ids.values()), "weights": WEIGHTS})
        run_id = res.json()["id"]
        GymScore.objects.filter(gym__name="Iron House", criterion__code="price").update(value=50)
        detail = self.client.get(f"/api/decisions/{run_id}").json()
        self.assertEqual(detail["electre"], res.json()["electre"])


class SeedRealData(ApiTestCase):
    def test_real_gyms_are_rankable_and_reseed_is_safe(self):
        from dss.management.commands.seed_real import GYMS

        call_command("seed_real", stdout=open("/dev/null", "w"))
        call_command("seed_real", stdout=open("/dev/null", "w"))
        real = Gym.objects.filter(name__in=[g[0] for g in GYMS])
        self.assertEqual(real.count(), 10)
        self.assertEqual(GymScore.objects.filter(gym__in=real).count(), 70)
        self.assertEqual(
            GymScore.objects.filter(gym__in=real, criterion__code="temperature").count(), 10
        )
        self.assertEqual(
            GymScore.objects.filter(gym__in=real, criterion__code="cleanliness").count(), 10
        )
        res = self.post("/api/decisions", {"gym_ids": [g.id for g in real], "weights": WEIGHTS})
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(len(res.json()["ranking"]), 10)
        all_static_weights = {
            "price": 0.20, "distance": 0.10, "equipment": 0.15, "hours": 0.10,
            "rating": 0.15, "temperature": 0.15, "cleanliness": 0.15,
        }
        res = self.post(
            "/api/decisions",
            {"gym_ids": [g.id for g in real], "weights": all_static_weights},
        )
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(len(res.json()["ranking"]), 10)


class DecisionValidation(ApiTestCase):
    def assertStatus(self, body, status, contains=None):
        res = self.post("/api/decisions", body)
        self.assertEqual(res.status_code, status, res.content)
        if contains:
            self.assertIn(contains, res.content.decode())

    def test_weights_must_sum_to_one(self):
        self.assertStatus({"gym_ids": list(self.ids.values()), "weights": {**WEIGHTS, "price": 0.5}},
                          422, "tổng trọng số")

    def test_weight_must_be_positive(self):
        self.assertStatus({"gym_ids": list(self.ids.values()),
                           "weights": {"price": 1.0, "distance": 0}}, 422)

    def test_needs_two_gyms(self):
        self.assertStatus({"gym_ids": [self.ids["Iron House"]], "weights": WEIGHTS}, 422)

    def test_duplicate_gym_ids(self):
        gid = self.ids["Iron House"]
        self.assertStatus({"gym_ids": [gid, gid], "weights": WEIGHTS}, 422, "trùng")

    def test_unknown_gym(self):
        self.assertStatus({"gym_ids": [self.ids["Iron House"], 99999], "weights": WEIGHTS}, 404)

    def test_unknown_criterion(self):
        self.assertStatus({"gym_ids": list(self.ids.values()), "weights": {"price": 0.5, "wifi": 0.5}},
                          422, "wifi")

    def test_missing_score_named_in_error(self):
        GymScore.objects.filter(gym__name="Iron House", criterion__code="hours").delete()
        self.assertStatus({"gym_ids": list(self.ids.values()), "weights": WEIGHTS},
                          422, "Iron House thiếu hours")

    def test_gym_with_no_scores_at_all(self):
        empty = Gym.objects.create(name="Phòng mới")
        self.assertStatus({"gym_ids": [self.ids["Iron House"], empty.id], "weights": WEIGHTS},
                          422, "Phòng mới thiếu")

    def test_subset_of_criteria_is_allowed(self):
        res = self.post("/api/decisions", {"gym_ids": list(self.ids.values()),
                                           "weights": {"price": 0.6, "rating": 0.4}})
        self.assertEqual(res.status_code, 201, res.content)


class GymEndpoints(ApiTestCase):
    def test_criteria_list(self):
        codes = [c["code"] for c in self.client.get("/api/criteria").json()]
        self.assertEqual(codes, [
            "price", "distance", "equipment", "hours", "rating", "temperature", "cleanliness",
            "trainer_quality", "trainer_fee",
        ])

    def test_create_and_rank_new_gym(self):
        res = self.post("/api/gyms", {
            "name": "Elite Gym", "address": "Hoàn Kiếm",
            "scores": {"price": 500, "distance": 1.0, "equipment": 8, "hours": 17, "rating": 4.5},
        })
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.json()["scores"]["price"], 500.0)
        res = self.post("/api/decisions", {"gym_ids": [*self.ids.values(), res.json()["id"]],
                                           "weights": WEIGHTS})
        self.assertEqual(len(res.json()["ranking"]), 5)

    def test_duplicate_name_is_409(self):
        res = self.post("/api/gyms", {"name": "Iron House"})
        self.assertEqual(res.status_code, 409)

    def test_bad_criterion_on_create_rolls_back(self):
        res = self.post("/api/gyms", {"name": "Ghost", "scores": {"wifi": 1}})
        self.assertEqual(res.status_code, 422)
        self.assertFalse(Gym.objects.filter(name="Ghost").exists())

    def test_score_must_be_positive(self):
        res = self.post("/api/gyms", {"name": "Zero", "scores": {"price": 0}})
        self.assertEqual(res.status_code, 422)

    def test_put_scores_updates_cell(self):
        gid = self.ids["Iron House"]
        res = self.put(f"/api/gyms/{gid}/scores", {"scores": {"price": 350}})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["scores"]["price"], 350.0)
        self.assertEqual(res.json()["scores"]["rating"], 3.9)

    def test_get_missing_gym_404(self):
        self.assertEqual(self.client.get("/api/gyms/99999").status_code, 404)

    def test_home_page_renders(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Chọn phòng gym")
