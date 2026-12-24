from decimal import Decimal
import uuid

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class GeographicZone(models.Model):
    class ZoneType(models.TextChoices):
        AGEB = "ageb", "AGEB"
        MUNICIPALITY = "municipality", "Municipio / alcaldia"

    zone_id = models.CharField(
        "ID de zona",
        primary_key=True,
        max_length=64,
        help_text="Ejemplo: ageb:0900300011234 o municipality:09003.",
    )
    official_code = models.CharField("Clave oficial", max_length=32)
    zone_type = models.CharField(
        "Tipo de zona", max_length=16, choices=ZoneType.choices
    )
    name = models.CharField("Nombre", max_length=200)
    parent = models.ForeignKey(
        "self",
        verbose_name="Municipio / alcaldia",
        related_name="children",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        help_text="Obligatorio para un AGEB; vacio para un municipio.",
    )
    geometry = models.JSONField(
        "Geometria GeoJSON",
        default=dict,
        help_text="Objeto GeoJSON de tipo Polygon o MultiPolygon.",
    )
    map_geometry = models.TextField(
        "Geometria GeoJSON para mapa",
        blank=True,
        help_text="Copia textual optimizada para servir poligonos grandes al frontend.",
    )
    properties = models.JSONField(
        "Propiedades adicionales", default=dict, blank=True
    )
    created_at = models.DateTimeField("Creada", auto_now_add=True)
    updated_at = models.DateTimeField("Actualizada", auto_now=True)

    class Meta:
        verbose_name = "Zona geografica"
        verbose_name_plural = "Zonas geograficas"
        ordering = ("zone_type", "name")
        constraints = [
            models.UniqueConstraint(
                fields=("zone_type", "official_code"),
                name="unique_official_code_per_zone_type",
            )
        ]
        indexes = [models.Index(fields=("parent",), name="zone_parent_idx")]

    def __str__(self):
        return f"{self.name} ({self.get_zone_type_display()})"

    def clean(self):
        super().clean()
        errors = {}

        if self.zone_type == self.ZoneType.MUNICIPALITY and self.parent_id:
            errors["parent"] = "Un municipio no puede depender de otra zona."
        elif self.zone_type == self.ZoneType.AGEB and not self.parent_id:
            errors["parent"] = "Un AGEB debe pertenecer a un municipio."

        if self.parent_id == self.zone_id:
            errors["parent"] = "Una zona no puede ser su propia zona padre."
        elif self.parent_id and self.parent.zone_type != self.ZoneType.MUNICIPALITY:
            errors["parent"] = "La zona padre debe ser un municipio."

        if self.geometry:
            geometry_type = self.geometry.get("type") if isinstance(self.geometry, dict) else None
            if geometry_type not in {"Polygon", "MultiPolygon"}:
                errors["geometry"] = (
                    "La geometria debe ser un objeto GeoJSON Polygon o MultiPolygon."
                )

        if not isinstance(self.properties, dict):
            errors["properties"] = "Las propiedades deben ser un objeto JSON."

        if errors:
            raise ValidationError(errors)


class DataSource(models.Model):
    institution = models.CharField("Institucion", max_length=120)
    name = models.CharField("Conjunto de datos", max_length=240)
    edition = models.CharField("Edicion", max_length=100, blank=True)
    temporal_start_year = models.PositiveSmallIntegerField(
        "Inicio de cobertura", null=True, blank=True
    )
    temporal_end_year = models.PositiveSmallIntegerField(
        "Fin de cobertura", null=True, blank=True
    )
    geographic_coverage = models.CharField(
        "Cobertura geografica", max_length=200, blank=True
    )
    geographic_level = models.CharField(
        "Nivel geografico", max_length=120, blank=True
    )
    reference_url = models.URLField("Referencia", blank=True)
    notes = models.TextField("Notas", blank=True)
    updated_at = models.DateTimeField("Actualizada", auto_now=True)

    class Meta:
        verbose_name = "Fuente de datos"
        verbose_name_plural = "Fuentes de datos"
        ordering = ("institution", "name", "edition")
        constraints = [
            models.UniqueConstraint(
                fields=("institution", "name", "edition"),
                name="unique_data_source_edition",
            )
        ]

    def __str__(self):
        suffix = f" - {self.edition}" if self.edition else ""
        return f"{self.institution}: {self.name}{suffix}"

    def clean(self):
        super().clean()
        if (
            self.temporal_start_year
            and self.temporal_end_year
            and self.temporal_start_year > self.temporal_end_year
        ):
            raise ValidationError(
                {"temporal_end_year": "El fin no puede ser anterior al inicio."}
            )


