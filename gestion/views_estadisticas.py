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
from django.views.generic import TemplateView, View

from .models import Eje, Proyecto, Tarea, Area, Direccion, Barrio, PerfilUsuario
from .utils import (
    PermisoRequeridoMixin, get_rol,
    queryset_proyectos_visibles, queryset_tareas_visibles,
    calcular_semaforo_area, calcular_semaforo_proyecto,
    consolidar_metricas_financieras, consolidar_impacto_barrial
)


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


def _construir_datasets_estadisticas(tareas_qs, proyectos_qs):
    """Construye los datasets serializables en JSON para Chart.js 4.x."""
    hoy = date.today()
    limite_7d = hoy + timedelta(days=7)

    tareas_list = list(tareas_qs)
    proyectos_list = list(proyectos_qs)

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

    # b. Avance por Proyecto (barras horizontales con % avance_ponderado)
    proy_labels = [p.nombre for p in proyectos_list[:15]]
    proy_avances = [float(p.avance_ponderado) for p in proyectos_list[:15]]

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

    # d. Presupuesto por Secretaría (MCA, devengado, pagado)
    sec_finanzas = defaultdict(lambda: {'mca': Decimal('0.00'), 'dev': Decimal('0.00'), 'pag': Decimal('0.00')})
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

    return {
        'avance_por_eje': {
            'labels': ejes_labels,
            'datasets': avance_eje_datasets,
        },
        'avance_por_proyecto': {
            'labels': proy_labels,
            'data': proy_avances,
        },
        'evolucion_temporal': {
            'labels': meses_labels,
            'programadas': [meses_prog[m] for m in meses_labels],
            'finalizadas': [meses_fin[m] for m in meses_labels],
        },
        'presupuesto_por_secretaria': {
            'labels': sec_labels,
            'mca': [float(sec_finanzas[s]['mca']) for s in sec_labels],
            'devengado': [float(sec_finanzas[s]['dev']) for s in sec_labels],
            'pagado': [float(sec_finanzas[s]['pag']) for s in sec_labels],
        },
        'cumplimiento_plazos': {
            'labels': ['En plazo / Finalizadas', 'Vencidas', 'Próximas a vencer (≤7d)'],
            'data': [en_plazo, vencidas, proximas],
        },
        'por_barrio': {
            'labels': [b[0] for b in barrios_ordenados],
            'cantidades': [b[1]['count'] for b in barrios_ordenados],
            'mca': [float(b[1]['mca']) for b in barrios_ordenados],
        },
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
        rol = get_rol(user)
        tareas_qs, proyectos_qs = _aplicar_filtros_estadisticas(self.request)

        # Semáforo por Secretaría sobre las tareas visibles
        areas_ids = set(tareas_qs.values_list('area_principal_id', flat=True))
        if rol in (PerfilUsuario.Rol.DEV, PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA):
            areas = Area.objects.filter(activo=True).order_by('nombre')
        else:
            areas = Area.objects.filter(pk__in=areas_ids, activo=True).order_by('nombre')

        semaforos = []
        conteo_semaforo = {'ROJO': 0, 'AMARILLO': 0, 'VERDE': 0, 'GRIS': 0}
        for a in areas:
            info = calcular_semaforo_area(a)
            conteo_semaforo[info['estado']] = conteo_semaforo.get(info['estado'], 0) + 1
            semaforos.append({'area': a, 'info': info})

        context['semaforos'] = semaforos
        context['conteo_semaforo'] = conteo_semaforo
        context['finanzas_resumen'] = consolidar_metricas_financieras(tareas_qs)
        context['total_proyectos'] = proyectos_qs.count()
        context['total_tareas'] = tareas_qs.count()

        # Matrices comparativas unificadas (ex-módulo Reportes)
        eje_id = self.request.GET.get('eje')
        ejes_activos = Eje.objects.filter(activo=True).order_by('nombre')
        if eje_id:
            ejes_activos = ejes_activos.filter(pk=eje_id)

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

        matriz_areas = []
        for a in areas:
            tareas_area = tareas_qs.filter(area_principal=a)
            propias_proy = proyectos_qs.filter(secretaria_responsable=a).count()
            comp_proy = proyectos_qs.filter(
                direcciones_intervinientes__area=a
            ).exclude(secretaria_responsable=a).distinct().count()
            propias_tar = tareas_area.count()
            comp_tar = tareas_qs.filter(
                Q(direcciones_invitadas__area=a) | Q(area_principal=a, es_otra=True)
            ).distinct().count()
            matriz_areas.append({
                'area': a,
                'semaforo': calcular_semaforo_area(a),
                'finanzas': consolidar_metricas_financieras(tareas_area),
                'propias_proyectos': propias_proy,
                'compartidos_proyectos': comp_proy,
                'propias_tareas': propias_tar,
                'compartidas_tareas': comp_tar,
            })
        context['matriz_areas'] = matriz_areas

        barrio_id = self.request.GET.get('barrio')
        matriz_barrios = consolidar_impacto_barrial()
        if barrio_id:
            matriz_barrios = [b for b in matriz_barrios if str(b['barrio'].pk) == str(barrio_id)]
        context['matriz_barrios'] = matriz_barrios

        context['matriz_proyectos'] = [
            {'proyecto': p, 'semaforo': calcular_semaforo_proyecto(p)}
            for p in proyectos_list
        ]

        # Catálogos para filtros
        context['ejes'] = Eje.objects.filter(activo=True).order_by('nombre')
        context['proyectos'] = queryset_proyectos_visibles(user).order_by('nombre')
        context['secretarias'] = Area.objects.filter(activo=True).order_by('nombre')
        context['direcciones'] = Direccion.objects.filter(activo=True).select_related('area')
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
        data = _construir_datasets_estadisticas(tareas_qs, proyectos_qs)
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
        datasets = _construir_datasets_estadisticas(tareas_qs, proyectos_qs)

        context['fecha_hora_generado'] = datetime.now().strftime("%d/%m/%Y, %H:%M:%S")
        context['finanzas'] = consolidar_metricas_financieras(tareas_qs)
        context['tareas'] = tareas_qs[:50]
        context['proyectos'] = proyectos_qs[:30]
        context['datasets'] = datasets
        return context
