"""Test hàm thuần topsis(). Không cần database."""
from django.test import SimpleTestCase

from dss.engine.topsis import topsis
from dss.services import rank_order


class TopsisMatchesCourseExample(SimpleTestCase):
    """Ví dụ "Lựa chọn cấp học bổng" trong tài liệu: 6 sinh viên, 5 tiêu chí benefit."""

    values = [
        [690, 3.1, 9, 7, 4],   # A
        [590, 3.9, 7, 6, 10],  # B
        [600, 3.6, 8, 8, 7],   # C
        [620, 3.8, 7, 10, 6],  # D
        [700, 2.8, 10, 4, 6],  # E
        [650, 4.0, 6, 9, 8],   # F
    ]
    weights = [0.3, 0.2, 0.2, 0.15, 0.15]
    benefit = [True] * 5

    def setUp(self):
        self.r = topsis(self.values, self.weights, self.benefit)

    def assertListAlmost(self, got, expected, places=4):
        self.assertEqual(len(got), len(expected))
        for g, e in zip(got, expected):
            self.assertAlmostEqual(g, e, places=places)

    def test_step1_normalized_row_A(self):
        self.assertListAlmost(self.r.normalized[0], [0.4381, 0.3555, 0.4623, 0.3763, 0.2306])

    def test_step3_ideal_solutions(self):
        self.assertListAlmost(self.r.best, [0.1333, 0.0917, 0.1027, 0.0806, 0.0865])
        self.assertListAlmost(self.r.worst, [0.1124, 0.0642, 0.0616, 0.0323, 0.0346])

    def test_step4_distances(self):
        self.assertListAlmost(self.r.s_plus, [0.0617, 0.0493, 0.0424, 0.0490, 0.0655, 0.0463])
        self.assertListAlmost(self.r.s_minus, [0.0441, 0.0608, 0.0498, 0.0575, 0.0493, 0.0609])

    def test_step5_closeness_and_winner(self):
        self.assertListAlmost(
            self.r.closeness, [0.4167, 0.5519, 0.5396, 0.5399, 0.4291, 0.5681]
        )
        # Theo C*: sinh viên F tốt nhất. Theo S*: sinh viên C tốt nhất.
        self.assertEqual(max(range(6), key=lambda i: self.r.closeness[i]), 5)
        self.assertEqual(min(range(6), key=lambda i: self.r.s_plus[i]), 2)


class TopsisWithCostCriteria(SimpleTestCase):
    """Ví dụ 4 phòng gym trong tài liệu thiết kế: price và distance là cost."""

    def test_gym_example(self):
        r = topsis(
            [[450, 1.2, 7, 16, 4.2], [300, 3.5, 6, 14, 3.9],
             [800, 0.8, 9, 18, 4.7], [600, 2.0, 8, 24, 4.4]],
            [0.30, 0.25, 0.20, 0.10, 0.15],
            [False, False, True, True, True],
        )
        for got, exp in zip(r.closeness, [0.7386, 0.4437, 0.5515, 0.5063]):
            self.assertAlmostEqual(got, exp, places=4)
        # Với cột cost, A* lấy min và A- lấy max.
        self.assertAlmostEqual(r.best[0], 0.0792, places=4)
        self.assertAlmostEqual(r.worst[0], 0.2111, places=4)


class TopsisEdgeCases(SimpleTestCase):
    def test_identical_alternatives_tie_at_half(self):
        r = topsis([[5, 2], [5, 2]], [0.5, 0.5], [True, False])
        self.assertEqual(r.closeness, [0.5, 0.5])

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            topsis([[1, 2]], [0.5, 0.5], [True, True])          # 1 phương án
        with self.assertRaises(ValueError):
            topsis([[1, 2], [1]], [0.5, 0.5], [True, True])     # thiếu ô
        with self.assertRaises(ValueError):
            topsis([[1, 0], [1, 2]], [0.5, 0.5], [True, True])  # giá trị 0

    def test_rank_order_ties_share_rank(self):
        self.assertEqual(
            rank_order([0.4, 0.7, 0.7, 0.1], [0.3, 0.2, 0.1, 0.9]),
            [(2, 1), (1, 1), (0, 3), (3, 4)],
        )
