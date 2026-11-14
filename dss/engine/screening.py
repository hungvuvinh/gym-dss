"""Lọc phương án trước khi xếp hạng (Chương 3: TRỘI, HỘI, TUYỂN, LOẠI BỎ DẦN;
Chương 2: "loại bỏ những phương án không thể chấp nhận được").

Ngưỡng theo hướng thuộc tính:
- lợi ích:        đạt nếu x ≥ ngưỡng
- giá:            đạt nếu x ≤ ngưỡng
- không đơn điệu: đạt nếu |x - x0| ≤ ngưỡng (ngưỡng = độ lệch cho phép)

Thứ tự: lọc theo ngưỡng trước, loại phương án bị trội sau. Nếu loại bị trội trước,
một phòng có thể bị loại vì thua một phòng mà chính phòng đó sau đó trượt ngưỡng.
"""
from dataclasses import dataclass, field

from .matrix import BENEFIT, COST, Matrix

CONJUNCTIVE = "conjunctive"  # HỘI
DISJUNCTIVE = "disjunctive"  # TUYỂN
SEQUENTIAL = "sequential"    # LOẠI BỎ DẦN
MODES = (CONJUNCTIVE, DISJUNCTIVE, SEQUENTIAL)


@dataclass
class ScreeningConfig:
    thresholds: dict[str, float] = field(default_factory=dict)
    mode: str = CONJUNCTIVE
    order: list[str] | None = None   # chỉ dùng cho SEQUENTIAL; mặc định = thứ tự của thresholds
    remove_dominated: bool = False
    dominance_codes: list[str] | None = None  # cột dùng để xét trội; mặc định = mọi cột


def _fmt(x: float) -> str:
    return f"{x:g}"


def meets(x: float, direction: str, t: float, x0: float | None) -> bool:
    if direction == BENEFIT:
        return x >= t
    if direction == COST:
        return x <= t
    return abs(x - x0) <= t


def rule_text(code: str, direction: str, t: float, x0: float | None) -> str:
    if direction == BENEFIT:
        return f"{code} ≥ {_fmt(t)}"
    if direction == COST:
        return f"{code} ≤ {_fmt(t)}"
    return f"|{code} − {_fmt(x0)}| ≤ {_fmt(t)}"


def _oriented(x: float, direction: str, x0: float | None) -> float:
    """Đổi về dạng 'lớn hơn là tốt hơn' để so sánh trội."""
    if direction == BENEFIT:
        return x
    if direction == COST:
        return -x
    return -abs(x - x0)


def dominators(mx: Matrix, rows: list[int], codes: list[str] | None = None) -> dict[int, list[int]]:
    """Ap trội hơn Aq nếu Ap tốt hơn hoặc bằng Aq ở mọi thuộc tính và tốt hơn hẳn ở ít nhất một.
    (Không có điều kiện "hơn hẳn ở ít nhất một" thì hai phòng giống hệt nhau sẽ trội lẫn nhau.)"""
    cols = range(len(mx.codes)) if codes is None else [mx.codes.index(c) for c in codes]
    g = {
        i: [_oriented(mx.values[i][j], mx.directions[j], mx.targets[j]) for j in cols]
        for i in rows
    }
    out: dict[int, list[int]] = {i: [] for i in rows}
    for p in rows:
        for q in rows:
            if p == q:
                continue
            if all(a >= b for a, b in zip(g[p], g[q])) and any(a > b for a, b in zip(g[p], g[q])):
                out[q].append(p)
    return out


def screen(mx: Matrix, alive: list[int], cfg: ScreeningConfig) -> tuple[list[int], list[dict]]:
    """Trả về (các dòng còn lại, nhật ký từng bước). Mỗi bước: {"step", "removed": [{index, name, reason}]}."""
    log: list[dict] = []
    alive = list(alive)

    def col(code):
        return mx.codes.index(code)

    def check(i, code):
        j = col(code)
        return meets(mx.values[i][j], mx.directions[j], cfg.thresholds[code], mx.targets[j])

    def fail_reason(i, code):
        j = col(code)
        return f"{code} = {_fmt(mx.values[i][j])}, cần {rule_text(code, mx.directions[j], cfg.thresholds[code], mx.targets[j])}"

    if cfg.thresholds:
        codes = list(cfg.thresholds)
        if cfg.mode == CONJUNCTIVE:
            removed, keep = [], []
            for i in alive:
                fails = [c for c in codes if not check(i, c)]
                if fails:
                    removed.append({"index": i, "name": mx.names[i],
                                    "reason": "; ".join(fail_reason(i, c) for c in fails)})
                else:
                    keep.append(i)
            log.append({"step": "Hội: đạt mọi ngưỡng", "removed": removed})
            alive = keep
        elif cfg.mode == DISJUNCTIVE:
            removed, keep = [], []
            for i in alive:
                if any(check(i, c) for c in codes):
                    keep.append(i)
                else:
                    removed.append({"index": i, "name": mx.names[i], "reason": "không đạt ngưỡng nào"})
            log.append({"step": "Tuyển: đạt ít nhất một ngưỡng", "removed": removed})
            alive = keep
        elif cfg.mode == SEQUENTIAL:
            for code in (cfg.order or codes):
                j = col(code)
                keep = [i for i in alive if check(i, code)]
                rule = rule_text(code, mx.directions[j], cfg.thresholds[code], mx.targets[j])
                if not keep:
                    log.append({"step": f"Loại bỏ dần: {rule}", "removed": [],
                                "note": "bỏ qua: bước này sẽ loại hết, dừng lại"})
                    break
                log.append({"step": f"Loại bỏ dần: {rule}",
                            "removed": [{"index": i, "name": mx.names[i], "reason": fail_reason(i, code)}
                                        for i in alive if i not in keep]})
                alive = keep
                if len(alive) == 1:
                    log[-1]["note"] = "chỉ còn một phương án, dừng lại"
                    break
        else:
            raise ValueError(f"cách lọc không hợp lệ: {cfg.mode}")

    if cfg.remove_dominated and len(alive) > 1:
        dom = dominators(mx, alive, cfg.dominance_codes)
        removed = [{"index": i, "name": mx.names[i],
                    "reason": "bị trội bởi " + ", ".join(mx.names[p] for p in dom[i])}
                   for i in alive if dom[i]]
        log.append({"step": "Trội: loại phương án bị phương án khác trội hơn", "removed": removed})
        alive = [i for i in alive if not dom[i]]

    return alive, log
