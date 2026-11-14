"""Các phương pháp xếp hạng (Chương 3, mục 3.3B). Mọi hàm đều thuần.

Mỗi phương pháp nhận (Matrix, trọng số theo thứ tự cột, params) và trả MethodOutput:
- score:    điểm để xếp hạng, cao hơn là tốt hơn; bằng điểm thì cùng hạng
- tiebreak: chỉ để sắp thứ tự hiển thị trong nhóm cùng hạng, nhỏ hơn đứng trước
- per_alt:  thông tin thêm cho từng phương án (S*, S-, φ+, lõi, ...)
- steps:    các ma trận trung gian, để màn hình "vì sao" hiển thị
"""
from dataclasses import dataclass

from .electre import electre
from .matrix import Matrix
from .prepare import LINEAR, VECTOR, normalize, orient_all_benefit, orient_for_topsis
from .topsis import topsis

EPS = 1e-12


@dataclass
class MethodOutput:
    score: list[float]
    tiebreak: list[float]
    per_alt: list[dict]
    steps: dict


def _weighted(r, w):
    return [[x * wj for x, wj in zip(row, w)] for row in r]


# ---------- TOPSIS ----------

def run_topsis(mx: Matrix, w: list[float], params: dict) -> MethodOutput:
    vals, benefit = orient_for_topsis(mx)
    r = topsis(vals, w, benefit)
    return MethodOutput(
        score=r.closeness,
        tiebreak=r.s_plus,
        per_alt=[{"s_plus": sp, "s_minus": sm} for sp, sm in zip(r.s_plus, r.s_minus)],
        steps={"prepared": vals, "benefit": benefit, "normalized": r.normalized,
               "weighted": r.weighted, "best": r.best, "worst": r.worst},
    )


# ---------- TÍCH HỢP, MAXIMAX, MAXIMIN ----------

def _benefit_table(mx: Matrix, params: dict):
    prepared = orient_all_benefit(mx)
    return prepared, normalize(prepared, params.get("normalization", LINEAR))


def run_saw(mx: Matrix, w: list[float], params: dict) -> MethodOutput:
    """TÍCH HỢP: chuẩn hóa bảng, d_i = Σ_j r_ij · w_j."""
    prepared, r = _benefit_table(mx, params)
    v = _weighted(r, w)
    d = [sum(row) for row in v]
    return MethodOutput(d, [0.0] * len(d), [{} for _ in d],
                        {"prepared": prepared, "normalized": r, "weighted": v})


def run_maximax(mx: Matrix, w: list[float], params: dict) -> MethodOutput:
    """MAXIMAX (lạc quan): l_i = max_j r_ij, chọn l lớn nhất. Không dùng trọng số."""
    prepared, r = _benefit_table(mx, params)
    l = [max(row) for row in r]
    return MethodOutput(l, [-sum(row) for row in r], [{"best_attr": mx.codes[row.index(max(row))]} for row in r],
                        {"prepared": prepared, "normalized": r})


def run_maximin(mx: Matrix, w: list[float], params: dict) -> MethodOutput:
    """MAXIMIN (bi quan): l_i = min_j r_ij, chọn l lớn nhất. Không dùng trọng số."""
    prepared, r = _benefit_table(mx, params)
    l = [min(row) for row in r]
    return MethodOutput(l, [-sum(row) for row in r], [{"worst_attr": mx.codes[row.index(min(row))]} for row in r],
                        {"prepared": prepared, "normalized": r})


# ---------- ELECTRE ----------

