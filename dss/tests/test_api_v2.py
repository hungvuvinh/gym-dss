"""API cho các tính năng theo Chương 2-3: lọc, nhiều phương pháp, so sánh, độ nhạy, cách lập trọng số."""
import json

from django.core.management import call_command
from django.test import TestCase

from dss.models import Criterion, DecisionResult, DecisionRun, Gym

W5 = {"price": 0.30, "distance": 0.25, "equipment": 0.20, "hours": 0.10, "rating": 0.15}


class Base(TestCase):
    def setUp(self):
        call_command("seed_demo", stdout=open("/dev/null", "w"))
        self.ids = {g.name: g.id for g in Gym.objects.all()}
        self.all = list(self.ids.values())

    def post(self, url, body):
        return self.client.post(url, json.dumps(body), content_type="application/json")

    def decide(self, **extra):
        res = self.post("/api/decisions", {"gym_ids": self.all, "weights": W5, **extra})
        self.assertEqual(res.status_code, 201, res.content)
        return res.json()


class Methods(Base):
    def test_methods_list(self):
        codes = [m["code"] for m in self.client.get("/api/methods").json()]
        self.assertEqual(codes, ["topsis", "saw", "electre", "promethee", "maximax", "maximin"])

    def test_saw_picks_lotus(self):
        body = self.decide(method="saw")
        self.assertEqual(body["ranking"][0]["gym"]["name"], "Lotus Fitness")
        self.assertEqual(body["ranking"][0]["score"], 0.7875)
        self.assertIsNone(body["ranking"][0]["closeness"])

    def test_electre_kernel_details(self):
        body = self.decide(method="electre")
        top = [r for r in body["ranking"] if r["rank"] == 1]
        self.assertTrue(all(r["details"]["in_kernel"] for r in top))
        steps = self.client.get(f"/api/decisions/{body['id']}").json()["steps"]
        self.assertIn("concordance", steps)
        self.assertEqual(sorted(steps["kernel"]), sorted(r["gym"]["name"] for r in top))

    def test_promethee_flows_sum_to_zero(self):
        body = self.decide(method="promethee")
        self.assertAlmostEqual(sum(r["score"] for r in body["ranking"]), 0, places=3)
        self.assertIn("phi_plus", body["ranking"][0]["details"])

    def test_unknown_method_422(self):
        res = self.post("/api/decisions", {"gym_ids": self.all, "weights": W5, "method": "magic"})
        self.assertEqual(res.status_code, 422)

    def test_compare_runs_every_method_and_saves_nothing(self):
        res = self.post("/api/decisions/compare", {"gym_ids": self.all, "weights": W5})
        self.assertEqual(res.status_code, 200, res.content)
        winners = {m["method"]: m["winners"] for m in res.json()["methods"]}
        self.assertEqual(winners["topsis"], ["FitZone Cầu Giấy"])
        self.assertEqual(winners["saw"], ["Lotus Fitness"])
        self.assertEqual(DecisionRun.objects.count(), 0)


class Screening(Base):
    def test_conjunctive_thresholds(self):
        body = self.decide(screening={"thresholds": {"price": 700, "distance": 3}})
        self.assertEqual([r["gym"]["name"] for r in body["ranking"]], ["FitZone Cầu Giấy", "City Gym 24h"])
        removed = {r["name"]: r["reason"] for r in body["screening_log"][0]["removed"]}
        self.assertIn("price = 800, cần price ≤ 700", removed["Lotus Fitness"])
        self.assertEqual(DecisionResult.objects.filter(run_id=body["id"]).count(), 2)

    def test_threshold_on_criterion_without_weight(self):
        """Lọc theo nhiệt độ nhưng không xếp hạng theo nhiệt độ."""
        body = self.decide(screening={"thresholds": {"temperature": 2}})
        self.assertNotIn("Iron House", [r["gym"]["name"] for r in body["ranking"]])  # 27 °C lệch 5
        self.assertEqual(set(body["weights"]), set(W5))

    def test_sequential_needs_matching_order(self):
        res = self.post("/api/decisions", {"gym_ids": self.all, "weights": W5,
                                           "screening": {"thresholds": {"price": 700}, "mode": "sequential",
                                                         "order": ["distance"]}})
        self.assertEqual(res.status_code, 422)

    def test_single_survivor(self):
        body = self.decide(screening={"thresholds": {"price": 350}})
        self.assertEqual(len(body["ranking"]), 1)
        self.assertIsNone(body["ranking"][0]["score"])
        self.assertIn("note", body["ranking"][0]["details"])

    def test_nothing_survives_422(self):
        res = self.post("/api/decisions", {"gym_ids": self.all, "weights": W5,
                                           "screening": {"thresholds": {"price": 100}}})
        self.assertEqual(res.status_code, 422)
        self.assertIn("không còn phòng nào", res.content.decode())

    def test_remove_dominated(self):
        dominated = Gym.objects.create(name="Phòng tệ")
        call_command("seed_demo", stdout=open("/dev/null", "w"))
        from dss.models import GymScore
        for c, v in zip(Criterion.objects.all(), [900, 5, 5, 12, 3.5, 30, 1]):
            GymScore.objects.create(gym=dominated, criterion=c, value=v)
        res = self.post("/api/decisions", {"gym_ids": [*self.all, dominated.id], "weights": W5,
                                           "screening": {"remove_dominated": True}})
        body = res.json()
        self.assertNotIn("Phòng tệ", [r["gym"]["name"] for r in body["ranking"]])
        self.assertIn("bị trội bởi", body["screening_log"][-1]["removed"][0]["reason"])


