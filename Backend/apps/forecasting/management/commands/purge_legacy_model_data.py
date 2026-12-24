from django.core.management.base import BaseCommand

from apps.forecasting.models import DataSource, ForecastRun, ZoneForecast


class Command(BaseCommand):
    help = (
        "Elimina datos legacy/demo de modelos Django. Conserva GeographicZone "
        "porque /api/zones/ sigue usando esas geometrías para el mapa."
    )

    def handle(self, *args, **options):
        forecasts_count = ZoneForecast.objects.count()
        runs_count = ForecastRun.objects.count()
        sources_count = DataSource.objects.count()

        ZoneForecast.objects.all().delete()
        ForecastRun.objects.all().delete()
        DataSource.objects.all().delete()

        self.stdout.write(
            self.style.SUCCESS(
                "Datos legacy eliminados: "
                f"{forecasts_count} predicciones, "
                f"{runs_count} ejecuciones y "
                f"{sources_count} fuentes. "
                "Las geometrías se conservaron."
            )
        )
