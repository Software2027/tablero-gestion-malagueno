"""
Vistas y API JSON del Módulo Estadísticas (FASE 6).
Respeta la visibilidad RBAC por rol mediante `queryset_proyectos_visibles` y `queryset_tareas_visibles`.
"""

import csv
import hashlib
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.urls import reverse
from django.views.generic import TemplateView, View

from .models import Eje, Proyecto, Tarea, Area, Direccion, Barrio, PerfilUsuario
from .utils import (
    PermisoRequeridoMixin, get_rol,
    _get_secretaria_usuario, _get_direccion_usuario, _get_direccion_ids_usuario,
    dependencias_permitidas_para_usuario,
    queryset_proyectos_visibles, queryset_tareas_visibles,
    calcular_semaforo_area, calcular_semaforo_proyecto,
    consolidar_metricas_financieras, consolidar_impacto_barrial
)


def _obtener_alcance_usuario_stats(user):
    """Determina el rol, área/dirección asignada y etiqueta de alcance para Estadísticas."""
    rol = get_rol(user)
    sec = _get_secretaria_usuario(user)
    dep = _get_direccion_usuario(user)
    dir_ids = _get_direccion_ids_usuario(user)
    es_global = rol in (PerfilUsuario.Rol.DEV, PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA)

    if es_global:
        etiqueta = "Vista Global Municipal (Todas las Secretarías y Direcciones)"
    elif rol == PerfilUsuario.Rol.SECRETARIA:
        etiqueta = f"Secretaría: {sec.nombre}" if sec else "Secretaría sin asignar"
    elif rol == PerfilUsuario.Rol.DIRECCION:
        etiqueta = f"Dirección: {dep.nombre}" if dep else "Dirección sin asignar"
    elif rol == PerfilUsuario.Rol.SUBDIRECCION:
        etiqueta = f"Subdirección: {dep.nombre}" if dep else "Subdirección sin asignar"
    elif rol == PerfilUsuario.Rol.PUBLICO:
        etiqueta = "Consulta Pública (Proyectos y Tareas Finalizados)"
    else:
        etiqueta = "Sin alcance asignado"

    return rol, sec, dep, dir_ids, etiqueta, es_global


