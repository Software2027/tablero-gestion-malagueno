"""
Módulo de Utilidades y Reglas de Negocio - Tablero de Gestión Municipal Malagueño 4.0.
Centraliza algoritmos de cálculo de salud operativa (semáforo), métricas financieras
y agregaciones territoriales.
"""

from datetime import date, timedelta
from decimal import Decimal
from functools import wraps
from typing import Dict, Any, List, Optional
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.models import User
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.db.models import Sum, Count, Q
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from .models import Tarea, Area, Direccion, Barrio, Proyecto, PerfilUsuario, EventoAgenda, Notificacion


# ==============================================================================
# 1. MOTOR DEL SEMÁFORO DE SALUD OPERATIVA
# ==============================================================================
SEMAFORO_ROJO = 'ROJO'        # Crítico: al menos 1 tarea vencida
SEMAFORO_AMARILLO = 'AMARILLO'  # Atención: tareas bloqueadas o vencimiento en <= 7 días
SEMAFORO_VERDE = 'VERDE'      # Saludable: al día
SEMAFORO_GRIS = 'GRIS'        # Sin tareas asignadas

COLOR_SEMAFORO_HEX = {
    SEMAFORO_ROJO: '#dc2626',
    SEMAFORO_AMARILLO: '#d97706',
    SEMAFORO_VERDE: '#338c33',
    SEMAFORO_GRIS: '#9ca3af',
}

COLOR_SEMAFORO_BG = {
    SEMAFORO_ROJO: '#fee2e2',
    SEMAFORO_AMARILLO: '#fef3c7',
    SEMAFORO_VERDE: '#eaf4ea',
    SEMAFORO_GRIS: '#f1f5f9',
}


def calcular_semaforo_area(area: Optional[Area] = None, tareas_qs=None) -> Dict[str, Any]:
    """
    Evalúa la salud operativa de una Secretaría o de un QuerySet de tareas filtrado.
    Reglas:
    - Rojo: Tiene al menos una tarea vencida (fecha_limite < hoy y estado != FINALIZADA).
    - Amarillo: Sin vencidas, pero con tareas BLOQUEADA o que vencen en <= 7 días.
    - Verde: Tareas activas en curso normal o finalizadas sin alertas.
    - Gris: 0 tareas registradas.
    """
    hoy = date.today()
    limite_alerta = hoy + timedelta(days=7)

    if tareas_qs is not None:
        tareas = tareas_qs.filter(archivado=False)
    else:
        tareas = Tarea.objects.filter(area_principal=area, archivado=False)
    total_tareas = tareas.count()

    if total_tareas == 0:
        return {
            'estado': SEMAFORO_GRIS,
            'color_hex': COLOR_SEMAFORO_HEX[SEMAFORO_GRIS],
            'color_bg': COLOR_SEMAFORO_BG[SEMAFORO_GRIS],
            'mensaje': 'Sin intervenciones asignadas',
            'total_tareas': 0,
            'vencidas': 0,
            'bloqueadas': 0,
            'por_vencer': 0,
            'finalizadas': 0,
            'porcentaje_cumplimiento': 0.0,
        }

    # 1. ¿Tiene al menos una tarea VENCIDA?
    vencidas = tareas.filter(
        fecha_limite__lt=hoy
    ).exclude(
        estado=Tarea.ESTADO_FINALIZADA
    ).count()

    if vencidas > 0:
        estado = SEMAFORO_ROJO
        mensaje = f'Crítico: {vencidas} tarea(s) vencida(s)'
    else:
        # 2. ¿Tiene tareas BLOQUEADAS o que vencen en los próximos 7 días?
        bloqueadas = tareas.filter(estado=Tarea.ESTADO_BLOQUEADA).count()
        por_vencer = tareas.filter(
            fecha_limite__gte=hoy,
            fecha_limite__lte=limite_alerta
        ).exclude(
            estado=Tarea.ESTADO_FINALIZADA
        ).count()

        if bloqueadas > 0 or por_vencer > 0:
            estado = SEMAFORO_AMARILLO
            detalles = []
            if bloqueadas > 0:
                detalles.append(f"{bloqueadas} bloqueada(s)")
            if por_vencer > 0:
                detalles.append(f"{por_vencer} por vencer en 7 días")
            mensaje = f"Atención: {', '.join(detalles)}"
        else:
            estado = SEMAFORO_VERDE
            mensaje = 'Al día: Ejecución en cronograma'

    finalizadas = tareas.filter(estado=Tarea.ESTADO_FINALIZADA).count()
    porcentaje_cumplimiento = round((finalizadas / total_tareas) * 100, 1) if total_tareas > 0 else 0.0

    return {
        'estado': estado,
        'color_hex': COLOR_SEMAFORO_HEX[estado],
        'color_bg': COLOR_SEMAFORO_BG[estado],
        'mensaje': mensaje,
        'total_tareas': total_tareas,
        'vencidas': vencidas,
        'bloqueadas': tareas.filter(estado=Tarea.ESTADO_BLOQUEADA).count(),
        'por_vencer': tareas.filter(
            fecha_limite__gte=hoy,
            fecha_limite__lte=limite_alerta
        ).exclude(estado=Tarea.ESTADO_FINALIZADA).count(),
        'finalizadas': finalizadas,
        'porcentaje_cumplimiento': porcentaje_cumplimiento,
    }


# ==============================================================================
# 2. CONSOLIDACIÓN FINANCIERA INSTITUCIONAL
# ==============================================================================
def consolidar_metricas_financieras(queryset=None) -> Dict[str, Any]:
    """
    Calcula los totales financieros consolidados para un conjunto de tareas o todo el municipio.
    MCA = Adjudicado + Redeterminaciones + Ampliaciones
    Devengado Pendiente = max(0, Devengado - Pagado)
    Avance Financiero % = (Pagado / MCA) * 100
    """
    if queryset is None:
        queryset = Tarea.objects.filter(archivado=False)

    agregaciones = queryset.aggregate(
        total_presupuesto_oficial=Sum('presupuesto_oficial'),
        total_adjudicado=Sum('monto_adjudicado'),
        total_redeterminaciones=Sum('redeterminaciones'),
        total_ampliaciones=Sum('ampliaciones'),
        total_devengado=Sum('monto_devengado'),
        total_pagado=Sum('monto_pagado'),
        total_en_tramite=Sum('pagos_en_tramite'),
    )

    oficial = agregaciones['total_presupuesto_oficial'] or Decimal('0.00')
    adjudicado = agregaciones['total_adjudicado'] or Decimal('0.00')
    redet = agregaciones['total_redeterminaciones'] or Decimal('0.00')
    ampl = agregaciones['total_ampliaciones'] or Decimal('0.00')
    devengado = agregaciones['total_devengado'] or Decimal('0.00')
    pagado = agregaciones['total_pagado'] or Decimal('0.00')
    en_tramite = agregaciones['total_en_tramite'] or Decimal('0.00')

    mca = adjudicado + redet + ampl
    pendiente_pago = max(Decimal('0.00'), devengado - pagado)
    saldo_por_ejecutar = max(Decimal('0.00'), mca - pagado)

    if mca > Decimal('0.00'):
        porcentaje_ejecutado = round(min((pagado / mca) * Decimal('100.00'), Decimal('100.00')), 2)
    else:
        porcentaje_ejecutado = Decimal('0.00')

    return {
        'presupuesto_oficial': oficial,
        'monto_adjudicado': adjudicado,
        'redeterminaciones': redet,
        'ampliaciones': ampl,
        'monto_contractual_actualizado': mca,
        'monto_devengado': devengado,
        'monto_pagado': pagado,
        'pagos_en_tramite': en_tramite,
        'devengado_pendiente_pago': pendiente_pago,
        'saldo_por_ejecutar': saldo_por_ejecutar,
        'porcentaje_ejecucion_financiera': porcentaje_ejecutado,
    }