class ForecastRun(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Borrador"
        PUBLISHED = "published", "Publicada"
        ARCHIVED = "archived", "Archivada"

    run_id = models.UUIDField(
        "ID de ejecucion", primary_key=True, default=uuid.uuid4, editable=False
    )
    service_key = models.SlugField(
        "Clave del servicio", max_length=80, default="older-adult-services"
    )
    service_name = models.CharField(
        "Servicio analizado",
        max_length=200,
        default="Servicios para personas adultas mayores",
    )
    base_year = models.PositiveSmallIntegerField(
        "Anio base",
        validators=(MinValueValidator(2000), MaxValueValidator(2100)),
    )
    metric_name = models.CharField(
        "Metrica proyectada", max_length=120, default="Indice de demanda"
    )
    metric_unit = models.CharField(
        "Unidad", max_length=60, default="puntos"
    )
    model_name = models.CharField("Modelo", max_length=160)
    model_version = models.CharField("Version", max_length=80)
    confidence_level = models.DecimalField(
        "Nivel de confianza",
        max_digits=4,
        decimal_places=3,
        default=Decimal("0.950"),
        validators=(
            MinValueValidator(Decimal("0.001")),
            MaxValueValidator(Decimal("0.999")),
        ),
    )
    status = models.CharField(
        "Estado", max_length=16, choices=Status.choices, default=Status.DRAFT
    )
    sources = models.ManyToManyField(
        DataSource,
        verbose_name="Fuentes de datos",
        related_name="forecast_runs",
        blank=True,
    )
    validation_metrics = models.JSONField(
        "Metricas de validacion", default=dict, blank=True
    )
    methodology = models.TextField("Metodologia", blank=True)
    limitations = models.TextField("Limitaciones", blank=True)
    generated_at = models.DateTimeField("Generada", auto_now_add=True)
    published_at = models.DateTimeField("Publicada", null=True, blank=True)

    class Meta:
        verbose_name = "Ejecucion de prediccion"
        verbose_name_plural = "Ejecuciones de prediccion"
        ordering = ("-generated_at",)
        indexes = [
            models.Index(
                fields=("status", "-generated_at"), name="run_status_date_idx"
            )
        ]

    def __str__(self):
        return f"{self.service_name} - {self.model_version} ({self.base_year})"

    def clean(self):
        super().clean()
        if not isinstance(self.validation_metrics, dict):
            raise ValidationError(
                {"validation_metrics": "Las metricas deben ser un objeto JSON."}
            )

        if self.status != self.Status.PUBLISHED:
            return

        if self._state.adding:
            raise ValidationError(
                {"status": "Guarda primero la ejecucion como borrador."}
            )

        publication_errors = self.publication_errors()
        if publication_errors:
            raise ValidationError({"status": " ".join(publication_errors)})

    def publication_errors(self):
        errors = []
        if self.sources.count() < 3:
            errors.append("Se requieren al menos tres fuentes de datos.")
        if not self.sources.filter(institution__icontains="INEGI").exists():
            errors.append("Al menos una fuente debe pertenecer al INEGI.")

        forecasts = self.zone_forecasts.all()
        if not forecasts.exists():
            errors.append("La ejecucion debe contener predicciones.")
            return errors

        expected_horizons = {1, 3, 5}
        zone_ids = forecasts.values_list("zone_id", flat=True).distinct()
        incomplete_zones = []
        for zone_id in zone_ids.iterator():
            horizons = set(
                forecasts.filter(zone_id=zone_id).values_list(
                    "horizon_years", flat=True
                )
            )
            if horizons != expected_horizons:
                incomplete_zones.append(zone_id)

        if incomplete_zones:
            preview = ", ".join(incomplete_zones[:5])
            errors.append(
                f"Todas las zonas deben tener horizontes 1, 3 y 5. Revisar: {preview}."
            )
        return errors

    def save(self, *args, **kwargs):
        if self.status == self.Status.PUBLISHED and self.published_at is None:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)