def _aplicar_filtros_estadisticas(request):
    """
    Aplica los filtros comunes (query params) sobre los QuerySets visibles según el rol del usuario.
    """
    user = request.user
    tareas_qs = queryset_tareas_visibles(user).select_related(
        'proyecto', 'proyecto__eje', 'area_principal', 'direccion', 'barrio_principal'
    )
    proyectos_qs = queryset_proyectos_visibles(user).select_related(
        'eje', 'secretaria_responsable'
    )

    eje_id = request.GET.get('eje')
    if eje_id:
        tareas_qs = tareas_qs.filter(proyecto__eje_id=eje_id)
        proyectos_qs = proyectos_qs.filter(eje_id=eje_id)

    proyecto_id = request.GET.get('proyecto')
    if proyecto_id:
        tareas_qs = tareas_qs.filter(proyecto_id=proyecto_id)
        proyectos_qs = proyectos_qs.filter(pk=proyecto_id)

    sec_id = request.GET.get('secretaria')
    alcance = request.GET.get('alcance', '')

    ref_sec_id = sec_id
    if not ref_sec_id:
        perfil = getattr(user, 'perfil', None)
        if perfil and perfil.rol in (
            PerfilUsuario.Rol.SECRETARIA,
            PerfilUsuario.Rol.DIRECCION,
            PerfilUsuario.Rol.SUBDIRECCION,
        ):
            ref_sec_id = perfil.secretaria_id or perfil.area_id

    if alcance == 'propias':
        if ref_sec_id:
            tareas_qs = tareas_qs.filter(area_principal_id=ref_sec_id)
            proyectos_qs = proyectos_qs.filter(secretaria_responsable_id=ref_sec_id)
        else:
            tareas_qs = tareas_qs.filter(es_otra=False, direcciones_invitadas__isnull=True)
            proyectos_qs = proyectos_qs.filter(direcciones_intervinientes__isnull=True)
    elif alcance == 'compartidas':
        if ref_sec_id:
            tareas_qs = tareas_qs.filter(
                Q(direcciones_invitadas__area_id=ref_sec_id) | Q(area_principal_id=ref_sec_id, es_otra=True)
            ).distinct()
            proyectos_qs = proyectos_qs.filter(
                direcciones_intervinientes__area_id=ref_sec_id
            ).exclude(secretaria_responsable_id=ref_sec_id).distinct()
        else:
            tareas_qs = tareas_qs.filter(Q(es_otra=True) | Q(direcciones_invitadas__isnull=False)).distinct()
            proyectos_qs = proyectos_qs.filter(direcciones_intervinientes__isnull=False).distinct()
    elif sec_id:
        tareas_qs = tareas_qs.filter(area_principal_id=sec_id)
        proyectos_qs = proyectos_qs.filter(secretaria_responsable_id=sec_id)

    dir_id = request.GET.get('direccion')
    if dir_id:
        tareas_qs = tareas_qs.filter(Q(direccion_id=dir_id) | Q(direcciones_invitadas__id=dir_id)).distinct()
        proyectos_qs = proyectos_qs.filter(direcciones_intervinientes__id=dir_id).distinct()

    estado = request.GET.get('estado')
    if estado:
        tareas_qs = tareas_qs.filter(estado=estado)

    barrio_id = request.GET.get('barrio')
    if barrio_id:
        tareas_qs = tareas_qs.filter(barrio_principal_id=barrio_id)

    if request.GET.get('es_prioritario') == '1':
        tareas_qs = tareas_qs.filter(Q(prioritario_intendencia=True) | Q(proyecto__es_prioritario_intendencia=True))
        proyectos_qs = proyectos_qs.filter(es_prioritario_intendencia=True)

    fecha_desde = request.GET.get('fecha_desde')
    fecha_hasta = request.GET.get('fecha_hasta')
    tipo_fecha = request.GET.get('tipo_fecha', 'programada')

    if fecha_desde or fecha_hasta:
        if tipo_fecha == 'creacion':
            if fecha_desde:
                tareas_qs = tareas_qs.filter(created_at__date__gte=fecha_desde)
                proyectos_qs = proyectos_qs.filter(creado_en__date__gte=fecha_desde)
            if fecha_hasta:
                tareas_qs = tareas_qs.filter(created_at__date__lte=fecha_hasta)
                proyectos_qs = proyectos_qs.filter(creado_en__date__lte=fecha_hasta)
        elif tipo_fecha == 'finalizacion':
            if fecha_desde:
                tareas_qs = tareas_qs.filter(estado=Tarea.ESTADO_FINALIZADA, updated_at__date__gte=fecha_desde)
                proyectos_qs = proyectos_qs.filter(fecha_fin_real__gte=fecha_desde)
            if fecha_hasta:
                tareas_qs = tareas_qs.filter(estado=Tarea.ESTADO_FINALIZADA, updated_at__date__lte=fecha_hasta)
                proyectos_qs = proyectos_qs.filter(fecha_fin_real__lte=fecha_hasta)
        else:  # 'programada'
            if fecha_desde:
                tareas_qs = tareas_qs.filter(fecha_limite__gte=fecha_desde)
                proyectos_qs = proyectos_qs.filter(fecha_programada__gte=fecha_desde)
            if fecha_hasta:
                tareas_qs = tareas_qs.filter(fecha_limite__lte=fecha_hasta)
                proyectos_qs = proyectos_qs.filter(fecha_programada__lte=fecha_hasta)

    return tareas_qs, proyectos_qs