# ==============================================================================
# 3. CONSOLIDACIÓN DE KPIS DEL DASHBOARD
# ==============================================================================
def obtener_kpis_dashboard(usuario=None) -> Dict[str, Any]:
    """
    Obtiene los indicadores ejecutivos principales:
    - Total de tareas activas
    - En Ejecución
    - Vencidas
    - Para Validar
    - Bloqueadas
    - Finalizadas
    """
    hoy = date.today()
    qs = queryset_tareas_visibles(usuario) if usuario else Tarea.objects.filter(archivado=False)

    total = qs.count()
    en_ejecucion = qs.filter(estado=Tarea.ESTADO_EN_EJECUCION).count()
    para_validar = qs.filter(estado=Tarea.ESTADO_PARA_VALIDAR).count()
    bloqueadas = qs.filter(estado=Tarea.ESTADO_BLOQUEADA).count()
    finalizadas = qs.filter(estado=Tarea.ESTADO_FINALIZADA).count()
    pendientes = qs.filter(estado=Tarea.ESTADO_PENDIENTE).count()

    vencidas = qs.filter(
        fecha_limite__lt=hoy
    ).exclude(
        estado=Tarea.ESTADO_FINALIZADA
    ).count()

    finanzas = consolidar_metricas_financieras(qs)

    return {
        'total': total,
        'en_ejecucion': en_ejecucion,
        'para_validar': para_validar,
        'bloqueadas': bloqueadas,
        'finalizadas': finalizadas,
        'pendientes': pendientes,
        'vencidas': vencidas,
        'finanzas': finanzas,
    }


# ==============================================================================
# 4. IMPACTO TERRITORIAL POR BARRIO
# ==============================================================================
def consolidar_impacto_barrial(tareas_qs=None) -> List[Dict[str, Any]]:
    """
    Agrupa la inversión y beneficiarios por barrio principal sobre `tareas_qs` (o todo el municipio si es None).
    Cumple con la regla de negocio: el Barrio Principal absorbe el 100% de la inversión
    para evitar duplicaciones presupuestarias.
    """
    barrios = Barrio.objects.all()
    base_qs = (tareas_qs if tareas_qs is not None else Tarea.objects.all()).filter(archivado=False)
    resultado = []

    for b in barrios:
        tareas_principales = base_qs.filter(barrio_principal=b)
        inversion = Decimal('0.00')
        beneficiarios_totales = 0

        for t in tareas_principales:
            inversion += t.monto_contractual_actualizado
            beneficiarios_totales += t.beneficiarios_calculados

        # Tareas adicionales donde el barrio interviene pero sin sumar monto
        tareas_adicionales_count = base_qs.filter(barrios_adicionales=b).count()

        resultado.append({
            'barrio': b,
            'total_inversion': inversion,
            'beneficiarios_estimados': beneficiarios_totales,
            'tareas_principales_count': tareas_principales.count(),
            'tareas_adicionales_count': tareas_adicionales_count,
            'total_intervenciones': tareas_principales.count() + tareas_adicionales_count,
        })

    # Ordenar por mayor inversión
    resultado.sort(key=lambda x: x['total_inversion'], reverse=True)
    return resultado


# ==============================================================================
# 5. CAPA DE PERMISOS RBAC (FUENTE DE VERDAD)
# ==============================================================================
def es_dev(user) -> bool:
    """Devuelve True exclusivamente si el usuario autenticado es superusuario (DEV)."""
    return bool(user and user.is_authenticated and user.is_superuser)


def get_rol(user) -> Optional[str]:
    """
    Retorna el rol efectivo del usuario autenticado o None si no tiene perfil activo.
    DEV se detecta automáticamente por `user.is_superuser=True`.
    """
    if not user or not user.is_authenticated or not user.is_active:
        return None
    if user.is_superuser:
        return PerfilUsuario.Rol.DEV
    perfil = getattr(user, 'perfil', None)
    if perfil is None or not perfil.activo:
        return None
    return perfil.rol


def _get_secretaria_usuario(user) -> Optional[Area]:
    """Obtiene la Secretaría asignada al usuario (prioriza `secretaria`, fallback a `area` legacy)."""
    perfil = getattr(user, 'perfil', None)
    if not perfil:
        return None
    return perfil.secretaria or perfil.area


def _get_direccion_usuario(user) -> Optional[Direccion]:
    """Obtiene la Dirección o Subdirección asignada al usuario."""
    perfil = getattr(user, 'perfil', None)
    if not perfil:
        return None
    return perfil.direccion


def _get_direccion_ids_usuario(user):
    """
    Devuelve la lista de IDs de dependencias visibles para el usuario:
    - DIRECCION: su dirección y todas las subdirecciones hijas (herencia jerárquica).
    - SUBDIRECCION: únicamente su propia subdirección.
    """
    dir_u = _get_direccion_usuario(user)
    if not dir_u:
        return []
    rol = get_rol(user)
    if rol == PerfilUsuario.Rol.DIRECCION and hasattr(dir_u, 'obtener_ids_jerarquia'):
        return dir_u.obtener_ids_jerarquia()
    return [dir_u.pk]


def dependencias_permitidas_para_usuario(user, incluir_propia: bool = True):
    """
    Devuelve el QuerySet de Direccion/Subdirección que el usuario puede asignar o invitar:
    - DEV, INTENDENCIA, ASESORIA: todas las dependencias activas (pueden mezclar Secretarías).
    - SECRETARIA: solo las Direcciones/Subdirecciones de su propia Secretaría.
    - DIRECCION: si `incluir_propia=True`, su Dirección + Subdirecciones hijas;
                 si `incluir_propia=False`, únicamente sus Subdirecciones hijas a cargo.
    - SUBDIRECCION: únicamente su propia Subdirección.
    """
    qs = Direccion.objects.filter(activo=True).select_related('area', 'padre').order_by('area__nombre', 'orden', 'nombre')
    rol = get_rol(user)
    if rol in (PerfilUsuario.Rol.DEV, PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA):
        return qs
    if rol == PerfilUsuario.Rol.SECRETARIA:
        sec = _get_secretaria_usuario(user)
        return qs.filter(area=sec) if sec else qs.none()
    if rol == PerfilUsuario.Rol.DIRECCION:
        dir_ids = _get_direccion_ids_usuario(user)
        if not incluir_propia:
            dir_u = _get_direccion_usuario(user)
            if dir_u:
                dir_ids = [did for did in dir_ids if did != dir_u.pk]
        return qs.filter(pk__in=dir_ids) if dir_ids else qs.none()
    if rol == PerfilUsuario.Rol.SUBDIRECCION:
        dir_ids = _get_direccion_ids_usuario(user)
        return qs.filter(pk__in=dir_ids) if dir_ids else qs.none()
    return qs.none()


