"""Decision service: nơi duy nhất chạm database cho việc ra quyết định.

Luồng: đọc ma trận (1 SELECT) → engine.evaluate (lọc + xếp hạng, hàm thuần) → lưu kết quả (2 INSERT).
Kiểm tra chéo ELECTRE cho TOPSIS: tính lại từ snapshot khi trả kết quả, không lưu.
"""
from django.db import transaction

from .engine.electre import electre
from .engine.matrix import TARGET, Matrix
from .engine.methods import METHODS
from .engine.pipeline import evaluate, stability
from .engine.prepare import orient_all_benefit
from .engine.screening import ScreeningConfig
from .models import Criterion, DecisionResult, DecisionRun, Gym, GymScore


# Ngưỡng của bước kiểm tra chéo: theo ví dụ cắt giảm ngân sách trong tài liệu.
ELECTRE_C = 0.5
ELECTRE_D = 0.5


class DecisionError(Exception):
    """Lỗi dữ liệu người dùng gửi lên. status = mã HTTP trả về."""

    def __init__(self, detail: str, status: int = 422):
        super().__init__(detail)
        self.detail = detail
        self.status = status


def build_matrix(gym_ids: list[int], codes_wanted: set[str]) -> tuple[Matrix, list[int]]:
    """Đọc ma trận gym × tiêu chí. Trả (Matrix, gym_ids theo đúng thứ tự dòng)."""
    criteria = {c.code: c for c in Criterion.objects.filter(code__in=codes_wanted)}
    unknown = sorted(set(codes_wanted) - set(criteria))
    if unknown:
        raise DecisionError(f"tiêu chí không tồn tại: {', '.join(unknown)}")

    # Thứ tự cột theo position của tiêu chí, không theo thứ tự trong JSON.
    ordered = sorted(criteria.values(), key=lambda c: (c.position, c.id))
    codes = [c.code for c in ordered]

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

    mx = Matrix(
        names=[names[g] for g in gym_ids],
        codes=codes,
        directions=[c.direction for c in ordered],
        targets=[float(c.target_value) if c.target_value is not None else None for c in ordered],
        values=[[cells[g][c] for c in codes] for g in gym_ids],
    )
    return mx, list(gym_ids)


def _screening_config(screening: dict | None) -> ScreeningConfig | None:
    if not screening:
        return None
    if not screening.get("thresholds") and not screening.get("remove_dominated"):
        return None
    return ScreeningConfig(
        thresholds=dict(screening.get("thresholds") or {}),
        mode=screening.get("mode") or "conjunctive",
        order=screening.get("order"),
        remove_dominated=bool(screening.get("remove_dominated")),
    )


def _codes_needed(weights: dict, screening: dict | None) -> set[str]:
    codes = set(weights)
    if screening:
        codes |= set(screening.get("thresholds") or {})
    return codes


def _evaluate(mx, weights, method, params, screening):
    try:
        return evaluate(mx, weights, method, params, _screening_config(screening))
    except ValueError as e:
        raise DecisionError(str(e)) from e


def _snapshot(mx: Matrix, gym_ids: list[int]) -> dict:
    return {"gym_ids": gym_ids, "gyms": mx.names, "codes": mx.codes, "directions": mx.directions,
            "targets": mx.targets, "values": mx.values}


def _matrix_from_snapshot(snap: dict) -> Matrix:
    directions = snap.get("directions")
    if directions is None:  # lần chạy cũ (trước 0002) chỉ lưu cờ benefit
        directions = ["benefit" if b else "cost" for b in snap["benefit"]]
    return Matrix(names=snap["gyms"], codes=snap["codes"], directions=directions,
                  targets=snap.get("targets") or [None] * len(snap["codes"]), values=snap["values"])


def _log_with_ids(log: list[dict], gym_ids: list[int]) -> list[dict]:
    return [{**step, "removed": [{"gym_id": gym_ids[r["index"]], "name": r["name"], "reason": r["reason"]}
                                 for r in step["removed"]]} for step in log]


@transaction.atomic
def run_decision(gym_ids, weights, method="topsis", params=None, screening=None, user=None) -> DecisionRun:
    params = params or {}
    mx, ids = build_matrix(gym_ids, _codes_needed(weights, screening))
    ev = _evaluate(mx, weights, method, params, screening)

    run = DecisionRun.objects.create(
        user=user if (user is not None and user.is_authenticated) else None,
        method=method,
        weights={c: weights[c] for c in mx.codes if c in weights},
        params={**params, "screening": screening or {}},
        input_snapshot=_snapshot(mx, ids),
        screening_log=_log_with_ids(ev.screening_log, ids),
    )
    rows = []
    for row, rank in ev.ranking:
        k = ev.alive.index(row)  # vị trí trong ma trận đã lọc
        extra = dict(ev.output.per_alt[k]) if ev.output else {"note": "chỉ còn phòng này sau khi lọc"}
        rows.append(DecisionResult(
            run=run, gym_id=ids[row], gym_name=mx.names[row], rank=rank,
            score=ev.output.score[k] if ev.output else None,
            s_plus=extra.pop("s_plus", None), s_minus=extra.pop("s_minus", None), details=extra,
        ))
    DecisionResult.objects.bulk_create(rows)
    return run