class ZoneForecast(models.Model):
    class Horizon(models.IntegerChoices):
        ONE_YEAR = 1, "1 anio"
        THREE_YEARS = 3, "3 anios"
        FIVE_YEARS = 5, "5 anios"

    class TrendDirection(models.TextChoices):
        INCREASE = "increase", "Aumenta"
        STABLE = "stable", "Estable"
        DECREASE = "decrease", "Disminuye"

    run = models.ForeignKey(
        ForecastRun,
        verbose_name="Ejecucion",
        related_name="zone_forecasts",
        on_delete=models.CASCADE,
    )
    zone = models.ForeignKey(
        GeographicZone,
        verbose_name="Zona",
        related_name="forecasts",
        on_delete=models.CASCADE,
    )
    horizon_years = models.PositiveSmallIntegerField(
        "Horizonte", choices=Horizon.choices
    )
    baseline_value = models.DecimalField(
        "Valor base", max_digits=18, decimal_places=4
    )
    predicted_value = models.DecimalField(
        "Valor proyectado", max_digits=18, decimal_places=4
    )
    trend_direction = models.CharField(
        "Direccion",
        max_length=16,
        choices=TrendDirection.choices,
    )
    growth_probability = models.DecimalField(
        "Probabilidad de crecimiento",
        max_digits=6,
        decimal_places=5,
        validators=(MinValueValidator(0), MaxValueValidator(1)),
    )
    confidence_lower = models.DecimalField(
        "Limite inferior", max_digits=18, decimal_places=4
    )
    confidence_upper = models.DecimalField(
        "Limite superior", max_digits=18, decimal_places=4
    )
    opportunity_score = models.DecimalField(
        "Puntuacion de oportunidad",
        max_digits=5,
        decimal_places=2,
        validators=(MinValueValidator(0), MaxValueValidator(100)),
    )
    indicators = models.JSONField("Indicadores", default=dict, blank=True)
    drivers = models.JSONField("Factores principales", default=list, blank=True)
    summary = models.TextField("Resumen", blank=True)
    quality_flags = models.JSONField(
        "Advertencias de calidad", default=list, blank=True
    )
    created_at = models.DateTimeField("Creada", auto_now_add=True)
    updated_at = models.DateTimeField("Actualizada", auto_now=True)

    class Meta:
        verbose_name = "Prediccion por zona"
        verbose_name_plural = "Predicciones por zona"
        ordering = ("run", "-opportunity_score", "horizon_years")
        constraints = [
            models.UniqueConstraint(
                fields=("run", "zone", "horizon_years"),
                name="unique_forecast_per_run_zone_horizon",
            ),
            models.CheckConstraint(
                condition=Q(growth_probability__gte=0)
                & Q(growth_probability__lte=1),
                name="growth_probability_between_zero_and_one",
            ),
            models.CheckConstraint(
                condition=Q(opportunity_score__gte=0)
                & Q(opportunity_score__lte=100),
                name="opportunity_score_between_zero_and_hundred",
            ),
            models.CheckConstraint(
                condition=Q(confidence_lower__lte=F("predicted_value"))
                & Q(confidence_upper__gte=F("predicted_value"))
                & Q(confidence_lower__lte=F("confidence_upper")),
                name="forecast_inside_confidence_interval",
            ),
        ]
        indexes = [
            models.Index(
                fields=("run", "horizon_years", "-opportunity_score"),
                name="forecast_ranking_idx",
            ),
            models.Index(fields=("zone",), name="forecast_zone_idx"),
        ]

    def __str__(self):
        return f"{self.zone.name} - {self.horizon_years} anios"

    def clean(self):
        super().clean()
        errors = {}
        if self.confidence_lower > self.predicted_value:
            errors["confidence_lower"] = (
                "El limite inferior no puede superar la prediccion."
            )
        if self.confidence_upper < self.predicted_value:
            errors["confidence_upper"] = (
                "El limite superior no puede ser menor que la prediccion."
            )
        if not isinstance(self.indicators, dict):
            errors["indicators"] = "Los indicadores deben ser un objeto JSON."
        if not isinstance(self.drivers, list):
            errors["drivers"] = "Los factores deben ser una lista JSON."
        if not isinstance(self.quality_flags, list):
            errors["quality_flags"] = "Las advertencias deben ser una lista JSON."
        if errors:
            raise ValidationError(errors)

    @property
    def target_year(self):
        return self.run.base_year + self.horizon_years

    @property
    def absolute_change(self):
        return self.predicted_value - self.baseline_value

    @property
    def percentage_change(self):
        if self.baseline_value == 0:
            return None
        return (self.absolute_change / self.baseline_value) * Decimal("100")

    @property
    def growth_level(self):
        if self.growth_probability >= Decimal("0.70000"):
            return "high"
        if self.growth_probability >= Decimal("0.40000"):
            return "medium"
        return "low"

    @property
    def opportunity_level(self):
        if self.opportunity_score >= Decimal("70"):
            return "high"
        if self.opportunity_score >= Decimal("40"):
            return "medium"
        return "low"