def queryset_proyectos_visibles(user):
    """
    Devuelve el QuerySet de Proyectos visibles según el rol del usuario.
    """
    qs = Proyecto.objects.all()
    rol = get_rol(user)
    if rol is None:
        return qs.none()

    if rol in (PerfilUsuario.Rol.DEV, PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA):
        return qs

    if rol == PerfilUsuario.Rol.SECRETARIA:
        sec = _get_secretaria_usuario(user)
        if not sec:
            return qs.none()
        return qs.filter(
            Q(secretaria_responsable=sec)
            | Q(direcciones_intervinientes__area=sec)
            | Q(
                tareas__archivado=False,
                tareas__areas_intervinientes=sec,
            )
            | Q(
                tareas__archivado=False,
                tareas__direcciones_invitadas__area=sec,
            )
        ).distinct()

    if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
        dir_ids = _get_direccion_ids_usuario(user)
        if not dir_ids:
            return qs.none()
        return qs.filter(
            Q(direcciones_intervinientes__in=dir_ids)
            | Q(creado_por=user)
            | Q(tareas__archivado=False, tareas__direccion_id__in=dir_ids)
            | Q(
                tareas__archivado=False,
                tareas__direcciones_invitadas__in=dir_ids,
            )
        ).distinct()

    if rol == PerfilUsuario.Rol.PUBLICO:
        return qs.filter(estado=Proyecto.Estado.FINALIZADO)

    return qs.none()


def queryset_tareas_visibles(user):
    """
    Devuelve el QuerySet de Tareas visibles (no archivadas) según el rol del usuario.
    """
    qs = Tarea.objects.filter(archivado=False)
    rol = get_rol(user)
    if rol is None:
        return qs.none()

    if rol in (PerfilUsuario.Rol.DEV, PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA):
        return qs

    if rol == PerfilUsuario.Rol.SECRETARIA:
        sec = _get_secretaria_usuario(user)
        if not sec:
            return qs.none()
        return qs.filter(
            Q(area_principal=sec)
            | Q(proyecto__secretaria_responsable=sec)
            | Q(proyecto__direcciones_intervinientes__area=sec)
            | Q(direccion__area=sec)
            | Q(areas_intervinientes=sec)
            | Q(direcciones_invitadas__area=sec)
        ).distinct()

    if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
        dir_ids = _get_direccion_ids_usuario(user)
        if not dir_ids:
            return qs.none()
        return qs.filter(
            Q(direccion_id__in=dir_ids)
            | Q(direcciones_invitadas__in=dir_ids)
        ).distinct()

    if rol == PerfilUsuario.Rol.PUBLICO:
        return qs.filter(estado=Tarea.ESTADO_FINALIZADA)

    return qs.none()


def queryset_tareas_propias(user):
    """Bandeja 'Mi Bandeja': tareas asignadas directamente a la dependencia titular del usuario."""
    qs = queryset_tareas_visibles(user)
    rol = get_rol(user)
    if rol == PerfilUsuario.Rol.SECRETARIA:
        sec = _get_secretaria_usuario(user)
        return qs.filter(area_principal=sec, direccion__isnull=True).distinct() if sec else qs.none()
    if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
        dir_u = _get_direccion_usuario(user)
        return qs.filter(direccion_id=dir_u.pk).distinct() if dir_u else qs.none()
    return qs


def queryset_tareas_supervision(user):
    """Bandeja 'Supervisión': tareas de las áreas subordinadas a cargo (Direcciones/Subdirecciones)."""
    qs = queryset_tareas_visibles(user)
    rol = get_rol(user)
    if rol == PerfilUsuario.Rol.SECRETARIA:
        sec = _get_secretaria_usuario(user)
        if not sec:
            return qs.none()
        return qs.filter(
            Q(area_principal=sec, direccion__isnull=False)
            | Q(direccion__area=sec)
            | Q(direcciones_invitadas__area=sec)
        ).distinct()
    if rol == PerfilUsuario.Rol.DIRECCION:
        dir_u = _get_direccion_usuario(user)
        if not dir_u:
            return qs.none()
        return qs.filter(Q(direccion__padre=dir_u) | Q(direcciones_invitadas__padre=dir_u)).distinct()
    return qs.none()


def tiene_supervision_tareas(user) -> bool:
    """Indica si el usuario posee dependencias subordinadas y debe ver la bandeja 'Supervisión'."""
    rol = get_rol(user)
    if rol == PerfilUsuario.Rol.SECRETARIA:
        return _get_secretaria_usuario(user) is not None
    if rol == PerfilUsuario.Rol.DIRECCION:
        dir_u = _get_direccion_usuario(user)
        return bool(dir_u and Direccion.objects.filter(padre=dir_u, activo=True).exists())
    return False


def queryset_tareas_compartidas(user):
    """Bandeja 'Tareas Compartidas': tareas donde participa como colaborador/invitado."""
    qs = queryset_tareas_visibles(user)
    rol = get_rol(user)
    if rol in (PerfilUsuario.Rol.DEV, PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA):
        return qs.filter(
            Q(es_otra=True) | Q(direcciones_invitadas__isnull=False) | Q(areas_intervinientes__isnull=False)
        ).distinct()
    if rol == PerfilUsuario.Rol.SECRETARIA:
        sec = _get_secretaria_usuario(user)
        if not sec:
            return qs.none()
        return qs.filter(
            areas_intervinientes=sec
        ).exclude(area_principal=sec).exclude(direcciones_invitadas__area=sec).distinct()
    if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
        dir_u = _get_direccion_usuario(user)
        if not dir_u:
            return qs.none()
        dir_ids = _get_direccion_ids_usuario(user)
        return qs.filter(direcciones_invitadas=dir_u).exclude(direccion_id__in=dir_ids).distinct()
    return qs.none()


