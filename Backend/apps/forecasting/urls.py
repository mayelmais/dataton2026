from django.urls import path

from . import api, production_api

app_name = "forecasting"

urlpatterns = [
    path("", api.api_index, name="api_index"),
    path("v1/metadata/", production_api.metadata, name="v1_metadata"),
    path("v1/alcaldias/", production_api.municipalities, name="v1_alcaldias"),
    path("v1/alcaldias/<str:cve>/", production_api.municipality_detail, name="v1_alcaldia_detail"),
    path("v1/servicios/", production_api.services, name="v1_servicios"),
    path("v1/resumen/", production_api.municipality_summary, name="v1_resumen"),
    path("v1/agebs/", production_api.agebs, name="v1_agebs"),
    path("v1/denue/", production_api.denue, name="v1_denue"),
    path("v1/tooltips/", production_api.tooltips, name="v1_tooltips"),
    path("zones/", api.zones, name="zones"),
    path("sources/", api.sources, name="sources"),
    path("runs/", api.runs, name="runs"),
    path("forecasts/", api.forecasts, name="forecasts"),
    path("dashboard/", api.dashboard, name="dashboard"),
]