class AttributeKinds(Base):
    def test_target_criterion_prefers_closest_to_ideal(self):
        body = self.decide(weights={"temperature": 1.0})
        self.assertEqual(body["ranking"][0]["gym"]["name"], "City Gym 24h")   # đúng 22 °C
        self.assertEqual(body["ranking"][-1]["gym"]["name"], "Iron House")    # 27 °C

    def test_linguistic_score_must_be_on_scale(self):
        res = self.post("/api/gyms", {"name": "X", "scores": {"cleanliness": 5}})
        self.assertEqual(res.status_code, 422)
        res = self.post("/api/gyms", {"name": "Y", "scores": {"cleanliness": 2.5}})
        self.assertEqual(res.status_code, 422)
        res = self.post("/api/gyms", {"name": "Z", "scores": {"cleanliness": 4}})
        self.assertEqual(res.status_code, 201)

    def test_criteria_expose_target_and_scale(self):
        c = {x["code"]: x for x in self.client.get("/api/criteria").json()}
        self.assertEqual(c["temperature"]["target_value"], 22.0)
        self.assertEqual(c["cleanliness"]["scale"], ["kém", "trung bình", "tốt", "rất tốt"])


class Weights(Base):
    def test_rank(self):
        res = self.post("/api/weights/rank", {"order": ["price", "distance", "equipment", "rating", "hours"]})
        w = res.json()["weights"]
        self.assertAlmostEqual(w["price"], 5 / 15)
        self.assertAlmostEqual(w["hours"], 1 / 15)

    def test_pairwise(self):
        p, x = True, False
        res = self.post("/api/weights/pairwise", {"codes": ["price", "distance", "equipment", "rating"],
                                                  "prefer": [[x, p, x, p], [x, x, x, x], [p, p, x, p], [x, p, x, x]]})
        self.assertEqual(res.json()["weights"], {"price": 0.3, "distance": 0.1, "equipment": 0.4, "rating": 0.2})

    def test_ahp(self):
        m = [[1, 7, 1, 7], [1 / 7, 1, 1 / 3, 2], [1, 3, 1, 5], [1 / 7, 1 / 2, 1 / 5, 1]]
        res = self.post("/api/weights/ahp", {"codes": ["price", "distance", "equipment", "rating"], "matrix": m})
        body = res.json()
        self.assertAlmostEqual(body["weights"]["price"], 0.48, places=2)
        self.assertTrue(body["consistent"])

    def test_ahp_not_reciprocal_422(self):
        res = self.post("/api/weights/ahp", {"codes": ["price", "distance"], "matrix": [[1, 3], [3, 1]]})
        self.assertEqual(res.status_code, 422)

    def test_unknown_code_422(self):
        self.assertEqual(self.post("/api/weights/rank", {"order": ["wifi"]}).status_code, 422)


class Sensitivity(Base):
    def test_price_range_and_flip(self):
        run_id = self.decide()["id"]
        body = self.client.get(f"/api/decisions/{run_id}/sensitivity").json()
        self.assertEqual(body["winners"], ["FitZone Cầu Giấy"])
        price = next(c for c in body["criteria"] if c["code"] == "price")
        self.assertLessEqual(price["stable_from"], 0.3)
        self.assertGreaterEqual(price["stable_to"], 0.3)
        self.assertEqual(price["below"]["winners"], ["Lotus Fitness"])


class BackwardCompat(Base):
    def test_old_snapshot_without_directions_still_explains(self):
        """Lần chạy tạo trước migration 0002 chỉ có cờ benefit trong snapshot."""
        run = DecisionRun.objects.create(
            method="topsis", weights=W5,
            input_snapshot={"gym_ids": self.all, "gyms": list(self.ids), "codes": list(W5),
                            "benefit": [False, False, True, True, True],
                            "values": [[450, 1.2, 7, 16, 4.2], [300, 3.5, 6, 14, 3.9],
                                       [800, 0.8, 9, 18, 4.7], [600, 2.0, 8, 24, 4.4]]},
        )
        res = self.client.get(f"/api/decisions/{run.id}")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertAlmostEqual(res.json()["steps"]["best"][0], 0.0792, places=4)
