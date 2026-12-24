from decimal import Decimal
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.forecasting.models import (
    DataSource,
    ForecastRun,
    GeographicZone,
    ZoneForecast,
)


RUN_ID = UUID("00000000-0000-4000-8000-000000000003")


class Command(BaseCommand):
    help = "RETIRADO: las predicciones demo AGEB ya no deben usarse."

    @transaction.atomic
    def handle(self, *args, **options):
        raise CommandError(
            "seed_ageb_forecasts fue retirado para evitar mezclar datos demo "
            "con producción. Usa exclusivamente /api/v1/ y "
            "Data/production/modelo_demanda_v1."
        )

        agebs = list(
            GeographicZone.objects.filter(
                zone_type=GeographicZone.ZoneType.AGEB,
                properties__import_source="inegi_mg_2025_cdmx",
            )
            .select_related("parent")
            .order_by("official_code")
        )

        if not agebs:
            raise CommandError(
                "No hay AGEB reales. Ejecuta primero ingest_geoestadistico_cdmx."
            )

        sources = list(
            DataSource.objects.filter(
                institution="INEGI",
                name__in=[
                    "Marco Geoestadistico",
                    "Censo de Población y Vivienda",
                    "Censo de Poblacion y Vivienda",
                    "DENUE servicios para adultos mayores",
                ],
            )
        )

        run, _ = ForecastRun.objects.update_or_create(
            run_id=RUN_ID,
            defaults={
                "service_key": "older-adult-services",
                "service_name": "Servicios para personas adultas mayores",
                "base_year": 2026,
                "metric_name": "Probabilidad de crecimiento del servicio",
                "metric_unit": "probabilidad",
                "model_name": "Modelo demostrativo AGEB",
                "model_version": "ageb-demo-v1",
                "confidence_level": Decimal("0.850"),
                "status": ForecastRun.Status.DRAFT,
                "validation_metrics": {
                    "description": "Métricas ficticias para validar la interfaz AGEB.",
                    "spatial_level": "AGEB",
                },
                "methodology": (
                    "Escenario sintético por AGEB. Usa variación territorial simple "
                    "para probar navegación, rangos e incertidumbre."
                ),
                "limitations": (
                    "Datos inventados con mayor incertidumbre territorial; deben "
                    "reemplazarse por el modelo final antes de interpretar resultados."
                ),
            },
        )
        run.sources.set(sources)

        horizons = {
            1: (Decimal("1.04"), Decimal("0.08")),
            3: (Decimal("1.13"), Decimal("0.14")),
            5: (Decimal("1.27"), Decimal("0.22")),
        }
        forecasts = []

        for index, zone in enumerate(agebs):
            baseline_value = Decimal(35 + (index % 46))
            base_probability = Decimal("0.28") + Decimal(index % 55) / Decimal("100")
            base_score = Decimal(25 + (index % 58))
            estimated_population = 450 + (index % 34) * 38

            for horizon, (factor, probability_bonus) in horizons.items():
                predicted = (baseline_value * factor).quantize(Decimal("0.0001"))
                margin = (predicted * Decimal("0.220")).quantize(Decimal("0.0001"))
                probability = min(
                    base_probability + probability_bonus,
                    Decimal("0.93000"),
                ).quantize(Decimal("0.00001"))
                score = min(base_score + Decimal(horizon * 2), Decimal("100"))

                forecasts.append(
                    ZoneForecast(
                        run=run,
                        zone=zone,
                        horizon_years=horizon,
                        baseline_value=baseline_value,
                        predicted_value=predicted,
                        trend_direction=ZoneForecast.TrendDirection.INCREASE,
                        growth_probability=probability,
                        confidence_lower=predicted - margin,
                        confidence_upper=predicted + margin,
                        opportunity_score=score,
                        indicators={
                            "estimated_population_65_plus": {
                                "label": "Población mayor estimada",
                                "value": estimated_population,
                                "unit": "personas aprox.",
                            },
                            "territorial_precision": {
                                "label": "Precisión territorial",
                                "value": "Rango amplio",
                                "unit": "",
                            },
                        },
                        drivers=[
                            {
                                "key": "ageb_context",
                                "label": "Contexto local dentro de la alcaldía",
                                "direction": "neutral",
                                "contribution": 0.35,
                            }
                        ],
                        summary=(
                            "Escenario demo: estimación aproximada de crecimiento "
                            f"del servicio en esta AGEB a {horizon} años."
                        ),
                        quality_flags=["demo_data", "wide_interval"],
                    )
                )

        ZoneForecast.objects.filter(run=run, zone__in=agebs).delete()
        ZoneForecast.objects.bulk_create(forecasts, batch_size=500)
        ForecastRun.objects.filter(run_id=run.run_id).update(
            status=ForecastRun.Status.PUBLISHED
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Predicciones demo AGEB listas: {len(forecasts)} filas para "
                f"{len(agebs)} AGEB."
            )
        )