def _construir_datasets_estadisticas(tareas_qs, proyectos_qs, user=None):
    """Construye los datasets serializables en JSON para Chart.js 4.x."""
    hoy = date.today()
    limite_7d = hoy + timedelta(days=7)

    tareas_list = list(tareas_qs)
    proyectos_list = list(proyectos_qs)
    rol = get_rol(user) if user else None
    sec_u = _get_secretaria_usuario(user) if user else None
    dir_ids_u = set(_get_direccion_ids_usuario(user)) if user else set()

    # a. Avance por Eje (barras apiladas por estado de tarea)
    estados_orden = [
        (Tarea.ESTADO_PENDIENTE, 'Pendiente', '#94a3b8'),
        (Tarea.ESTADO_EN_EJECUCION, 'En Ejecución', '#0284c7'),
        (Tarea.ESTADO_BLOQUEADA, 'Bloqueada', '#d97706'),
        (Tarea.ESTADO_PARA_VALIDAR, 'Para Validar', '#7c3aed'),
        (Tarea.ESTADO_FINALIZADA, 'Finalizada', '#338c33'),
    ]
    ejes_map = defaultdict(lambda: defaultdict(int))
    for t in tareas_list:
        eje_nombre = t.proyecto.eje.nombre if (t.proyecto_id and t.proyecto.eje_id) else 'Sin Eje'
        ejes_map[eje_nombre][t.estado] += 1

    ejes_labels = sorted(ejes_map.keys())
    avance_eje_datasets = []
    for est_key, est_label, est_color in estados_orden:
        avance_eje_datasets.append({
            'label': est_label,
            'backgroundColor': est_color,
            'data': [ejes_map[eje_nom][est_key] for eje_nom in ejes_labels],
        })

    # b. Avance por Proyecto (barras horizontales con % avance_ponderado y color semántico)
    proy_labels = [p.nombre for p in proyectos_list[:15]]
    proy_avances = [float(p.avance_ponderado) for p in proyectos_list[:15]]
    proy_colores = [
        '#338c33' if av >= 80 else ('#246da8' if av >= 40 else '#d97706')
        for av in proy_avances
    ]

    # c. Evolución temporal: tareas finalizadas vs programadas por mes (YYYY-MM)
    meses_prog = defaultdict(int)
    meses_fin = defaultdict(int)
    for t in tareas_list:
        if t.fecha_limite:
            meses_prog[t.fecha_limite.strftime('%Y-%m')] += 1
        if t.estado == Tarea.ESTADO_FINALIZADA and t.updated_at:
            meses_fin[t.updated_at.strftime('%Y-%m')] += 1

    meses_labels = sorted(set(list(meses_prog.keys()) + list(meses_fin.keys())))
    if not meses_labels:
        meses_labels = [hoy.strftime('%Y-%m')]

    # d. Presupuesto adaptado al alcance del rol (MCA, devengado, pagado)
    sec_finanzas = defaultdict(lambda: {'mca': Decimal('0.00'), 'dev': Decimal('0.00'), 'pag': Decimal('0.00')})
    if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
        presupuesto_titulo = "Presupuesto de tu Área (Propias vs. Compartidas)"
        for t in tareas_list:
            if t.direccion_id in dir_ids_u:
                etiqueta = t.direccion.nombre if t.direccion_id else 'Propia'
            else:
                etiqueta = 'Compartidas (Colaboraciones)'
            sec_finanzas[etiqueta]['mca'] += t.monto_contractual_actualizado
            sec_finanzas[etiqueta]['dev'] += (t.monto_devengado or Decimal('0.00'))
            sec_finanzas[etiqueta]['pag'] += (t.monto_pagado or Decimal('0.00'))
    elif rol == PerfilUsuario.Rol.SECRETARIA:
        presupuesto_titulo = "Presupuesto por Dirección / Subdirección"
        for t in tareas_list:
            if sec_u and t.area_principal_id != sec_u.pk:
                etiqueta = f"Colab. ({t.area_principal.codigo if t.area_principal_id else 'OTRA'})"
            elif t.direccion_id:
                etiqueta = t.direccion.nombre
            else:
                etiqueta = "Nivel Secretaría"
            sec_finanzas[etiqueta]['mca'] += t.monto_contractual_actualizado
            sec_finanzas[etiqueta]['dev'] += (t.monto_devengado or Decimal('0.00'))
            sec_finanzas[etiqueta]['pag'] += (t.monto_pagado or Decimal('0.00'))
    else:
        presupuesto_titulo = "Presupuesto por Secretaría"
        for t in tareas_list:
            cod = t.area_principal.codigo if t.area_principal_id else 'OTRA'
            sec_finanzas[cod]['mca'] += t.monto_contractual_actualizado
            sec_finanzas[cod]['dev'] += (t.monto_devengado or Decimal('0.00'))
            sec_finanzas[cod]['pag'] += (t.monto_pagado or Decimal('0.00'))

    sec_labels = sorted(sec_finanzas.keys())

    # e. Cumplimiento de plazos (torta: en plazo / vencidas / próximas a vencer)
    en_plazo = 0
    vencidas = 0
    proximas = 0
    for t in tareas_list:
        if t.estado == Tarea.ESTADO_FINALIZADA:
            en_plazo += 1
        elif t.fecha_limite:
            if t.fecha_limite < hoy:
                vencidas += 1
            elif t.fecha_limite <= limite_7d:
                proximas += 1
            else:
                en_plazo += 1
        else:
            en_plazo += 1

    # f. Por Barrio (cantidad e inversión MCA)
    barrios_map = defaultdict(lambda: {'count': 0, 'mca': Decimal('0.00')})
    for t in tareas_list:
        b_nom = t.barrio_principal.nombre if t.barrio_principal_id else 'Sin barrio'
        barrios_map[b_nom]['count'] += 1
        barrios_map[b_nom]['mca'] += t.monto_contractual_actualizado

    barrios_ordenados = sorted(barrios_map.items(), key=lambda x: x[1]['mca'], reverse=True)[:12]

    # g. Mapa interactivo de proyectos georreferenciados
    colores_estado_proy = {
        Proyecto.Estado.PLANIFICADO: '#64748b',
        Proyecto.Estado.EN_EJECUCION: '#2563eb',
        Proyecto.Estado.BLOQUEADO: '#dc2626',
        Proyecto.Estado.PARA_VALIDAR: '#7c3aed',
        Proyecto.Estado.FINALIZADO: '#16a34a',
        Proyecto.Estado.CANCELADO: '#475569',
    }
    mapa_proyectos = []
    for p in proyectos_list:
        if p.latitud is not None and p.longitud is not None:
            mapa_proyectos.append({
                'id': p.pk,
                'nombre': p.nombre,
                'lat': float(p.latitud),
                'lng': float(p.longitud),
                'ubicacion': p.ubicacion_referencia or '',
                'eje': p.eje.nombre if p.eje_id else '',
                'secretaria': p.secretaria_responsable.nombre if p.secretaria_responsable_id else '',
                'secretaria_codigo': p.secretaria_responsable.codigo if p.secretaria_responsable_id else '',
                'secretaria_color': (
                    p.secretaria_responsable.color_identificador
                    if p.secretaria_responsable_id and p.secretaria_responsable.color_identificador
                    else '#338c33'
                ),
                'estado': p.estado,
                'estado_display': p.get_estado_display(),
                'estado_color': colores_estado_proy.get(p.estado, '#338c33'),
                'avance': float(p.avance_ponderado or 0),
                'mca': float(p.mca_calculado or 0),
                'pagado': float(p.total_pagado or 0),
                'url': '' if rol == PerfilUsuario.Rol.PUBLICO else reverse('gestion:proyecto_detail', kwargs={'pk': p.pk}),
            })

    return {
        'avance_por_eje': {
            'labels': ejes_labels,
            'datasets': avance_eje_datasets,
        },
        'avance_por_proyecto': {
            'labels': proy_labels,
            'data': proy_avances,
            'colors': proy_colores,
        },
        'evolucion_temporal': {
            'labels': meses_labels,
            'programadas': [meses_prog[m] for m in meses_labels],
            'finalizadas': [meses_fin[m] for m in meses_labels],
        },
        'presupuesto_por_secretaria': {
            'title': presupuesto_titulo,
            'labels': sec_labels,
            'mca': [float(sec_finanzas[s]['mca']) for s in sec_labels],
            'devengado': [float(sec_finanzas[s]['dev']) for s in sec_labels],
            'pagado': [float(sec_finanzas[s]['pag']) for s in sec_labels],
        },
        'cumplimiento_plazos': {
            'labels': ['En plazo / Finalizadas', 'Vencidas', 'Próximas a vencer (≤7d)'],
            'data': [en_plazo, vencidas, proximas],
            'total': en_plazo + vencidas + proximas,
        },
        'por_barrio': {
            'labels': [b[0] for b in barrios_ordenados],
            'cantidades': [b[1]['count'] for b in barrios_ordenados],
            'mca': [float(b[1]['mca']) for b in barrios_ordenados],
        },
        'mapa_proyectos': mapa_proyectos,
        'resumen': {
            'total_tareas': len(tareas_list),
            'total_proyectos': len(proyectos_list),
        }
    }


