"""Test hàm thuần topsis(). Không cần database."""
from django.test import SimpleTestCase

from dss.engine.electre import concordance_discordance, electre, kernel
from dss.engine.topsis import topsis
from dss.engine.pipeline import rank_order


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


class ElectreMatchesCourseExample(SimpleTestCase):
    """Ví dụ "Cắt giảm ngân sách Khoa Thể dục": 3 phương án, X1 là cost (tốt nhất = 12)."""

    values = [
        [30, 174140, 3],  # A1
        [29, 74683, 4],   # A2
        [12, 22496, 5],   # A3
    ]
    weights = [0.2, 0.7, 0.1]
    benefit = [False, True, True]

    # Bảng bước 2 đúng như in trong tài liệu (đã làm tròn 4 chữ số).
    pdf_weighted = [
        [0.0693, 0.6388, 0.0424],
        [0.0717, 0.2740, 0.0566],
        [0.1733, 0.0825, 0.0707],
    ]
    # D12, D13, D21, D23, D31, D32 trong tài liệu.
    pdf_discordance = {
        (0, 1): 0.0435, (0, 2): 0.1921, (1, 0): 0.9565,
        (1, 2): 0.3766, (2, 0): 0.8079, (2, 1): 0.6234,
    }

    def setUp(self):
        self.r = electre(self.values, self.weights, self.benefit, c_threshold=0.5, d_threshold=0.5)

    def test_step1_normalized(self):
        # Tài liệu in A2/X1 = 0.3587, giá trị đúng là 0.35864: chênh 6e-5 nên so tới 1e-4.
        expected = [[0.3466, 0.9126, 0.4243], [0.3587, 0.3914, 0.5657], [0.8667, 0.1179, 0.7071]]
        for got_row, exp_row in zip(self.r.normalized, expected):
            for g, e in zip(got_row, exp_row):
                self.assertAlmostEqual(g, e, delta=1e-4)

    def test_step2_weighted(self):
        for got_row, exp_row in zip(self.r.weighted, self.pdf_weighted):
            for g, e in zip(got_row, exp_row):
                self.assertAlmostEqual(g, e, places=4)

    def test_step3_concordance_sets(self):
        # Chỉ số cột tính từ 0: {2} trong tài liệu là [1] ở đây, {1,3} là [0, 2].
        s = self.r.concordance_sets
        for k, l in [(0, 1), (0, 2), (1, 2)]:
            self.assertEqual(s[k][l], [1])
        for k, l in [(1, 0), (2, 0), (2, 1)]:
            self.assertEqual(s[k][l], [0, 2])

    def test_step4_concordance_index(self):
        c = self.r.concordance
        for k, l in [(0, 1), (0, 2), (1, 2)]:
            self.assertAlmostEqual(c[k][l], 0.7, places=4)
        for k, l in [(1, 0), (2, 0), (2, 1)]:
            self.assertAlmostEqual(c[k][l], 0.3, places=4)

    def test_step4_discordance_index_from_pdf_table(self):
        """Tài liệu tính D từ bảng bước 2 đã làm tròn. Đưa đúng bảng đó vào: khớp 4 chữ số."""
        _, _, d = concordance_discordance(self.pdf_weighted, self.weights)
        for (k, l), e in self.pdf_discordance.items():
            self.assertAlmostEqual(d[k][l], e, places=4)

    def test_step4_discordance_index_full_precision(self):
        """Không làm tròn giữa chừng thì D12 = 0.04335 (tài liệu 0.0435): lệch tối đa 2e-4."""
        for (k, l), e in self.pdf_discordance.items():
            self.assertAlmostEqual(self.r.discordance[k][l], e, delta=2.5e-4)
            self.assertAlmostEqual(self.r.discordance[k][l] + self.r.discordance[l][k], 1.0)

    def test_step5_outranking_and_kernel(self):
        # A1 -> A2, A1 -> A3, A2 -> A3. Lõi {A1}.
        self.assertEqual(sorted(self.r.outranks), [(0, 1), (0, 2), (1, 2)])
        self.assertEqual(self.r.kernel, [0])


class ElectreEdgeCases(SimpleTestCase):
    def test_identical_alternatives_both_in_kernel(self):
        r = electre([[5, 2], [5, 2]], [0.5, 0.5], [True, False])
        self.assertEqual(r.discordance, [[0.0, 0.0], [0.0, 0.0]])
        self.assertEqual(r.kernel, [0, 1])

    def test_kernel_with_incomparable_alternatives(self):
        # 0 -> 1, không ai trội hơn 2: lõi {0, 2}.
        self.assertEqual(kernel(3, [(0, 1)]), [0, 2])

    def test_kernel_cycle_keeps_everyone(self):
        self.assertEqual(kernel(3, [(0, 1), (1, 2), (2, 0)]), [0, 1, 2])

    def test_kernel_mutual_pair_still_eliminates_the_rest(self):
        # 0 và 1 trội hơn lẫn nhau, cả hai trội hơn 2: lõi {0, 1}, không có 2.
        self.assertEqual(kernel(3, [(0, 1), (1, 0), (0, 2), (1, 2)]), [0, 1])

    def test_kernel_chain_after_cycle(self):
        # Chu trình {0,1} -> 2 -> 3, và 3 không bị {0,1} trội hơn: lõi {0, 1, 3}.
        self.assertEqual(kernel(4, [(0, 1), (1, 0), (1, 2), (2, 3)]), [0, 1, 3])

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            electre([[1, 2]], [0.5, 0.5], [True, True])
        with self.assertRaises(ValueError):
            electre([[1, 0], [1, 2]], [0.5, 0.5], [True, False])  # 0 ở cột cost: 1/0
