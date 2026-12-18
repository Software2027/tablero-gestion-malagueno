"""
Middleware de control de inactividad de sesión (30 minutos por defecto).
"""

import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect


class InactividadSessionMiddleware:
    """
    Cierra la sesión del usuario automáticamente si supera `SESSION_INACTIVITY_TIMEOUT`
    segundos sin actividad y muestra un aviso en la pantalla de login.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path or ''
        if (
            request.user.is_authenticated
            and not path.startswith(getattr(settings, 'STATIC_URL', '/static/'))
            and not path.startswith(getattr(settings, 'MEDIA_URL', '/media/'))
        ):
            timeout = int(getattr(settings, 'SESSION_INACTIVITY_TIMEOUT', 1800))
            ahora = int(time.time())
            ultimo = request.session.get('_last_activity_ts')

            if ultimo is not None and (ahora - int(ultimo)) > timeout:
                logout(request)
                minutos = max(1, timeout // 60)
                messages.warning(
                    request,
                    f"Tu sesión se cerró automáticamente tras {minutos} minutos de inactividad. Ingresá nuevamente."
                )
                es_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
                if es_ajax:
                    return JsonResponse({'error': 'Sesión expirada por inactividad.'}, status=401)
                return redirect(getattr(settings, 'LOGIN_URL', 'login'))

            request.session['_last_activity_ts'] = ahora

        return self.get_response(request)
