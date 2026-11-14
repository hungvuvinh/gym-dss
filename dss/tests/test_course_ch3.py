"""Đối chiếu engine với các ví dụ trong slide Chương 3 (HeTGQD_Chuong_3.pdf, TD Khang)."""
from math import exp, sqrt

from django.test import SimpleTestCase

from dss.engine.matrix import BENEFIT, COST, TARGET, Matrix
from dss.engine.methods import promethee_i_relation, run_electre, run_promethee, run_saw
from dss.engine.pipeline import evaluate, reweight, stability
from dss.engine.prepare import LINEAR, VECTOR, normalize, orient_all_benefit, target_scores
from dss.engine.screening import CONJUNCTIVE, DISJUNCTIVE, SEQUENTIAL, ScreeningConfig, dominators, screen
from dss.engine.weights import ahp_combine, ahp_priorities, from_pairwise, from_rank


def col(rows, j):
    return [r[j] for r in rows]


class AlmostMixin:
    # Slide cắt bớt (không làm tròn) chữ số và tính các bước sau từ số đã cắt,
    # nên so với slide dùng sai số 5e-4 thay vì 4 chữ số tuyệt đối.
    def assertListAlmost(self, got, expected, places=None, delta=5e-4):
        self.assertEqual(len(got), len(expected))
        for g, e in zip(got, expected):
            if places is None:
                self.assertAlmostEqual(g, e, delta=delta)
            else:
                self.assertAlmostEqual(g, e, places=places)


# Ví dụ "Cắt giảm ngân sách": X1 số người bị ảnh hưởng (giá), X2 tiền tiết kiệm (lợi ích),
# X3 chi phí phát sinh đã đổi sang thang điểm (trung bình=3, thấp=4, rất thấp=5; lợi ích).
BUDGET = Matrix(
    names=["A1", "A2", "A3"], codes=["X1", "X2", "X3"],
    directions=[COST, BENEFIT, BENEFIT], targets=[None, None, None],
    values=[[30, 174140, 3], [29, 74683, 4], [12, 22496, 5]],
)
BUDGET_W = [0.2, 0.7, 0.1]


class Normalization(AlmostMixin, SimpleTestCase):
    """Slide 47: VÍ DỤ - CHUẨN HÓA."""

    def test_cost_attribute(self):
        mx = Matrix(["a", "b", "c"], ["x"], [COST], [None], [[30], [29], [12]])
        prepared = orient_all_benefit(mx)
        self.assertListAlmost(col(normalize(prepared, LINEAR), 0), [0.4, 0.414, 1], places=3)
        self.assertListAlmost(col(normalize(prepared, VECTOR), 0), [0.3466, 0.3587, 0.8667])

    def test_benefit_attribute(self):
        rows = [[174170], [74683], [22496]]
        self.assertListAlmost(col(normalize(rows, LINEAR), 0), [1, 0.429, 0.129], places=3)
        self.assertListAlmost(col(normalize(rows, VECTOR), 0), [0.913, 0.391, 0.118], places=3)

    def test_non_monotonic_attribute(self):
        """Theo công thức trên slide: σ = sqrt(Σ(x − x0)² / (m − 1)) = sqrt(15/4)."""
        r = target_scores([3, 4, 5, 6, 7], 4)
        sigma = sqrt(15 / 4)
        self.assertEqual(r[1], 1.0)  # x = x0 là tốt nhất
        self.assertAlmostEqual(r[0], exp(-((1 / sigma) ** 2) / 2))
        self.assertAlmostEqual(r[4], exp(-((3 / sigma) ** 2) / 2))
        self.assertAlmostEqual(r[0], r[2])  # 3 và 5 cùng cách x0 một đơn vị
        self.assertGreater(r[0], r[3])       # lệch 1 tốt hơn lệch 2

    def test_target_all_equal(self):
        self.assertEqual(target_scores([22, 22], 22), [1.0, 1.0])


