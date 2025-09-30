from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from device.views import devices_list, dashboard

from django.views.generic import TemplateView

urlpatterns = [
    path('admin/', admin.site.urls),
    path('dispositivos/', devices_list, name="listar_dispositivos"),
    # …… los otros path

    path("", dashboard, name="dashboard"),
    path("", include("accounts.urls")),  # login, logout
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
