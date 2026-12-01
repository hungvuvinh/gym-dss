"""Endpoint chỉ điều phối: kiểm tra, đọc, gọi service, trả về. Mọi phép tính nằm trong engine."""
from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch
from django.shortcuts import get_object_or_404
from ninja import NinjaAPI
from ninja.renderers import JSONRenderer

from .engine import weights as weights_engine
from .engine.methods import METHODS
from .models import Criterion, DecisionResult, DecisionRun, Gym, GymScore, Package, Trainer
from .schemas import (
    AhpWeightsIn,
    CompareOut,
    CoordinatesIn,
    CriterionOut,
    DecisionDetailOut,
    DecisionIn,
    DecisionListItem,
    DecisionOut,
    ErrorOut,
    GymIn,
    GymOut,
    MethodOut,
    PackageIn,
    PackageOut,
    PairwiseWeightsIn,
    RankWeightsIn,
    ScoresIn,
    SensitivityOut,
    TrainerIn,
    TrainerOut,
    WeightsOut,
)
from .services import (
    DecisionError,
    compare_methods,
    criterion_checks,
    electre_check,
    run_decision,
    sensitivity_for,
    steps_for,
)


class UTF8Renderer(JSONRenderer):
    """Trả tiếng Việt nguyên dạng ("thiếu") thay vì "thi\\u1ebfu"."""

    json_dumps_params = {"ensure_ascii": False}


api = NinjaAPI(
    title="Gym DSS",
    version="2.0.0",
    description="Xếp hạng phòng gym: TOPSIS, Tích hợp, ELECTRE, PROMETHEE, Maximax, Maximin",
    renderer=UTF8Renderer(),
)


@api.exception_handler(DecisionError)
def on_decision_error(request, exc: DecisionError):
    return api.create_response(request, {"detail": exc.detail}, status=exc.status)


# ---------- helpers ----------

def _gym_out(gym: Gym) -> dict:
    return {
        "id": gym.id,
        "name": gym.name,
        "address": gym.address,
        "latitude": float(gym.latitude) if gym.latitude is not None else None,
        "longitude": float(gym.longitude) if gym.longitude is not None else None,
        "scores": {s.criterion.code: float(s.value) for s in gym.scores.all()},
    }


def _gyms_qs():
    return Gym.objects.prefetch_related(
        Prefetch("scores", queryset=GymScore.objects.select_related("criterion"))
    )


def _write_scores(gym: Gym, scores: dict[str, float]) -> None:
    criteria = {c.code: c for c in Criterion.objects.filter(code__in=scores)}
    unknown = sorted(set(scores) - set(criteria))
    if unknown:
        raise DecisionError(f"tiêu chí không tồn tại: {', '.join(unknown)}")
    for code, value in scores.items():
        criterion_checks(criteria[code], value)
        GymScore.objects.update_or_create(
            gym=gym, criterion=criteria[code], defaults={"value": value}
        )


def _r(x, n=4):
    return None if x is None else round(x, n)