class EstadisticasDashboardView(PermisoRequeridoMixin, TemplateView):
    """Dashboard interactivo de Estadísticas con filtros GET y tarjetas de semáforo."""
    template_name = 'gestion/estadisticas/estadisticas_dashboard.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        rol, sec_usuario, dir_usuario, dir_ids, alcance_banner, es_rol_global = _obtener_alcance_usuario_stats(user)
        tareas_qs, proyectos_qs = _aplicar_filtros_estadisticas(self.request)

        # Semáforo y Matriz aislados según el rol del usuario
        semaforos = []
        conteo_semaforo = {'ROJO': 0, 'AMARILLO': 0, 'VERDE': 0, 'GRIS': 0}
        matriz_areas = []
        mostrar_tab_semaforo = True
        titulo_tab_semaforo = "Secretarías y Semáforo"

        if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
            hijas_qs = Direccion.objects.none()
            if rol == PerfilUsuario.Rol.DIRECCION and dir_usuario:
                hijas_ids = [did for did in dir_ids if did != dir_usuario.pk]
                if hijas_ids:
                    hijas_qs = Direccion.objects.filter(pk__in=hijas_ids, activo=True).order_by('orden', 'nombre')

            if hijas_qs.exists():
                titulo_tab_semaforo = "Subdirecciones y Semáforo"
                for sub in hijas_qs:
                    t_sub = tareas_qs.filter(Q(direccion=sub) | Q(direcciones_invitadas=sub)).distinct()
                    info_sub = calcular_semaforo_area(sec_usuario, tareas_qs=t_sub)
                    conteo_semaforo[info_sub['estado']] = conteo_semaforo.get(info_sub['estado'], 0) + 1
                    semaforos.append({'area': sec_usuario, 'dependencia': sub, 'info': info_sub})
            else:
                mostrar_tab_semaforo = False

            if sec_usuario:
                info = calcular_semaforo_area(sec_usuario, tareas_qs=tareas_qs)
                if not mostrar_tab_semaforo:
                    conteo_semaforo[info['estado']] = conteo_semaforo.get(info['estado'], 0) + 1
                propias_proy = proyectos_qs.filter(secretaria_responsable=sec_usuario).count()
                comp_proy = proyectos_qs.exclude(secretaria_responsable=sec_usuario).distinct().count()
                t_propias_qs = tareas_qs.filter(direccion=dir_usuario) if dir_usuario else tareas_qs.filter(direccion_id__in=dir_ids)
                t_comp_qs = tareas_qs.exclude(direccion_id__in=dir_ids).distinct()
                propias_tar = t_propias_qs.count()
                comp_tar = t_comp_qs.count()
                cumpl_propias = calcular_semaforo_area(sec_usuario, tareas_qs=t_propias_qs)
                cumpl_compartidas = calcular_semaforo_area(sec_usuario, tareas_qs=t_comp_qs)
                cumpl_supervision = None
                if hijas_qs.exists():
                    t_sup_qs = tareas_qs.filter(direccion_id__in=[h.pk for h in hijas_qs])
                    if t_sup_qs.exists():
                        cumpl_supervision = calcular_semaforo_area(sec_usuario, tareas_qs=t_sup_qs)
                matriz_areas.append({
                    'area': sec_usuario,
                    'dependencia': dir_usuario,
                    'semaforo': info,
                    'cumpl_propias': cumpl_propias,
                    'cumpl_compartidas': cumpl_compartidas,
                    'cumpl_supervision': cumpl_supervision,
                    'finanzas': consolidar_metricas_financieras(tareas_qs),
                    'propias_proyectos': propias_proy,
                    'compartidos_proyectos': comp_proy,
                    'propias_tareas': propias_tar,
                    'compartidas_tareas': comp_tar,
                })
        elif rol == PerfilUsuario.Rol.SECRETARIA:
            titulo_tab_semaforo = "Direcciones y Semáforo"
            areas = Area.objects.filter(pk=sec_usuario.pk, activo=True) if sec_usuario else Area.objects.none()
            deps_sec = Direccion.objects.filter(area=sec_usuario, activo=True).order_by('orden', 'nombre') if sec_usuario else Direccion.objects.none()
            if deps_sec.exists():
                for dep in deps_sec:
                    t_dep = tareas_qs.filter(Q(direccion=dep) | Q(direcciones_invitadas=dep)).distinct()
                    info_dep = calcular_semaforo_area(sec_usuario, tareas_qs=t_dep)
                    conteo_semaforo[info_dep['estado']] = conteo_semaforo.get(info_dep['estado'], 0) + 1
                    semaforos.append({'area': sec_usuario, 'dependencia': dep, 'info': info_dep})
            else:
                mostrar_tab_semaforo = False

            for a in areas:
                info = calcular_semaforo_area(a, tareas_qs=tareas_qs)
                propias_proy = proyectos_qs.filter(secretaria_responsable=a).count()
                comp_proy = proyectos_qs.filter(
                    direcciones_intervinientes__area=a
                ).exclude(secretaria_responsable=a).distinct().count()
                propias_tar_qs = tareas_qs.filter(area_principal=a)
                comp_tar_qs = tareas_qs.filter(
                    Q(direcciones_invitadas__area=a) | Q(area_principal=a, es_otra=True)
                ).distinct()
                propias_tar = propias_tar_qs.count()
                comp_tar = comp_tar_qs.count()
                matriz_areas.append({
                    'area': a,
                    'semaforo': info,
                    'cumpl_propias': calcular_semaforo_area(a, tareas_qs=propias_tar_qs),
                    'cumpl_compartidas': calcular_semaforo_area(a, tareas_qs=comp_tar_qs),
                    'cumpl_supervision': None,
                    'finanzas': consolidar_metricas_financieras(tareas_qs),
                    'propias_proyectos': propias_proy,
                    'compartidos_proyectos': comp_proy,
                    'propias_tareas': propias_tar,
                    'compartidas_tareas': comp_tar,
                })
        else:
            sec_f = self.request.GET.get('secretaria')
            areas_ids = set(tareas_qs.values_list('area_principal_id', flat=True))
            if es_rol_global:
                areas = Area.objects.filter(activo=True).order_by('nombre')
                if sec_f:
                    areas = areas.filter(pk=sec_f)
            else:
                areas = Area.objects.filter(pk__in=areas_ids, activo=True).order_by('nombre')
            for a in areas:
                tareas_area = tareas_qs.filter(area_principal=a)
                info = calcular_semaforo_area(a, tareas_qs=tareas_area)
                conteo_semaforo[info['estado']] = conteo_semaforo.get(info['estado'], 0) + 1
                semaforos.append({'area': a, 'info': info})
                propias_proy = proyectos_qs.filter(secretaria_responsable=a).count()
                comp_proy = proyectos_qs.filter(
                    direcciones_intervinientes__area=a
                ).exclude(secretaria_responsable=a).distinct().count()
                propias_tar = tareas_area.count()
                comp_tar_qs = tareas_qs.filter(
                    Q(direcciones_invitadas__area=a) | Q(area_principal=a, es_otra=True)
                ).distinct()
                comp_tar = comp_tar_qs.count()
                matriz_areas.append({
                    'area': a,
                    'semaforo': info,
                    'cumpl_propias': info,
                    'cumpl_compartidas': calcular_semaforo_area(a, tareas_qs=comp_tar_qs),
                    'cumpl_supervision': None,
                    'finanzas': consolidar_metricas_financieras(tareas_area),
                    'propias_proyectos': propias_proy,
                    'compartidos_proyectos': comp_proy,
                    'propias_tareas': propias_tar,
                    'compartidas_tareas': comp_tar,
                })

        context['semaforos'] = semaforos
        context['conteo_semaforo'] = conteo_semaforo
        context['mostrar_tab_semaforo'] = mostrar_tab_semaforo
        context['titulo_tab_semaforo'] = titulo_tab_semaforo

        if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION, PerfilUsuario.Rol.SECRETARIA) and matriz_areas:
            f0 = matriz_areas[0]
            etiqueta_cumpl = (
                dir_usuario.nombre if dir_usuario
                else (sec_usuario.codigo if sec_usuario else 'Mi Área')
            )
            sup_info = f0.get('cumpl_supervision')
            context['resumen_cumplimiento'] = {
                'etiqueta': etiqueta_cumpl,
                'propio_pct': f0['cumpl_propias']['porcentaje_cumplimiento'],
                'propio_total': f0['cumpl_propias']['total_tareas'],
                'comp_pct': f0['cumpl_compartidas']['porcentaje_cumplimiento'],
                'comp_total': f0['cumpl_compartidas']['total_tareas'],
                'sup_pct': sup_info['porcentaje_cumplimiento'] if sup_info else 0,
                'sup_total': sup_info['total_tareas'] if sup_info else 0,
            }
        else:
            if len(matriz_areas) == 1:
                f0 = matriz_areas[0]
                context['resumen_cumplimiento'] = {
                    'etiqueta': f0['area'].codigo,
                    'propio_pct': f0['cumpl_propias']['porcentaje_cumplimiento'],
                    'propio_total': f0['cumpl_propias']['total_tareas'],
                    'comp_pct': f0['cumpl_compartidas']['porcentaje_cumplimiento'],
                    'comp_total': f0['cumpl_compartidas']['total_tareas'],
                    'sup_pct': 0,
                    'sup_total': 0,
                }
            else:
                tot_g = tareas_qs.count()
                fin_g = tareas_qs.filter(estado=Tarea.ESTADO_FINALIZADA).count()
                comp_qs_g = tareas_qs.filter(Q(es_otra=True) | Q(direcciones_invitadas__isnull=False)).distinct()
                tot_cg = comp_qs_g.count()
                fin_cg = comp_qs_g.filter(estado=Tarea.ESTADO_FINALIZADA).count()
                context['resumen_cumplimiento'] = {
                    'etiqueta': 'Global',
                    'propio_pct': round((fin_g / tot_g) * 100, 1) if tot_g else 0.0,
                    'propio_total': tot_g,
                    'comp_pct': round((fin_cg / tot_cg) * 100, 1) if tot_cg else 0.0,
                    'comp_total': tot_cg,
                    'sup_pct': 0,
                    'sup_total': 0,
                }

        context['finanzas_resumen'] = consolidar_metricas_financieras(tareas_qs)
        context['total_proyectos'] = proyectos_qs.count()
        context['total_tareas'] = tareas_qs.count()
        context['alcance_banner'] = alcance_banner
        context['es_rol_global_stats'] = es_rol_global
        context['es_rol_direccion_stats'] = rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION)
        if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION):
            context['titulo_presupuesto_chart'] = "Presupuesto de tu Área (Propias vs. Compartidas)"
        elif rol == PerfilUsuario.Rol.SECRETARIA:
            context['titulo_presupuesto_chart'] = "Presupuesto por Dirección / Subdirección"
        else:
            context['titulo_presupuesto_chart'] = "Presupuesto por Secretaría (MCA / Devengado / Pagado)"

        # Matrices comparativas unificadas (ex-módulo Reportes)
        eje_id = self.request.GET.get('eje')
        ejes_activos = Eje.objects.filter(activo=True).order_by('nombre')
        if eje_id:
            ejes_activos = ejes_activos.filter(pk=eje_id)
        if not es_rol_global:
            ejes_visibles_ids = set(proyectos_qs.values_list('eje_id', flat=True))
            ejes_activos = ejes_activos.filter(pk__in=ejes_visibles_ids)

        proyectos_list = list(proyectos_qs)
        matriz_ejes = []
        for eje in ejes_activos:
            proys_eje = [p for p in proyectos_list if p.eje_id == eje.pk]
            tareas_eje = tareas_qs.filter(proyecto__eje=eje)
            mca_eje = sum((p.mca_calculado for p in proys_eje), Decimal('0.00'))
            pag_eje = sum((p.total_pagado for p in proys_eje), Decimal('0.00'))
            avance_eje = (
                round(sum((p.avance_ponderado for p in proys_eje), Decimal('0.00')) / Decimal(len(proys_eje)), 2)
                if proys_eje else Decimal('0.00')
            )
            vencidos_eje = sum(1 for p in proys_eje if p.esta_vencida)
            sem_estado = 'ROJO' if vencidos_eje > 0 else ('VERDE' if proys_eje else 'GRIS')
            matriz_ejes.append({
                'eje': eje,
                'proyectos_count': len(proys_eje),
                'tareas_count': tareas_eje.count(),
                'avance': avance_eje,
                'mca': mca_eje,
                'pagado': pag_eje,
                'semaforo': sem_estado,
            })
        context['matriz_ejes'] = matriz_ejes
        context['matriz_areas'] = matriz_areas

        barrio_id = self.request.GET.get('barrio')
        matriz_barrios = consolidar_impacto_barrial(tareas_qs=tareas_qs)
        if not es_rol_global or self.request.GET:
            matriz_barrios = [b for b in matriz_barrios if b['total_intervenciones'] > 0]
        if barrio_id:
            matriz_barrios = [b for b in matriz_barrios if str(b['barrio'].pk) == str(barrio_id)]
        context['matriz_barrios'] = matriz_barrios

        context['matriz_proyectos'] = [
            {'proyecto': p, 'semaforo': calcular_semaforo_proyecto(p)}
            for p in proyectos_list
        ]

        # Catálogos para filtros acotados por rol
        if es_rol_global:
            context['ejes'] = Eje.objects.filter(activo=True).order_by('nombre')
            context['secretarias'] = Area.objects.filter(activo=True).order_by('nombre')
            context['direcciones'] = Direccion.objects.filter(activo=True).select_related('area')
        elif rol == PerfilUsuario.Rol.SECRETARIA:
            context['ejes'] = Eje.objects.filter(activo=True, pk__in=proyectos_qs.values_list('eje_id', flat=True)).order_by('nombre')
            context['secretarias'] = Area.objects.filter(pk=sec_usuario.pk, activo=True) if sec_usuario else Area.objects.none()
            context['direcciones'] = dependencias_permitidas_para_usuario(user)
        else:
            context['ejes'] = Eje.objects.filter(activo=True, pk__in=proyectos_qs.values_list('eje_id', flat=True)).order_by('nombre')
            context['secretarias'] = Area.objects.filter(pk=sec_usuario.pk, activo=True) if sec_usuario else Area.objects.none()
            context['direcciones'] = dependencias_permitidas_para_usuario(user)

        context['proyectos'] = queryset_proyectos_visibles(user).order_by('nombre')
        context['estados'] = Tarea.ESTADOS_CHOICES
        context['barrios'] = Barrio.objects.all().order_by('nombre')
        context['filtros_activos'] = self.request.GET
        context['query_string'] = self.request.GET.urlencode()
        return context


