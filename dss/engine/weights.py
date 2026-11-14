"""Cách lập bộ trọng số (Chương 3: "VÍ DỤ - TRỌNG SỐ" và AHP). Mọi trọng số ≥ 0, tổng = 1."""
from math import prod

# Chỉ số ngẫu nhiên RI của Saaty, theo số tiêu chí n. (Phần kiểm tra nhất quán không có trên slide;
# đây là cách làm chuẩn của AHP, thêm vào để cảnh báo khi bảng so sánh mâu thuẫn.)
RANDOM_INDEX = {1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32, 8: 1.41, 9: 1.45, 10: 1.49}


def from_rank(n: int) -> list[float]:
    """Từ thứ tự 1..n (1 = quan trọng nhất): w_r = (n − r + 1) / Σ. n=5 → (0.33, 0.27, 0.2, 0.13, 0.07)."""
    if n < 1:
        raise ValueError("cần ít nhất 1 tiêu chí")
    total = n * (n + 1) / 2
    return [(n - r) / total for r in range(n)]


def from_pairwise(prefer: list[list[bool]]) -> list[float]:
    """Từ bảng so sánh: prefer[i][j] = True nếu Xi quan trọng hơn Xj ("p" trên slide).
    w_i = (1 + số lần Xi hơn) / Σ. Ví dụ slide → (0.3, 0.1, 0.4, 0.2)."""
    n = len(prefer)
    if n < 1 or any(len(row) != n for row in prefer):
        raise ValueError("bảng so sánh phải vuông")
    for i in range(n):
        for j in range(i + 1, n):
            if prefer[i][j] and prefer[j][i]:
                raise ValueError(f"mâu thuẫn ở cặp ({i + 1}, {j + 1}): cả hai cùng quan trọng hơn")
    wins = [1 + sum(1 for j in range(n) if j != i and prefer[i][j]) for i in range(n)]
    s = sum(wins)
    return [x / s for x in wins]


def _check_reciprocal(a: list[list[float]]) -> None:
    n = len(a)
    if n < 1 or any(len(row) != n for row in a):
        raise ValueError("ma trận AHP phải vuông")
    for i in range(n):
        if abs(a[i][i] - 1) > 1e-9:
            raise ValueError("đường chéo ma trận AHP phải bằng 1")
        for j in range(n):
            if a[i][j] <= 0:
                raise ValueError("mọi phần tử ma trận AHP phải > 0")
            if abs(a[i][j] * a[j][i] - 1) > 1e-6:
                raise ValueError(f"a[{i + 1}][{j + 1}] · a[{j + 1}][{i + 1}] phải bằng 1")


def ahp_priorities(a: list[list[float]]) -> dict:
    """Trọng số AHP bằng trung bình nhân từng dòng rồi chuẩn hóa (cách trên slide),
    kèm λmax, CI = (λmax − n)/(n − 1), CR = CI / RI."""
    _check_reciprocal(a)
    n = len(a)
    geo = [prod(row) ** (1 / n) for row in a]
    s = sum(geo)
    w = [g / s for g in geo]
    aw = [sum(a[i][j] * w[j] for j in range(n)) for i in range(n)]
    lam = sum(aw[i] / w[i] for i in range(n)) / n
    ci = (lam - n) / (n - 1) if n > 2 else 0.0
    ri = RANDOM_INDEX.get(n, 1.49)
    cr = ci / ri if ri else 0.0
    return {"weights": w, "geometric_means": geo, "lambda_max": lam, "ci": ci, "cr": cr,
            "consistent": cr < 0.1}


def ahp_combine(criteria_weights: list[float], local: list[list[float]]) -> list[float]:
    """local[j][i] = mức thỏa tiêu chí j của phương án i. Kết quả_i = Σ_j w_j · local[j][i]."""
    m = len(local[0])
    return [sum(w * local[j][i] for j, w in enumerate(criteria_weights)) for i in range(m)]
