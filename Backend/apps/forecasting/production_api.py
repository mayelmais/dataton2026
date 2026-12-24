"""Vistas de solo lectura para el paquete congelado modelo_demanda_v1."""
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from .services import production_data


SERVICE_LABELS = {
    "RESIDENCIAL": "Atención residencial",
    "PERSONAL_ENFERMERIA": "Personal / enfermería",
    "DIA_COMUNITARIO": "Día / comunitario",
}


def error(message, status):
    return JsonResponse({"error": {"message": message}}, status=status)


def production_error(handler):
    def wrapped(request, *args, **kwargs):
        try:
            return handler(request, *args, **kwargs)
        except production_data.ProductionDataError as exc:
            return error(str(exc), 400)

    return wrapped


@require_GET
@production_error
def metadata(request):
    return JsonResponse(production_data.metadata())


@require_GET
@production_error
def municipalities(request):
    return JsonResponse({"alcaldias": production_data.municipalities()})


@require_GET
@production_error
def services(request):
    return JsonResponse(
        {
            "servicios": [
                {"id": service, "etiqueta": SERVICE_LABELS[service]}
                for service in ("RESIDENCIAL", "PERSONAL_ENFERMERIA", "DIA_COMUNITARIO")
            ]
        }
    )


@require_GET
@production_error
def municipality_detail(request, cve):
    year = production_data.validate_year(request.GET.get("year"))
    service = production_data.validate_service(request.GET.get("service"))
    records = production_data.municipality_detail(cve, year, service)
    if records is None:
        return error("La alcaldía solicitada no existe en producción.", 404)
    return JsonResponse({"cve_alcaldia": cve, "records": records})


@require_GET
@production_error
def municipality_summary(request):
    cve = request.GET.get("alcaldia")
    if not cve:
        return error("El parámetro alcaldia es obligatorio.", 400)
    year = production_data.validate_year(request.GET.get("year"), required=True)
    record = production_data.municipality_summary(cve, year)
    if record is None:
        return error("La alcaldía solicitada no existe en producción.", 404)
    return JsonResponse({"record": record})


@require_GET
@production_error
def agebs(request):
    cve = request.GET.get("alcaldia")
    if not cve:
        return error("El parámetro alcaldia es obligatorio.", 400)
    year = production_data.validate_year(request.GET.get("year"), required=True)
    service = production_data.validate_service(request.GET.get("service"))
    records = production_data.ageb_records(cve, year, service)
    if records is None:
        return error("La alcaldía solicitada no existe en producción.", 404)
    return JsonResponse({"cve_alcaldia": cve, "anio": year, "servicio": service, "records": records})


@require_GET
@production_error
def denue(request):
    cve = request.GET.get("alcaldia")
    records = production_data.denue_records(cve, request.GET.get("codigo_scian"))
    if records is None:
        return error("La alcaldía solicitada no existe en producción.", 404)
    return JsonResponse({"records": records})


@require_GET
@production_error
def tooltips(request):
    return JsonResponse(production_data.tooltips())
