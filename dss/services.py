"""Decision service: nơi duy nhất chạm database cho việc ra quyết định.

Luồng: đọc ma trận không N+1 → engine.evaluate (lọc + xếp hạng, hàm thuần) → lưu kết quả.
Kiểm tra chéo ELECTRE cho TOPSIS: tính lại từ snapshot khi trả kết quả, không lưu.
"""
from decimal import Decimal

from django.db import transaction
from django.db.models import Prefetch

from .engine.distance import haversine_km
from .engine.electre import electre
from .engine.matrix import TARGET, Matrix
from .engine.methods import METHODS
from .engine.pipeline import evaluate, stability
from .engine.prepare import orient_all_benefit
from .engine.screening import ScreeningConfig
from .models import Criterion, DecisionResult, DecisionRun, Gym, GymScore, Package, Trainer


# Ngưỡng của bước kiểm tra chéo: theo ví dụ cắt giảm ngân sách trong tài liệu.
ELECTRE_C = 0.5
ELECTRE_D = 0.5
MIN_DISTANCE_KM = 0.001


class DecisionError(Exception):
    """Lỗi dữ liệu người dùng gửi lên. status = mã HTTP trả về."""

    def __init__(self, detail: str, status: int = 422):
        super().__init__(detail)
        self.detail = detail
        self.status = status


def _distance_from_location(
    gym_name: str,
    gym_latitude: Decimal | None,
    gym_longitude: Decimal | None,
    user_location: dict[str, float],
) -> float:
    if gym_latitude is None or gym_longitude is None:
        raise DecisionError(
            f"{gym_name} chưa có tọa độ. Hãy cập nhật vĩ độ và kinh độ trước khi dùng vị trí."
        )
    distance = haversine_km(
        user_location["latitude"],
        user_location["longitude"],
        float(gym_latitude),
        float(gym_longitude),
    )
    # Cột giá phải dương vì các bước chuẩn bị đổi hướng bằng 1/x.
    return max(distance, MIN_DISTANCE_KM)


def build_matrix(
    gym_ids: list[int],
    codes_wanted: set[str],
    user_location: dict[str, float] | None = None,
) -> tuple[Matrix, list[int]]:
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
    gym_coordinates: dict[int, tuple[Decimal | None, Decimal | None]] = {}
    for s in scores:
        cells[s.gym_id][s.criterion.code] = float(s.value)
        names[s.gym_id] = s.gym.name
        gym_coordinates[s.gym_id] = (s.gym.latitude, s.gym.longitude)

    # Phòng không có dòng điểm nào sẽ không xuất hiện trong JOIN: kiểm tra tồn tại riêng.
    missing_ids = [gid for gid in gym_ids if gid not in names]
    distance_from_location = user_location is not None and "distance" in codes
    if missing_ids or distance_from_location:
        lookup_ids = gym_ids if distance_from_location else missing_ids
        existing = {
            gid: (name, latitude, longitude)
            for gid, name, latitude, longitude in Gym.objects.filter(
                id__in=lookup_ids
            ).values_list("id", "name", "latitude", "longitude")
        }
        not_found = [gid for gid in missing_ids if gid not in existing]
        if not_found:
            raise DecisionError(f"không tìm thấy phòng gym: {not_found}", status=404)
        for gid, (name, latitude, longitude) in existing.items():
            names[gid] = name
            gym_coordinates[gid] = (latitude, longitude)

    if distance_from_location:
        for gym_id in gym_ids:
            latitude, longitude = gym_coordinates[gym_id]
            cells[gym_id]["distance"] = _distance_from_location(
                names[gym_id], latitude, longitude, user_location
            )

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


