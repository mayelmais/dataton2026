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


RUN_ID = UUID("00000000-0000-4000-8000-000000000002")


class Command(BaseCommand):
    help = "RETIRADO: las predicciones demo municipales ya no deben usarse."

    @transaction.atomic
    def handle(self, *args, **options):
        raise CommandError(
            "seed_municipality_forecasts fue retirado para evitar mezclar datos "
            "demo con producción. Usa exclusivamente /api/v1/ y "
            "Data/production/modelo_demanda_v1."
        )

        municipalities = list(
            GeographicZone.objects.filter(
                zone_type=GeographicZone.ZoneType.MUNICIPALITY,
                properties__import_source="inegi_mg_2025_cdmx",
            ).order_by("official_code")
        )

        if not municipalities:
            raise CommandError(
                "No hay alcaldias reales. Ejecuta primero ingest_geoestadistico_cdmx."
            )

        source_specs = [
            {
                "institution": "INEGI",
                "name": "Marco Geoestadistico",
                "edition": "2025 Ciudad de Mexico",
                "temporal_start_year": 2025,
                "temporal_end_year": 2025,
                "geographic_coverage": "Ciudad de Mexico",
                "geographic_level": "Alcaldia y AGEB",
                "reference_url": "https://www.inegi.org.mx/",
            },
            {
                "institution": "INEGI",
                "name": "Censo de Población y Vivienda",
                "edition": "2020",
                "temporal_start_year": 2020,
                "temporal_end_year": 2020,
                "geographic_coverage": "Ciudad de Mexico",
                "geographic_level": "AGEB",
            },
            {
                "institution": "INEGI",
                "name": "DENUE servicios para adultos mayores",
                "edition": "Demo 2019-2026",
                "temporal_start_year": 2019,
                "temporal_end_year": 2026,
                "geographic_coverage": "Ciudad de Mexico",
                "geographic_level": "Establecimiento",
            },
        ]
        sources = []
        for spec in source_specs:
            source, _ = DataSource.objects.update_or_create(
                institution=spec["institution"],
                name=spec["name"],
                edition=spec["edition"],
                defaults=spec,
            )
            sources.append(source)

        run, _ = ForecastRun.objects.update_or_create(
            run_id=RUN_ID,
            defaults={
                "service_key": "older-adult-services",
                "service_name": "Servicios para personas adultas mayores",
                "base_year": 2026,
                "metric_name": "Indice de oportunidad territorial",
                "metric_unit": "puntos",
                "model_name": "Modelo demostrativo municipal",
                "model_version": "municipal-demo-v1",
                "confidence_level": Decimal("0.950"),
                "status": ForecastRun.Status.DRAFT,
                "validation_metrics": {
                    "mae": 6.8,
                    "r2": 0.71,
                    "description": "Metricas ficticias para probar la interfaz.",
                },
                "methodology": (
                    "Escenario sintetico para visualizar predicciones por alcaldia "
                    "mientras se integra el modelo final."
                ),
                "limitations": (
                    "Datos inventados; no deben usarse para decisiones reales."
                ),
            },
        )
        run.sources.set(sources)

        horizons = {
            1: (Decimal("1.06"), Decimal("0.57000"), Decimal("2")),
            3: (Decimal("1.18"), Decimal("0.71000"), Decimal("7")),
            5: (Decimal("1.34"), Decimal("0.82000"), Decimal("12")),
        }
        forecasts = []

        for index, zone in enumerate(municipalities):
            baseline_value = Decimal(78 + index * 4)
            base_score = Decimal(38 + (index * 9) % 48)
            population_65_plus = 21000 + index * 3400
            existing_services = 14 + (index * 6) % 37
            dependency_index = Decimal("31.5") + Decimal(index) * Decimal("1.7")

            for horizon, (factor, probability, score_bonus) in horizons.items():
                predicted = (baseline_value * factor).quantize(Decimal("0.0001"))
                margin = (predicted * Decimal("0.095")).quantize(Decimal("0.0001"))
                score = min(base_score + score_bonus, Decimal("100"))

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
                            "population_65_plus": {
                                "label": "Población de 65 años y más",
                                "value": population_65_plus,
                                "unit": "personas",
                            },
                            "existing_services": {
                                "label": "Servicios existentes",
                                "value": existing_services,
                                "unit": "establecimientos",
                            },
                            "dependency_index": {
                                "label": "Índice de dependencia estimado",
                                "value": float(dependency_index),
                                "unit": "puntos",
                            },
                        },
                        drivers=[
                            {
                                "key": "population_65_plus",
                                "label": "Concentración de personas mayores",
                                "direction": "positive",
                                "contribution": 0.46,
                            },
                            {
                                "key": "existing_services",
                                "label": "Oferta territorial existente",
                                "direction": "negative",
                                "contribution": 0.24,
                            },
                            {
                                "key": "dependency_index",
                                "label": "Presión demográfica",
                                "direction": "positive",
                                "contribution": 0.18,
                            },
                        ],
                        summary=(
                            "Escenario demo: la alcaldia muestra aumento esperado "
                            f"en la demanda a {horizon} anios."
                        ),
                        quality_flags=["demo_data"],
                    )
                )

        ZoneForecast.objects.filter(run=run, zone__in=municipalities).delete()
        ZoneForecast.objects.bulk_create(forecasts, batch_size=100)
        ForecastRun.objects.filter(run_id=run.run_id).update(
            status=ForecastRun.Status.PUBLISHED
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Predicciones demo listas: {len(forecasts)} filas para "
                f"{len(municipalities)} alcaldias."
            )
        )
