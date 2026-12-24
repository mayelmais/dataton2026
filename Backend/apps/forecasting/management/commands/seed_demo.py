from decimal import Decimal
import json
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.forecasting.models import (
    DataSource,
    ForecastRun,
    GeographicZone,
    ZoneForecast,
)


def polygon(west, south, east, north):
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [west, south],
                [east, south],
                [east, north],
                [west, north],
                [west, south],
            ]
        ],
    }


class Command(BaseCommand):
    help = "RETIRADO: los datos demo ya no deben usarse en el producto."

    @transaction.atomic
    def handle(self, *args, **options):
        raise CommandError(
            "seed_demo fue retirado para evitar mezclar datos demo con producción. "
            "Usa exclusivamente /api/v1/ y Data/production/modelo_demanda_v1."
        )

        municipality, _ = GeographicZone.objects.update_or_create(
            zone_id="municipality:demo-09003",
            defaults={
                "official_code": "09003-DEMO",
                "zone_type": GeographicZone.ZoneType.MUNICIPALITY,
                "name": "Coyoacan (geometria demo)",
                "parent": None,
                "geometry": polygon(-99.21, 19.29, -99.10, 19.36),
                "map_geometry": json.dumps(polygon(-99.21, 19.29, -99.10, 19.36)),
                "properties": {"is_demo": True},
            },
        )
        municipality.full_clean()
        municipality.save()

        zone_specs = [
            (
                "ageb:demo-001",
                "DEMO001",
                "AGEB demo 001",
                polygon(-99.20, 19.30, -99.17, 19.33),
                100,
                78,
                2800,
                6,
            ),
            (
                "ageb:demo-002",
                "DEMO002",
                "AGEB demo 002",
                polygon(-99.16, 19.30, -99.13, 19.33),
                100,
                64,
                2100,
                11,
            ),
            (
                "ageb:demo-003",
                "DEMO003",
                "AGEB demo 003",
                polygon(-99.15, 19.33, -99.12, 19.35),
                100,
                46,
                1600,
                15,
            ),
        ]

        zones = []
        for zone_id, code, name, geometry, *_ in zone_specs:
            zone, _ = GeographicZone.objects.update_or_create(
                zone_id=zone_id,
                defaults={
                    "official_code": code,
                    "zone_type": GeographicZone.ZoneType.AGEB,
                    "name": name,
                    "parent": municipality,
                    "geometry": geometry,
                    "map_geometry": json.dumps(geometry),
                    "properties": {"is_demo": True},
                },
            )
            zone.full_clean()
            zone.save()
            zones.append(zone)

        source_specs = [
            {
                "institution": "INEGI",
                "name": "Directorio Estadistico Nacional de Unidades Economicas",
                "edition": "2019, 2022, 2024 y 2026",
                "temporal_start_year": 2019,
                "temporal_end_year": 2026,
                "geographic_coverage": "Ciudad de Mexico",
                "geographic_level": "Establecimiento",
            },
            {
                "institution": "INEGI",
                "name": "Censo de Poblacion y Vivienda",
                "edition": "2020",
                "temporal_start_year": 2020,
                "temporal_end_year": 2020,
                "geographic_coverage": "Ciudad de Mexico",
                "geographic_level": "AGEB y manzana",
            },
            {
                "institution": "CONAPO",
                "name": "Proyecciones de poblacion",
                "edition": "Serie demostrativa",
                "temporal_start_year": 2020,
                "temporal_end_year": 2031,
                "geographic_coverage": "Ciudad de Mexico",
                "geographic_level": "Municipio",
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
            source.full_clean()
            source.save()
            sources.append(source)

        run, _ = ForecastRun.objects.update_or_create(
            run_id=UUID("00000000-0000-4000-8000-000000000001"),
            defaults={
                "service_key": "older-adult-services",
                "service_name": "Servicios para personas adultas mayores",
                "base_year": 2026,
                "metric_name": "Indice de demanda",
                "metric_unit": "puntos",
                "model_name": "Modelo demostrativo",
                "model_version": "demo-v1",
                "confidence_level": Decimal("0.950"),
                "status": ForecastRun.Status.DRAFT,
                "validation_metrics": {
                    "mae": 7.4,
                    "description": "Valor ficticio para construir la interfaz",
                },
                "methodology": "Datos simulados para desarrollar el MVP.",
                "limitations": "No usar estos resultados para tomar decisiones reales.",
            },
        )
        run.sources.set(sources)

        horizons = {
            1: (Decimal("1.05"), Decimal("0.62000"), Decimal("0")),
            3: (Decimal("1.15"), Decimal("0.76000"), Decimal("4")),
            5: (Decimal("1.28"), Decimal("0.84000"), Decimal("8")),
        }

        all_zone_specs = [
            (municipality, 100, 69, 6500, 32),
            *[
                (zone, baseline, score, population, services)
                for zone, (*_, baseline, score, population, services) in zip(
                    zones, zone_specs
                )
            ],
        ]

        real_municipalities = GeographicZone.objects.filter(
            zone_type=GeographicZone.ZoneType.MUNICIPALITY,
            properties__import_source="inegi_mg_2025_cdmx",
        ).order_by("official_code")

        for index, zone in enumerate(real_municipalities):
            baseline = 82 + index * 3
            score = 42 + (index * 7) % 43
            population = 18000 + index * 2600
            services = 18 + (index * 5) % 31
            all_zone_specs.append((zone, baseline, score, population, services))

        for zone, baseline, base_score, population, services in all_zone_specs:
            baseline_value = Decimal(str(baseline))
            for horizon, (factor, probability, score_bonus) in horizons.items():
                predicted = (baseline_value * factor).quantize(Decimal("0.0001"))
                margin = (predicted * Decimal("0.08")).quantize(Decimal("0.0001"))
                forecast, _ = ZoneForecast.objects.update_or_create(
                    run=run,
                    zone=zone,
                    horizon_years=horizon,
                    defaults={
                        "baseline_value": baseline_value,
                        "predicted_value": predicted,
                        "trend_direction": ZoneForecast.TrendDirection.INCREASE,
                        "growth_probability": probability,
                        "confidence_lower": predicted - margin,
                        "confidence_upper": predicted + margin,
                        "opportunity_score": Decimal(str(base_score)) + score_bonus,
                        "indicators": {
                            "population_65_plus": {
                                "label": "Poblacion de 65 anios y mas",
                                "value": population,
                                "unit": "personas",
                            },
                            "existing_services": {
                                "label": "Servicios existentes",
                                "value": services,
                                "unit": "establecimientos",
                            },
                        },
                        "drivers": [
                            {
                                "key": "population_65_plus",
                                "label": "Crecimiento de la poblacion mayor",
                                "direction": "positive",
                                "contribution": 0.42,
                            },
                            {
                                "key": "existing_services",
                                "label": "Oferta de servicios existente",
                                "direction": "negative",
                                "contribution": 0.28,
                            },
                        ],
                        "summary": (
                            "Resultado ficticio: se espera un aumento de la demanda "
                            f"a {horizon} anios."
                        ),
                        "quality_flags": ["demo_data"],
                    },
                )
                forecast.full_clean()
                forecast.save()

        run.status = ForecastRun.Status.PUBLISHED
        run.full_clean()
        run.save()

        self.stdout.write(
            self.style.SUCCESS(
                "Datos demo listos: 4 zonas, 3 fuentes, 1 ejecucion y 12 predicciones."
            )
        )