def _build_contextual_matrix(
    gym_ids: list[int],
    codes_wanted: set[str],
    package_pref: dict | None,
    trainer_pref: dict | None,
    user_location: dict[str, float] | None = None,
) -> tuple[Matrix, list[int], list[dict], dict[str, dict]]:
    """Lọc và tổng hợp dữ liệu gói/PT trước khi đưa ma trận vào engine."""
    criteria = {c.code: c for c in Criterion.objects.filter(code__in=codes_wanted)}
    unknown = sorted(set(codes_wanted) - set(criteria))
    if unknown:
        raise DecisionError(f"tiêu chí không tồn tại: {', '.join(unknown)}")
    ordered = sorted(criteria.values(), key=lambda c: (c.position, c.id))
    codes = [c.code for c in ordered]

    gyms = Gym.objects.filter(id__in=gym_ids).prefetch_related(
        "packages",
        "trainers",
        Prefetch("scores", queryset=GymScore.objects.select_related("criterion")),
    ).in_bulk()
    missing = [gid for gid in gym_ids if gid not in gyms]
    if missing:
        raise DecisionError(f"không tìm thấy phòng gym: {missing}", status=404)

    survivors: list[Gym] = []
    contexts: dict[str, dict] = {}
    contextual_removed: dict[str, list[dict]] = {}
    package_active = package_pref is not None
    trainer_active = trainer_pref is not None

    for gym_id in gym_ids:
        gym = gyms[gym_id]
        package = None
        if package_active:
            packages = list(gym.packages.all())
            duration = package_pref.get("duration_months")
            budget = package_pref.get("max_monthly_budget")
            matching_packages = [
                p for p in packages
                if (duration is None or p.duration_months == duration)
                and (budget is None or p.price / p.duration_months <= Decimal(str(budget)))
            ]
            if not matching_packages:
                reason = "Không có gói tập phù hợp"
                if duration is not None:
                    reason += f" thời hạn {duration} tháng"
                if budget is not None:
                    reason += f" với ngân sách ≤ {budget:g}k/tháng"
                contextual_removed.setdefault("Gói tập", []).append(
                    {"gym_id": gym.id, "name": gym.name, "reason": reason}
                )
                continue
            package = min(
                matching_packages,
                key=lambda p: (p.price / p.duration_months, p.duration_months, p.price, p.id),
            )

        trainers = list(gym.trainers.all())
        if trainer_active:
            min_experience = trainer_pref.get("min_experience")
            min_rating = trainer_pref.get("min_rating")
            max_hourly_rate = trainer_pref.get("max_hourly_rate")
            trainers = [
                t for t in trainers
                if (min_experience is None or t.years_experience >= Decimal(str(min_experience)))
                and (min_rating is None or t.rating >= Decimal(str(min_rating)))
                and (max_hourly_rate is None or t.hourly_rate <= Decimal(str(max_hourly_rate)))
            ]
            if trainer_pref.get("required") and not trainers:
                reason = "Không có PT đạt yêu cầu"
                if min_experience is not None:
                    reason += f" (cần exp ≥ {min_experience:g} năm"
                    if min_rating is not None:
                        reason += f", rating ≥ {min_rating:g} sao)"
                    else:
                        reason += ")"
                elif min_rating is not None:
                    reason += f" (cần rating ≥ {min_rating:g} sao)"
                contextual_removed.setdefault("Huấn luyện viên", []).append(
                    {"gym_id": gym.id, "name": gym.name, "reason": reason}
                )
                continue

        survivors.append(gym)
        context = {}
        if package is not None:
            context["package"] = {
                "name": package.name,
                "duration_months": package.duration_months,
                "price": float(package.price),
                "monthly_price": package.monthly_price,
                "benefits": package.benefits,
            }
        if trainer_active or {"trainer_quality", "trainer_fee"} & set(codes):
            context["trainers"] = [
                {
                    "name": t.name,
                    "years_experience": float(t.years_experience),
                    "rating": float(t.rating),
                    "specialty": t.specialty,
                    "hourly_rate": float(t.hourly_rate),
                }
                for t in trainers
            ]
        contexts[str(gym.id)] = context

    if (package_active or (trainer_pref and trainer_pref.get("required"))) and len(survivors) < 2:
        raise DecisionError(
            f"Sau khi lọc gói tập và PT, chỉ còn {len(survivors)} phòng đạt yêu cầu. "
            "Cần tối thiểu 2 phòng để xếp hạng."
        )
    if not survivors:
        raise DecisionError("không còn phòng gym phù hợp")

    values = []
    gaps = []
    for gym in survivors:
        cells = {score.criterion.code: float(score.value) for score in gym.scores.all()}
        context = contexts[str(gym.id)]
        if user_location is not None and "distance" in codes:
            cells["distance"] = _distance_from_location(
                gym.name, gym.latitude, gym.longitude, user_location
            )
        if package_active and "price" in codes:
            cells["price"] = context["package"]["monthly_price"]
        trainer_rows = context.get("trainers", [])
        if trainer_rows:
            if "trainer_quality" in codes:
                cells["trainer_quality"] = sum(t["rating"] for t in trainer_rows) / len(trainer_rows)
            if "trainer_fee" in codes:
                cells["trainer_fee"] = sum(t["hourly_rate"] for t in trainer_rows) / len(trainer_rows)
        lacking = [code for code in codes if code not in cells]
        if lacking:
            gaps.append(f"{gym.name} thiếu {', '.join(lacking)}")
        else:
            values.append([cells[code] for code in codes])
    if gaps:
        raise DecisionError("thiếu dữ liệu: " + "; ".join(gaps))

    mx = Matrix(
        names=[gym.name for gym in survivors],
        codes=codes,
        directions=[c.direction for c in ordered],
        targets=[float(c.target_value) if c.target_value is not None else None for c in ordered],
        values=values,
    )
    survivor_ids = [gym.id for gym in survivors]
    contextual_log = [
        {"step": step, "removed": removed} for step, removed in contextual_removed.items()
    ]
    return mx, survivor_ids, contextual_log, contexts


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


