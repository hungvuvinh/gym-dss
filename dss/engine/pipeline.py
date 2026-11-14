"""Ghép các bước: lọc → xếp hạng theo phương pháp đã chọn → phân tích độ nhạy. Thuần, không chạm DB."""
from dataclasses import dataclass
from typing import Callable

from .matrix import Matrix
from .methods import METHODS, MethodOutput
from .screening import ScreeningConfig, screen


@dataclass
class Evaluation:
    alive: list[int]                    # chỉ số dòng (trong ma trận gốc) còn lại sau khi lọc
    screening_log: list[dict]
    output: MethodOutput | None         # None nếu chỉ còn 1 phương án
    ranking: list[tuple[int, int]]      # (chỉ số dòng gốc, hạng), theo thứ tự hiển thị
    sub: Matrix                         # ma trận đã lọc, chỉ gồm các cột có trọng số


def rank_order(score: list[float], tiebreak: list[float]) -> list[tuple[int, int]]:
    """Trả [(chỉ số, hạng)]. Bằng điểm (làm tròn 1e-9) thì cùng hạng; trong nhóm hòa, tiebreak nhỏ đứng trước."""
    order = sorted(range(len(score)), key=lambda i: (-round(score[i], 9), tiebreak[i]))
    out, rank, prev = [], 0, None
    for pos, i in enumerate(order, start=1):
        key = round(score[i], 9)
        if key != prev:
            rank, prev = pos, key
        out.append((i, rank))
    return out


def evaluate(mx: Matrix, weights: dict[str, float], method: str = "topsis",
             params: dict | None = None, screening: ScreeningConfig | None = None) -> Evaluation:
    params = params or {}
    if method not in METHODS:
        raise ValueError(f"phương pháp không hợp lệ: {method}")
    rank_codes = [c for c in mx.codes if c in weights]
    if not rank_codes:
        raise ValueError("cần ít nhất một tiêu chí có trọng số")

    alive, log = list(range(len(mx.names))), []
    if screening is not None:
        if screening.dominance_codes is None:
            screening.dominance_codes = rank_codes
        alive, log = screen(mx, alive, screening)
    if not alive:
        raise ValueError("không còn phòng nào sau khi lọc")

    sub = mx.subset(alive, rank_codes)
    if len(alive) == 1:
        return Evaluation(alive, log, None, [(alive[0], 1)], sub)
    out = METHODS[method][1](sub, [weights[c] for c in rank_codes], params)
    ranking = [(alive[i], r) for i, r in rank_order(out.score, out.tiebreak)]
    return Evaluation(alive, log, out, ranking, sub)


def reweight(weights: dict[str, float], code: str, value: float) -> dict[str, float]:
    """Đặt trọng số `code` = value, chia lại phần còn lại cho các tiêu chí khác theo đúng tỉ lệ cũ."""
    rest = sum(w for c, w in weights.items() if c != code)
    if rest <= 0:
        return {code: 1.0}
    k = (1 - value) / rest
    return {c: (value if c == code else w * k) for c, w in weights.items()}


def stability(winners_of: Callable[[dict[str, float]], frozenset], weights: dict[str, float],
              code: str, step: float = 0.01) -> dict:
    """Quét trọng số của `code` xuống và lên từng `step` (các trọng số khác giữ tỉ lệ),
    tìm khoảng mà nhóm hạng 1 không đổi, và nhóm hạng 1 mới ngay khi ra khỏi khoảng đó."""
    base = winners_of(weights)
    w0 = weights[code]
    if len(weights) == 1:
        return {"code": code, "weight": w0, "stable_from": 0.0, "stable_to": 1.0, "below": None, "above": None}

    def scan(direction):
        k = 1
        last = w0
        while True:
            v = round(w0 + direction * k * step, 10)
            if v <= 0 or v >= 1:
                return last, None
            win = winners_of(reweight(weights, code, v))
            if win != base:
                return last, {"weight": v, "winners": sorted(win)}
            last, k = v, k + 1

    lo, below = scan(-1)
    hi, above = scan(+1)
    return {"code": code, "weight": w0, "stable_from": lo, "stable_to": hi, "below": below, "above": above}