class Weights(AlmostMixin, SimpleTestCase):
    """Slide 48: VÍ DỤ - TRỌNG SỐ, và các slide AHP."""

    def test_from_rank(self):
        self.assertListAlmost(from_rank(5), [0.33, 0.27, 0.2, 0.13, 0.07], places=2)

    def test_from_pairwise_table(self):
        p, x = True, False
        prefer = [
            [x, p, x, p],  # X1
            [x, x, x, x],  # X2
            [p, p, x, p],  # X3
            [x, p, x, x],  # X4
        ]
        self.assertListAlmost(from_pairwise(prefer), [0.3, 0.1, 0.4, 0.2])

    def test_pairwise_rejects_contradiction(self):
        with self.assertRaises(ValueError):
            from_pairwise([[False, True], [True, False]])

    def test_ahp_criteria_weights(self):
        a = [[1, 7, 1, 7], [1 / 7, 1, 1 / 3, 2], [1, 3, 1, 5], [1 / 7, 1 / 2, 1 / 5, 1]]
        r = ahp_priorities(a)
        self.assertListAlmost(r["geometric_means"], [2.65, 0.56, 1.97, 0.35], places=2)
        self.assertListAlmost(r["weights"], [0.48, 0.10, 0.36, 0.06], places=2)

    def test_ahp_full_example(self):
        crit = ahp_priorities([[1, 7, 1, 7], [1 / 7, 1, 1 / 3, 2], [1, 3, 1, 5], [1 / 7, 1 / 2, 1 / 5, 1]])["weights"]
        mats = [
            [[1, 1 / 3, 2], [3, 1, 5], [1 / 2, 1 / 5, 1]],      # thỏa M
            [[1, 3, 1 / 5], [1 / 3, 1, 1 / 7], [5, 7, 1]],      # thỏa S
            [[1, 1 / 5, 2], [5, 1, 7], [1 / 2, 1 / 7, 1]],      # thỏa G
            [[1, 1 / 3, 1 / 5], [3, 1, 1 / 3], [5, 3, 1]],      # thỏa W
        ]
        local = [ahp_priorities(m)["weights"] for m in mats]
        self.assertListAlmost(local[0], [0.23, 0.65, 0.12], places=2)
        self.assertListAlmost(local[1], [0.19, 0.08, 0.73], places=2)
        self.assertListAlmost(ahp_combine(crit, local), [0.1966, 0.6020, 0.2014], places=2)

    def test_ahp_rejects_non_reciprocal(self):
        with self.assertRaises(ValueError):
            ahp_priorities([[1, 3], [3, 1]])

    def test_ahp_inconsistency_is_flagged(self):
        # A > B (9), B > C (9), nhưng C > A (9): mâu thuẫn nặng.
        r = ahp_priorities([[1, 9, 1 / 9], [1 / 9, 1, 9], [9, 1 / 9, 1]])
        self.assertFalse(r["consistent"])
        self.assertGreater(r["cr"], 0.1)


class Electre(AlmostMixin, SimpleTestCase):
    """Slide 62-63: Ví dụ ELECTRE, cắt giảm ngân sách Khoa Thể dục."""

    def setUp(self):
        self.out = run_electre(BUDGET, BUDGET_W, {})
        self.s = self.out.steps

    def test_step1_normalized(self):
        n = self.s["normalized"]
        self.assertListAlmost(n[0], [0.3466, 0.9126, 0.4243])
        self.assertListAlmost(n[2], [0.8667, 0.1179, 0.7071])

    def test_step2_weighted(self):
        self.assertListAlmost(self.s["weighted"][0], [0.0693, 0.6388, 0.0424])
        self.assertListAlmost(self.s["weighted"][2], [0.1733, 0.0825, 0.0707])

    def test_step4_indices(self):
        C, D = self.s["concordance"], self.s["discordance"]
        for p, q in [(0, 1), (0, 2), (1, 2)]:
            self.assertAlmostEqual(C[p][q], 0.7)
            self.assertAlmostEqual(C[q][p], 0.3)
        self.assertAlmostEqual(D[0][1], 0.0435, delta=5e-4)
        self.assertAlmostEqual(D[0][2], 0.1921, delta=5e-4)
        self.assertAlmostEqual(D[1][0], 0.9565, delta=5e-4)
        self.assertAlmostEqual(D[1][2], 0.3766, delta=5e-4)
        self.assertAlmostEqual(D[2][0], 0.8079, delta=5e-4)
        self.assertAlmostEqual(D[2][1], 0.6234, delta=5e-4)

    def test_step5_thresholds_graph_kernel(self):
        self.assertAlmostEqual(self.s["c_threshold"], 0.5)
        self.assertAlmostEqual(self.s["d_threshold"], 0.5)
        self.assertEqual(sorted(map(tuple, self.s["edges"])), [("A1", "A2"), ("A1", "A3"), ("A2", "A3")])
        self.assertEqual(self.s["kernel"], ["A1"])
        self.assertTrue(self.s["kernel_complete"])

    def test_ranking_puts_kernel_first(self):
        ev = evaluate(BUDGET, dict(zip(BUDGET.codes, BUDGET_W)), "electre")
        self.assertEqual(ev.ranking, [(0, 1), (1, 2), (2, 2)])  # A2 trội 1 phòng nên đứng trước A3