def _snapshot(mx: Matrix, gym_ids: list[int], contexts: dict[str, dict] | None = None) -> dict:
    return {
        "gym_ids": gym_ids,
        "gyms": mx.names,
        "codes": mx.codes,
        "directions": mx.directions,
        "targets": mx.targets,
        "values": mx.values,
        "context_by_gym": contexts or {},
    }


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
def run_decision(
    gym_ids, weights, method="topsis", params=None, screening=None, user=None,
    package_pref=None, trainer_pref=None, user_location=None,
) -> DecisionRun:
    params = params or {}
    codes_wanted = _codes_needed(weights, screening)
    if package_pref is not None or trainer_pref is not None or {
        "trainer_quality", "trainer_fee"
    } & codes_wanted:
        mx, ids, contextual_log, contexts = _build_contextual_matrix(
            gym_ids, codes_wanted, package_pref, trainer_pref, user_location
        )
    else:
        mx, ids = build_matrix(gym_ids, codes_wanted, user_location)
        contextual_log, contexts = [], {}
    ev = _evaluate(mx, weights, method, params, screening)

    run = DecisionRun.objects.create(
        user=user if (user is not None and user.is_authenticated) else None,
        method=method,
        weights={c: weights[c] for c in mx.codes if c in weights},
        params={
            **params,
            "screening": screening or {},
            "package_pref": package_pref,
            "trainer_pref": trainer_pref,
        },
        input_snapshot=_snapshot(mx, ids, contexts),
        screening_log=contextual_log + _log_with_ids(ev.screening_log, ids),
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


def compare_methods(
    gym_ids, weights, params=None, screening=None, package_pref=None, trainer_pref=None,
    user_location=None,
) -> dict:
    """Chạy mọi phương pháp trên cùng dữ liệu, không lưu. Dùng cho màn hình so sánh."""
    params = params or {}
    codes_wanted = _codes_needed(weights, screening)
    if package_pref is not None or trainer_pref is not None or {
        "trainer_quality", "trainer_fee"
    } & codes_wanted:
        mx, ids, contextual_log, _ = _build_contextual_matrix(
            gym_ids, codes_wanted, package_pref, trainer_pref, user_location
        )
    else:
        mx, ids = build_matrix(gym_ids, codes_wanted, user_location)
        contextual_log = []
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
    return {
        "methods": out,
        "screening_log": contextual_log + _log_with_ids(log or [], ids),
    }


def _run_inputs(run: DecisionRun):
    params = dict(run.params or {})
    screening = params.pop("screening", None) or None
    params.pop("package_pref", None)
    params.pop("trainer_pref", None)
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