def run_electre(mx: Matrix, w: list[float], params: dict) -> MethodOutput:
    """ELECTRE như một phương pháp xếp hạng. Phần tính toán dùng chung engine.electre
    với bước kiểm tra chéo cho TOPSIS; ở đây chỉ đưa cột về dạng lợi ích (giá → 1/x,
    không đơn điệu → exp(-z²/2)) rồi gói kết quả theo dạng MethodOutput.

    ELECTRE không cho điểm: hạng 1 = trong lõi, các phòng còn lại cùng hạng 2,
    xếp hiển thị theo (số phòng nó trội − số phòng trội nó).
    """
    prepared = orient_all_benefit(mx)
    r = electre(prepared, w, [True] * len(w), params.get("electre_c"), params.get("electre_d"))
    m = len(prepared)
    dominates = {i: [l for k, l in r.outranks if k == i] for i in range(m)}
    dominated_by = {i: [k for k, l in r.outranks if l == i] for i in range(m)}
    kernel = set(r.kernel)
    # Lõi theo slide: mọi đỉnh ngoài lõi đều bị một đỉnh trong lõi trội hơn.
    complete = all(any(k in kernel for k in dominated_by[i]) for i in range(m) if i not in kernel)
    net = [len(dominates[i]) - len(dominated_by[i]) for i in range(m)]
    blank = lambda a: [[None if i == j else a[i][j] for j in range(m)] for i in range(m)]  # noqa: E731
    return MethodOutput(
        score=[1.0 if i in kernel else 0.0 for i in range(m)],
        tiebreak=[-x for x in net],
        per_alt=[{"in_kernel": i in kernel,
                  "dominates": [mx.names[q] for q in dominates[i]],
                  "dominated_by": [mx.names[p] for p in dominated_by[i]]} for i in range(m)],
        steps={"prepared": prepared, "normalized": r.normalized, "weighted": r.weighted,
               "concordance": blank(r.concordance), "discordance": blank(r.discordance),
               "c_threshold": r.c_threshold, "d_threshold": r.d_threshold,
               "edges": [[mx.names[p], mx.names[q]] for p, q in r.outranks],
               "kernel": [mx.names[i] for i in r.kernel], "kernel_complete": complete},
    )


# ---------- PROMETHEE ----------

def promethee_i_relation(fp_a, fm_a, fp_b, fm_b) -> str:
    """PROMETHEE I giữa a và b: 'P' (a hơn b), 'P-' (b hơn a), 'I' (ngang), 'R' (không so sánh được)."""
    def cmp(x, y):
        return 0 if abs(x - y) <= EPS else (1 if x > y else -1)
    plus, minus = cmp(fp_a, fp_b), cmp(fm_b, fm_a)  # minus = 1 nghĩa là φ-(a) < φ-(b)
    if plus == 0 and minus == 0:
        return "I"
    if plus >= 0 and minus >= 0:
        return "P"
    if plus <= 0 and minus <= 0:
        return "P-"
    return "R"


def run_promethee(mx: Matrix, w: list[float], params: dict) -> MethodOutput:
    """PROMETHEE theo slide: d_j(a,b) = g_j(a) − g_j(b), P_j = 1 nếu d_j > 0,
    π(a,b) = Σ P_j · w_j, φ+(a) = Σ π(a,x)/(m−1), φ−(a) = Σ π(x,a)/(m−1),
    PROMETHEE II: φ = φ+ − φ−."""
    g = orient_all_benefit(mx)
    m = len(g)
    pi = [[None] * m for _ in range(m)]
    for a in range(m):
        for b in range(m):
            if a != b:
                pi[a][b] = sum(wj for x, y, wj in zip(g[a], g[b], w) if x - y > EPS)
    fp = [sum(pi[a][x] for x in range(m) if x != a) / (m - 1) for a in range(m)]
    fm = [sum(pi[x][a] for x in range(m) if x != a) / (m - 1) for a in range(m)]
    phi = [p - n for p, n in zip(fp, fm)]
    relations = [{"a": mx.names[a], "b": mx.names[b], "relation": promethee_i_relation(fp[a], fm[a], fp[b], fm[b])}
                 for a in range(m) for b in range(a + 1, m)]
    return MethodOutput(
        score=phi,
        tiebreak=[-x for x in fp],
        per_alt=[{"phi_plus": p, "phi_minus": n} for p, n in zip(fp, fm)],
        steps={"prepared": g, "pi": pi, "phi_plus": fp, "phi_minus": fm, "phi": phi,
               "promethee_i": relations},
    )


METHODS = {
    "topsis": ("TOPSIS", run_topsis, "Gần phương án lý tưởng, xa phương án tồi nhất"),
    "saw": ("Tích hợp (tổng có trọng số)", run_saw, "d = Σ r·w trên bảng đã chuẩn hóa"),
    "electre": ("ELECTRE", run_electre, "Đồ thị trội và lõi; không cho phép bù trừ quá mức"),
    "promethee": ("PROMETHEE II", run_promethee, "Dòng hơn cấp φ = φ+ − φ−"),
    "maximax": ("Maximax (lạc quan)", run_maximax, "Chọn phòng có điểm mạnh nhất cao nhất; bỏ qua trọng số"),
    "maximin": ("Maximin (bi quan)", run_maximin, "Chọn phòng có điểm yếu nhất đỡ nhất; bỏ qua trọng số"),
}