def _round_nested(value):
    if isinstance(value, float):
        return _r(value)
    if isinstance(value, dict):
        return {key: _round_nested(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round_nested(item) for item in value]
    return value


def _decision_out(run: DecisionRun) -> dict:
    snapshot = run.input_snapshot or {}
    contexts = snapshot.get("context_by_gym", {})
    snapshot_gym_ids = {
        name: gym_id for gym_id, name in zip(
            snapshot.get("gym_ids", []), snapshot.get("gyms", [])
        )
    }
    return {
        "id": run.id,
        "method": run.method,
        "created_at": run.created_at,
        "weights": run.weights,
        "params": run.params or {},
        "screening_log": run.screening_log or [],
        "ranking": [
            {
                "rank": r.rank,
                "gym": {"id": r.gym_id, "name": r.gym_name},
                "score": _r(r.score),
                "s_plus": _r(r.s_plus),
                "s_minus": _r(r.s_minus),
                "closeness": _r(r.score) if run.method == "topsis" else None,
                "details": {k: (_r(v) if isinstance(v, float) else v) for k, v in (r.details or {}).items()},
                "context": _round_nested(contexts.get(str(
                    r.gym_id if r.gym_id is not None else snapshot_gym_ids.get(r.gym_name)
                ))),
            }
            for r in run.results.all()
        ],
        "electre": electre_check(run),
    }


def _codes_exist(codes):
    found = set(Criterion.objects.filter(code__in=codes).values_list("code", flat=True))
    unknown = [c for c in codes if c not in found]
    if unknown:
        raise DecisionError(f"tiêu chí không tồn tại: {', '.join(unknown)}")


def _engine_call(fn, *args):
    try:
        return fn(*args)
    except ValueError as e:
        raise DecisionError(str(e)) from e


# ---------- criteria, methods ----------

@api.get("/criteria", response=list[CriterionOut], tags=["criteria"])
def list_criteria(request):
    return [
        {"id": c.id, "code": c.code, "name": c.name, "unit": c.unit, "direction": c.direction,
         "target_value": float(c.target_value) if c.target_value is not None else None, "scale": c.scale or []}
        for c in Criterion.objects.all()
    ]


@api.get("/methods", response=list[MethodOut], tags=["decisions"])
def list_methods(request):
    return [{"code": code, "label": label, "description": desc, "uses_weights": code not in ("maximax", "maximin")}
            for code, (label, _, desc) in METHODS.items()]


# ---------- gyms ----------

@api.get("/gyms", response=list[GymOut], tags=["gyms"])
def list_gyms(request):
    return [_gym_out(g) for g in _gyms_qs()]


@api.post("/gyms", response={201: GymOut, 409: ErrorOut, 422: ErrorOut}, tags=["gyms"])
def create_gym(request, payload: GymIn):
    try:
        with transaction.atomic():
            gym = Gym.objects.create(
                name=payload.name.strip(),
                address=payload.address,
                latitude=payload.latitude,
                longitude=payload.longitude,
            )
            _write_scores(gym, payload.scores)
    except IntegrityError:
        return 409, {"detail": f"đã có phòng gym tên '{payload.name}'"}
    return 201, _gym_out(_gyms_qs().get(pk=gym.pk))


@api.get("/gyms/{gym_id}", response=GymOut, tags=["gyms"])
def get_gym(request, gym_id: int):
    return _gym_out(get_object_or_404(_gyms_qs(), pk=gym_id))


@api.put("/gyms/{gym_id}/scores", response={200: GymOut, 422: ErrorOut}, tags=["gyms"])
def put_scores(request, gym_id: int, payload: ScoresIn):
    gym = get_object_or_404(Gym, pk=gym_id)
    with transaction.atomic():
        _write_scores(gym, payload.scores)
    return 200, _gym_out(_gyms_qs().get(pk=gym.pk))


@api.delete("/gyms/{gym_id}", response={204: None}, tags=["gyms"])
def delete_gym(request, gym_id: int):
    get_object_or_404(Gym, pk=gym_id).delete()
    return 204, None


@api.put(
    "/gyms/{gym_id}/coordinates",
    response={200: GymOut, 404: ErrorOut, 422: ErrorOut},
    tags=["gyms"],
)
def update_gym_coordinates(request, gym_id: int, payload: CoordinatesIn):
    gym = get_object_or_404(Gym, pk=gym_id)
    gym.latitude = payload.latitude
    gym.longitude = payload.longitude
    gym.save(update_fields=["latitude", "longitude"])
    return 200, _gym_out(_gyms_qs().get(pk=gym.pk))


@api.get("/gyms/{gym_id}/packages", response=list[PackageOut], tags=["gyms"])
def list_packages(request, gym_id: int):
    gym = get_object_or_404(Gym, pk=gym_id)
    return [
        {"id": p.id, "gym_id": gym.id, "name": p.name, "duration_months": p.duration_months,
         "price": float(p.price), "monthly_price": p.monthly_price, "benefits": p.benefits or []}
        for p in gym.packages.all()
    ]


@api.post(
    "/gyms/{gym_id}/packages",
    response={201: PackageOut, 404: ErrorOut, 422: ErrorOut},
    tags=["gyms"],
)
def create_package(request, gym_id: int, payload: PackageIn):
    gym = get_object_or_404(Gym, pk=gym_id)
    package = Package.objects.create(
        gym=gym,
        name=payload.name.strip(),
        duration_months=payload.duration_months,
        price=payload.price,
        benefits=payload.benefits,
    )
    return 201, {
        "id": package.id,
        "gym_id": gym.id,
        "name": package.name,
        "duration_months": package.duration_months,
        "price": float(package.price),
        "monthly_price": package.monthly_price,
        "benefits": package.benefits,
    }


@api.delete("/packages/{package_id}", response={204: None}, tags=["gyms"])
def delete_package(request, package_id: int):
    get_object_or_404(Package, pk=package_id).delete()
    return 204, None


@api.get("/gyms/{gym_id}/trainers", response=list[TrainerOut], tags=["gyms"])
def list_trainers(request, gym_id: int):
    gym = get_object_or_404(Gym, pk=gym_id)
    return [
        {"id": t.id, "gym_id": gym.id, "name": t.name, "years_experience": float(t.years_experience),
         "rating": float(t.rating), "specialty": t.specialty, "hourly_rate": float(t.hourly_rate)}
        for t in gym.trainers.all()
    ]


@api.post(
    "/gyms/{gym_id}/trainers",
    response={201: TrainerOut, 404: ErrorOut, 422: ErrorOut},
    tags=["gyms"],
)
def create_trainer(request, gym_id: int, payload: TrainerIn):
    gym = get_object_or_404(Gym, pk=gym_id)
    trainer = Trainer.objects.create(
        gym=gym,
        name=payload.name.strip(),
        years_experience=payload.years_experience,
        rating=payload.rating,
        specialty=payload.specialty,
        hourly_rate=payload.hourly_rate,
    )
    return 201, {
        "id": trainer.id,
        "gym_id": gym.id,
        "name": trainer.name,
        "years_experience": float(trainer.years_experience),
        "rating": float(trainer.rating),
        "specialty": trainer.specialty,
        "hourly_rate": float(trainer.hourly_rate),
    }


@api.delete("/trainers/{trainer_id}", response={204: None}, tags=["gyms"])
def delete_trainer(request, trainer_id: int):
    get_object_or_404(Trainer, pk=trainer_id).delete()
    return 204, None


# ---------- weights ----------

@api.post("/weights/rank", response={200: WeightsOut, 422: ErrorOut}, tags=["weights"])
def weights_from_rank(request, payload: RankWeightsIn):
    """Từ thứ tự quan trọng: w = (n − r + 1) / Σ."""
    if len(set(payload.order)) != len(payload.order):
        raise DecisionError("order không được trùng tiêu chí")
    _codes_exist(payload.order)
    w = weights_engine.from_rank(len(payload.order))
    return 200, {"weights": dict(zip(payload.order, w))}


@api.post("/weights/pairwise", response={200: WeightsOut, 422: ErrorOut}, tags=["weights"])
def weights_from_pairwise(request, payload: PairwiseWeightsIn):
    """Từ bảng so sánh hơn/không hơn: w = (1 + số lần hơn) / Σ."""
    _codes_exist(payload.codes)
    if len(payload.prefer) != len(payload.codes):
        raise DecisionError("prefer phải có đúng một dòng cho mỗi tiêu chí")
    w = _engine_call(weights_engine.from_pairwise, payload.prefer)
    return 200, {"weights": dict(zip(payload.codes, w))}


@api.post("/weights/ahp", response={200: WeightsOut, 422: ErrorOut}, tags=["weights"])
def weights_from_ahp(request, payload: AhpWeightsIn):
    """AHP: trung bình nhân từng dòng, chuẩn hóa; kèm CR để kiểm tra nhất quán (CR < 0,1)."""
    _codes_exist(payload.codes)
    if len(payload.matrix) != len(payload.codes):
        raise DecisionError("matrix phải có đúng một dòng cho mỗi tiêu chí")
    r = _engine_call(weights_engine.ahp_priorities, payload.matrix)
    return 200, {"weights": dict(zip(payload.codes, r["weights"])), "lambda_max": r["lambda_max"],
                 "ci": r["ci"], "cr": r["cr"], "consistent": r["consistent"]}


# ---------- decisions ----------

def _runs_qs():
    return DecisionRun.objects.prefetch_related(
        Prefetch("results", queryset=DecisionResult.objects.order_by("rank", "id"))
    )


@api.post("/decisions", response={201: DecisionOut, 404: ErrorOut, 422: ErrorOut}, tags=["decisions"])
def create_decision(request, payload: DecisionIn):
    run = run_decision(payload.gym_ids, payload.weights, payload.method, payload.params(),
                       payload.screening_dict(), user=request.user,
                       user_location=payload.user_location_dict(),
                       **payload.contextual_params())
    return 201, _decision_out(_runs_qs().get(pk=run.pk))


@api.post("/decisions/compare", response={200: CompareOut, 404: ErrorOut, 422: ErrorOut}, tags=["decisions"])
def compare_decision(request, payload: DecisionIn):
    """Chạy cùng dữ liệu qua mọi phương pháp, không lưu. `method` trong body bị bỏ qua."""
    return 200, compare_methods(
        payload.gym_ids,
        payload.weights,
        payload.params(),
        payload.screening_dict(),
        user_location=payload.user_location_dict(),
        **payload.contextual_params(),
    )


@api.get("/decisions", response=list[DecisionListItem], tags=["decisions"])
def list_decisions(request, limit: int = 20):
    limit = max(1, min(limit, 100))
    runs = _runs_qs().annotate(n=Count("results"))[:limit]
    return [
        {
            "id": r.id,
            "method": r.method,
            "created_at": r.created_at,
            "winner": ", ".join(x.gym_name for x in r.results.all() if x.rank == 1),
            "n_gyms": r.n,
        }
        for r in runs
    ]


@api.get("/decisions/{run_id}", response=DecisionDetailOut, tags=["decisions"])
def get_decision(request, run_id: int):
    run = get_object_or_404(_runs_qs(), pk=run_id)
    return {**_decision_out(run), "steps": steps_for(run)}


@api.get("/decisions/{run_id}/sensitivity", response=SensitivityOut, tags=["decisions"])
def get_sensitivity(request, run_id: int, step: float = 0.01):
    """Với mỗi tiêu chí: trọng số chạy trong khoảng nào thì nhóm hạng 1 vẫn giữ nguyên."""
    step = min(max(step, 0.005), 0.1)
    run = get_object_or_404(DecisionRun, pk=run_id)
    return sensitivity_for(run, step)