class EstadisticasApiView(PermisoRequeridoMixin, View):
    """
    Endpoint JSON para Chart.js con caché de 60s (configurable vía ESTADISTICAS_CACHE_TTL).
    """
    def get(self, request):
        user = request.user
        rol = get_rol(user) or 'NONE'
        raw_key = f"estadisticas_api:{user.pk}:{rol}:{request.GET.urlencode()}"
        cache_key = hashlib.md5(raw_key.encode('utf-8')).hexdigest()

        ttl = getattr(settings, 'ESTADISTICAS_CACHE_TTL', 60)
        cached_data = cache.get(cache_key)
        if cached_data is not None:
            return JsonResponse(cached_data)

        tareas_qs, proyectos_qs = _aplicar_filtros_estadisticas(request)
        data = _construir_datasets_estadisticas(tareas_qs, proyectos_qs, user=user)
        cache.set(cache_key, data, ttl)
        return JsonResponse(data)


class EstadisticasExportCSVView(PermisoRequeridoMixin, View):
    """Exporta una fila por tarea filtrada con eje, proyecto, secretaría, dirección, fechas, montos y avance."""
    permiso_requerido = 'exportar_reportes'

    def get(self, request):
        tareas_qs, _ = _aplicar_filtros_estadisticas(request)

        response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
        response['Content-Disposition'] = f'attachment; filename="estadisticas_malagueno_{date.today():%Y%m%d}.csv"'

        writer = csv.writer(response, delimiter=';')
        writer.writerow([
            'Eje', 'Proyecto', 'Tarea', 'Secretaria', 'Direccion',
            'Estado', 'Fecha Programada', 'Fecha Creacion',
            'Presupuesto Oficial', 'MCA', 'Devengado', 'Pagado',
            '% Avance General', '% Avance Fisico', '% Avance Financiero'
        ])

        for t in tareas_qs:
            writer.writerow([
                t.proyecto.eje.nombre if (t.proyecto_id and t.proyecto.eje_id) else '',
                t.proyecto.nombre if t.proyecto_id else '',
                t.titulo,
                t.area_principal.nombre if t.area_principal_id else '',
                t.direccion.nombre if t.direccion_id else '',
                t.get_estado_display(),
                t.fecha_limite.strftime('%d/%m/%Y') if t.fecha_limite else '',
                t.created_at.strftime('%d/%m/%Y') if t.created_at else '',
                f"{t.presupuesto_oficial:.2f}",
                f"{t.monto_contractual_actualizado:.2f}",
                f"{t.monto_devengado:.2f}",
                f"{t.monto_pagado:.2f}",
                f"{t.porcentaje_general}%",
                f"{t.porcentaje_fisico}%",
                f"{t.porcentaje_financiero}%",
            ])

        return response


class EstadisticasExportPDFView(PermisoRequeridoMixin, TemplateView):
    """Vista imprimible en PDF de Estadísticas con el mismo layout ejecutivo de reportes_pdf.html."""
    template_name = 'gestion/estadisticas/estadisticas_pdf.html'
    permiso_requerido = 'exportar_reportes'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tareas_qs, proyectos_qs = _aplicar_filtros_estadisticas(self.request)
        datasets = _construir_datasets_estadisticas(tareas_qs, proyectos_qs, user=self.request.user)

        context['fecha_hora_generado'] = datetime.now().strftime("%d/%m/%Y, %H:%M:%S")
        context['finanzas'] = consolidar_metricas_financieras(tareas_qs)
        context['tareas'] = tareas_qs[:50]
        context['proyectos'] = proyectos_qs[:30]
        context['datasets'] = datasets
        return context
