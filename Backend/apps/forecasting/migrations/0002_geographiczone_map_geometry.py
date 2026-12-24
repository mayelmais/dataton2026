from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("forecasting", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="geographiczone",
            name="map_geometry",
            field=models.TextField(
                "Geometria GeoJSON para mapa",
                blank=True,
                help_text="Copia textual optimizada para servir poligonos grandes al frontend.",
            ),
        ),
    ]
