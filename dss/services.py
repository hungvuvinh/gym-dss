"""Decision service: nơi duy nhất chạm database cho việc xếp hạng.

Luồng: đọc ma trận (1 SELECT) -> gọi topsis() (hàm thuần) -> lưu kết quả (2 INSERT).
ELECTRE chỉ để kiểm tra chéo: tính lại từ snapshot khi trả kết quả, không lưu.
"""
from dataclasses import dataclass

from django.db import transaction

from .engine.electre import electre
from .engine.topsis import topsis
from .models import Criterion, DecisionResult, DecisionRun, Gym, GymScore


class DecisionError(Exception):
    """Lỗi dữ liệu người dùng gửi lên. status = mã HTTP trả về."""

    def __init__(self, detail: str, status: int = 422):
        super().__init__(detail)
        self.detail = detail
        self.status = status


# Ngưỡng của ví dụ cắt giảm ngân sách trong tài liệu.
ELECTRE_C = 0.5
ELECTRE_D = 0.5


@dataclass
class DecisionMatrix:
    gym_ids: list[int]
    gym_names: list[str]
    codes: list[str]
    benefit: list[bool]
    weights: list[float]
    values: list[list[float]]


def build_matrix(gym_ids: list[int], weights: dict[str, float]) -> DecisionMatrix:
    criteria = {c.code: c for c in Criterion.objects.filter(code__in=weights)}
    unknown = sorted(set(weights) - set(criteria))
    if unknown:
        raise DecisionError(f"tiêu chí không tồn tại: {', '.join(unknown)}")

    # Giữ thứ tự cột theo position của tiêu chí, không theo thứ tự trong JSON.
    codes = [c.code for c in sorted(criteria.values(), key=lambda c: (c.position, c.id))]

    scores = (
        GymScore.objects.filter(gym_id__in=gym_ids, criterion__code__in=codes)
        .select_related("gym", "criterion")
    )
    cells: dict[int, dict[str, float]] = {gid: {} for gid in gym_ids}
    names: dict[int, str] = {}
    for s in scores:
        cells[s.gym_id][s.criterion.code] = float(s.value)
        names[s.gym_id] = s.gym.name

    # Phòng không có dòng điểm nào sẽ không xuất hiện trong JOIN: kiểm tra tồn tại riêng.
    missing_ids = [gid for gid in gym_ids if gid not in names]
    if missing_ids:
        existing = dict(Gym.objects.filter(id__in=missing_ids).values_list("id", "name"))
        not_found = [gid for gid in missing_ids if gid not in existing]
        if not_found:
            raise DecisionError(f"không tìm thấy phòng gym: {not_found}", status=404)
        names.update(existing)

    gaps = []
    for gid in gym_ids:
        lacking = [c for c in codes if c not in cells[gid]]
        if lacking:
            gaps.append(f"{names[gid]} thiếu {', '.join(lacking)}")
    if gaps:
        raise DecisionError("thiếu dữ liệu: " + "; ".join(gaps))

    return DecisionMatrix(
        gym_ids=list(gym_ids),
        gym_names=[names[g] for g in gym_ids],
        codes=codes,
        benefit=[criteria[c].direction == Criterion.Direction.BENEFIT for c in codes],
        weights=[weights[c] for c in codes],
        values=[[cells[g][c] for c in codes] for g in gym_ids],
    )


def rank_order(closeness: list[float], s_plus: list[float]) -> list[tuple[int, int]]:
    """Trả về [(chỉ số dòng, hạng)]. Bằng C* (làm tròn 1e-9) thì cùng hạng;
    thứ tự hiển thị trong nhóm hòa theo S* nhỏ hơn trước."""
    order = sorted(range(len(closeness)), key=lambda i: (-round(closeness[i], 9), s_plus[i]))
    out, rank, prev = [], 0, None
    for pos, i in enumerate(order, start=1):
        key = round(closeness[i], 9)
        if key != prev:
            rank, prev = pos, key
        out.append((i, rank))
    return out


@transaction.atomic
def run_decision(gym_ids: list[int], weights: dict[str, float], user=None) -> DecisionRun:
    m = build_matrix(gym_ids, weights)
    result = topsis(m.values, m.weights, m.benefit)

    run = DecisionRun.objects.create(
        user=user if (user is not None and user.is_authenticated) else None,
        method="topsis",
        weights={c: w for c, w in zip(m.codes, m.weights)},
        input_snapshot={
            "gym_ids": m.gym_ids,
            "gyms": m.gym_names,
            "codes": m.codes,
            "benefit": m.benefit,
            "values": m.values,
        },
    )
    DecisionResult.objects.bulk_create(
        [
            DecisionResult(
                run=run,
                gym_id=m.gym_ids[i],
                gym_name=m.gym_names[i],
                s_plus=result.s_plus[i],
                s_minus=result.s_minus[i],
                closeness=result.closeness[i],
                rank=rank,
            )
            for i, rank in rank_order(result.closeness, result.s_plus)
        ]
    )
    return run


def steps_for(run: DecisionRun) -> dict:
    """Tính lại các ma trận trung gian từ snapshot, để màn hình "vì sao" hiển thị."""
    snap = run.input_snapshot
    weights = [run.weights[c] for c in snap["codes"]]
    r = topsis(snap["values"], weights, snap["benefit"])
    return {
        "gyms": snap["gyms"],
        "codes": snap["codes"],
        "benefit": snap["benefit"],
        "raw": snap["values"],
        "normalized": r.normalized,
        "weighted": r.weighted,
        "best": r.best,
        "worst": r.worst,
    }


def electre_check(run: DecisionRun) -> dict:
    """Chạy ELECTRE trên snapshot. Nếu hạng 1 và hạng 2 của TOPSIS cùng nằm trong lõi,
    ELECTRE không tách được hai phòng đó: trả kèm ghi chú là chúng khá sát nhau.

    Dùng run.results.all() nên không thêm truy vấn khi results đã được prefetch.
    """
    snap = run.input_snapshot
    weights = [run.weights[c] for c in snap["codes"]]
    r = electre(snap["values"], weights, snap["benefit"], ELECTRE_C, ELECTRE_D)

    # Tên phòng là duy nhất trong một snapshot, nên ghép kết quả với dòng snapshot theo tên.
    ranked = [x.gym_name for x in sorted(run.results.all(), key=lambda x: (x.rank, x.s_plus, x.id))]
    in_kernel = {snap["gyms"][i] for i in r.kernel}
    note = None
    if len(ranked) >= 2 and ranked[0] in in_kernel and ranked[1] in in_kernel:
        note = (
            f"{ranked[0]} và {ranked[1]} đều nằm trong lõi ELECTRE: "
            "hai phòng này khá sát nhau, không phòng nào trội hẳn phòng kia."
        )
    return {
        "c_threshold": ELECTRE_C,
        "d_threshold": ELECTRE_D,
        "kernel": [name for name in ranked if name in in_kernel],
        "note": note,
    }
