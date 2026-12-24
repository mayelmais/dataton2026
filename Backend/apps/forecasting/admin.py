from django.contrib import admin
from django.db.models import Count

from .models import DataSource, ForecastRun, GeographicZone, ZoneForecast


@admin.register(GeographicZone)
class GeographicZoneAdmin(admin.ModelAdmin):
    list_display = (
        "zone_id",
        "name",
        "zone_type",
        "official_code",
        "parent",
        "children_total",
    )
    list_filter = ("zone_type",)
    search_fields = ("zone_id", "official_code", "name")
    autocomplete_fields = ("parent",)
    readonly_fields = ("created_at", "updated_at")
    ordering = ("zone_type", "name")

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(children_count=Count("children"))

    @admin.display(description="AGEB hijas", ordering="children_count")
    def children_total(self, obj):
        return obj.children_count


@admin.register(DataSource)
class DataSourceAdmin(admin.ModelAdmin):
    list_display = (
        "institution",
        "name",
        "edition",
        "temporal_start_year",
        "temporal_end_year",
        "geographic_level",
    )
    list_filter = ("institution", "geographic_level")
    search_fields = ("institution", "name", "edition")
    readonly_fields = ("updated_at",)


@admin.register(ForecastRun)
class ForecastRunAdmin(admin.ModelAdmin):
    list_display = (
        "service_name",
        "model_version",
        "base_year",
        "status",
        "source_total",
        "forecast_total",
        "generated_at",
    )
    list_filter = ("status", "base_year", "service_key")
    search_fields = ("service_name", "model_name", "model_version", "run_id")
    filter_horizontal = ("sources",)
    readonly_fields = ("run_id", "generated_at", "published_at")

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(
                sources_count=Count("sources", distinct=True),
                forecasts_count=Count("zone_forecasts", distinct=True),
            )
        )

    @admin.display(description="Fuentes", ordering="sources_count")
    def source_total(self, obj):
        return obj.sources_count

    @admin.display(description="Predicciones", ordering="forecasts_count")
    def forecast_total(self, obj):
        return obj.forecasts_count


@admin.register(ZoneForecast)
class ZoneForecastAdmin(admin.ModelAdmin):
    list_display = (
        "zone",
        "horizon_years",
        "target_year_display",
        "trend_direction",
        "growth_probability_display",
        "opportunity_score",
        "opportunity_level_display",
        "run",
    )
    list_filter = ("horizon_years", "trend_direction", "run__status")
    search_fields = (
        "zone__zone_id",
        "zone__official_code",
        "zone__name",
        "run__service_name",
        "run__model_version",
    )
    autocomplete_fields = ("zone", "run")
    list_select_related = ("zone", "run")
    readonly_fields = (
        "target_year_display",
        "absolute_change_display",
        "percentage_change_display",
        "growth_level_display",
        "opportunity_level_display",
        "created_at",
        "updated_at",
    )

    @admin.display(description="Anio objetivo")
    def target_year_display(self, obj):
        return obj.target_year if obj.pk else "-"

    @admin.display(description="Cambio absoluto")
    def absolute_change_display(self, obj):
        return obj.absolute_change if obj.pk else "-"

    @admin.display(description="Cambio porcentual")
    def percentage_change_display(self, obj):
        if not obj.pk or obj.percentage_change is None:
            return "-"
        return f"{obj.percentage_change:.2f}%"

    @admin.display(description="Probabilidad")
    def growth_probability_display(self, obj):
        return f"{obj.growth_probability * 100:.1f}%"

    @admin.display(description="Nivel de crecimiento")
    def growth_level_display(self, obj):
        return obj.growth_level if obj.pk else "-"

    @admin.display(description="Nivel de oportunidad")
    def opportunity_level_display(self, obj):
        return obj.opportunity_level if obj.pk else "-"


admin.site.site_header = "Dataton 2026 - Administracion"
admin.site.site_title = "Dataton 2026"
admin.site.index_title = "Datos y predicciones territoriales"
