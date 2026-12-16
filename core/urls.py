"""
Enrutador de URLs principal del proyecto.
"""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

# Solo el usuario DEV (superusuario activo) puede acceder al Admin de Django
admin.site.has_permission = lambda request: bool(request.user.is_active and request.user.is_superuser)

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('gestion.urls')),
    path('', include(('gestion.urls', 'gestion'), namespace='gestion')),
]

# Servir archivos estáticos y media durante desarrollo
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0])