def queryset_proyectos_propios(user):
    """Bandeja 'Mis Proyectos': proyectos propios de la Secretaría/rama del usuario."""
    qs = queryset_proyectos_visibles(user)
    rol = get_rol(user)
    if rol in (PerfilUsuario.Rol.SECRETARIA, PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
        sec = _get_secretaria_usuario(user)
        return qs.filter(secretaria_responsable=sec).distinct() if sec else qs.none()
    return qs


def queryset_proyectos_compartidos(user):
    """Bandeja 'Compartidos / Supervisión': proyectos ajenos donde interviene o supervisa."""
    qs = queryset_proyectos_visibles(user)
    rol = get_rol(user)
    if rol in (PerfilUsuario.Rol.DEV, PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA):
        return qs.filter(
            Q(direcciones_intervinientes__isnull=False) | Q(tareas__es_otra=True)
        ).distinct()
    if rol in (PerfilUsuario.Rol.SECRETARIA, PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
        sec = _get_secretaria_usuario(user)
        return qs.exclude(secretaria_responsable=sec).distinct() if sec else qs.none()
    return qs.none()


def queryset_eventos_visibles(user):
    """
    Devuelve el QuerySet de EventoAgenda visibles según el rol del usuario:
    - DEV, ASESORIA: todos.
    - INTENDENCIA: únicamente eventos planificados donde debe asistir (requiere_intendente=True).
    - SECRETARIA: únicamente eventos donde fue convocado (requiere_secretarios=user).
    - DIRECCION / SUBDIRECCION: únicamente eventos donde fue convocado (requiere_directores=user).
    - PUBLICO / None: vacío.
    """
    qs = EventoAgenda.objects.select_related('proyecto', 'proyecto__eje', 'proyecto__secretaria_responsable').all()
    rol = get_rol(user)
    if rol is None or rol == PerfilUsuario.Rol.PUBLICO:
        return qs.none()

    if rol in (PerfilUsuario.Rol.DEV, PerfilUsuario.Rol.ASESORIA):
        return qs

    if rol == PerfilUsuario.Rol.INTENDENCIA:
        return qs.filter(Q(requiere_intendente=True) | Q(creado_por=user)).distinct()

    if rol == PerfilUsuario.Rol.SECRETARIA:
        return qs.filter(Q(requiere_secretarios=user) | Q(creado_por=user)).distinct()

    if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
        return qs.filter(Q(requiere_directores=user) | Q(creado_por=user)).distinct()

    return qs.none()


def _es_dueno_tarea_secretaria(sec: Optional[Area], tarea: Tarea) -> bool:
    if not sec:
        return False
    if tarea.area_principal_id == sec.pk:
        return True
    if tarea.proyecto_id and tarea.proyecto.secretaria_responsable_id == sec.pk:
        return True
    return False


def _es_invitado_es_otra_secretaria(sec: Optional[Area], tarea: Tarea) -> bool:
    if not sec:
        return False
    if tarea.areas_intervinientes.filter(pk=sec.pk).exists():
        return True
    return tarea.direcciones_invitadas.filter(area=sec).exists()


def _es_dueno_tarea_direccion(dir_ids, tarea: Tarea) -> bool:
    if not dir_ids:
        return False
    return tarea.direccion_id in dir_ids


def _es_invitado_es_otra_direccion(dir_ids, tarea: Tarea) -> bool:
    if not dir_ids:
        return False
    return tarea.direcciones_invitadas.filter(pk__in=dir_ids).exists()


def puede(user, accion: str, objeto=None) -> bool:
    """
    Fuente de verdad de permisos RBAC del sistema.
    Evalúa si `user` tiene permiso para ejecutar `accion` (opcionalmente sobre `objeto`).
    """
    rol = get_rol(user)
    if rol is None:
        return False

    ROLES_SUPERIORES = (PerfilUsuario.Rol.DEV, PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA)
    sec = _get_secretaria_usuario(user)
    dir_ids = _get_direccion_ids_usuario(user)

    if accion == 'ver_todo':
        return rol in ROLES_SUPERIORES

    if accion == 'ver_proyecto':
        if rol in ROLES_SUPERIORES:
            return True
        if rol == PerfilUsuario.Rol.PUBLICO:
            return False
        if objeto is None:
            return True
        if rol == PerfilUsuario.Rol.SECRETARIA:
            return queryset_proyectos_visibles(user).filter(pk=objeto.pk).exists()
        if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
            return queryset_proyectos_visibles(user).filter(pk=objeto.pk).exists()
        return False

    if accion == 'editar_proyecto':
        if rol in ROLES_SUPERIORES:
            return True
        if objeto is not None and objeto.estado == Proyecto.Estado.FINALIZADO:
            return False
        if rol == PerfilUsuario.Rol.SECRETARIA and objeto is not None:
            return bool(sec and objeto.secretaria_responsable_id == sec.pk)
        if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION) and objeto is not None:
            return objeto.creado_por_id == user.pk
        return False

    if accion == 'crear_proyecto':
        if rol in ROLES_SUPERIORES:
            return True
        if rol == PerfilUsuario.Rol.SECRETARIA:
            if objeto is not None:
                return bool(sec and objeto.secretaria_responsable_id == sec.pk)
            return sec is not None
        if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
            if objeto is not None:
                return bool(sec and objeto.secretaria_responsable_id == sec.pk)
            return bool(sec and dir_ids)
        return False

    if accion == 'finalizar_proyecto':
        if objeto is not None and objeto.es_prioritario_intendencia:
            if es_dev(user):
                return False
            return rol in (PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA)
        if rol in ROLES_SUPERIORES:
            return True
        if rol == PerfilUsuario.Rol.SECRETARIA and objeto is not None:
            return bool(
                sec
                and objeto.secretaria_responsable_id == sec.pk
                and not objeto.es_prioritario_intendencia
            )
        return False

    if accion == 'validar_proyecto':
        if es_dev(user):
            return False
        if rol not in (PerfilUsuario.Rol.ASESORIA, PerfilUsuario.Rol.INTENDENCIA):
            return False
        if objeto is not None:
            return objeto.estado == Proyecto.Estado.PARA_VALIDAR
        return True

    if accion == 'validar_tarea':
        if es_dev(user):
            return False
        if rol not in (PerfilUsuario.Rol.ASESORIA, PerfilUsuario.Rol.INTENDENCIA):
            return False
        if objeto is not None:
            return objeto.estado == Tarea.ESTADO_PARA_VALIDAR
        return True

    if accion == 'crear_tarea':
        if rol in ROLES_SUPERIORES:
            return True
        if rol == PerfilUsuario.Rol.SECRETARIA:
            if objeto is not None:
                return bool(sec and objeto.area_principal_id == sec.pk)
            return sec is not None
        if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
            if objeto is not None:
                return bool(dir_ids and objeto.direccion_id in dir_ids)
            return bool(dir_ids)
        return False

    if accion == 'ver_tarea':
        if rol in ROLES_SUPERIORES:
            return True
        if rol == PerfilUsuario.Rol.PUBLICO:
            return False
        if objeto is None:
            return True
        return queryset_tareas_visibles(user).filter(pk=objeto.pk).exists()

    if accion == 'editar_tarea':
        if rol in ROLES_SUPERIORES:
            return True
        if objeto is None:
            return False
        if objeto.proyecto_id and objeto.proyecto.estado == Proyecto.Estado.FINALIZADO:
            return False
        if rol == PerfilUsuario.Rol.SECRETARIA:
            # SECRETARIA no puede editar tareas es_otra de otra secretaría (solo verlas)
            return _es_dueno_tarea_secretaria(sec, objeto)
        if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
            return _es_dueno_tarea_direccion(dir_ids, objeto)
        return False

    if accion == 'actualizar_seguimiento_tarea':
        if rol in ROLES_SUPERIORES:
            return True
        if objeto is None:
            return False
        if objeto.proyecto_id and objeto.proyecto.estado == Proyecto.Estado.FINALIZADO:
            return False
        if rol == PerfilUsuario.Rol.SECRETARIA:
            return _es_dueno_tarea_secretaria(sec, objeto) or _es_invitado_es_otra_secretaria(sec, objeto)
        if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
            return _es_dueno_tarea_direccion(dir_ids, objeto) or _es_invitado_es_otra_direccion(dir_ids, objeto)
        return False

    if accion == 'finalizar_tarea':
        if objeto is None:
            return False
        es_prio = bool(objeto.prioritario_intendencia)
        if es_prio:
            if es_dev(user):
                return False
            return rol in (PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA)
        if rol in ROLES_SUPERIORES:
            return True
        if rol == PerfilUsuario.Rol.SECRETARIA:
            return _es_dueno_tarea_secretaria(sec, objeto)
        if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
            return _es_dueno_tarea_direccion(dir_ids, objeto)
        return False

    if accion == 'configurar_catalogos':
        return es_dev(user)

    if accion == 'ver_ejes':
        return rol in (
            PerfilUsuario.Rol.DEV,
            PerfilUsuario.Rol.INTENDENCIA,
            PerfilUsuario.Rol.ASESORIA,
            PerfilUsuario.Rol.SECRETARIA,
        )

    if accion == 'acceder_admin_django':
        return es_dev(user)

    if accion == 'ver_datos_respaldo':
        return rol in ROLES_SUPERIORES

    if accion == 'exportar_reportes':
        return rol is not None

    if accion == 'gestionar_agenda':
        return rol in (PerfilUsuario.Rol.ASESORIA, PerfilUsuario.Rol.DEV, PerfilUsuario.Rol.INTENDENCIA)

    if accion == 'crear_evento_agenda':
        return rol is not None and rol != PerfilUsuario.Rol.PUBLICO

    if accion == 'editar_evento_agenda':
        if rol in (PerfilUsuario.Rol.ASESORIA, PerfilUsuario.Rol.DEV):
            return True
        if rol != PerfilUsuario.Rol.PUBLICO and objeto is not None:
            return objeto.creado_por_id == user.pk
        return False

    if accion == 'ver_agenda':
        return rol is not None and rol != PerfilUsuario.Rol.PUBLICO

    return False


def denegar_permiso(request, mensaje: str = "No tiene permisos suficientes para realizar esta acción."):
    """Registra el mensaje de error y devuelve la vista amigable 403 con alerta del sistema."""
    try:
        messages.error(request, mensaje)
    except Exception:
        pass
    return render(request, 'gestion/errores/sin_permiso.html', {'mensaje_error': mensaje}, status=403)


def _redirigir_sin_perfil(request):
    """Cierra la sesión si el usuario no posee perfil activo y redirige al login."""
    if request.user.is_authenticated:
        logout(request)
    messages.error(request, "Su usuario no posee un perfil activo asignado. Contacte al administrador.")
    return redirect('login')


def requiere_rol(*roles):
    """Decorador para vistas basadas en función que exige uno de los roles indicados."""
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')
            rol = get_rol(request.user)
            if rol is None:
                return _redirigir_sin_perfil(request)
            if rol not in roles:
                return denegar_permiso(request, "No tiene permisos para acceder a este recurso.")
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator


def no_dev_en_validacion(view_func):
    """Bloquea al superusuario (DEV) de participar en el circuito de validación de negocio."""
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('login')
        if es_dev(request.user):
            return denegar_permiso(request, "El superusuario no participa del circuito de validación de negocio.")
        return view_func(request, *args, **kwargs)
    return _wrapped


def solo_dev(view_func):
    """Restringe el acceso exclusivamente al superusuario (DEV)."""
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('login')
        if not es_dev(request.user):
            return denegar_permiso(request, "Acceso restringido exclusivamente al administrador técnico (DEV).")
        return view_func(request, *args, **kwargs)
    return _wrapped


def requiere_permiso(accion: str, get_objeto=None):
    """Decorador para vistas basadas en función que valida `puede(user, accion, objeto)`."""
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')
            if get_rol(request.user) is None:
                return _redirigir_sin_perfil(request)
            objeto = get_objeto(request, *args, **kwargs) if callable(get_objeto) else None
            if not puede(request.user, accion, objeto):
                return denegar_permiso(request, "No tiene permisos suficientes para realizar esta acción.")
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator


def usuarios_por_roles(*roles):
    """Devuelve usuarios activos con perfil activo perteneciente a alguno de los roles indicados."""
    return list(
        User.objects.filter(
            is_active=True,
            perfil__activo=True,
            perfil__rol__in=roles,
        ).distinct()
    )


def usuarios_responsables_tarea(tarea: Tarea):
    """
    Devuelve los usuarios receptores de notificaciones de una tarea:
    encargado de la dirección/subdirección (y dirección padre), colaboradores invitados y secretaría.
    """
    dir_ids = set()
    if tarea.direccion_id:
        dir_ids.add(tarea.direccion_id)
        if tarea.direccion and tarea.direccion.padre_id:
            dir_ids.add(tarea.direccion.padre_id)
    if tarea.pk:
        dir_ids.update(tarea.direcciones_invitadas.values_list('pk', flat=True))

    filtros = Q()
    if dir_ids:
        filtros |= Q(perfil__direccion_id__in=dir_ids)
    if tarea.area_principal_id:
        filtros |= Q(
            perfil__rol=PerfilUsuario.Rol.SECRETARIA,
            perfil__secretaria_id=tarea.area_principal_id,
        ) | Q(
            perfil__rol=PerfilUsuario.Rol.SECRETARIA,
            perfil__area_id=tarea.area_principal_id,
        )
    if not filtros:
        return []
    return list(
        User.objects.filter(is_active=True, perfil__activo=True).filter(filtros).distinct()
    )


def usuarios_responsables_proyecto(proyecto: Proyecto):
    """Devuelve los usuarios de la secretaría responsable y direcciones intervinientes del proyecto."""
    filtros = Q()
    if proyecto.secretaria_responsable_id:
        filtros |= Q(
            perfil__rol=PerfilUsuario.Rol.SECRETARIA,
            perfil__secretaria_id=proyecto.secretaria_responsable_id,
        ) | Q(
            perfil__rol=PerfilUsuario.Rol.SECRETARIA,
            perfil__area_id=proyecto.secretaria_responsable_id,
        )
    if proyecto.pk:
        dir_ids = list(proyecto.direcciones_intervinientes.values_list('pk', flat=True))
        if dir_ids:
            filtros |= Q(perfil__direccion_id__in=dir_ids)
        sec_intervinientes = list(
            proyecto.direcciones_intervinientes.values_list('area_id', flat=True).distinct()
        )
        if sec_intervinientes:
            filtros |= Q(
                perfil__rol=PerfilUsuario.Rol.SECRETARIA,
                perfil__secretaria_id__in=sec_intervinientes,
            ) | Q(
                perfil__rol=PerfilUsuario.Rol.SECRETARIA,
                perfil__area_id__in=sec_intervinientes,
            )
    if not filtros:
        return []
    return list(
        User.objects.filter(is_active=True, perfil__activo=True).filter(filtros).distinct()
    )


def puede_participar_chat_proyecto(user, proyecto: Proyecto) -> bool:
    """
    Habilita el chat interno de un proyecto a integrantes, invitados en tareas del proyecto
    y roles superiores (DEV, INTENDENCIA, ASESORIA). Excluye PUBLICO y áreas ajenas.
    """
    rol = get_rol(user)
    if rol is None or rol == PerfilUsuario.Rol.PUBLICO or proyecto is None:
        return False
    if rol in (PerfilUsuario.Rol.DEV, PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA):
        return True
    return queryset_proyectos_visibles(user).filter(pk=proyecto.pk).exists()


def usuarios_participantes_chat_proyecto(proyecto: Proyecto):
    """
    Devuelve todos los usuarios activos que participan del proyecto (responsables,
    intervinientes, invitados en tareas y conducción: Intendencia / Asesoría).
    """
    if not proyecto or not proyecto.pk:
        return []

    dir_ids = set(proyecto.direcciones_intervinientes.values_list('pk', flat=True))
    sec_ids = set()
    if proyecto.secretaria_responsable_id:
        sec_ids.add(proyecto.secretaria_responsable_id)
    sec_ids.update(proyecto.direcciones_intervinientes.values_list('area_id', flat=True))

    for t in proyecto.tareas.filter(archivado=False).prefetch_related('direcciones_invitadas', 'areas_intervinientes'):
        if t.area_principal_id:
            sec_ids.add(t.area_principal_id)
        if t.direccion_id:
            dir_ids.add(t.direccion_id)
        sec_ids.update(t.areas_intervinientes.values_list('pk', flat=True))
        for d in t.direcciones_invitadas.all():
            dir_ids.add(d.pk)
            if d.area_id:
                sec_ids.add(d.area_id)

    # Incluir direcciones padre de subdirecciones participantes
    if dir_ids:
        padres = Direccion.objects.filter(pk__in=dir_ids, padre_id__isnull=False).values_list('padre_id', flat=True)
        dir_ids.update(padres)

    filtros = Q(perfil__rol__in=[PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA])
    if dir_ids:
        filtros |= Q(perfil__direccion_id__in=dir_ids)
    if sec_ids:
        filtros |= (
            Q(perfil__rol=PerfilUsuario.Rol.SECRETARIA, perfil__secretaria_id__in=sec_ids)
            | Q(perfil__rol=PerfilUsuario.Rol.SECRETARIA, perfil__area_id__in=sec_ids)
        )

    return list(User.objects.filter(is_active=True, perfil__activo=True).filter(filtros).distinct())


def notificar_chat_proyecto_agrupado(proyecto: Proyecto, autor, resumen_msg: str):
    """
    Opción A: Notifica nuevos mensajes del chat agrupados por proyecto.
    Si el usuario ya tiene una notificación CHAT_PROYECTO sin leer para ese proyecto,
    evita generar alertas repetidas hasta que la lea.
    """
    from django.urls import reverse
    url_dest = reverse('gestion:proyecto_detail', kwargs={'pk': proyecto.pk})
    receptores = usuarios_participantes_chat_proyecto(proyecto)
    autor_nom = autor.get_full_name() or autor.username
    texto = (resumen_msg or '').strip() or 'Adjuntó un archivo en el chat.'

    for u in receptores:
        if autor and u.pk == autor.pk:
            continue
        ya_pendiente = Notificacion.objects.filter(
            usuario=u,
            tipo=Notificacion.Tipo.CHAT_PROYECTO,
            url_destino=url_dest,
            leida=False,
            archivada=False,
        ).exists()
        if ya_pendiente:
            continue
        Notificacion.objects.create(
            usuario=u,
            tipo=Notificacion.Tipo.CHAT_PROYECTO,
            titulo=f"Nuevo mensaje en chat: {proyecto.nombre}",
            mensaje=f"{autor_nom}: {texto[:150]}",
            url_destino=url_dest,
        )


def notificar_usuarios(usuarios, tipo: str, titulo: str, mensaje: str, url_destino: str = '', excluir_user=None):
    """Crea notificaciones persistentes evitando duplicados por usuario."""
    vistos = set()
    excluir_id = excluir_user.pk if (excluir_user and getattr(excluir_user, 'pk', None)) else None
    lote = []
    for u in usuarios:
        if not u or not getattr(u, 'pk', None):
            continue
        if excluir_id and u.pk == excluir_id:
            continue
        if u.pk in vistos:
            continue
        vistos.add(u.pk)
        lote.append(Notificacion(
            usuario=u,
            tipo=tipo,
            titulo=titulo[:200],
            mensaje=mensaje,
            url_destino=url_destino[:255],
        ))
    if lote:
        Notificacion.objects.bulk_create(lote)


def marcar_notificaciones_leidas_por_url(user, url_destino: str) -> int:
    """
    Marca como leídas las notificaciones pendientes del usuario cuya url_destino
    coincide con la vista que acaba de abrir, evitando alertas fantasma.
    """
    if not user or not getattr(user, 'is_authenticated', False) or not url_destino:
        return 0
    return Notificacion.objects.filter(
        usuario=user,
        leida=False,
        url_destino=url_destino,
    ).update(leida=True)


def usuarios_superiores_para_respuesta(tarea: Tarea, excluir_user=None):
    """
    Devuelve los responsables superiores directos de la tarea (Dirección titular/padre y Secretaría)
    a quienes notificar cuando un seguimiento marca 'Requiere respuesta'.
    No notifica a Asesoría Técnica si no está involucrada en la tarea.
    """
    filtros = Q()
    if tarea.direccion_id:
        filtros |= Q(perfil__direccion_id=tarea.direccion_id)
        if tarea.direccion and tarea.direccion.padre_id:
            filtros |= Q(perfil__direccion_id=tarea.direccion.padre_id)
    if tarea.area_principal_id:
        filtros |= Q(
            perfil__rol=PerfilUsuario.Rol.SECRETARIA,
            perfil__secretaria_id=tarea.area_principal_id,
        ) | Q(
            perfil__rol=PerfilUsuario.Rol.SECRETARIA,
            perfil__area_id=tarea.area_principal_id,
        )
    if not filtros:
        return []
    qs = User.objects.filter(is_active=True, perfil__activo=True).filter(filtros).distinct()
    if excluir_user and getattr(excluir_user, 'pk', None):
        qs = qs.exclude(pk=excluir_user.pk)
    return list(qs)


def formatear_firmante_usuario(user) -> str:
    """
    Genera la etiqueta institucional no editable para 'Quién registra / Área':
    Nombre y Apellido — Dependencia (Secretaría).
    """
    if not user or not getattr(user, 'is_authenticated', False):
        return ""
    nombre = (user.get_full_name() or user.username or "").strip()
    if user.is_superuser:
        return f"{nombre} — DEV (Soporte Técnico)"[:150]
    perfil = getattr(user, 'perfil', None)
    if not perfil:
        return nombre[:150]

    sec = perfil.secretaria or perfil.area
    dep = perfil.direccion
    if dep and sec:
        if dep.padre_id:
            area_txt = f"{dep.nombre} ({dep.padre.nombre} · {sec.codigo})"
        else:
            area_txt = f"{dep.nombre} ({sec.codigo})"
    elif dep:
        area_txt = dep.nombre
    elif sec:
        area_txt = sec.nombre
    else:
        area_txt = perfil.get_rol_display()

    return f"{nombre} — {area_txt}"[:150]


def permisos_context(request) -> Dict[str, Any]:
    """
    Context processor global para exponer el rol, los permisos de navegación
    y los contadores de alertas pendientes/planificadas en el sidebar.
    """
    user = getattr(request, 'user', None)
    rol = get_rol(user) if user else None

    proyectos_alerta_count = 0
    tareas_alerta_count = 0
    notificaciones_no_leidas_count = 0
    chats_no_leidos_count = 0
    if rol and rol != PerfilUsuario.Rol.PUBLICO:
        from .models import MensajeProyecto, LecturaChatProyecto
        proyectos_vis = queryset_proyectos_visibles(user)
        proyectos_alerta_count = proyectos_vis.filter(
            estado=Proyecto.Estado.PLANIFICADO
        ).count()
        tareas_alerta_count = queryset_tareas_visibles(user).filter(
            estado=Tarea.ESTADO_PENDIENTE
        ).count()
        notificaciones_no_leidas_count = (
            Notificacion.objects
            .filter(usuario=user, archivada=False, leida=False)
            .exclude(tipo=Notificacion.Tipo.CHAT_PROYECTO)
            .count()
        )
        proy_ids = list(proyectos_vis.values_list('pk', flat=True))
        if proy_ids:
            lecturas_map = dict(
                LecturaChatProyecto.objects.filter(
                    usuario=user,
                    proyecto_id__in=proy_ids,
                ).values_list('proyecto_id', 'ultimo_mensaje_id')
            )
            for msg_id, pid in (
                MensajeProyecto.objects
                .filter(proyecto_id__in=proy_ids)
                .exclude(autor=user)
                .values_list('pk', 'proyecto_id')
            ):
                if msg_id > lecturas_map.get(pid, 0):
                    chats_no_leidos_count += 1

    sec = _get_secretaria_usuario(user) if rol else None
    return {
        'rol_usuario': rol,
        'sec_usuario_id': sec.pk if sec else None,
        'proyectos_alerta_count': proyectos_alerta_count,
        'tareas_alerta_count': tareas_alerta_count,
        'notificaciones_no_leidas_count': notificaciones_no_leidas_count,
        'chats_no_leidos_count': chats_no_leidos_count,
        'comunicacion_badge_count': notificaciones_no_leidas_count + chats_no_leidos_count,
        'puede_ver_todo': puede(user, 'ver_todo') if rol else False,
        'puede_ver_datos_respaldo': puede(user, 'ver_datos_respaldo') if rol else False,
        'puede_gestionar_agenda': puede(user, 'gestionar_agenda') if rol else False,
        'puede_ver_agenda': puede(user, 'ver_agenda') if rol else False,
        'puede_ver_ejes': puede(user, 'ver_ejes') if rol else False,
        'puede_crear_proyecto': puede(user, 'crear_proyecto') if rol else False,
        'puede_crear_tarea': puede(user, 'crear_tarea') if rol else False,
        'puede_exportar_reportes': puede(user, 'exportar_reportes') if rol else False,
        'puede_configurar_catalogos': puede(user, 'configurar_catalogos') if rol else False,
        'puede_acceder_admin_django': puede(user, 'acceder_admin_django') if rol else False,
        'puede_validar_negocio': (rol in (PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA)),
        'es_dev': es_dev(user),
        'es_intendencia': (rol == PerfilUsuario.Rol.INTENDENCIA),
        'es_asesoria': (rol == PerfilUsuario.Rol.ASESORIA),
        'es_secretaria': (rol == PerfilUsuario.Rol.SECRETARIA),
        'es_direccion': (rol == PerfilUsuario.Rol.DIRECCION),
        'es_subdireccion': (rol == PerfilUsuario.Rol.SUBDIRECCION),
        'es_publico': (rol == PerfilUsuario.Rol.PUBLICO),
        'es_rol_publico': (rol == PerfilUsuario.Rol.PUBLICO),
    }


class PermisoRequeridoMixin(LoginRequiredMixin):
    """
    Mixin centralizado RBAC para Class-Based Views.
    - Si el usuario no tiene perfil activo (y no es DEV superuser), cierra sesión y redirige a login.
    - Valida `no_dev_en_validacion`, `roles_permitidos` y/o `permiso_requerido` usando `puede()`.
    """
    permiso_requerido = None
    roles_permitidos = None
    no_dev_en_validacion = False

    def get_objeto_permiso(self):
        return None

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()

        if self.no_dev_en_validacion and es_dev(request.user):
            return denegar_permiso(request, "El superusuario no participa del circuito de validación de negocio.")

        rol = get_rol(request.user)
        if rol is None:
            return _redirigir_sin_perfil(request)

        if self.roles_permitidos is not None:
            if rol not in self.roles_permitidos:
                return denegar_permiso(request, "No tiene permisos suficientes para acceder a esta sección.")

        if self.permiso_requerido is not None:
            objeto = self.get_objeto_permiso()
            if not puede(request.user, self.permiso_requerido, objeto):
                return denegar_permiso(request, "No tiene permisos suficientes para realizar esta acción.")

        return super().dispatch(request, *args, **kwargs)


# ==============================================================================
# 6. VALIDADORES CONTABLES Y SEMÁFORO DE PROYECTO (FASE 4)
# ==============================================================================
UMBRAL_DEUDA_FLOTANTE_PCT = Decimal('30.00')


def validar_regla_contable(pagado: Decimal, devengado: Decimal, mca: Decimal, entidad: str = "registro"):
    """
    Regla contable blindada: 0 <= pagado <= devengado <= mca.
    Lanza ValidationError con detalle específico por campo si se viola.
    """
    pagado = pagado or Decimal('0.00')
    devengado = devengado or Decimal('0.00')
    mca = mca or Decimal('0.00')

    if mca < Decimal('0.00'):
        raise ValidationError(
            f"El MCA del {entidad} (${mca:,.2f}) no puede ser negativo."
        )

    if pagado > devengado:
        raise ValidationError({
            'monto_pagado': f"En {entidad}, el Monto Pagado (${pagado:,.2f}) no puede superar al Monto Devengado (${devengado:,.2f})."
        })

    if devengado > mca and (mca > Decimal('0.00') or devengado > Decimal('0.00')):
        if entidad == "proyecto":
            raise ValidationError(
                f"En {entidad}, el Total Devengado (${devengado:,.2f}) no puede superar al MCA calculado (${mca:,.2f})."
            )
        if mca > Decimal('0.00'):
            raise ValidationError({
                'monto_devengado': f"En {entidad}, el Monto Devengado (${devengado:,.2f}) no puede superar al MCA (${mca:,.2f})."
            })


def calcular_semaforo_proyecto(proyecto: Proyecto) -> Dict[str, Any]:
    """
    Calcula el semáforo de salud operativa y financiera de un Proyecto:
    - ROJO: si hay tareas vencidas o deuda flotante > 30% del total devengado.
    - AMARILLO: sin rojas, si hay tareas bloqueadas o próximas a vencer (<= 7 días).
    - VERDE: si todo está al día.
    """
    hoy = date.today()
    limite_alerta = hoy + timedelta(days=7)

    tareas = proyecto.tareas.filter(archivado=False).exclude(estado__in=['CANCELADA', 'CANCELADO'])
    vencidas = tareas.filter(fecha_limite__lt=hoy).exclude(estado=Tarea.ESTADO_FINALIZADA).count()
    bloqueadas = tareas.filter(estado=Tarea.ESTADO_BLOQUEADA).count()
    por_vencer = tareas.filter(
        fecha_limite__gte=hoy,
        fecha_limite__lte=limite_alerta
    ).exclude(estado=Tarea.ESTADO_FINALIZADA).count()

    devengado = proyecto.total_devengado
    deuda = proyecto.deuda_flotante
    pct_deuda = round((deuda / devengado) * Decimal('100.00'), 2) if devengado > Decimal('0.00') else Decimal('0.00')

    if vencidas > 0 or pct_deuda > UMBRAL_DEUDA_FLOTANTE_PCT:
        estado = SEMAFORO_ROJO
        motivos = []
        if vencidas > 0:
            motivos.append(f"{vencidas} tarea(s) vencida(s)")
        if pct_deuda > UMBRAL_DEUDA_FLOTANTE_PCT:
            motivos.append(f"deuda flotante {pct_deuda}% (> {UMBRAL_DEUDA_FLOTANTE_PCT}%)")
        mensaje = f"Crítico: {', '.join(motivos)}"
    elif bloqueadas > 0 or por_vencer > 0:
        estado = SEMAFORO_AMARILLO
        motivos = []
        if bloqueadas > 0:
            motivos.append(f"{bloqueadas} bloqueada(s)")
        if por_vencer > 0:
            motivos.append(f"{por_vencer} por vencer en <= 7 días")
        mensaje = f"Atención: {', '.join(motivos)}"
    else:
        estado = SEMAFORO_VERDE
        mensaje = "Al día: ejecución y finanzas en regla"

    return {
        'estado': estado,
        'color_hex': COLOR_SEMAFORO_HEX[estado],
        'color_bg': COLOR_SEMAFORO_BG[estado],
        'mensaje': mensaje,
        'vencidas': vencidas,
        'bloqueadas': bloqueadas,
        'por_vencer': por_vencer,
        'pct_deuda_flotante': pct_deuda,
    }


def verificar_inicio_automatico_proyecto(proyecto, usuario_ejecutor=None):
    """
    Si el proyecto está en estado PLANIFICADO y alguna de sus tareas inicia ejecución
    (pasa a EN_EJECUCION, PARA_VALIDAR o FINALIZADA), pasa el proyecto automáticamente
    a EN_EJECUCION y completa fecha_inicio_real si estaba vacía.
    """
    if not proyecto or proyecto.estado != Proyecto.Estado.PLANIFICADO:
        return None
    proyecto.estado = Proyecto.Estado.EN_EJECUCION
    if not proyecto.fecha_inicio_real:
        proyecto.fecha_inicio_real = date.today()
    if usuario_ejecutor is not None:
        proyecto._current_user = usuario_ejecutor
    proyecto.save()
    return Proyecto.Estado.EN_EJECUCION


def verificar_cierre_automatico_proyecto(proyecto, usuario_ejecutor=None):
    """
    Al finalizarse todas las tareas activas de un proyecto:
    - Si es prioritario para Intendencia -> pasa automáticamente a PARA_VALIDAR y notifica a Intendencia + Asesoría.
    - Si NO es prioritario -> pasa automáticamente a FINALIZADO (con fecha_fin_real) y notifica a responsables.
    - En ambos casos, envía notificación a Asesoría Técnica para agendar evento si aplica.
    """
    if not proyecto or proyecto.estado in (Proyecto.Estado.FINALIZADO, Proyecto.Estado.CANCELADO):
        return None
    if not proyecto.todas_tareas_finalizadas:
        return None

    from django.urls import reverse

    url_proy = reverse('gestion:proyecto_detail', kwargs={'pk': proyecto.pk})

    if proyecto.es_prioritario_intendencia:
        if proyecto.estado == Proyecto.Estado.PARA_VALIDAR:
            return None
        proyecto.estado = Proyecto.Estado.PARA_VALIDAR
        if usuario_ejecutor is not None:
            proyecto._current_user = usuario_ejecutor
        proyecto.save()

        notificar_usuarios(
            usuarios_por_roles(PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA),
            Notificacion.Tipo.PARA_VALIDAR,
            f"Proyecto listo para validar: {proyecto.nombre}",
            f"Todas las tareas de '{proyecto.nombre}' finalizaron y el proyecto pasó automáticamente a 'Para Validar'.",
            url_destino=url_proy,
            excluir_user=None,
        )
        return Proyecto.Estado.PARA_VALIDAR

    proyecto.estado = Proyecto.Estado.FINALIZADO
    if not proyecto.fecha_fin_real:
        proyecto.fecha_fin_real = proyecto.fecha_finalizacion_real_calculada or date.today()
    if usuario_ejecutor is not None:
        proyecto._current_user = usuario_ejecutor
    proyecto.save()

    notificar_usuarios(
        usuarios_responsables_proyecto(proyecto),
        Notificacion.Tipo.VALIDACION_APROBADA,
        f"Proyecto finalizado: {proyecto.nombre}",
        f"Todas las tareas de '{proyecto.nombre}' finalizaron y el proyecto pasó automáticamente a Finalizado.",
        url_destino=url_proy,
        excluir_user=usuario_ejecutor,
    )
    notificar_usuarios(
        usuarios_por_roles(PerfilUsuario.Rol.ASESORIA),
        Notificacion.Tipo.AGENDA,
        f"Proyecto finalizado — Evaluar Agenda: {proyecto.nombre}",
        f"El proyecto '{proyecto.nombre}' finalizó al 100%. Podés programar un evento en Agenda si aplica.",
        url_destino=f"{reverse('gestion:evento_create')}?proyecto={proyecto.pk}",
        excluir_user=None,
    )
    return Proyecto.Estado.FINALIZADO

