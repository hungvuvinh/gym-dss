from django.contrib import admin

from .models import Criterion, DecisionResult, DecisionRun, Gym, GymScore


class GymScoreInline(admin.TabularInline):
    model = GymScore
    extra = 0


@admin.register(Gym)
class GymAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "address")
    search_fields = ("name", "address")
    inlines = [GymScoreInline]


@admin.register(Criterion)
class CriterionAdmin(admin.ModelAdmin):
    list_display = ("position", "code", "name", "unit", "direction", "target_value")
    list_display_links = ("code",)
    ordering = ("position",)


class DecisionResultInline(admin.TabularInline):
    model = DecisionResult
    extra = 0
    readonly_fields = ("rank", "gym_name", "score", "s_plus", "s_minus", "details")
    exclude = ("gym",)
    can_delete = False


@admin.register(DecisionRun)
class DecisionRunAdmin(admin.ModelAdmin):
    list_display = ("id", "method", "user", "created_at")
    readonly_fields = ("method", "user", "weights", "input_snapshot", "created_at")
    inlines = [DecisionResultInline]
