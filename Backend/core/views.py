from django.http import JsonResponse
from django.urls import reverse


def root_index(request):
    return JsonResponse(
        {
            "message": "Backend Dataton activo. Usa /api/ para datos y /admin/ para administrar.",
            "admin_url": request.build_absolute_uri(reverse("admin:index")),
            "api_url": request.build_absolute_uri(reverse("forecasting:api_index")),
        }
    )
