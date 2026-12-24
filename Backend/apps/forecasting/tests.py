from decimal import Decimal

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.test import TestCase

from .management.commands.ingest_geoestadistico_cdmx import simplify_closed_ring
from .models import DataSource, ForecastRun, GeographicZone, ZoneForecast


DEMO_GEOMETRY = {
    "type": "Polygon",
    "coordinates": [[[-99.2, 19.3], [-99.1, 19.3], [-99.1, 19.4], [-99.2, 19.3]]],
}


class GeometrySimplificationTests(TestCase):
    def test_removes_redundant_points_and_keeps_ring_closed(self):
        ring = [(0, 0), (5, 0.1), (10, 0), (10, 10), (0, 10), (0, 0)]

        simplified = simplify_closed_ring(ring, tolerance=0.2)

        self.assertEqual(simplified[0], simplified[-1])
        self.assertNotIn((5, 0.1), simplified)
        self.assertGreaterEqual(len(set(simplified[:-1])), 3)

    def test_preserves_significant_corners(self):
        ring = [(0, 0), (5, 3), (10, 0), (10, 10), (0, 10), (0, 0)]

        simplified = simplify_closed_ring(ring, tolerance=0.2)

        self.assertIn((5, 3), simplified)


class GeographicZoneTests(TestCase):
    def test_all_domain_models_are_available_in_admin(self):
        for model in (GeographicZone, DataSource, ForecastRun, ZoneForecast):
            self.assertIn(model, admin.site._registry)

    def test_ageb_requires_municipality(self):
        zone = GeographicZone(
            zone_id="ageb:test",
            official_code="TEST",
            zone_type=GeographicZone.ZoneType.AGEB,
            name="AGEB de prueba",
            geometry=DEMO_GEOMETRY,
        )

        with self.assertRaises(ValidationError):
            zone.full_clean()


class ZoneForecastTests(TestCase):
    def setUp(self):
        self.municipality = GeographicZone.objects.create(
            zone_id="municipality:test",
            official_code="MTEST",
            zone_type=GeographicZone.ZoneType.MUNICIPALITY,
            name="Municipio de prueba",
            geometry=DEMO_GEOMETRY,
        )
        self.zone = GeographicZone.objects.create(
            zone_id="ageb:test",
            official_code="ATEST",
            zone_type=GeographicZone.ZoneType.AGEB,
            name="AGEB de prueba",
            parent=self.municipality,
            geometry=DEMO_GEOMETRY,
        )
        self.run = ForecastRun.objects.create(
            service_name="Servicio de prueba",
            base_year=2026,
            model_name="Modelo de prueba",
            model_version="v1",
        )

    def test_frontend_derived_values(self):
        forecast = ZoneForecast(
            run=self.run,
            zone=self.zone,
            horizon_years=3,
            baseline_value=Decimal("100"),
            predicted_value=Decimal("120"),
            trend_direction=ZoneForecast.TrendDirection.INCREASE,
            growth_probability=Decimal("0.75"),
            confidence_lower=Decimal("110"),
            confidence_upper=Decimal("130"),
            opportunity_score=Decimal("82"),
        )
        forecast.full_clean()

        self.assertEqual(forecast.target_year, 2029)
        self.assertEqual(forecast.percentage_change, Decimal("20"))
        self.assertEqual(forecast.growth_level, "high")
        self.assertEqual(forecast.opportunity_level, "high")

    def test_prediction_must_be_inside_confidence_interval(self):
        forecast = ZoneForecast(
            run=self.run,
            zone=self.zone,
            horizon_years=1,
            baseline_value=Decimal("100"),
            predicted_value=Decimal("120"),
            trend_direction=ZoneForecast.TrendDirection.INCREASE,
            growth_probability=Decimal("0.75"),
            confidence_lower=Decimal("125"),
            confidence_upper=Decimal("130"),
            opportunity_score=Decimal("82"),
        )

        with self.assertRaises(ValidationError):
            forecast.full_clean()


class ApiEndpointTests(TestCase):
    def setUp(self):
        self.municipality = GeographicZone.objects.create(
            zone_id="municipality:api",
            official_code="MAPI",
            zone_type=GeographicZone.ZoneType.MUNICIPALITY,
            name="Municipio API",
            geometry=DEMO_GEOMETRY,
        )
        self.zone = GeographicZone.objects.create(
            zone_id="ageb:api",
            official_code="AAPI",
            zone_type=GeographicZone.ZoneType.AGEB,
            name="AGEB API",
            parent=self.municipality,
            geometry=DEMO_GEOMETRY,
        )
        self.source = DataSource.objects.create(
            institution="INEGI",
            name="Fuente API",
            edition="2026",
            geographic_level="AGEB",
        )
        self.run = ForecastRun.objects.create(
            service_name="Servicio API",
            base_year=2026,
            model_name="Modelo API",
            model_version="v1",
        )
        self.run.sources.add(self.source)
        ZoneForecast.objects.create(
            run=self.run,
            zone=self.zone,
            horizon_years=1,
            baseline_value=Decimal("100"),
            predicted_value=Decimal("115"),
            trend_direction=ZoneForecast.TrendDirection.INCREASE,
            growth_probability=Decimal("0.72000"),
            confidence_lower=Decimal("105"),
            confidence_upper=Decimal("125"),
            opportunity_score=Decimal("80"),
        )

    def test_api_index_lists_production_v1_endpoints(self):
        response = self.client.get("/api/")

        self.assertEqual(response.status_code, 200)
        endpoints = response.json()["endpoints"]
        self.assertIn("zones", endpoints)
        self.assertIn("v1_metadata", endpoints)
        self.assertIn("v1_alcaldias", endpoints)
        self.assertIn("v1_agebs", endpoints)
        self.assertNotIn("dashboard", endpoints)

    def test_legacy_dashboard_is_disabled(self):
        response = self.client.get("/api/dashboard/")
        payload = response.json()

        self.assertEqual(response.status_code, 410)
        self.assertIn("/api/v1/", payload["error"]["message"])