class Promethee(AlmostMixin, SimpleTestCase):
    """Slide không có ví dụ số: số dưới đây tính tay trên dữ liệu cắt giảm ngân sách.
    π(A1,A2)=π(A1,A3)=π(A2,A3)=0.7 (chỉ X2 hơn); chiều ngược lại = 0.3 (X1, X3 hơn)."""

    def test_flows(self):
        out = run_promethee(BUDGET, BUDGET_W, {})
        self.assertListAlmost(out.steps["phi_plus"], [0.7, 0.5, 0.3])
        self.assertListAlmost(out.steps["phi_minus"], [0.3, 0.5, 0.7])
        self.assertListAlmost(out.score, [0.4, 0.0, -0.4])
        self.assertAlmostEqual(sum(out.score), 0.0)  # tổng φ luôn bằng 0
        self.assertEqual({r["relation"] for r in out.steps["promethee_i"]}, {"P"})

    def test_promethee_i_relations(self):
        self.assertEqual(promethee_i_relation(0.6, 0.2, 0.4, 0.3), "P")   # φ+ lớn hơn, φ- nhỏ hơn
        self.assertEqual(promethee_i_relation(0.4, 0.3, 0.6, 0.2), "P-")
        self.assertEqual(promethee_i_relation(0.5, 0.5, 0.5, 0.5), "I")
        self.assertEqual(promethee_i_relation(0.6, 0.5, 0.4, 0.3), "R")   # φ+ lớn hơn nhưng φ- cũng lớn hơn


SCHOLARSHIP = Matrix(
    names=list("ABCDEF"), codes=["GRE", "GPA", "College", "Recommendation", "Interview"],
    directions=[BENEFIT] * 5, targets=[None] * 5,
    values=[[690, 3.1, 9, 7, 4], [590, 3.9, 7, 6, 10], [600, 3.6, 8, 8, 7],
            [620, 3.8, 7, 10, 6], [700, 2.8, 10, 4, 6], [650, 4.0, 6, 9, 8]],
)
THRESHOLDS = {"GRE": 620, "GPA": 3.2, "College": 6, "Recommendation": 6, "Interview": 6}


class Screening(SimpleTestCase):
    """Slide 50-54: TRỘI, HỘI, TUYỂN, LOẠI BỎ DẦN."""

    def names(self, mx, rows):
        return [mx.names[i] for i in rows]

    def test_conjunctive(self):
        alive, log = screen(SCHOLARSHIP, list(range(6)), ScreeningConfig(THRESHOLDS, CONJUNCTIVE))
        self.assertEqual(self.names(SCHOLARSHIP, alive), ["D", "F"])
        reasons = {r["name"]: r["reason"] for r in log[0]["removed"]}
        self.assertIn("GPA = 3.1, cần GPA ≥ 3.2", reasons["A"])

    def test_disjunctive(self):
        alive, _ = screen(SCHOLARSHIP, list(range(6)), ScreeningConfig(THRESHOLDS, DISJUNCTIVE))
        self.assertEqual(len(alive), 6)

    def test_sequential_in_slide_order(self):
        order = ["GRE", "GPA", "College", "Interview", "Recommendation"]
        alive, log = screen(SCHOLARSHIP, list(range(6)), ScreeningConfig(THRESHOLDS, SEQUENTIAL, order))
        self.assertEqual(self.names(SCHOLARSHIP, alive), ["D", "F"])
        self.assertEqual([r["name"] for r in log[0]["removed"]], ["B", "C"])   # GRE ≥ 620
        self.assertEqual([r["name"] for r in log[1]["removed"]], ["A", "E"])   # GPA ≥ 3.2

    def test_sequential_stops_at_one(self):
        alive, log = screen(SCHOLARSHIP, list(range(6)),
                            ScreeningConfig({"GRE": 695, "GPA": 3.5}, SEQUENTIAL))
        self.assertEqual(self.names(SCHOLARSHIP, alive), ["E"])
        self.assertEqual(len(log), 1)

    def test_sequential_skips_step_that_empties(self):
        alive, log = screen(SCHOLARSHIP, list(range(6)),
                            ScreeningConfig({"GRE": 650, "GPA": 4.5}, SEQUENTIAL))
        self.assertEqual(self.names(SCHOLARSHIP, alive), ["A", "E", "F"])
        self.assertIn("bỏ qua", log[1]["note"])

    def test_dominance_example(self):
        """VÍ DỤ - TRỘI: poor=1, fair=2, good=3, excellent=4; X3 là xác suất phát sinh vấn đề (nhỏ thì tốt)."""
        mx = Matrix(
            names=[f"S{i}" for i in range(1, 8)], codes=["X1", "X2", "X3"],
            directions=[BENEFIT, BENEFIT, COST], targets=[None] * 3,
            values=[[1, 3, 0.5], [4, 2, 1.0], [1, 1, 1.0], [2, 2, 0.1], [3, 4, 0.2], [2, 3, 0.9], [3, 2, 1.0]],
        )
        dom = dominators(mx, list(range(7)))
        undominated = [mx.names[i] for i in range(7) if not dom[i]]
        self.assertEqual(undominated, ["S2", "S4", "S5"])
        self.assertIn(1, dom[6])  # S2 → S7
        self.assertIn(4, dom[0])  # S5 → S1

    def test_identical_alternatives_do_not_dominate_each_other(self):
        mx = Matrix(["a", "b"], ["x"], [BENEFIT], [None], [[5], [5]])
        self.assertEqual(dominators(mx, [0, 1]), {0: [], 1: []})

    def test_target_threshold(self):
        mx = Matrix(["a", "b", "c"], ["t"], [TARGET], [22.0], [[24], [28], [21]])
        alive, _ = screen(mx, [0, 1, 2], ScreeningConfig({"t": 2}))
        self.assertEqual(alive, [0, 2])