def compare_methods(gym_ids, weights, params=None, screening=None) -> dict:
    """Chạy mọi phương pháp trên cùng dữ liệu, không lưu. Dùng cho màn hình so sánh."""
    params = params or {}
    mx, ids = build_matrix(gym_ids, _codes_needed(weights, screening))
    out = []
    log = None
    for code, (label, _, _) in METHODS.items():
        ev = _evaluate(mx, weights, code, params, screening)
        log = ev.screening_log
        ranking = []
        for row, rank in ev.ranking:
            k = ev.alive.index(row)
            ranking.append({"gym": {"id": ids[row], "name": mx.names[row]}, "rank": rank,
                            "score": ev.output.score[k] if ev.output else None})
        out.append({"method": code, "label": label,
                    "winners": [r["gym"]["name"] for r in ranking if r["rank"] == 1], "ranking": ranking})
    return {"methods": out, "screening_log": _log_with_ids(log or [], ids)}


def _run_inputs(run: DecisionRun):
    params = dict(run.params or {})
    screening = params.pop("screening", None) or None
    return _matrix_from_snapshot(run.input_snapshot), run.weights, run.method, params, screening


def steps_for(run: DecisionRun) -> dict:
    """Tính lại các ma trận trung gian từ snapshot, để màn hình "vì sao" hiển thị."""
    mx, weights, method, params, screening = _run_inputs(run)
    ev = _evaluate(mx, weights, method, params, screening)
    base = {"method": method, "gyms": ev.sub.names, "codes": ev.sub.codes,
            "directions": ev.sub.directions, "targets": ev.sub.targets,
            "benefit": [d == "benefit" for d in ev.sub.directions], "raw": ev.sub.values}
    if ev.output:
        base.update(ev.output.steps)
    return base


def sensitivity_for(run: DecisionRun, step: float = 0.01) -> dict:
    """Với từng tiêu chí: khoảng trọng số mà nhóm hạng 1 không đổi (các trọng số khác giữ tỉ lệ)."""
    mx, weights, method, params, screening = _run_inputs(run)

    def winners_of(w):
        ev = _evaluate(mx, w, method, params, screening)
        return frozenset(mx.names[i] for i, r in ev.ranking if r == 1)

    base = sorted(winners_of(weights))
    return {"winners": base, "step": step,
            # Theo thứ tự tiêu chí, không theo thứ tự khóa: jsonb của Postgres tự sắp lại khóa.
            "criteria": [stability(winners_of, weights, code, step) for code in mx.codes if code in weights]}


def electre_check(run: DecisionRun) -> dict | None:
    """Chỉ cho lần chạy TOPSIS: chạy ELECTRE trên cùng các phòng (sau khi lọc) và cùng trọng số.
    Nếu hạng 1 và hạng 2 của TOPSIS cùng nằm trong lõi, ELECTRE không tách được hai phòng đó:
    trả kèm ghi chú là chúng khá sát nhau.

    Ngưỡng cố định C = D = 0.5 (như ví dụ cắt giảm ngân sách), khác phương pháp ELECTRE độc lập
    (ngưỡng = trung bình, như slide). Khi có phòng hòa nhau ở một tiêu chí, trung bình C vượt 0.5:
    ví dụ 2 phòng giống hệt nhau + 1 phòng khác cho C = 0.667, đủ để phòng khác lọt vào lõi
    và làm mất ghi chú "sát nhau" giữa hai phòng giống hệt.

    Dùng run.results.all() nên không thêm truy vấn khi results đã được prefetch.
    """
    if run.method != "topsis":
        return None
    mx, weights, method, params, screening = _run_inputs(run)
    ev = _evaluate(mx, weights, method, params, screening)
    if ev.output is None:  # chỉ còn một phòng sau khi lọc
        return None
    sub = ev.sub
    r = electre(orient_all_benefit(sub), [weights[c] for c in sub.codes], [True] * len(sub.codes),
                ELECTRE_C, ELECTRE_D)

    # Tên phòng là duy nhất trong một snapshot, nên ghép kết quả với dòng snapshot theo tên.
    ranked = [x.gym_name for x in sorted(run.results.all(), key=lambda x: (x.rank, x.s_plus or 0, x.id))]
    in_kernel = {sub.names[i] for i in r.kernel}
    note = None
    if len(ranked) >= 2 and ranked[0] in in_kernel and ranked[1] in in_kernel:
        note = (
            f"{ranked[0]} và {ranked[1]} đều nằm trong lõi ELECTRE: "
            "hai phòng này khá sát nhau, không phòng nào trội hẳn phòng kia."
        )
    return {
        "c_threshold": round(r.c_threshold, 4),
        "d_threshold": round(r.d_threshold, 4),
        "kernel": [name for name in ranked if name in in_kernel],
        "note": note,
    }


def criterion_checks(criterion: Criterion, value: float) -> None:
    """Thuộc tính ngôn ngữ: điểm phải là vị trí 1..k của một nhãn."""
    if criterion.scale:
        k = len(criterion.scale)
        if value != int(value) or not 1 <= value <= k:
            raise DecisionError(f"{criterion.code} là thang ngôn ngữ, điểm phải là số nguyên 1..{k}")


__all__ = ["DecisionError", "TARGET", "build_matrix", "compare_methods", "criterion_checks", "electre_check",
           "run_decision", "sensitivity_for", "steps_for"]
