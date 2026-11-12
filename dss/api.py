"""Endpoint chỉ điều phối: kiểm tra, đọc, gọi service, trả về. Mọi phép tính nằm trong engine."""
from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch
from django.shortcuts import get_object_or_404
from ninja import NinjaAPI
from ninja.renderers import JSONRenderer

from .models import Criterion, DecisionResult, DecisionRun, Gym, GymScore
from .schemas import (
    CriterionOut,
    DecisionDetailOut,
    DecisionIn,
    DecisionListItem,
    DecisionOut,
    ErrorOut,
    GymIn,
    GymOut,
    ScoresIn,
)
from .services import DecisionError, electre_check, run_decision, steps_for

class UTF8Renderer(JSONRenderer):
    """Trả tiếng Việt nguyên dạng ("thiếu") thay vì "thi\\u1ebfu"."""

    json_dumps_params = {"ensure_ascii": False}


api = NinjaAPI(
    title="Gym DSS",
    version="1.0.0",
    description="Xếp hạng phòng gym bằng TOPSIS",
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
        GymScore.objects.update_or_create(
            gym=gym, criterion=criteria[code], defaults={"value": value}
        )


def _decision_out(run: DecisionRun) -> dict:
    return {
        "id": run.id,
        "method": run.method,
        "created_at": run.created_at,
        "weights": run.weights,
        "ranking": [
            {
                "rank": r.rank,
                "gym": {"id": r.gym_id, "name": r.gym_name},
                "s_plus": round(r.s_plus, 4),
                "s_minus": round(r.s_minus, 4),
                "closeness": round(r.closeness, 4),
            }
            for r in run.results.all()
        ],
        "electre": electre_check(run),
    }


# ---------- criteria ----------

@api.get("/criteria", response=list[CriterionOut], tags=["criteria"])
def list_criteria(request):
    return Criterion.objects.all()


# ---------- gyms ----------

@api.get("/gyms", response=list[GymOut], tags=["gyms"])
def list_gyms(request):
    return [_gym_out(g) for g in _gyms_qs()]


@api.post("/gyms", response={201: GymOut, 409: ErrorOut, 422: ErrorOut}, tags=["gyms"])
def create_gym(request, payload: GymIn):
    try:
        with transaction.atomic():
            gym = Gym.objects.create(name=payload.name.strip(), address=payload.address)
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


# ---------- decisions ----------

def _runs_qs():
    return DecisionRun.objects.prefetch_related(
        Prefetch("results", queryset=DecisionResult.objects.order_by("rank", "s_plus", "id"))
    )


@api.post(
    "/decisions",
    response={201: DecisionOut, 404: ErrorOut, 422: ErrorOut},
    tags=["decisions"],
)
def create_decision(request, payload: DecisionIn):
    run = run_decision(payload.gym_ids, payload.weights, user=request.user)
    return 201, _decision_out(_runs_qs().get(pk=run.pk))


@api.get("/decisions", response=list[DecisionListItem], tags=["decisions"])
def list_decisions(request, limit: int = 20):
    limit = max(1, min(limit, 100))
    runs = _runs_qs().annotate(n=Count("results"))[:limit]
    return [
        {
            "id": r.id,
            "created_at": r.created_at,
            "winner": r.results.all()[0].gym_name if r.n else "",
            "n_gyms": r.n,
        }
        for r in runs
    ]


@api.get("/decisions/{run_id}", response=DecisionDetailOut, tags=["decisions"])
def get_decision(request, run_id: int):
    run = get_object_or_404(_runs_qs(), pk=run_id)
    return {**_decision_out(run), "steps": steps_for(run)}
