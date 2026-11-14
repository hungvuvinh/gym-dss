"""ELECTRE: hàm thuần, dùng để kiểm tra chéo kết quả TOPSIS.

Các bước theo ví dụ "Cắt giảm ngân sách Khoa Thể dục" trong tài liệu môn học:
1. Chuẩn hóa      r_ij = x_ij / sqrt(tổng bình phương cột j)
                  Cột "cost" được đảo thành 1/x trước khi chuẩn hóa (tài liệu làm vậy với X1:
                  giá trị tốt nhất là 12, nhỏ nhất, và sau chuẩn hóa A3 có r lớn nhất).
2. Nhân trọng số  v_ij = w_j * r_ij
3. Tập phù hợp    C(k,l) = {j : v_kj >= v_lj},  tập không phù hợp D(k,l) = phần còn lại
4. Chỉ số         C_kl = tổng w_j với j thuộc C(k,l)
                  D_kl = tổng |v_kj - v_lj| trên D(k,l) / tổng |v_kj - v_lj| trên mọi j
                  (dạng tổng như tài liệu, nên D_kl + D_lk = 1)
5. Trội hơn       ngưỡng C, D mặc định = trung bình các C_kl, D_kl (slide: "Tính C, D bằng
                  trung bình các chỉ số"); k -> l khi C_kl >= C và D_kl < D (slide dùng dấu <).
                  Lõi = các phương án không bị phương án nào còn lại trội hơn (xem kernel()).
                  Khi không có hai phương án hòa nhau ở tiêu chí nào, C_kl + C_lk = 1 và
                  D_kl + D_lk = 1, nên cả hai trung bình đúng bằng 0.5 như ví dụ trong tài liệu.
"""
from dataclasses import dataclass
from math import sqrt

from .topsis import check_matrix


@dataclass(frozen=True)
class ElectreResult:
    normalized: list[list[float]]
    weighted: list[list[float]]
    # Ma trận m x m; đường chéo không có nghĩa: tập rỗng, chỉ số 0.
    concordance_sets: list[list[list[int]]]
    concordance: list[list[float]]
    discordance: list[list[float]]
    outranks: list[tuple[int, int]]
    kernel: list[int]
    c_threshold: float
    d_threshold: float


def concordance_discordance(
    weighted: list[list[float]], weights: list[float]
) -> tuple[list[list[list[int]]], list[list[float]], list[list[float]]]:
    """Bước 3 + 4 trên ma trận đã nhân trọng số."""
    m, n = len(weighted), len(weights)
    sets = [[[] for _ in range(m)] for _ in range(m)]
    c_idx = [[0.0] * m for _ in range(m)]
    d_idx = [[0.0] * m for _ in range(m)]
    for k in range(m):
        for l in range(m):
            if k == l:
                continue
            agree = [j for j in range(n) if weighted[k][j] >= weighted[l][j]]
            diffs = [abs(weighted[k][j] - weighted[l][j]) for j in range(n)]
            total = sum(diffs)
            sets[k][l] = agree
            c_idx[k][l] = sum(weights[j] for j in agree)
            # total == 0 khi hai phương án giống hệt nhau: không có bất đồng nào.
            d_idx[k][l] = sum(d for j, d in enumerate(diffs) if j not in agree) / total if total else 0.0
    return sets, c_idx, d_idx


def _components(m: int, outranks: list[tuple[int, int]]) -> list[int]:
    """Thành phần liên thông mạnh (Kosaraju). Trả về mã thành phần của từng phương án."""
    succ = [[] for _ in range(m)]
    pred = [[] for _ in range(m)]
    for k, l in outranks:
        succ[k].append(l)
        pred[l].append(k)

    order, seen = [], [False] * m
    for start in range(m):
        if seen[start]:
            continue
        seen[start] = True
        stack = [(start, iter(succ[start]))]
        while stack:
            node, it = stack[-1]
            nxt = next((x for x in it if not seen[x]), None)
            if nxt is None:
                order.append(node)
                stack.pop()
            else:
                seen[nxt] = True
                stack.append((nxt, iter(succ[nxt])))

    comp = [-1] * m
    for start in reversed(order):
        if comp[start] != -1:
            continue
        comp[start], stack = start, [start]
        while stack:
            for x in pred[stack.pop()]:
                if comp[x] == -1:
                    comp[x] = start
                    stack.append(x)
    return comp


def kernel(m: int, outranks: list[tuple[int, int]]) -> list[int]:
    """Lõi của đồ thị trội hơn.

    Các phương án trội hơn lẫn nhau (chu trình, ví dụ hai phòng giống hệt nhau) được gộp
    thành một nút: coi như ngang nhau. Đồ thị gộp không còn chu trình, nên lõi là duy nhất:
    lặp lấy các nút chưa bị nút nào còn lại trội hơn, đưa vào lõi, bỏ chúng và những nút
    chúng trội hơn.
    """
    comp = _components(m, outranks)
    edges = {(comp[k], comp[l]) for k, l in outranks if comp[k] != comp[l]}
    remaining, core = set(comp), set()
    while remaining:
        top = {c for c in remaining if not any((k, c) in edges for k in remaining)}
        core |= top
        remaining -= top | {l for k, l in edges if k in top}
    return [i for i in range(m) if comp[i] in core]


def electre(
    values: list[list[float]],
    weights: list[float],
    benefit: list[bool],
    c_threshold: float | None = None,
    d_threshold: float | None = None,
) -> ElectreResult:
    """Cùng đầu vào với topsis(). Mọi giá trị phải > 0 (cột cost được đảo 1/x)."""
    check_matrix(values, weights, benefit)

    # Bước 1 + 2
    oriented = [[x if b else 1 / x for x, b in zip(row, benefit)] for row in values]
    norms = [sqrt(sum(x * x for x in col)) for col in zip(*oriented)]
    normalized = [[x / nrm for x, nrm in zip(row, norms)] for row in oriented]
    weighted = [[w * r for r, w in zip(row, weights)] for row in normalized]

    # Bước 3 + 4
    sets, c_idx, d_idx = concordance_discordance(weighted, weights)

    # Bước 5. Ngưỡng mặc định = trung bình các chỉ số trên mọi cặp k != l.
    m = len(values)
    pairs = [(k, l) for k in range(m) for l in range(m) if k != l]
    if c_threshold is None:
        c_threshold = sum(c_idx[k][l] for k, l in pairs) / len(pairs)
    if d_threshold is None:
        d_threshold = sum(d_idx[k][l] for k, l in pairs) / len(pairs)
    # Sai số 1e-9: C_kl = 0.5 do cộng số thực vẫn tính là đạt C >= 0.5;
    # D_kl phải nhỏ hơn hẳn D (slide: D_kl < D).
    outranks = [
        (k, l) for k, l in pairs
        if c_idx[k][l] >= c_threshold - 1e-9 and d_idx[k][l] < d_threshold - 1e-9
    ]
    return ElectreResult(
        normalized, weighted, sets, c_idx, d_idx, outranks, kernel(m, outranks),
        c_threshold, d_threshold,
    )