GYMS = Matrix(
    names=["FitZone", "Iron House", "Lotus", "City Gym"],
    codes=["price", "distance", "equipment", "hours", "rating"],
    directions=[COST, COST, BENEFIT, BENEFIT, BENEFIT], targets=[None] * 5,
    values=[[450, 1.2, 7, 16, 4.2], [300, 3.5, 6, 14, 3.9], [800, 0.8, 9, 18, 4.7], [600, 2.0, 8, 24, 4.4]],
)
GYM_W = {"price": 0.30, "distance": 0.25, "equipment": 0.20, "hours": 0.10, "rating": 0.15}


class MethodsOnGyms(AlmostMixin, SimpleTestCase):
    def winner(self, method, **params):
        ev = evaluate(GYMS, GYM_W, method, params)
        return [GYMS.names[i] for i, r in ev.ranking if r == 1]

    def test_methods_can_disagree(self):
        self.assertEqual(self.winner("topsis"), ["FitZone"])
        self.assertEqual(self.winner("saw"), ["Lotus"])
        self.assertEqual(self.winner("maximin"), ["FitZone"])

    def test_saw_value(self):
        out = run_saw(GYMS, list(GYM_W.values()), {"normalization": LINEAR})
        self.assertAlmostEqual(out.score[2], 0.7875, places=4)

    def test_screening_then_rank(self):
        ev = evaluate(GYMS, GYM_W, "topsis", screening=ScreeningConfig({"price": 700, "distance": 3}))
        self.assertEqual([GYMS.names[i] for i, _ in ev.ranking], ["FitZone", "City Gym"])

    def test_single_survivor(self):
        ev = evaluate(GYMS, GYM_W, "topsis", screening=ScreeningConfig({"price": 400}))
        self.assertIsNone(ev.output)
        self.assertEqual(ev.ranking, [(1, 1)])

    def test_nothing_survives(self):
        with self.assertRaises(ValueError):
            evaluate(GYMS, GYM_W, "topsis", screening=ScreeningConfig({"price": 100}))


class Sensitivity(AlmostMixin, SimpleTestCase):
    def winners_of(self, w):
        ev = evaluate(GYMS, w, "topsis")
        return frozenset(GYMS.names[i] for i, r in ev.ranking if r == 1)

    def test_reweight_keeps_sum_and_ratios(self):
        w = reweight(GYM_W, "price", 0.5)
        self.assertAlmostEqual(sum(w.values()), 1.0)
        self.assertAlmostEqual(w["distance"] / w["equipment"], 0.25 / 0.20)

    def test_price_weight_range(self):
        s = stability(self.winners_of, GYM_W, "price")
        self.assertLessEqual(s["stable_from"], 0.30)
        self.assertGreaterEqual(s["stable_to"], 0.30)
        # Bỏ quá ít trọng số cho giá thì phòng đắt nhưng tốt (Lotus) vươn lên.
        self.assertEqual(s["below"]["winners"], ["Lotus"])
