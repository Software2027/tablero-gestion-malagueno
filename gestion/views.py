"""
Vistas del Tablero de Gestión Municipal Malagueño 4.0.
Implementa vistas basadas en clases (CBV) con control de acceso por roles.
"""

from django.shortcuts import render, get_object_or_404, redirect
from django.views.generic import View, TemplateView, ListView, CreateView, UpdateView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView, LogoutView
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.urls import reverse_lazy, reverse
from django.http import JsonResponse, HttpResponseForbidden
from django.utils import timezone
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from urllib.parse import urlencode

from .models import (
    Tarea, Area, Direccion, Barrio, ComentarioActualizacion,
    ArchivoAdjunto, AuditLog, PerfilUsuario, Eje, Proyecto,
    AmpliacionProyecto, ReconduccionTarea, EventoAgenda, Notificacion
)
from .forms import (
    TareaForm,
    SeguimientoRapidoForm,
    ValidacionResolucionForm,
    ComentarioForm,
    ArchivoAdjuntoForm,
    ActualizacionSeguimientoForm
)
from .utils import (
    obtener_kpis_dashboard, calcular_semaforo_area,
    consolidar_metricas_financieras, consolidar_impacto_barrial,
    puede, get_rol, es_dev, queryset_tareas_visibles, queryset_proyectos_visibles,
    _redirigir_sin_perfil, calcular_semaforo_proyecto, PermisoRequeridoMixin,
    denegar_permiso, usuarios_por_roles, usuarios_responsables_tarea, notificar_usuarios,
    dependencias_permitidas_para_usuario,
    queryset_tareas_propias, queryset_tareas_supervision, queryset_tareas_compartidas,
    queryset_proyectos_propios, queryset_proyectos_compartidos,
    tiene_supervision_tareas, verificar_inicio_automatico_proyecto,
    verificar_cierre_automatico_proyecto,
    marcar_notificaciones_leidas_por_url, usuarios_superiores_para_respuesta,
    formatear_firmante_usuario, puede_participar_chat_proyecto,
)


# ==============================================================================
# MIXINS DE SEGURIDAD Y ÁMBITO POR ROL
# ==============================================================================
class ScopeTareaQuerysetMixin:
    """
    Filtra el QuerySet de tareas de acuerdo al rol del usuario mediante `queryset_tareas_visibles`.
    """
    def get_queryset(self):
        return queryset_tareas_visibles(self.request.user)


# ==============================================================================
# AUTENTICACIÓN
# ==============================================================================
class MunicipalLoginView(LoginView):
    template_name = 'gestion/auth/login.html'
    redirect_authenticated_user = True

    def form_valid(self, form):
        user = form.get_user()
        if get_rol(user) is None:
            messages.error(self.request, "Su usuario no posee un perfil activo asignado. Contacte al administrador.")
            return redirect('login')
        return super().form_valid(form)

    def get_success_url(self):
        if get_rol(self.request.user) == PerfilUsuario.Rol.PUBLICO:
            return reverse('gestion:estadisticas_dashboard')
        return reverse('panel_ejecutivo')


# ==============================================================================
# 1. PANEL EJECUTIVO (DASHBOARD)
# ==============================================================================
class PanelEjecutivoView(PermisoRequeridoMixin, TemplateView):
    template_name = 'gestion/panel/panel_ejecutivo.html'
    LIMITE_COLUMNA = 5

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and get_rol(request.user) == PerfilUsuario.Rol.PUBLICO:
            return redirect('gestion:estadisticas_dashboard')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        usuario = self.request.user
        rol = get_rol(usuario)
        params = self.request.GET

        es_rol_global = rol in (
            PerfilUsuario.Rol.DEV,
            PerfilUsuario.Rol.INTENDENCIA,
            PerfilUsuario.Rol.ASESORIA,
        )
        es_secretaria_rol = (rol == PerfilUsuario.Rol.SECRETARIA)
        es_direccion_rol = (rol == PerfilUsuario.Rol.DIRECCION)
        es_subdireccion_rol = (rol == PerfilUsuario.Rol.SUBDIRECCION)
        es_publico_rol = (rol == PerfilUsuario.Rol.PUBLICO)

        proyectos_base = queryset_proyectos_visibles(usuario)
        tareas_base = queryset_tareas_visibles(usuario)

        # Filtro por alcance (solo para roles operativos)
        mostrar_sup = tiene_supervision_tareas(usuario)
        alcance = params.get('alcance', 'todas').strip()
        if alcance == 'propias' and (es_secretaria_rol or es_direccion_rol or es_subdireccion_rol):
            proyectos_qs = queryset_proyectos_propios(usuario)
            tareas_qs = queryset_tareas_propias(usuario)
        elif alcance == 'supervision' and mostrar_sup:
            proyectos_qs = queryset_proyectos_compartidos(usuario)
            tareas_qs = queryset_tareas_supervision(usuario)
        elif alcance == 'compartidas' and (es_secretaria_rol or es_direccion_rol or es_subdireccion_rol):
            proyectos_qs = queryset_proyectos_compartidos(usuario)
            tareas_qs = queryset_tareas_compartidas(usuario)
        else:
            alcance = 'todas'
            proyectos_qs = proyectos_base
            tareas_qs = tareas_base

        proyectos_qs = proyectos_qs.select_related(
            'eje', 'secretaria_responsable'
        ).prefetch_related('direcciones_intervinientes')
        tareas_qs = tareas_qs.select_related(
            'proyecto', 'proyecto__eje', 'area_principal', 'direccion'
        ).prefetch_related('areas_intervinientes', 'direcciones_invitadas')

        # Filtros comunes / por rol
        q = params.get('q', '').strip()
        eje_id = params.get('eje', '').strip()
        proyecto_id = params.get('proyecto', '').strip()
        secretaria_id = params.get('secretaria', '').strip()
        direccion_id = params.get('direccion', '').strip()
        fecha_desde = params.get('fecha_desde', '').strip()
        fecha_hasta = params.get('fecha_hasta', '').strip()
        solo_prioritario = params.get('prioritario') == '1'
        solo_vencidas = params.get('vencidas') == '1'

        if q:
            proyectos_qs = proyectos_qs.filter(
                Q(nombre__icontains=q) | Q(descripcion__icontains=q)
            )
            tareas_qs = tareas_qs.filter(
                Q(titulo__icontains=q) | Q(descripcion__icontains=q) | Q(proyecto__nombre__icontains=q)
            )
        if eje_id:
            proyectos_qs = proyectos_qs.filter(eje_id=eje_id)
            tareas_qs = tareas_qs.filter(proyecto__eje_id=eje_id)
        if proyecto_id:
            proyectos_qs = proyectos_qs.filter(pk=proyecto_id)
            tareas_qs = tareas_qs.filter(proyecto_id=proyecto_id)
        if secretaria_id and (es_rol_global or es_publico_rol):
            proyectos_qs = proyectos_qs.filter(
                Q(secretaria_responsable_id=secretaria_id)
                | Q(direcciones_intervinientes__area_id=secretaria_id)
                | Q(tareas__areas_intervinientes__id=secretaria_id)
                | Q(tareas__direcciones_invitadas__area_id=secretaria_id)
            ).distinct()
            tareas_qs = tareas_qs.filter(
                Q(area_principal_id=secretaria_id)
                | Q(areas_intervinientes__id=secretaria_id)
                | Q(direcciones_invitadas__area_id=secretaria_id)
            ).distinct()
        if direccion_id and (es_rol_global or es_secretaria_rol or es_direccion_rol):
            proyectos_qs = proyectos_qs.filter(
                Q(direcciones_intervinientes__id=direccion_id)
                | Q(tareas__direccion_id=direccion_id)
                | Q(tareas__direcciones_invitadas__id=direccion_id)
            ).distinct()
            tareas_qs = tareas_qs.filter(
                Q(direccion_id=direccion_id) | Q(direcciones_invitadas__id=direccion_id)
            ).distinct()
        if fecha_desde:
            proyectos_qs = proyectos_qs.filter(fecha_programada__gte=fecha_desde)
            tareas_qs = tareas_qs.filter(fecha_limite__gte=fecha_desde)
        if fecha_hasta:
            proyectos_qs = proyectos_qs.filter(fecha_programada__lte=fecha_hasta)
            tareas_qs = tareas_qs.filter(fecha_limite__lte=fecha_hasta)
        if solo_prioritario and es_rol_global:
            proyectos_qs = proyectos_qs.filter(es_prioritario_intendencia=True)
            tareas_qs = tareas_qs.filter(
                Q(prioritario_intendencia=True) | Q(proyecto__es_prioritario_intendencia=True)
            )
        if solo_vencidas and not es_publico_rol:
            hoy = date.today()
            proyectos_qs = proyectos_qs.filter(fecha_programada__lt=hoy).exclude(
                estado__in=[Proyecto.Estado.FINALIZADO, Proyecto.Estado.CANCELADO]
            )
            tareas_qs = tareas_qs.filter(fecha_limite__lt=hoy).exclude(
                estado=Tarea.ESTADO_FINALIZADA
            )

        # 1. KPIs recalculados sobre el queryset filtrado
        hoy = date.today()
        context['kpis'] = {
            'total': tareas_qs.count(),
            'pendientes': tareas_qs.filter(estado=Tarea.ESTADO_PENDIENTE).count(),
            'en_ejecucion': tareas_qs.filter(estado=Tarea.ESTADO_EN_EJECUCION).count(),
            'bloqueadas': tareas_qs.filter(estado=Tarea.ESTADO_BLOQUEADA).count(),
            'para_validar': tareas_qs.filter(estado=Tarea.ESTADO_PARA_VALIDAR).count(),
            'finalizadas': tareas_qs.filter(estado=Tarea.ESTADO_FINALIZADA).count(),
            'vencidas': tareas_qs.filter(fecha_limite__lt=hoy).exclude(estado=Tarea.ESTADO_FINALIZADA).count(),
        }

        def _pct_cumpl(qs_in):
            tot = qs_in.count()
            fin = qs_in.filter(estado=Tarea.ESTADO_FINALIZADA).count() if tot else 0
            return (round((fin / tot) * 100, 1) if tot else 0.0), tot

        if es_secretaria_rol or es_direccion_rol or es_subdireccion_rol:
            perfil = getattr(usuario, 'perfil', None)
            sec_u = (perfil.secretaria or perfil.area) if perfil else None
            dir_u = perfil.direccion if perfil else None
            etiqueta_c = dir_u.nombre if dir_u else (sec_u.codigo if sec_u else 'Mi Área')
            prop_pct, prop_tot = _pct_cumpl(
                tareas_qs.filter(pk__in=queryset_tareas_propias(usuario).values('pk'))
            )
            comp_pct, comp_tot = _pct_cumpl(
                tareas_qs.filter(pk__in=queryset_tareas_compartidas(usuario).values('pk'))
            )
            sup_pct, sup_tot = (
                _pct_cumpl(tareas_qs.filter(pk__in=queryset_tareas_supervision(usuario).values('pk')))
                if mostrar_sup else (0.0, 0)
            )
        else:
            etiqueta_c = 'Global'
            if direccion_id and direccion_id.isdigit():
                d_obj = Direccion.objects.filter(pk=int(direccion_id)).first()
                if d_obj:
                    etiqueta_c = d_obj.nombre
            elif secretaria_id and secretaria_id.isdigit():
                a_obj = Area.objects.filter(pk=int(secretaria_id)).first()
                if a_obj:
                    etiqueta_c = a_obj.codigo
            prop_pct, prop_tot = _pct_cumpl(tareas_qs)
            comp_pct, comp_tot = _pct_cumpl(
                tareas_qs.filter(Q(es_otra=True) | Q(direcciones_invitadas__isnull=False)).distinct()
            )
            sup_pct, sup_tot = 0.0, 0

        context['resumen_cumplimiento'] = {
            'etiqueta': etiqueta_c,
            'propio_pct': prop_pct,
            'propio_total': prop_tot,
            'comp_pct': comp_pct,
            'comp_total': comp_tot,
            'sup_pct': sup_pct,
            'sup_total': sup_tot,
        }

        # Parámetros compartidos para arrastrar filtros al hacer clic en "Ver los N ->"
        base_proy_params = {}
        base_tarea_params = {}
        if q:
            base_proy_params['q'] = q
            base_tarea_params['q'] = q
        if eje_id:
            base_proy_params['eje'] = eje_id
            base_tarea_params['eje'] = eje_id
        if proyecto_id:
            base_tarea_params['proyecto'] = proyecto_id
        if secretaria_id and (es_rol_global or es_publico_rol):
            base_proy_params['secretaria'] = secretaria_id
            base_tarea_params['area'] = secretaria_id
        if direccion_id and (es_rol_global or es_secretaria_rol or es_direccion_rol):
            base_proy_params['direccion'] = direccion_id
            base_tarea_params['direccion'] = direccion_id
        if fecha_desde:
            base_proy_params['fecha_desde'] = fecha_desde
            base_tarea_params['fecha_desde'] = fecha_desde
        if fecha_hasta:
            base_proy_params['fecha_hasta'] = fecha_hasta
            base_tarea_params['fecha_hasta'] = fecha_hasta
        if solo_prioritario and es_rol_global:
            base_proy_params['prioritario'] = '1'
            base_tarea_params['prioritario'] = '1'
        if solo_vencidas and not es_publico_rol:
            base_tarea_params['vencidas'] = '1'
        if alcance in ('propias', 'supervision', 'compartidas'):
            if alcance == 'propias':
                base_proy_params['bandeja'] = 'mia'
                base_tarea_params['bandeja'] = 'mia'
            elif alcance == 'supervision':
                base_proy_params['bandeja'] = 'compartidas'
                base_tarea_params['bandeja'] = 'supervision'
            elif alcance == 'compartidas':
                base_proy_params['bandeja'] = 'compartidas'
                base_tarea_params['bandeja'] = 'compartidas'

        # 2. Proyectos agrupados por estado (máximo LIMITE_COLUMNA por columna)
        estados_proy_config = [
            (Proyecto.Estado.PLANIFICADO, 'Planificado', '#475569', '#f8fafc', 'fa-compass-drafting'),
            (Proyecto.Estado.EN_EJECUCION, 'En Ejecución', '#0284c7', '#f0f9ff', 'fa-gears'),
            (Proyecto.Estado.BLOQUEADO, 'Bloqueado', '#d97706', '#fffbeb', 'fa-triangle-exclamation'),
            (Proyecto.Estado.PARA_VALIDAR, 'Para Validar', '#7c3aed', '#f5f3ff', 'fa-shield-halved'),
            (Proyecto.Estado.FINALIZADO, 'Finalizado', '#16a34a', '#f0fdf4', 'fa-circle-check'),
        ]
        if es_publico_rol:
            estados_proy_config = [c for c in estados_proy_config if c[0] == Proyecto.Estado.FINALIZADO]

        proyectos_por_estado = []
        proy_list_url = reverse('gestion:proyecto_list')
        for est_cod, est_nom, color_hex, color_bg, icono in estados_proy_config:
            qs_est = proyectos_qs.filter(estado=est_cod)
            total_est = qs_est.count()
            items = list(qs_est[:self.LIMITE_COLUMNA])
            q_params = {**base_proy_params, 'estado': est_cod}
            proyectos_por_estado.append({
                'codigo': est_cod,
                'nombre': est_nom,
                'color_hex': color_hex,
                'color_bg': color_bg,
                'icono': icono,
                'total': total_est,
                'items': items,
                'hay_mas': total_est > self.LIMITE_COLUMNA,
                'url_ver_todos': f"{proy_list_url}?{urlencode(q_params)}",
            })
        context['proyectos_por_estado'] = proyectos_por_estado
        context['total_proyectos_visibles'] = proyectos_qs.count()

        # 3. Tareas agrupadas por estado (máximo LIMITE_COLUMNA por columna)
        estados_tarea_config = [
            (Tarea.ESTADO_PENDIENTE, 'Pendiente', '#64748b', '#f8fafc', 'fa-hourglass-start'),
            (Tarea.ESTADO_EN_EJECUCION, 'En Ejecución', '#0284c7', '#f0f9ff', 'fa-spinner'),
            (Tarea.ESTADO_BLOQUEADA, 'Bloqueada', '#dc2626', '#fef2f2', 'fa-ban'),
            (Tarea.ESTADO_PARA_VALIDAR, 'Para Validar', '#7c3aed', '#f5f3ff', 'fa-clipboard-check'),
            (Tarea.ESTADO_FINALIZADA, 'Finalizada', '#16a34a', '#f0fdf4', 'fa-circle-check'),
        ]
        if es_publico_rol:
            estados_tarea_config = [c for c in estados_tarea_config if c[0] == Tarea.ESTADO_FINALIZADA]

        tareas_por_estado = []
        tareas_list_url = reverse('tareas_lista')
        for est_cod, est_nom, color_hex, color_bg, icono in estados_tarea_config:
            qs_est = tareas_qs.filter(estado=est_cod)
            total_est = qs_est.count()
            items = list(qs_est[:self.LIMITE_COLUMNA])
            q_params = {**base_tarea_params, 'estado': est_cod}
            tareas_por_estado.append({
                'codigo': est_cod,
                'nombre': est_nom,
                'color_hex': color_hex,
                'color_bg': color_bg,
                'icono': icono,
                'total': total_est,
                'items': items,
                'hay_mas': total_est > self.LIMITE_COLUMNA,
                'url_ver_todos': f"{tareas_list_url}?{urlencode(q_params)}",
            })
        context['tareas_por_estado'] = tareas_por_estado

        # 4. Indicadores de Proyectos y Tareas Compartidos / Colaborativos (sin duplicar bloques)
        proy_comp_qs = proyectos_qs.filter(
            Q(direcciones_intervinientes__isnull=False) | Q(tareas__es_otra=True)
        ).distinct()
        tareas_comp_qs = tareas_qs.filter(
            Q(es_otra=True) | Q(direcciones_invitadas__isnull=False) | Q(areas_intervinientes__isnull=False)
        ).distinct()
        context['proyectos_compartidos_ids'] = set(proy_comp_qs.values_list('pk', flat=True))
        context['proyectos_compartidos_count'] = proy_comp_qs.count()
        context['tareas_compartidas_count'] = tareas_comp_qs.count()

        # 5. Alertas rápidas de gestión (para Intendencia / Asesoría)
        context['proyectos_por_validar'] = list(proyectos_qs.filter(estado=Proyecto.Estado.PARA_VALIDAR)[:self.LIMITE_COLUMNA])
        context['tareas_por_validar'] = list(tareas_qs.filter(estado=Tarea.ESTADO_PARA_VALIDAR)[:self.LIMITE_COLUMNA])
        context['tareas_vencidas_recientes'] = list(
            tareas_qs.filter(fecha_limite__lt=hoy).exclude(estado=Tarea.ESTADO_FINALIZADA)[:self.LIMITE_COLUMNA]
        )

        # 6. Catálogos y flags para barra de filtros según rol
        context['es_rol_global_panel'] = es_rol_global
        context['es_secretaria_panel'] = es_secretaria_rol
        context['es_direccion_panel'] = es_direccion_rol
        context['es_subdireccion_panel'] = es_subdireccion_rol
        context['es_publico_panel'] = es_publico_rol
        context['es_validador_panel'] = rol in (PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA)
        context['mostrar_supervision_panel'] = mostrar_sup
        context['limite_columna'] = self.LIMITE_COLUMNA

        context['ejes_filtro'] = Eje.objects.filter(activo=True).order_by('nombre')
        context['proyectos_filtro'] = proyectos_base.order_by('nombre')
        if es_rol_global or es_publico_rol:
            context['secretarias_filtro'] = Area.objects.filter(activo=True).order_by('nombre')
        else:
            context['secretarias_filtro'] = Area.objects.none()

        if es_rol_global:
            context['direcciones_filtro'] = Direccion.objects.filter(activo=True).select_related('area', 'padre').order_by('area__nombre', 'orden', 'nombre')
        elif es_secretaria_rol or es_direccion_rol:
            context['direcciones_filtro'] = dependencias_permitidas_para_usuario(usuario, incluir_propia=True).select_related('area', 'padre')
        else:
            context['direcciones_filtro'] = Direccion.objects.none()

        context['filtros_activos'] = params
        context['hay_filtros_activos'] = any(
            params.get(k) for k in ('q', 'eje', 'proyecto', 'secretaria', 'direccion', 'fecha_desde', 'fecha_hasta', 'prioritario', 'vencidas')
        ) or alcance != 'todas'

        return context


# ==============================================================================
# 2. GESTIÓN DE TAREAS (LISTADO Y FILTROS)
# ==============================================================================
class TareasListView(PermisoRequeridoMixin, ScopeTareaQuerysetMixin, ListView):
    model = Tarea
    template_name = 'gestion/tareas/tareas_lista.html'
    context_object_name = 'tareas'
    paginate_by = 15
    permiso_requerido = 'ver_tarea'

    def _usa_bandejas(self):
        return get_rol(self.request.user) in (
            PerfilUsuario.Rol.SECRETARIA,
            PerfilUsuario.Rol.DIRECCION,
            PerfilUsuario.Rol.SUBDIRECCION,
        )

    def _resolver_bandeja(self):
        if not self._usa_bandejas():
            return 'mia'
        user = self.request.user
        tiene_sup = tiene_supervision_tareas(user)
        bandeja = self.request.GET.get('bandeja')
        if bandeja == 'compartidas':
            return 'compartidas'
        if bandeja == 'supervision' and tiene_sup:
            return 'supervision'
        if bandeja == 'mia':
            return 'mia'
        if (
            get_rol(user) == PerfilUsuario.Rol.SECRETARIA
            and tiene_sup
            and not queryset_tareas_propias(user).exists()
            and queryset_tareas_supervision(user).exists()
        ):
            return 'supervision'
        return 'mia'

    def get_queryset(self):
        if not self._usa_bandejas():
            qs = queryset_tareas_visibles(self.request.user)
        else:
            bandeja = self._resolver_bandeja()
            if bandeja == 'compartidas':
                qs = queryset_tareas_compartidas(self.request.user)
            elif bandeja == 'supervision':
                qs = queryset_tareas_supervision(self.request.user)
            else:
                qs = queryset_tareas_propias(self.request.user)
        qs = qs.select_related(
            'proyecto', 'proyecto__eje', 'area_principal', 'barrio_principal', 'direccion'
        )

        # Búsqueda por texto
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(titulo__icontains=q) |
                Q(responsable_operativo__icontains=q) |
                Q(descripcion__icontains=q) |
                Q(proyecto__nombre__icontains=q)
            )

        # Filtro de Proyecto y Eje
        proyecto_id = self.request.GET.get('proyecto')
        if proyecto_id:
            qs = qs.filter(proyecto_id=proyecto_id)

        eje_id = self.request.GET.get('eje')
        if eje_id:
            qs = qs.filter(proyecto__eje_id=eje_id)

        # Filtro de Área y Dirección
        area_id = self.request.GET.get('area')
        if area_id:
            qs = qs.filter(area_principal_id=area_id)

        dir_id = self.request.GET.get('direccion')
        if dir_id:
            qs = qs.filter(Q(direccion_id=dir_id) | Q(direcciones_invitadas__id=dir_id)).distinct()

        # Filtro de Estado
        estado = self.request.GET.get('estado')
        if estado:
            qs = qs.filter(estado=estado)

        # Filtro de Prioridad
        prioridad = self.request.GET.get('prioridad')
        if prioridad:
            qs = qs.filter(prioridad=prioridad)

        # Filtro "Prioritario Intendencia"
        if self.request.GET.get('prioritario') == '1':
            qs = qs.filter(Q(prioritario_intendencia=True) | Q(proyecto__es_prioritario_intendencia=True))

        # Filtro "es_otra"
        if self.request.GET.get('es_otra') == '1':
            qs = qs.filter(es_otra=True)

        # Filtro "Solo Vencidas"
        if self.request.GET.get('vencidas') == '1':
            hoy = date.today()
            qs = qs.filter(fecha_limite__lt=hoy).exclude(estado=Tarea.ESTADO_FINALIZADA)

        # Rango de fecha programada (fecha_limite)
        fecha_desde = self.request.GET.get('fecha_desde')
        if fecha_desde:
            qs = qs.filter(fecha_limite__gte=fecha_desde)

        fecha_hasta = self.request.GET.get('fecha_hasta')
        if fecha_hasta:
            qs = qs.filter(fecha_limite__lte=fecha_hasta)

        # Orden por estado operativo (Pendiente -> En Ejecución -> Bloqueada -> Para Validar -> Finalizada),
        # y dentro de cada estado: vencidas/prioritarias primero y fecha límite ascendente
        orden_estados = {
            Tarea.ESTADO_PENDIENTE: 0,
            Tarea.ESTADO_EN_EJECUCION: 1,
            Tarea.ESTADO_BLOQUEADA: 2,
            Tarea.ESTADO_PARA_VALIDAR: 3,
            Tarea.ESTADO_FINALIZADA: 4,
        }
        tareas_ordenadas = sorted(
            qs,
            key=lambda t: (
                orden_estados.get(t.estado, 9),
                0 if t.esta_vencida else 1,
                0 if t.prioritario_intendencia else 1,
                t.fecha_limite or date.max,
                -t.id,
            )
        )
        return tareas_ordenadas

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        usa_bandejas = self._usa_bandejas()
        mostrar_sup = usa_bandejas and tiene_supervision_tareas(user)
        context['usa_bandejas'] = usa_bandejas
        context['bandeja_activa'] = self._resolver_bandeja()
        context['mostrar_bandeja_supervision'] = mostrar_sup
        context['count_bandeja_mia'] = queryset_tareas_propias(user).count() if usa_bandejas else 0
        context['count_bandeja_supervision'] = queryset_tareas_supervision(user).count() if mostrar_sup else 0
        context['count_bandeja_compartidas'] = queryset_tareas_compartidas(user).count() if usa_bandejas else 0
        params_sin_page = self.request.GET.copy()
        params_sin_page.pop('page', None)
        context['querystring_sin_page'] = params_sin_page.urlencode()
        rol_u = get_rol(user)
        es_sup_fin = rol_u in (PerfilUsuario.Rol.ASESORIA, PerfilUsuario.Rol.INTENDENCIA)
        context['tareas_editables_ids'] = {
            t.pk for t in context['tareas']
            if puede(user, 'editar_tarea', t) and (t.estado != Tarea.ESTADO_FINALIZADA or es_sup_fin)
        }
        context['proyectos'] = queryset_proyectos_visibles(user).order_by('nombre')
        context['ejes'] = Eje.objects.filter(activo=True).order_by('nombre')
        context['areas'] = Area.objects.filter(activo=True)
        context['direcciones'] = Direccion.objects.filter(activo=True).select_related('area')
        context['estados'] = Tarea.ESTADOS_CHOICES
        context['prioridades'] = Tarea.PRIORIDADES_CHOICES
        context['filtros_activos'] = self.request.GET
        return context


# ==============================================================================
# 3. CREACIÓN Y EDICIÓN DE TAREAS
# ==============================================================================
class TareaCreateView(PermisoRequeridoMixin, CreateView):
    model = Tarea
    form_class = TareaForm
    template_name = 'gestion/tareas/tarea_form_modal.html'
    success_url = reverse_lazy('tareas_lista')
    permiso_requerido = 'crear_tarea'

    def get_initial(self):
        initial = super().get_initial()
        proy_id = self.request.GET.get('proyecto')
        if proy_id:
            initial['proyecto'] = proy_id
        return initial

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['usuario'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        import json
        from gestion.models import Direccion, Barrio
        
        return _enriquecer_contexto_form_tarea(context, self.request.user)

    def form_valid(self, form):
        # Inyectar usuario actual para auditoría (AuditLog)
        form.instance._current_user = self.request.user
        messages.success(self.request, "Tarea creada exitosamente.")
        response = super().form_valid(form)
        notificar_usuarios(
            usuarios_responsables_tarea(self.object),
            Notificacion.Tipo.TAREA_PENDIENTE,
            f"Nueva tarea asignada: {self.object.titulo}",
            f"Se creó la tarea '{self.object.titulo}' en el proyecto '{self.object.proyecto.nombre}' (estado: {self.object.get_estado_display()}).",
            url_destino=reverse('tarea_seguimiento', kwargs={'pk': self.object.pk}),
            excluir_user=self.request.user,
        )
        return response


def _enriquecer_contexto_form_tarea(context, user, tarea_actual=None):
    """Carga los mapas JSON de direcciones, barrios y presupuesto de proyectos para TareaForm."""
    import json
    from gestion.models import Direccion, Barrio

    rol = get_rol(user)
    incluir_propia = not (rol == PerfilUsuario.Rol.DIRECCION and tarea_actual is None)
    deps_permitidas = dependencias_permitidas_para_usuario(user, incluir_propia=incluir_propia)
    if rol == PerfilUsuario.Rol.DIRECCION and not deps_permitidas.exists():
        deps_permitidas = dependencias_permitidas_para_usuario(user, incluir_propia=True)

    mapa_dir = {}
    for d in deps_permitidas:
        area_id = str(d.area_id)
        if area_id not in mapa_dir:
            mapa_dir[area_id] = []
        mapa_dir[area_id].append({'id': d.id, 'nombre': d.nombre})
    context['mapa_direcciones_json'] = json.dumps(mapa_dir)

    mapa_barrios = {}
    for b in Barrio.objects.all():
        mapa_barrios[str(b.id)] = {
            'id': b.id,
            'nombre': b.nombre,
            'tipo': b.tipo_urbanizacion,
            'viviendas': b.cantidad_viviendas,
            'poblacion': b.poblacion_estimada,
        }
    context['mapa_barrios_json'] = json.dumps(mapa_barrios)

    mapa_proyectos = {}
    for p in queryset_proyectos_visibles(user).select_related('secretaria_responsable').prefetch_related('tareas', 'direcciones_intervinientes__area'):
        tareas_otras = [
            t for t in p.tareas.all()
            if not t.archivado and (tarea_actual is None or t.pk != tarea_actual.pk)
        ]
        comprometido = sum((float(t.monto_contractual_actualizado or 0) for t in tareas_otras), 0.0)
        mca = float(p.mca_calculado or 0)

        dirs_interv = [d for d in p.direcciones_intervinientes.all() if d.activo]
        secs_dict = {}
        if p.secretaria_responsable_id and p.secretaria_responsable.activo:
            secs_dict[p.secretaria_responsable_id] = {
                'id': p.secretaria_responsable_id,
                'nombre': p.secretaria_responsable.nombre,
            }
        for d in dirs_interv:
            if d.area_id and d.area_id not in secs_dict and d.area.activo:
                secs_dict[d.area_id] = {
                    'id': d.area_id,
                    'nombre': d.area.nombre,
                }

        mapa_proyectos[str(p.pk)] = {
            'id': p.pk,
            'nombre': p.nombre,
            'mca': mca,
            'comprometido_otras': comprometido,
            'disponible': mca - comprometido,
            'fecha_programada': p.fecha_programada.isoformat() if p.fecha_programada else '',
            'fecha_programada_str': p.fecha_programada.strftime('%d/%m/%Y') if p.fecha_programada else '',
            'secretaria_id': p.secretaria_responsable_id,
            'secretarias': sorted(secs_dict.values(), key=lambda x: x['nombre']),
            'direcciones_intervinientes': [
                {'id': d.pk, 'nombre': d.nombre, 'area_id': d.area_id}
                for d in dirs_interv
            ],
        }
    context['mapa_proyectos_json'] = json.dumps(mapa_proyectos)
    context['es_rol_superior_tarea'] = rol in (
        PerfilUsuario.Rol.DEV, PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA
    )
    return context


class TareaUpdateView(PermisoRequeridoMixin, UpdateView):
    model = Tarea
    form_class = TareaForm
    template_name = 'gestion/tareas/tarea_form_modal.html'
    success_url = reverse_lazy('tareas_lista')

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if get_rol(request.user) is None:
            return _redirigir_sin_perfil(request)

        tarea = self.get_object()
        usuario = request.user
        rol = get_rol(usuario)

        # Regla 1: Permiso RBAC para editar la tarea
        if not puede(usuario, 'editar_tarea', tarea):
            return denegar_permiso(request, "No tiene permisos para modificar la estructura o presupuesto de esta tarea. Puede registrar avances desde Seguimiento.")

        # Regla 2: Si está 'PARA_VALIDAR' y no es rol superior, queda en modo solo lectura estricto
        if rol not in (PerfilUsuario.Rol.ASESORIA, PerfilUsuario.Rol.INTENDENCIA) and tarea.estado in (Tarea.ESTADO_PARA_VALIDAR, Tarea.ESTADO_FINALIZADA):
            estado_txt = 'Finalizada' if tarea.estado == Tarea.ESTADO_FINALIZADA else 'Para Validar'
            messages.warning(request, f'La tarea "#{tarea.id}" está en estado "{estado_txt}" y se encuentra en modo solo lectura.')
            return redirect('tarea_seguimiento', pk=tarea.pk)

        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['usuario'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        import json
        from gestion.models import Direccion, Barrio
        
        return _enriquecer_contexto_form_tarea(context, self.request.user, tarea_actual=self.object)

    def form_valid(self, form):
        tarea_previa = Tarea.objects.get(pk=self.object.pk)
        anteriores_ids = {u.pk for u in usuarios_responsables_tarea(tarea_previa)}

        # Inyectar usuario actual para auditoría (AuditLog)
        form.instance._current_user = self.request.user
        response = super().form_valid(form)

        nuevos_usuarios = [
            u for u in usuarios_responsables_tarea(self.object)
            if u.pk not in anteriores_ids
        ]
        if nuevos_usuarios:
            proy_nombre = self.object.proyecto.nombre if self.object.proyecto_id else 'Sin proyecto'
            notificar_usuarios(
                nuevos_usuarios,
                Notificacion.Tipo.TAREA_PENDIENTE,
                f"Nueva asignación en tarea: {self.object.titulo}",
                f"Tu área fue incorporada a la tarea '{self.object.titulo}' del proyecto '{proy_nombre}'.",
                url_destino=reverse('tarea_seguimiento', kwargs={'pk': self.object.pk}),
                excluir_user=self.request.user,
            )

        if self.object.estado in (Tarea.ESTADO_EN_EJECUCION, Tarea.ESTADO_PARA_VALIDAR, Tarea.ESTADO_FINALIZADA):
            verificar_inicio_automatico_proyecto(self.object.proyecto, self.request.user)
        if self.object.estado == Tarea.ESTADO_FINALIZADA:
            verificar_cierre_automatico_proyecto(self.object.proyecto, self.request.user)
        messages.success(self.request, "Tarea actualizada exitosamente.")
        return response


class TareaArchivarView(PermisoRequeridoMixin, View):
    """Soft Delete lógico de tareas."""
    def post(self, request, pk):
        tarea = get_object_or_404(Tarea, pk=pk)
        usuario = request.user

        if not puede(usuario, 'editar_tarea', tarea):
            return HttpResponseForbidden("No tiene permisos para archivar esta tarea.")

        tarea._current_user = usuario
        tarea.archivado = True
        tarea.save()
        messages.info(request, f'La tarea "#{tarea.id} - {tarea.titulo}" ha sido archivada.')
        return redirect('tareas_lista')


# ==============================================================================
# 4. MODAL DE SEGUIMIENTO Y EVIDENCIAS MULTIMEDIA
# ==============================================================================
class SeguimientoView(PermisoRequeridoMixin, View):
    """
    Vista unificada de seguimiento y bitácora de novedades con evidencias multimedia.
    Agrupa en un solo paso: comentario, autor/área, archivos adjuntos y requerimientos.
    """
    def get(self, request, pk):
        tarea = get_object_or_404(Tarea, pk=pk)
        if not puede(request.user, 'ver_tarea', tarea):
            return HttpResponseForbidden("No tiene permisos para visualizar el seguimiento de esta tarea.")
        marcar_notificaciones_leidas_por_url(
            request.user,
            reverse('tarea_seguimiento', kwargs={'pk': tarea.pk})
        )
        comentarios = tarea.comentarios.select_related('autor').prefetch_related('archivos').all().order_by('-created_at')
        archivos = tarea.archivos.all().order_by('-subido_el')

        # Firmante institucional automático (nombre + secretaría/dirección/subdirección)
        quien_default = formatear_firmante_usuario(request.user)

        actualizacion_form = ActualizacionSeguimientoForm(initial={'quien_comenta': quien_default})
        seguimiento_rapido_form = SeguimientoRapidoForm(
            instance=tarea,
            usuario=request.user,
            initial={'quien_comenta': quien_default},
        )

        # Armado de eventos para la card de Historial
        historial_eventos = []
        # Evento de creación
        if tarea.created_at:
            historial_eventos.append({
                'titulo': 'Tarea creada en el sistema',
                'fecha': tarea.created_at,
                'detalle': f'Responsable operativo: {tarea.responsable_operativo or "A designar"}'
            })
        
        # Eventos por cada actualización/visita registrada
        for c in comentarios:
            resumen = c.mensaje.split('\n')[0][:65] if c.mensaje else "Actualización registrada"
            firmante = c.quien_comenta or c.autor.get_full_name() or c.autor.username
            historial_eventos.append({
                'titulo': f'{resumen} ({firmante})',
                'fecha': c.created_at,
                'detalle': f'{c.archivos.count()} archivo(s) adjunto(s)' if c.archivos.exists() else 'Sin adjuntos'
            })

        # Eventos de auditoría
        for a in tarea.auditorias.all()[:10]:
            usuario_str = a.usuario.get_full_name() or a.usuario.username if a.usuario else "Sistema"
            if a.entidad == AuditLog.ENTIDAD_RECONDUCCION:
                titulo_ev = 'Reconducción de Tarea'
                detalle_ev = f'{a.valor_nuevo} · Por {usuario_str}'
            elif a.campo_modificado and a.campo_modificado != 'id' and a.valor_nuevo:
                titulo_ev = f'Acción: {a.get_accion_display()} ({a.campo_modificado})'
                detalle_ev = f'{a.valor_nuevo} · Por {usuario_str}'
            else:
                titulo_ev = f'Acción: {a.get_accion_display()}'
                detalle_ev = f'Por {usuario_str}'
            historial_eventos.append({
                'titulo': titulo_ev,
                'fecha': a.timestamp,
                'detalle': detalle_ev,
            })

        # Ordenar eventos cronológicamente (más recientes primero)
        historial_eventos.sort(key=lambda x: x['fecha'], reverse=True)

        rol = get_rol(request.user)
        es_prio_bloqueado = bool(tarea.prioritario_intendencia)
        ampliaciones_proyecto = tarea.proyecto.ampliaciones.all() if tarea.proyecto_id else []
        reconducciones_tarea = tarea.reconducciones.select_related('creado_por').all()
        auditorias = tarea.auditorias.select_related('usuario').all()[:20]

        puede_modificar_estado_actual = (
            tarea.estado != Tarea.ESTADO_FINALIZADA
            or rol in (PerfilUsuario.Rol.ASESORIA, PerfilUsuario.Rol.INTENDENCIA)
        )

        return render(request, 'gestion/tareas/seguimiento_modal.html', {
            'tarea': tarea,
            'comentarios': comentarios,
            'archivos': archivos,
            'actualizacion_form': actualizacion_form,
            'seguimiento_rapido_form': seguimiento_rapido_form,
            'historial_eventos': historial_eventos,
            'ampliaciones_proyecto': ampliaciones_proyecto,
            'reconducciones_tarea': reconducciones_tarea,
            'auditorias': auditorias,
            'es_prioritario_bloqueado': es_prio_bloqueado,
            'puede_finalizar_directo': puede(request.user, 'finalizar_tarea', tarea) and puede_modificar_estado_actual,
            'puede_enviar_validar': puede(request.user, 'actualizar_seguimiento_tarea', tarea) and puede_modificar_estado_actual,
            'puede_actualizar_seguimiento': puede(request.user, 'actualizar_seguimiento_tarea', tarea) and puede_modificar_estado_actual,
            'puede_editar_tarea': puede(request.user, 'editar_tarea', tarea) and puede_modificar_estado_actual,
            'puede_validar_tarea': puede(request.user, 'validar_tarea', tarea),
            'puede_usar_chat': bool(tarea.proyecto_id and puede_participar_chat_proyecto(request.user, tarea.proyecto)),
        })

    def post(self, request, pk):
        tarea = get_object_or_404(Tarea, pk=pk)
        tipo_accion = request.POST.get('tipo_accion')

        if (
            tarea.estado == Tarea.ESTADO_FINALIZADA
            and get_rol(request.user) not in (PerfilUsuario.Rol.ASESORIA, PerfilUsuario.Rol.INTENDENCIA)
            and tipo_accion in ('actualizar_seguimiento', 'finalizar_tarea', 'enviar_validar')
        ):
            return denegar_permiso(
                request,
                "Esta tarea ya está Finalizada. Únicamente Asesoría Técnica o Intendencia pueden editarla."
            )

        if tipo_accion == 'finalizar_tarea':
            if not puede(request.user, 'finalizar_tarea', tarea):
                return HttpResponseForbidden("Esta tarea requiere validación superior (Para Validar).")
            tarea._current_user = request.user
            tarea.estado = Tarea.ESTADO_FINALIZADA
            tarea.save()
            verificar_cierre_automatico_proyecto(tarea.proyecto, request.user)
            messages.success(request, f'Tarea "#{tarea.id}" finalizada correctamente.')
            return redirect('tarea_seguimiento', pk=tarea.pk)

        if tipo_accion == 'enviar_validar':
            if not puede(request.user, 'actualizar_seguimiento_tarea', tarea):
                return denegar_permiso(request, "No tiene permisos para enviar a validar esta tarea.")
            if (tarea.porcentaje_general or Decimal('0.00')) < Decimal('100.00'):
                messages.error(
                    request,
                    f'La tarea "#{tarea.id}" debe tener 100% de avance general antes de enviarse a validar (actual: {tarea.porcentaje_general}%).'
                )
                return redirect('tarea_seguimiento', pk=tarea.pk)
            tarea._current_user = request.user
            tarea.estado = Tarea.ESTADO_PARA_VALIDAR
            tarea.save()
            notificar_usuarios(
                usuarios_por_roles(PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA),
                Notificacion.Tipo.PARA_VALIDAR,
                f"Tarea para validar: {tarea.titulo}",
                f"La tarea '#{tarea.id} - {tarea.titulo}' alcanzó el 100% y fue enviada a validación por {request.user.get_full_name() or request.user.username}.",
                url_destino=reverse('tarea_seguimiento', kwargs={'pk': tarea.pk}),
                excluir_user=request.user,
            )
            messages.info(request, f'Tarea "#{tarea.id}" enviada a revisión ("Para Validar").')
            return redirect('tarea_seguimiento', pk=tarea.pk)

        if not puede(request.user, 'actualizar_seguimiento_tarea', tarea):
            return HttpResponseForbidden("No tiene permisos para actualizar el seguimiento de esta tarea.")

        if tipo_accion == 'actualizar_seguimiento':
            if not puede(request.user, 'actualizar_seguimiento_tarea', tarea):
                return denegar_permiso(request, "No tiene permisos para actualizar el seguimiento de esta tarea.")
            prev_estado = tarea.estado
            prev_gen = tarea.porcentaje_general
            prev_fis = tarea.porcentaje_fisico
            prev_dev = tarea.monto_devengado
            prev_pag = tarea.monto_pagado

            seg_form = SeguimientoRapidoForm(request.POST, instance=tarea, usuario=request.user)
            if seg_form.is_valid():
                with transaction.atomic():
                    obj = seg_form.save(commit=False)
                    obj._current_user = request.user
                    mensaje_txt = seg_form.cleaned_data['mensaje'].strip()
                    if obj.estado == Tarea.ESTADO_BLOQUEADA:
                        obj.observaciones = ((obj.observaciones or '') + f"\n[BLOQUEO {date.today():%d/%m/%Y}]: {mensaje_txt}").strip()
                    obj.save()

                    cambios = []
                    if obj.estado != prev_estado:
                        cambios.append(f"Estado: {obj.get_estado_display()}")
                    if obj.porcentaje_general != prev_gen:
                        cambios.append(f"Avance Gral.: {prev_gen}% -> {obj.porcentaje_general}%")
                    if obj.porcentaje_fisico != prev_fis:
                        cambios.append(f"Avance Físico: {prev_fis}% -> {obj.porcentaje_fisico}%")
                    if obj.monto_devengado != prev_dev:
                        cambios.append(f"Devengado: ${obj.monto_devengado:,.2f}")
                    if obj.monto_pagado != prev_pag:
                        cambios.append(f"Pagado: ${obj.monto_pagado:,.2f}")

                    texto_comentario = f"[{ ' | '.join(cambios) }]\n{mensaje_txt}" if cambios else mensaje_txt
                    quien = formatear_firmante_usuario(request.user)

                    comentario = ComentarioActualizacion.objects.create(
                        tarea=obj,
                        autor=request.user,
                        quien_comenta=quien,
                        mensaje=texto_comentario,
                        requiere_respuesta=bool(seg_form.cleaned_data.get('requiere_respuesta')),
                    )

                    LIMITE_40MB = 40 * 1024 * 1024
                    archivos_guardados = 0
                    for f in request.FILES.getlist('archivos'):
                        if f.size > LIMITE_40MB:
                            messages.warning(request, f'El archivo "{f.name}" supera el límite de 40MB y fue omitido.')
                            continue
                        ArchivoAdjunto.objects.create(
                            tarea=obj,
                            comentario=comentario,
                            archivo=f,
                            nombre_original=f.name,
                            tamano_bytes=f.size,
                            tipo_mime=f.content_type or '',
                        )
                        archivos_guardados += 1

                if seg_form.cleaned_data.get('requiere_respuesta'):
                    notificar_usuarios(
                        usuarios_superiores_para_respuesta(obj, request.user),
                        Notificacion.Tipo.SEGUIMIENTO,
                        f"Requiere respuesta: {obj.titulo}",
                        f"{request.user.get_full_name() or request.user.username} solicitó respuesta/intervención en '#{obj.id} - {obj.titulo}': {mensaje_txt[:150]}",
                        url_destino=reverse('tarea_seguimiento', kwargs={'pk': obj.pk}),
                        excluir_user=request.user,
                    )

                if obj.estado in (Tarea.ESTADO_EN_EJECUCION, Tarea.ESTADO_PARA_VALIDAR, Tarea.ESTADO_FINALIZADA):
                    inicio_auto = verificar_inicio_automatico_proyecto(obj.proyecto, request.user)
                    if inicio_auto == Proyecto.Estado.EN_EJECUCION:
                        messages.info(request, f'El proyecto "{obj.proyecto.nombre}" pasó automáticamente a "En Ejecución".')

                if obj.estado == Tarea.ESTADO_PARA_VALIDAR and prev_estado != Tarea.ESTADO_PARA_VALIDAR:
                    notificar_usuarios(
                        usuarios_por_roles(PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA),
                        Notificacion.Tipo.PARA_VALIDAR,
                        f"Tarea para validar: {obj.titulo}",
                        f"La tarea '#{obj.id} - {obj.titulo}' fue enviada a validación por {request.user.get_full_name() or request.user.username}.",
                        url_destino=reverse('tarea_seguimiento', kwargs={'pk': obj.pk}),
                        excluir_user=request.user,
                    )
                elif obj.estado == Tarea.ESTADO_FINALIZADA:
                    nuevo_est = verificar_cierre_automatico_proyecto(obj.proyecto, request.user)
                    if nuevo_est == Proyecto.Estado.PARA_VALIDAR:
                        messages.info(request, f'Todas las tareas finalizaron: el proyecto "{obj.proyecto.nombre}" pasó a "Para Validar".')
                    elif nuevo_est == Proyecto.Estado.FINALIZADO:
                        messages.success(request, f'Todas las tareas finalizaron: el proyecto "{obj.proyecto.nombre}" pasó a "Finalizado".')

                if archivos_guardados > 0:
                    messages.success(request, f"Seguimiento registrado con {archivos_guardados} evidencia(s) adjunta(s).")
                else:
                    messages.success(request, "Seguimiento, avance y comentario registrados correctamente.")
            else:
                for field, errs in seg_form.errors.items():
                    messages.error(request, f"{errs.as_text()}")
            return redirect('tarea_seguimiento', pk=tarea.pk)

        if tipo_accion == 'resolver_requerimiento':
            comentario_id = request.POST.get('comentario_id')
            comentario = get_object_or_404(ComentarioActualizacion, id=comentario_id, tarea=tarea)
            comentario.resuelto = True
            comentario.save()
            if comentario.autor and comentario.autor_id != request.user.pk:
                notificar_usuarios(
                    [comentario.autor],
                    Notificacion.Tipo.SEGUIMIENTO,
                    f"Requerimiento resuelto: {tarea.titulo}",
                    f"{request.user.get_full_name() or request.user.username} marcó como resuelto tu requerimiento en '#{tarea.id} - {tarea.titulo}'.",
                    url_destino=reverse('tarea_seguimiento', kwargs={'pk': tarea.pk}),
                    excluir_user=request.user,
                )
            messages.success(request, "Requerimiento marcado como resuelto.")
            return redirect('tarea_seguimiento', pk=tarea.pk)

        # Acción principal unificada: Guardar comentario + autor + archivos
        form = ActualizacionSeguimientoForm(request.POST)
        if form.is_valid():
            comentario = form.save(commit=False)
            comentario.tarea = tarea
            comentario.autor = request.user
            
            if not comentario.quien_comenta:
                if hasattr(request.user, 'perfil') and request.user.perfil.area:
                    comentario.quien_comenta = request.user.perfil.area.nombre
                else:
                    comentario.quien_comenta = request.user.get_full_name() or request.user.username
            
            comentario.save()

            # Procesar múltiples archivos adjuntos
            archivos_subidos = request.FILES.getlist('archivos')
            LIMITE_40MB = 40 * 1024 * 1024
            archivos_guardados = 0

            for f in archivos_subidos:
                if f.size > LIMITE_40MB:
                    messages.warning(request, f'El archivo "{f.name}" supera el límite de 40MB y fue omitido.')
                    continue

                archivo_obj = ArchivoAdjunto(
                    tarea=tarea,
                    comentario=comentario,
                    archivo=f,
                    nombre_original=f.name,
                    tamano_bytes=f.size,
                    tipo_mime=f.content_type or ''
                )
                archivo_obj.save()
                archivos_guardados += 1

            if archivos_guardados > 0:
                messages.success(request, f"Actualización publicada exitosamente con {archivos_guardados} evidencia(s) adjunta(s).")
            else:
                messages.success(request, "Actualización publicada exitosamente.")
        else:
            for error in form.errors.values():
                messages.error(request, error.as_text())

        return redirect('tarea_seguimiento', pk=tarea.pk)


# ==============================================================================
# 5. VALIDACIÓN JERÁRQUICA (INTENDENCIA / ASESORÍA)
# ==============================================================================
class TareaValidarView(PermisoRequeridoMixin, View):
    """
    Resuelve tareas en estado PARA_VALIDAR (Aprobar -> Finalizada / Rechazar -> En Ejecución).
    El superusuario (DEV) no participa del circuito de validación de negocio.
    """
    no_dev_en_validacion = True
    roles_permitidos = (
        PerfilUsuario.Rol.INTENDENCIA,
        PerfilUsuario.Rol.ASESORIA,
    )

    def get(self, request, pk):
        tarea = get_object_or_404(Tarea, pk=pk)
        form = ValidacionResolucionForm()
        return render(request, 'gestion/tareas/tarea_validar_modal.html', {
            'tarea': tarea,
            'form': form
        })

    def post(self, request, pk):
        tarea = get_object_or_404(Tarea, pk=pk)
        usuario = request.user

        # Si viene aprobación directa desde el detalle de tarea
        if request.POST.get('accion_directa') == 'aprobar':
            tarea._current_user = usuario
            tarea.estado = Tarea.ESTADO_FINALIZADA
            tarea.save()
            verificar_cierre_automatico_proyecto(tarea.proyecto, usuario)
            AuditLog.objects.create(
                entidad=AuditLog.ENTIDAD_TAREA,
                entidad_id=tarea.pk,
                tarea=tarea,
                usuario=usuario,
                accion=AuditLog.ACCION_VALIDACION,
                campo_modificado='firma_validacion',
                valor_anterior='PARA_VALIDAR',
                valor_nuevo=f"Aprobado por {usuario.username} el {datetime.now():%d/%m/%Y %H:%M}"
            )
            messages.success(request, f'Tarea "#{tarea.id}" validada y FINALIZADA con firma de {usuario.username}.')
            notificar_usuarios(
                usuarios_responsables_tarea(tarea),
                Notificacion.Tipo.VALIDACION_APROBADA,
                f"Validación aprobada: {tarea.titulo}",
                f"La finalización de la tarea '#{tarea.id} - {tarea.titulo}' fue aprobada por {usuario.get_full_name() or usuario.username}.",
                url_destino=reverse('tarea_seguimiento', kwargs={'pk': tarea.pk}),
                excluir_user=usuario,
            )
            return redirect('tarea_seguimiento', pk=tarea.pk)

        form = ValidacionResolucionForm(request.POST)
        if form.is_valid():
            accion = form.cleaned_data['accion']
            motivo = form.cleaned_data['motivo_rechazo']
            tarea._current_user = usuario

            if accion == ValidacionResolucionForm.ACCION_APROBAR:
                tarea.estado = Tarea.ESTADO_FINALIZADA
                tarea.save()
                messages.success(request, f'Tarea "#{tarea.id}" validada y FINALIZADA con éxito.')
            else:
                tarea.estado = Tarea.ESTADO_EN_EJECUCION
                if motivo:
                    nota = f"\n[VALIDACIÓN RECHAZADA {date.today():%d/%m/%Y}]: {motivo}"
                    tarea.observaciones = (tarea.observaciones or '') + nota
                ComentarioActualizacion.objects.create(
                    tarea=tarea,
                    autor=usuario,
                    mensaje=f"[VALIDACIÓN RECHAZADA]: {motivo}",
                    requiere_respuesta=True
                )
                tarea.save()
                AuditLog.objects.create(
                    entidad=AuditLog.ENTIDAD_TAREA,
                    entidad_id=tarea.pk,
                    tarea=tarea,
                    usuario=usuario,
                    accion=AuditLog.ACCION_RECHAZO,
                    campo_modificado='estado',
                    valor_anterior=Tarea.ESTADO_PARA_VALIDAR,
                    valor_nuevo=f"EN_EJECUCION ({motivo})"
                )
                messages.warning(request, f'Validación rechazada. La tarea regresó al estado "En Ejecución".')

            return redirect('tareas_lista')

        return render(request, 'gestion/tareas/tarea_validar_modal.html', {
            'tarea': tarea,
            'form': form
        })


class TareaRechazarView(PermisoRequeridoMixin, View):
    """
    Rechaza la finalización de una tarea en estado PARA_VALIDAR con motivo obligatorio.
    El superusuario (DEV) no participa del circuito de validación de negocio.
    """
    no_dev_en_validacion = True
    roles_permitidos = (
        PerfilUsuario.Rol.INTENDENCIA,
        PerfilUsuario.Rol.ASESORIA,
    )

    def post(self, request, pk):
        tarea = get_object_or_404(Tarea, pk=pk)
        motivo = request.POST.get('motivo_rechazo', '').strip()
        if not motivo:
            messages.error(request, "Debe indicar un motivo obligatorio para rechazar la finalización de la tarea.")
            return redirect('tarea_seguimiento', pk=tarea.pk)

        usuario = request.user
        tarea._current_user = usuario
        tarea.estado = Tarea.ESTADO_EN_EJECUCION
        nota = f"\n[VALIDACIÓN RECHAZADA {date.today():%d/%m/%Y} por {usuario.username}]: {motivo}"
        tarea.observaciones = (tarea.observaciones or '') + nota
        tarea.save()

        ComentarioActualizacion.objects.create(
            tarea=tarea,
            autor=usuario,
            mensaje=f"[VALIDACIÓN RECHAZADA]: {motivo}",
            requiere_respuesta=True
        )
        AuditLog.objects.create(
            entidad=AuditLog.ENTIDAD_TAREA,
            entidad_id=tarea.pk,
            tarea=tarea,
            usuario=usuario,
            accion=AuditLog.ACCION_RECHAZO,
            campo_modificado='estado',
            valor_anterior=Tarea.ESTADO_PARA_VALIDAR,
            valor_nuevo=f"EN_EJECUCION ({motivo})"
        )
        messages.warning(request, f'Finalización rechazada. La tarea regresó a "En Ejecución".')
        notificar_usuarios(
            usuarios_responsables_tarea(tarea),
            Notificacion.Tipo.VALIDACION_RECHAZADA,
            f"Validación rechazada: {tarea.titulo}",
            f"La tarea '#{tarea.id} - {tarea.titulo}' regresó a En Ejecución. Motivo: {motivo}",
            url_destino=reverse('tarea_seguimiento', kwargs={'pk': tarea.pk}),
            excluir_user=usuario,
        )
        return redirect('tarea_seguimiento', pk=tarea.pk)


# ==============================================================================
# 6. ÁREAS MUNICIPALES (DIRECTORIO Y DETALLE)
# ==============================================================================
class AreasListView(PermisoRequeridoMixin, ListView):
    model = Area
    template_name = 'gestion/areas/areas_lista.html'
    context_object_name = 'areas'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        areas_info = []
        for area in context['areas']:
            semaforo = calcular_semaforo_area(area)
            areas_info.append({
                'area': area,
                'semaforo': semaforo
            })
        context['areas_info'] = areas_info
        return context


class AreaDetalleView(PermisoRequeridoMixin, TemplateView):
    template_name = 'gestion/areas/area_detalle.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        area = get_object_or_404(Area, pk=self.kwargs['pk'])
        context['area'] = area
        context['semaforo'] = calcular_semaforo_area(area)

        # Tareas propias e interáreas filtradas según el alcance RBAC del usuario
        qs_visibles = queryset_tareas_visibles(self.request.user)
        context['tareas_propias'] = qs_visibles.filter(area_principal=area)
        context['tareas_interareas'] = qs_visibles.filter(areas_intervinientes=area)
        context['finanzas'] = consolidar_metricas_financieras(context['tareas_propias'])
        context['direcciones'] = area.direcciones.filter(activo=True)
        return context


# ==============================================================================
# 7. MÓDULO DE REPORTES E INFORMES
# ==============================================================================
import csv
import json
from django.http import HttpResponse
from django.db import transaction


class ReportesView(PermisoRequeridoMixin, TemplateView):
    """
    Matriz comparativa de gestión e indicadores por área y por barrio.
    """
    template_name = 'gestion/reportes/reportes.html'
    permiso_requerido = 'exportar_reportes'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        qs_visibles = queryset_tareas_visibles(self.request.user)
        proyectos_visibles = queryset_proyectos_visibles(self.request.user).select_related(
            'eje', 'secretaria_responsable'
        )

        # Filtros por Eje y Proyecto
        eje_id = self.request.GET.get('eje')
        proyecto_id = self.request.GET.get('proyecto')
        if eje_id:
            qs_visibles = qs_visibles.filter(proyecto__eje_id=eje_id)
            proyectos_visibles = proyectos_visibles.filter(eje_id=eje_id)
        if proyecto_id:
            qs_visibles = qs_visibles.filter(proyecto_id=proyecto_id)
            proyectos_visibles = proyectos_visibles.filter(pk=proyecto_id)

        # 1. Matriz comparativa Eje vs Eje
        ejes_activos = Eje.objects.filter(activo=True).order_by('nombre')
        if eje_id:
            ejes_activos = ejes_activos.filter(pk=eje_id)

        matriz_ejes = []
        for eje in ejes_activos:
            proys_eje = list(proyectos_visibles.filter(eje=eje))
            tareas_eje = qs_visibles.filter(proyecto__eje=eje)
            mca_eje = sum((p.mca_calculado for p in proys_eje), Decimal('0.00'))
            pag_eje = sum((p.total_pagado for p in proys_eje), Decimal('0.00'))
            avance_eje = round(sum((p.avance_ponderado for p in proys_eje), Decimal('0.00')) / Decimal(len(proys_eje)), 2) if proys_eje else Decimal('0.00')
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

        # 2. Matriz por Área
        areas = Area.objects.filter(activo=True)
        matriz_areas = []
        for a in areas:
            tareas_area = qs_visibles.filter(area_principal=a)
            semaforo = calcular_semaforo_area(a)
            finanzas = consolidar_metricas_financieras(tareas_area)
            matriz_areas.append({
                'area': a,
                'semaforo': semaforo,
                'finanzas': finanzas,
            })
        context['matriz_areas'] = matriz_areas

        # 3. Matriz Territorial por Barrio
        context['matriz_barrios'] = consolidar_impacto_barrial()

        # 4. Totales Consolidados
        context['totales_globales'] = consolidar_metricas_financieras(qs_visibles)

        # 5. Matriz financiera consolidada por Proyecto
        matriz_proyectos = []
        for p in proyectos_visibles:
            matriz_proyectos.append({
                'proyecto': p,
                'semaforo': calcular_semaforo_proyecto(p),
            })
        context['matriz_proyectos'] = matriz_proyectos

        context['ejes_filtro'] = Eje.objects.filter(activo=True).order_by('nombre')
        context['proyectos_filtro'] = queryset_proyectos_visibles(self.request.user).order_by('nombre')
        context['filtros_activos'] = self.request.GET
        return context


class ReporteImprimiblePDFView(PermisoRequeridoMixin, ScopeTareaQuerysetMixin, ListView):
    """
    Genera el Informe Ejecutivo de Estado de Situación de Malagueño
    según el diseño oficial estructurado en 5 secciones e imprimible en PDF.
    """
    model = Tarea
    template_name = 'gestion/reportes/reportes_pdf.html'
    context_object_name = 'tareas'
    permiso_requerido = 'exportar_reportes'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        hoy = date.today()
        ahora = datetime.now()
        qs = self.get_queryset().filter(archivado=False)

        # 1. Metadatos del encabezado
        context['fecha_hora_generado'] = ahora.strftime("%d/%m/%Y, %H:%M:%S")
        usuario = self.request.user
        rol = get_rol(usuario)
        if rol == PerfilUsuario.Rol.SECRETARIA:
            dep = usuario.perfil.secretaria or usuario.perfil.area
            context['alcance_informe'] = f"Gestión de {dep.nombre}" if dep else "Gestión de Secretaría"
        elif rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION) and usuario.perfil.direccion:
            context['alcance_informe'] = f"Gestión de {usuario.perfil.direccion.nombre}"
        elif rol == PerfilUsuario.Rol.PUBLICO:
            context['alcance_informe'] = "Auditoría Pública (Solo Finalizados)"
        else:
            context['alcance_informe'] = "Gestión municipal general"

        # 2. Contadores superiores
        total_tareas = qs.count()
        total_finalizados = qs.filter(estado=Tarea.ESTADO_FINALIZADA).count()
        total_en_ejecucion = qs.filter(estado=Tarea.ESTADO_EN_EJECUCION).count()
        total_vencidos = qs.filter(fecha_limite__lt=hoy).exclude(estado=Tarea.ESTADO_FINALIZADA).count()
        total_otros = max(0, total_tareas - (total_finalizados + total_en_ejecucion + total_vencidos))

        context['total_tareas'] = total_tareas
        context['total_finalizados'] = total_finalizados
        context['total_en_ejecucion'] = total_en_ejecucion
        context['total_vencidos'] = total_vencidos
        context['total_otros'] = total_otros

        # Porcentajes para barra apilada
        if total_tareas > 0:
            pct_fin = round((total_finalizados / total_tareas) * 100)
            pct_eje = round((total_en_ejecucion / total_tareas) * 100)
            pct_ven = round((total_vencidos / total_tareas) * 100)
            pct_otr = max(0, 100 - (pct_fin + pct_eje + pct_ven))
        else:
            pct_fin = pct_eje = pct_ven = pct_otr = 0

        context['pct_finalizados'] = pct_fin
        context['pct_en_ejecucion'] = pct_eje
        context['pct_vencidos'] = pct_ven
        context['pct_otros'] = pct_otr

        # 3. Situación general (Finanzas consolidadas)
        finanzas = consolidar_metricas_financieras(qs)
        context['finanzas'] = finanzas

        # 4. Semáforo y estado por área (14 Secretarías)
        areas = Area.objects.filter(activo=True)
        matriz_areas = []
        for a in areas:
            t_area = Tarea.objects.filter(
                Q(area_principal=a) | Q(areas_intervinientes=a),
                archivado=False
            ).distinct()
            cnt_total = t_area.count()
            cnt_fin = t_area.filter(estado=Tarea.ESTADO_FINALIZADA).count()
            cnt_ven = t_area.filter(fecha_limite__lt=hoy).exclude(estado=Tarea.ESTADO_FINALIZADA).count()
            cnt_bloq = t_area.filter(estado=Tarea.ESTADO_BLOQUEADA).count()
            cnt_prox = t_area.filter(
                fecha_limite__gte=hoy,
                fecha_limite__lte=hoy + timedelta(days=7)
            ).exclude(estado=Tarea.ESTADO_FINALIZADA).count()

            # Cálculo de avance promedio
            if cnt_total > 0:
                suma_avances = sum(float(t.porcentaje_general or 0) for t in t_area)
                pct_avance = round(suma_avances / cnt_total)
            else:
                pct_avance = 0

            # Determinación semáforo
            if cnt_total == 0:
                sem_class = "gray"
                sem_label = "Sin tareas"
            elif cnt_ven > 0:
                sem_class = "red"
                sem_label = "Rojo · vencidas"
            elif cnt_bloq > 0 or cnt_prox > 0:
                sem_class = "yellow"
                sem_label = "Amarillo · atención"
            else:
                sem_class = "green"
                sem_label = "Al día"

            matriz_areas.append({
                'nombre': a.nombre,
                'sem_class': sem_class,
                'sem_label': sem_label,
                'total': cnt_total,
                'finalizados': cnt_fin,
                'vencidos': cnt_ven,
                'avance': pct_avance,
            })
        context['matriz_areas'] = matriz_areas

        # 5. Cinco temas prioritarios
        # Tareas abiertas ordenadas por prioritario_intendencia DESC, prioridad DESC, fecha_limite ASC
        from django.db.models import Case, When, Value, IntegerField
        cinco_prio = qs.exclude(estado=Tarea.ESTADO_FINALIZADA).annotate(
            orden_prioridad=Case(
                When(prioridad=Tarea.PRIORIDAD_CRITICA, then=Value(4)),
                When(prioridad=Tarea.PRIORIDAD_ALTA, then=Value(3)),
                When(prioridad=Tarea.PRIORIDAD_MEDIA, then=Value(2)),
                When(prioridad=Tarea.PRIORIDAD_BAJA, then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            )
        ).order_by('-prioritario_intendencia', '-orden_prioridad', 'fecha_limite')[:5]
        context['cinco_prioritarios'] = cinco_prio

        # 6. Cinco próximos a vencer
        # Tareas abiertas con fecha_limite >= hoy ordenadas por cercanía
        cinco_prox = qs.exclude(estado=Tarea.ESTADO_FINALIZADA).filter(
            fecha_limite__gte=hoy
        ).order_by('fecha_limite')[:5]
        context['cinco_proximos_a_vencer'] = cinco_prox

        # 7. Inversión e impacto por barrio
        # Solo barrios con tareas asociadas o sin barrio asignado
        barrios_activos = Barrio.objects.filter(tareas_principales__in=qs).distinct()
        matriz_barrios = []
        for b in barrios_activos:
            t_barrio = qs.filter(barrio_principal=b)
            if t_barrio.exists():
                mca_b = sum((t.monto_contractual_actualizado or Decimal('0.00')) for t in t_barrio)
                pag_b = sum((t.monto_pagado or Decimal('0.00')) for t in t_barrio)
                viv_dir = sum((t.viviendas_directas or 0) for t in t_barrio)
                viv_ind = sum((t.viviendas_indirectas or 0) for t in t_barrio)
                per_dir = sum((t.personas_directas or 0) for t in t_barrio)
                per_ind = sum((t.personas_indirectas or 0) for t in t_barrio)

                matriz_barrios.append({
                    'nombre': b.nombre,
                    'tareas_count': t_barrio.count(),
                    'mca': mca_b,
                    'pagado': pag_b,
                    'viv_directas': viv_dir,
                    'viv_indirectas': viv_ind,
                    'per_directas': per_dir,
                    'per_indirectas': per_ind,
                })

        # Tareas sin barrio asignado si existieran
        t_sin_barrio = qs.filter(barrio_principal__isnull=True)
        if t_sin_barrio.exists():
            mca_sb = sum((t.monto_contractual_actualizado or Decimal('0.00')) for t in t_sin_barrio)
            pag_sb = sum((t.monto_pagado or Decimal('0.00')) for t in t_sin_barrio)
            matriz_barrios.append({
                'nombre': "Sin barrio asignado",
                'tareas_count': t_sin_barrio.count(),
                'mca': mca_sb,
                'pagado': pag_sb,
                'viv_directas': sum((t.viviendas_directas or 0) for t in t_sin_barrio),
                'viv_indirectas': sum((t.viviendas_indirectas or 0) for t in t_sin_barrio),
                'per_directas': sum((t.personas_directas or 0) for t in t_sin_barrio),
                'per_indirectas': sum((t.personas_indirectas or 0) for t in t_sin_barrio),
            })

        context['matriz_barrios_impacto'] = matriz_barrios

        # 8. Matriz Financiera por Proyecto + Secciones Oficiales 2, 3 y 5
        proyectos_visibles = queryset_proyectos_visibles(usuario).select_related('eje', 'secretaria_responsable')
        proyectos_visibles_list = list(proyectos_visibles)
        context['total_proyectos'] = len(proyectos_visibles_list)
        context['matriz_proyectos_pdf'] = [
            {'proyecto': p, 'semaforo': calcular_semaforo_proyecto(p)}
            for p in proyectos_visibles_list
        ]

        # Sección 2: Estado por Eje (avance, presupuesto, semáforo)
        matriz_ejes_pdf = []
        for eje in Eje.objects.filter(activo=True).order_by('nombre'):
            proys_eje = [p for p in proyectos_visibles_list if p.eje_id == eje.pk]
            mca_eje = sum((p.mca_calculado for p in proys_eje), Decimal('0.00'))
            pag_eje = sum((p.total_pagado for p in proys_eje), Decimal('0.00'))
            avance_eje = round(sum((p.avance_ponderado for p in proys_eje), Decimal('0.00')) / Decimal(len(proys_eje)), 2) if proys_eje else Decimal('0.00')
            vencidos_eje = sum(1 for p in proys_eje if p.esta_vencida)
            bloq_eje = sum(1 for p in proys_eje if p.estado == Proyecto.Estado.BLOQUEADO)
            if not proys_eje:
                sem_class, sem_label = 'gray', 'Sin proyectos'
            elif vencidos_eje > 0:
                sem_class, sem_label = 'red', 'Rojo · vencidos'
            elif bloq_eje > 0:
                sem_class, sem_label = 'yellow', 'Amarillo · atención'
            else:
                sem_class, sem_label = 'green', 'Al día'
            matriz_ejes_pdf.append({
                'nombre': eje.nombre,
                'proyectos_count': len(proys_eje),
                'avance': avance_eje,
                'mca': mca_eje,
                'pagado': pag_eje,
                'sem_class': sem_class,
                'sem_label': sem_label,
            })
        context['matriz_ejes_pdf'] = matriz_ejes_pdf

        # Sección 3: Proyectos prioritarios para Intendencia (con estado de validación)
        context['proyectos_prioritarios_pdf'] = [
            p for p in proyectos_visibles_list if p.es_prioritario_intendencia
        ]

        # Sección 5: Anexo de tareas vencidas y bloqueadas
        context['anexo_vencidas_bloqueadas'] = qs.filter(
            Q(estado=Tarea.ESTADO_BLOQUEADA) |
            (Q(fecha_limite__lt=hoy) & ~Q(estado=Tarea.ESTADO_FINALIZADA))
        ).select_related('proyecto', 'area_principal').order_by('fecha_limite')

        return context


class ExportarCSVView(PermisoRequeridoMixin, ScopeTareaQuerysetMixin, View):
    """
    Exporta el listado de tareas a formato CSV con encoding compatible con Excel (UTF-8-SIG).
    """
    permiso_requerido = 'exportar_reportes'
    def get(self, request):
        qs = self.get_queryset()
        response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
        response['Content-Disposition'] = f'attachment; filename="tablero_malagueno_{date.today():%Y%m%d}.csv"'

        writer = csv.writer(response, delimiter=';')
        writer.writerow([
            'ID', 'Titulo', 'Proyecto', 'Eje', 'Area Principal', 'Direccion', 'Responsable Operativo',
            'Estado', 'Prioridad', 'Prioritario Intendencia', 'Fecha Limite',
            '% General', '% Fisico', '% Financiero',
            'Presupuesto Oficial', 'Adjudicado', 'Redeterminaciones', 'Ampliaciones',
            'MCA (Monto Actualizado)', 'Devengado', 'Pagado', 'Devengado Pendiente',
            'MCA Proyecto', 'Avance Ponderado Proyecto',
            'Barrio Principal', 'Beneficiarios Estimados'
        ])

        for t in qs:
            writer.writerow([
                t.id,
                t.titulo,
                t.proyecto.nombre if t.proyecto else '',
                t.proyecto.eje.nombre if t.proyecto and t.proyecto.eje else '',
                t.area_principal.codigo,
                t.direccion.nombre if t.direccion else '',
                t.responsable_operativo or '',
                t.get_estado_display(),
                t.get_prioridad_display(),
                'SI' if t.prioritario_intendencia else 'NO',
                t.fecha_limite.strftime('%d/%m/%Y') if t.fecha_limite else '',
                f"{t.porcentaje_general}%",
                f"{t.porcentaje_fisico}%",
                f"{t.porcentaje_financiero}%",
                f"{t.presupuesto_oficial:.2f}",
                f"{t.monto_adjudicado:.2f}",
                f"{t.redeterminaciones:.2f}",
                f"{t.ampliaciones:.2f}",
                f"{t.monto_contractual_actualizado:.2f}",
                f"{t.monto_devengado:.2f}",
                f"{t.monto_pagado:.2f}",
                f"{t.devengado_pendiente_pago:.2f}",
                f"{t.proyecto.mca_calculado:.2f}" if t.proyecto else '0.00',
                f"{t.proyecto.avance_ponderado}%" if t.proyecto else '0.00%',
                t.barrio_principal.nombre if t.barrio_principal else '',
                t.beneficiarios_calculados
            ])

        return response


class ExportarJSONView(PermisoRequeridoMixin, ScopeTareaQuerysetMixin, View):
    """
    Exporta las tareas a JSON según el alcance del usuario.
    """
    permiso_requerido = 'exportar_reportes'
    def get(self, request):
        qs = self.get_queryset()
        data = []
        for t in qs:
            data.append({
                'id': t.id,
                'titulo': t.titulo,
                'area': t.area_principal.codigo,
                'estado': t.estado,
                'prioridad': t.prioridad,
                'prioritario_intendencia': t.prioritario_intendencia,
                'fecha_limite': str(t.fecha_limite) if t.fecha_limite else None,
                'porcentaje_general': float(t.porcentaje_general),
                'porcentaje_fisico': float(t.porcentaje_fisico),
                'porcentaje_financiero': float(t.porcentaje_financiero),
                'monto_contractual_actualizado': float(t.monto_contractual_actualizado),
                'monto_devengado': float(t.monto_devengado),
                'monto_pagado': float(t.monto_pagado),
                'barrio_principal': t.barrio_principal.nombre if t.barrio_principal else None,
                'beneficiarios': t.beneficiarios_calculados,
            })
        response = HttpResponse(json.dumps(data, indent=2, ensure_ascii=False), content_type='application/json')
        response['Content-Disposition'] = f'attachment; filename="tareas_malagueno_{date.today():%Y%m%d}.json"'
        return response


class ExportarBarriosCSVView(PermisoRequeridoMixin, View):
    """
    Exporta la matriz de inversión y beneficiarios por barrio a formato CSV (UTF-8-SIG para Excel).
    """
    permiso_requerido = 'exportar_reportes'

    def get(self, request):
        import csv
        response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
        response['Content-Disposition'] = f'attachment; filename="inversion_barrios_malagueno_{date.today():%Y%m%d}.csv"'

        writer = csv.writer(response, delimiter=';')
        writer.writerow([
            'Barrio', 'Tipo Urbanizacion', 'Viviendas Oficiales (Censo)', 'Poblacion Estimada',
            'Tareas Principales', 'Tareas Adicionales', 'Total Intervenciones',
            'Monto Contractual (MCA $)', 'Monto Pagado ($)',
            'Viviendas Directas', 'Viviendas Indirectas',
            'Personas Directas', 'Personas Indirectas', 'Total Beneficiarios Estimados'
        ])

        qs_visibles = queryset_tareas_visibles(request.user)
        barrios = Barrio.objects.all().order_by('nombre')
        for b in barrios:
            tareas_p = qs_visibles.filter(barrio_principal=b)
            tareas_a = qs_visibles.filter(barrios_adicionales=b)

            mca = sum((t.monto_contractual_actualizado or Decimal('0.00')) for t in tareas_p)
            pagado = sum((t.monto_pagado or Decimal('0.00')) for t in tareas_p)
            v_dir = sum((t.viviendas_directas or 0) for t in tareas_p)
            v_ind = sum((t.viviendas_indirectas or 0) for t in tareas_p)
            p_dir = sum((t.personas_directas or 0) for t in tareas_p)
            p_ind = sum((t.personas_indirectas or 0) for t in tareas_p)
            total_ben = sum(t.beneficiarios_calculados for t in tareas_p)

            writer.writerow([
                b.nombre,
                b.get_tipo_urbanizacion_display(),
                b.cantidad_viviendas,
                b.poblacion_estimada,
                tareas_p.count(),
                tareas_a.count(),
                tareas_p.count() + tareas_a.count(),
                f"{mca:.2f}",
                f"{pagado:.2f}",
                v_dir,
                v_ind,
                p_dir,
                p_ind,
                total_ben
            ])

        return response


# ==============================================================================
# 8. MÓDULO DE DATOS Y RESPALDO (EXCLUSIVO INTENDENCIA / ASESORÍA)
# ==============================================================================
class DatosRespaldoView(PermisoRequeridoMixin, View):
    """
    Permite descargar un respaldo integral de base de datos o restaurarlo desde JSON.
    Estrictamente restringido a DEV, Intendencia y Asesoría Técnica.
    """
    permiso_requerido = 'ver_datos_respaldo'

    def get(self, request):
        return render(request, 'gestion/respaldo/datos_respaldo.html', {
            'total_areas': Area.objects.count(),
            'total_barrios': Barrio.objects.count(),
            'total_ejes': Eje.objects.count(),
            'total_proyectos': Proyecto.objects.count(),
            'total_tareas': Tarea.objects.count(),
            'total_ampliaciones': AmpliacionProyecto.objects.count(),
            'total_reconducciones': ReconduccionTarea.objects.count(),
            'total_eventos': EventoAgenda.objects.count(),
            'total_auditorias': AuditLog.objects.count(),
        })

    def post(self, request):
        accion = request.POST.get('accion')

        # DESCARGAR RESPALDO COMPLETO
        if accion == 'exportar_completo':
            dump_data = {
                'version_esquema': '2.0',
                'fecha_respaldo': str(date.today()),
                'areas': list(Area.objects.values('id', 'codigo', 'nombre', 'responsable_nombre', 'color_identificador', 'activo')),
                'barrios': list(Barrio.objects.values('id', 'nombre', 'tipo_urbanizacion', 'cantidad_viviendas', 'poblacion_estimada')),
                'direcciones': list(Direccion.objects.values('id', 'area_id', 'nombre', 'responsable_nombre', 'orden', 'activo')),
                'ejes': list(Eje.objects.values('id', 'nombre', 'descripcion', 'activo')),
                'proyectos': list(Proyecto.objects.values(
                    'id', 'eje_id', 'nombre', 'descripcion', 'secretaria_responsable_id',
                    'fecha_programada', 'fecha_inicio_real', 'fecha_fin_real',
                    'estado', 'es_prioritario_intendencia', 'monto_base', 'observaciones'
                )),
                'tareas': list(Tarea.objects.values(
                    'id', 'proyecto_id', 'titulo', 'descripcion', 'area_principal_id', 'direccion_id',
                    'responsable_operativo', 'tipo_intervencion', 'prioridad', 'prioritario_intendencia',
                    'es_otra', 'estado', 'fecha_limite', 'porcentaje_general', 'porcentaje_fisico',
                    'porcentaje_financiero', 'presupuesto_oficial', 'monto_adjudicado',
                    'redeterminaciones', 'ampliaciones', 'monto_devengado', 'monto_pagado',
                    'pagos_en_tramite', 'barrio_principal_id', 'modalidad_beneficiarios',
                    'viviendas_directas', 'viviendas_indirectas', 'personas_directas', 'personas_indirectas',
                    'cantidad_beneficiarios_input', 'link_google_maps', 'observaciones', 'archivado'
                )),
                'ampliaciones': list(AmpliacionProyecto.objects.values(
                    'id', 'proyecto_id', 'descripcion', 'monto', 'fecha'
                )),
                'reconducciones': list(ReconduccionTarea.objects.values(
                    'id', 'tarea_id', 'motivo', 'monto_ajuste', 'fecha'
                )),
                'eventos_agenda': list(EventoAgenda.objects.values(
                    'id', 'proyecto_id', 'titulo', 'descripcion', 'fecha_inicio', 'fecha_fin',
                    'ubicacion', 'estado', 'requiere_intendente'
                )),
            }
            # Convertir Decimals y Dates a string
            contenido_json = json.dumps(dump_data, default=str, indent=2, ensure_ascii=False)
            response = HttpResponse(contenido_json, content_type='application/json')
            response['Content-Disposition'] = f'attachment; filename="respaldo_malagueno_{date.today():%Y%m%d_%H%M}.json"'
            return response

        # IMPORTAR RESPALDO JSON (CON COMPATIBILIDAD HACIA ATRÁS)
        elif accion == 'importar_respaldo':
            archivo = request.FILES.get('archivo_respaldo')
            if not archivo:
                messages.error(request, "Debe seleccionar un archivo JSON válido de respaldo.")
                return redirect('datos_respaldo')

            try:
                data = json.load(archivo)
                es_formato_viejo = not any(
                    k in data for k in ('ejes', 'proyectos', 'ampliaciones', 'reconducciones', 'eventos_agenda')
                )

                with transaction.atomic():
                    area_map = {}
                    for a_data in data.get('areas', []):
                        area_obj, _ = Area.objects.update_or_create(
                            codigo=a_data['codigo'],
                            defaults={
                                'nombre': a_data['nombre'],
                                'responsable_nombre': a_data.get('responsable_nombre', ''),
                                'color_identificador': a_data.get('color_identificador', '#338c33'),
                                'activo': a_data.get('activo', True),
                            }
                        )
                        if 'id' in a_data:
                            area_map[a_data['id']] = area_obj

                    barrio_map = {}
                    for b_data in data.get('barrios', []):
                        barrio_obj, _ = Barrio.objects.update_or_create(
                            nombre=b_data['nombre'],
                            defaults={
                                'tipo_urbanizacion': b_data.get('tipo_urbanizacion', 'ABIERTO'),
                                'cantidad_viviendas': b_data.get('cantidad_viviendas', 0),
                                'poblacion_estimada': b_data.get('poblacion_estimada', 0),
                            }
                        )
                        if 'id' in b_data:
                            barrio_map[b_data['id']] = barrio_obj

                    dir_map = {}
                    for d_data in data.get('direcciones', []):
                        area_obj = area_map.get(d_data.get('area_id')) or Area.objects.filter(pk=d_data.get('area_id')).first()
                        if not area_obj:
                            continue
                        dir_obj, _ = Direccion.objects.update_or_create(
                            area=area_obj,
                            nombre=d_data['nombre'],
                            defaults={
                                'responsable_nombre': d_data.get('responsable_nombre', ''),
                                'orden': d_data.get('orden', 0),
                                'activo': d_data.get('activo', True),
                            }
                        )
                        if 'id' in d_data:
                            dir_map[d_data['id']] = dir_obj

                    eje_map = {}
                    for e_data in data.get('ejes', []):
                        eje_obj, _ = Eje.objects.update_or_create(
                            nombre=e_data['nombre'],
                            defaults={
                                'descripcion': e_data.get('descripcion', ''),
                                'activo': e_data.get('activo', True),
                            }
                        )
                        if 'id' in e_data:
                            eje_map[e_data['id']] = eje_obj

                    proy_map = {}
                    for p_data in data.get('proyectos', []):
                        eje_obj = eje_map.get(p_data.get('eje_id')) or Eje.objects.filter(pk=p_data.get('eje_id')).first()
                        sec_obj = area_map.get(p_data.get('secretaria_responsable_id')) or Area.objects.filter(pk=p_data.get('secretaria_responsable_id')).first()
                        if not eje_obj or not sec_obj:
                            continue
                        proy_obj, _ = Proyecto.objects.update_or_create(
                            eje=eje_obj,
                            nombre=p_data['nombre'],
                            secretaria_responsable=sec_obj,
                            defaults={
                                'descripcion': p_data.get('descripcion', ''),
                                'fecha_programada': p_data.get('fecha_programada') or None,
                                'fecha_inicio_real': p_data.get('fecha_inicio_real') or None,
                                'fecha_fin_real': p_data.get('fecha_fin_real') or None,
                                'estado': p_data.get('estado', Proyecto.Estado.PLANIFICADO),
                                'es_prioritario_intendencia': p_data.get('es_prioritario_intendencia', False),
                                'monto_base': Decimal(str(p_data.get('monto_base') or '0.00')),
                                'observaciones': p_data.get('observaciones', ''),
                                'creado_por': request.user,
                            }
                        )
                        if 'id' in p_data:
                            proy_map[p_data['id']] = proy_obj

                    tarea_map = {}
                    for t_data in data.get('tareas', []):
                        proy_obj = proy_map.get(t_data.get('proyecto_id')) or Proyecto.objects.filter(pk=t_data.get('proyecto_id')).first()
                        area_obj = area_map.get(t_data.get('area_principal_id')) or Area.objects.filter(pk=t_data.get('area_principal_id')).first()
                        if not proy_obj or not area_obj:
                            continue
                        dir_obj = dir_map.get(t_data.get('direccion_id'))
                        barrio_obj = barrio_map.get(t_data.get('barrio_principal_id'))
                        tarea_obj, _ = Tarea.objects.update_or_create(
                            proyecto=proy_obj,
                            titulo=t_data['titulo'],
                            area_principal=area_obj,
                            defaults={
                                'descripcion': t_data.get('descripcion', ''),
                                'direccion': dir_obj,
                                'responsable_operativo': t_data.get('responsable_operativo', ''),
                                'tipo_intervencion': t_data.get('tipo_intervencion', ''),
                                'prioridad': t_data.get('prioridad', Tarea.PRIORIDAD_MEDIA),
                                'prioritario_intendencia': t_data.get('prioritario_intendencia', False),
                                'es_otra': t_data.get('es_otra', False),
                                'estado': t_data.get('estado', Tarea.ESTADO_PENDIENTE),
                                'fecha_limite': t_data.get('fecha_limite') or None,
                                'porcentaje_general': Decimal(str(t_data.get('porcentaje_general') or '0.00')),
                                'porcentaje_fisico': Decimal(str(t_data.get('porcentaje_fisico') or '0.00')),
                                'presupuesto_oficial': Decimal(str(t_data.get('presupuesto_oficial') or '0.00')),
                                'monto_adjudicado': Decimal(str(t_data.get('monto_adjudicado') or '0.00')),
                                'redeterminaciones': Decimal(str(t_data.get('redeterminaciones') or '0.00')),
                                'ampliaciones': Decimal(str(t_data.get('ampliaciones') or '0.00')),
                                'monto_devengado': Decimal(str(t_data.get('monto_devengado') or '0.00')),
                                'monto_pagado': Decimal(str(t_data.get('monto_pagado') or '0.00')),
                                'pagos_en_tramite': Decimal(str(t_data.get('pagos_en_tramite') or '0.00')),
                                'barrio_principal': barrio_obj,
                                'modalidad_beneficiarios': t_data.get('modalidad_beneficiarios', Tarea.MODALIDAD_SIN_DATO),
                                'viviendas_directas': t_data.get('viviendas_directas', 0),
                                'viviendas_indirectas': t_data.get('viviendas_indirectas', 0),
                                'personas_directas': t_data.get('personas_directas', 0),
                                'personas_indirectas': t_data.get('personas_indirectas', 0),
                                'cantidad_beneficiarios_input': t_data.get('cantidad_beneficiarios_input', 0),
                                'link_google_maps': t_data.get('link_google_maps', ''),
                                'observaciones': t_data.get('observaciones', ''),
                                'archivado': t_data.get('archivado', False),
                            }
                        )
                        if 'id' in t_data:
                            tarea_map[t_data['id']] = tarea_obj

                    for a_data in data.get('ampliaciones', []):
                        proy_obj = proy_map.get(a_data.get('proyecto_id')) or Proyecto.objects.filter(pk=a_data.get('proyecto_id')).first()
                        if not proy_obj:
                            continue
                        AmpliacionProyecto.objects.get_or_create(
                            proyecto=proy_obj,
                            descripcion=a_data['descripcion'],
                            monto=Decimal(str(a_data['monto'])),
                            fecha=a_data['fecha'],
                            defaults={'creado_por': request.user}
                        )

                    for r_data in data.get('reconducciones', []):
                        tarea_obj = tarea_map.get(r_data.get('tarea_id')) or Tarea.objects.filter(pk=r_data.get('tarea_id')).first()
                        if not tarea_obj:
                            continue
                        ReconduccionTarea.objects.get_or_create(
                            tarea=tarea_obj,
                            motivo=r_data['motivo'],
                            monto_ajuste=Decimal(str(r_data['monto_ajuste'])),
                            fecha=r_data['fecha'],
                            defaults={'creado_por': request.user}
                        )

                    for ev_data in data.get('eventos_agenda', []):
                        proy_obj = proy_map.get(ev_data.get('proyecto_id')) or Proyecto.objects.filter(pk=ev_data.get('proyecto_id')).first()
                        if not proy_obj:
                            continue
                        EventoAgenda.objects.update_or_create(
                            proyecto=proy_obj,
                            titulo=ev_data['titulo'],
                            fecha_inicio=ev_data['fecha_inicio'],
                            defaults={
                                'descripcion': ev_data.get('descripcion', ''),
                                'fecha_fin': ev_data['fecha_fin'],
                                'ubicacion': ev_data.get('ubicacion', ''),
                                'estado': ev_data.get('estado', EventoAgenda.Estado.PROGRAMADO),
                                'requiere_intendente': ev_data.get('requiere_intendente', False),
                                'creado_por': request.user,
                            }
                        )

                if es_formato_viejo:
                    messages.warning(
                        request,
                        "Respaldo de formato anterior importado correctamente (solo áreas/barrios; sin ejes, proyectos ni agenda)."
                    )
                else:
                    messages.success(request, "Respaldo integral importado y procesado exitosamente sin inconsistencias.")
            except Exception as e:
                messages.error(request, f"Error al procesar el archivo de respaldo: {str(e)}")

            return redirect('datos_respaldo')

        return redirect('datos_respaldo')


class DependenciasCascadaApiView(LoginRequiredMixin, View):
    """
    Devuelve en JSON el catálogo activo de Direcciones y Subdirecciones
    para filtrado en cascada (Secretaría -> Dirección -> Subdirección).
    """
    def get(self, request):
        deps = list(
            Direccion.objects.filter(activo=True)
            .order_by('orden', 'nombre')
            .values('id', 'nombre', 'area_id', 'padre_id', 'tipo')
        )
        return JsonResponse({'dependencias': deps})


class NotificacionesListView(PermisoRequeridoMixin, View):
    """
    Bandeja de notificaciones del usuario autenticado:
    separa activas (pendientes/leídas) de archivadas, con paginación y filtros por categoría.
    """
    def get(self, request):
        rol = get_rol(request.user)
        if rol == PerfilUsuario.Rol.PUBLICO:
            return denegar_permiso(request, "El rol Público / Auditoría solo tiene acceso al módulo de Estadísticas.")
        es_rol_global = rol in (
            PerfilUsuario.Rol.DEV,
            PerfilUsuario.Rol.INTENDENCIA,
            PerfilUsuario.Rol.ASESORIA,
        )
        base_activas = Notificacion.objects.filter(usuario=request.user, archivada=False).exclude(
            tipo=Notificacion.Tipo.CHAT_PROYECTO
        )
        base_archivadas = Notificacion.objects.filter(usuario=request.user, archivada=True).exclude(
            tipo=Notificacion.Tipo.CHAT_PROYECTO
        )

        no_leidas = base_activas.filter(leida=False).count()
        leidas_count = base_activas.filter(leida=True).count()
        archivadas_count = base_archivadas.count()
        total_todas = base_activas.count()

        estado_filtro = request.GET.get('estado', 'todas')
        if estado_filtro not in ('todas', 'pendientes', 'leidas', 'archivadas'):
            estado_filtro = 'todas'
        tipo_filtro = request.GET.get('tipo', '').strip()

        if estado_filtro == 'archivadas':
            qs = base_archivadas
        elif estado_filtro == 'pendientes':
            qs = base_activas.filter(leida=False)
        elif estado_filtro == 'leidas':
            qs = base_activas.filter(leida=True)
        else:
            qs = base_activas

        if tipo_filtro == 'VALIDACION':
            qs = qs.filter(tipo__in=[
                Notificacion.Tipo.PARA_VALIDAR,
                Notificacion.Tipo.VALIDACION_APROBADA,
                Notificacion.Tipo.VALIDACION_RECHAZADA,
            ])
        elif tipo_filtro == 'ASIGNACION':
            qs = qs.filter(tipo__in=[
                Notificacion.Tipo.TAREA_PENDIENTE,
                Notificacion.Tipo.PROYECTO_PLANIFICADO,
            ])
        elif tipo_filtro in (Notificacion.Tipo.AGENDA, Notificacion.Tipo.SEGUIMIENTO, Notificacion.Tipo.PARA_VALIDAR):
            qs = qs.filter(tipo=tipo_filtro)

        q = request.GET.get('q', '').strip()
        fecha_desde = request.GET.get('fecha_desde', '').strip()
        fecha_hasta = request.GET.get('fecha_hasta', '').strip()
        sec_id = request.GET.get('secretaria', '').strip() if es_rol_global else ''
        dir_id = request.GET.get('direccion', '').strip() if es_rol_global else ''
        proy_id = request.GET.get('proyecto', '').strip() if es_rol_global else ''

        if q:
            qs = qs.filter(Q(titulo__icontains=q) | Q(mensaje__icontains=q))
        if fecha_desde:
            try:
                dt_fd = timezone.make_aware(datetime.combine(date.fromisoformat(fecha_desde[:10]), time.min))
                qs = qs.filter(creada_en__gte=dt_fd)
            except ValueError:
                pass
        if fecha_hasta:
            try:
                dt_fh = timezone.make_aware(datetime.combine(date.fromisoformat(fecha_hasta[:10]), time.max))
                qs = qs.filter(creada_en__lte=dt_fh)
            except ValueError:
                pass

        if proy_id:
            proy_obj = Proyecto.objects.filter(pk=proy_id).first()
            t_ids = Tarea.objects.filter(proyecto_id=proy_id).values_list('pk', flat=True)
            urls = {
                reverse('gestion:proyecto_detail', kwargs={'pk': proy_id}),
                f"{reverse('gestion:evento_create')}?proyecto={proy_id}",
            }
            urls.update(reverse('tarea_seguimiento', kwargs={'pk': tid}) for tid in t_ids)
            filtro_proy = Q(url_destino__in=urls)
            if proy_obj:
                filtro_proy |= Q(titulo__icontains=proy_obj.nombre) | Q(mensaje__icontains=proy_obj.nombre)
            qs = qs.filter(filtro_proy)

        if sec_id:
            p_ids = Proyecto.objects.filter(
                Q(secretaria_responsable_id=sec_id) | Q(direcciones_intervinientes__area_id=sec_id)
            ).values_list('pk', flat=True).distinct()
            t_ids = Tarea.objects.filter(
                Q(area_principal_id=sec_id)
                | Q(areas_intervinientes__id=sec_id)
                | Q(direcciones_invitadas__area_id=sec_id)
            ).values_list('pk', flat=True).distinct()
            urls_sec = {reverse('gestion:proyecto_detail', kwargs={'pk': pid}) for pid in p_ids}
            urls_sec.update(f"{reverse('gestion:evento_create')}?proyecto={pid}" for pid in p_ids)
            urls_sec.update(reverse('tarea_seguimiento', kwargs={'pk': tid}) for tid in t_ids)
            qs = qs.filter(url_destino__in=urls_sec)

        if dir_id:
            p_ids = Proyecto.objects.filter(
                Q(direcciones_intervinientes__id=dir_id)
                | Q(tareas__direccion_id=dir_id)
                | Q(tareas__direcciones_invitadas__id=dir_id)
            ).values_list('pk', flat=True).distinct()
            t_ids = Tarea.objects.filter(
                Q(direccion_id=dir_id) | Q(direcciones_invitadas__id=dir_id)
            ).values_list('pk', flat=True).distinct()
            urls_dir = {reverse('gestion:proyecto_detail', kwargs={'pk': pid}) for pid in p_ids}
            urls_dir.update(f"{reverse('gestion:evento_create')}?proyecto={pid}" for pid in p_ids)
            urls_dir.update(reverse('tarea_seguimiento', kwargs={'pk': tid}) for tid in t_ids)
            qs = qs.filter(url_destino__in=urls_dir)

        paginator = Paginator(qs.order_by('leida', '-creada_en'), 15)
        page_obj = paginator.get_page(request.GET.get('page'))
        params_sin_page = request.GET.copy()
        params_sin_page.pop('page', None)

        return render(request, 'gestion/notificaciones/notificaciones_lista.html', {
            'notificaciones': page_obj.object_list,
            'page_obj': page_obj,
            'querystring_sin_page': params_sin_page.urlencode(),
            'no_leidas_count': no_leidas,
            'leidas_count': leidas_count,
            'archivadas_count': archivadas_count,
            'total_todas': total_todas,
            'estado_filtro': estado_filtro,
            'tipo_filtro': tipo_filtro,
            'es_rol_global_notif': es_rol_global,
            'secretarias_filtro': Area.objects.filter(activo=True).order_by('nombre') if es_rol_global else Area.objects.none(),
            'direcciones_filtro': Direccion.objects.filter(activo=True).select_related('area', 'padre').order_by('area__nombre', 'orden', 'nombre') if es_rol_global else Direccion.objects.none(),
            'proyectos_filtro': Proyecto.objects.order_by('nombre') if es_rol_global else Proyecto.objects.none(),
            'filtros_activos': request.GET,
        })

    def post(self, request):
        accion = request.POST.get('accion')
        if accion == 'marcar_todas':
            Notificacion.objects.filter(usuario=request.user, archivada=False, leida=False).update(leida=True)
            messages.success(request, "Todas las notificaciones fueron marcadas como leídas.")
            return redirect('notificaciones_lista')

        if accion == 'archivar_leidas':
            archivadas = Notificacion.objects.filter(
                usuario=request.user, archivada=False, leida=True
            ).update(archivada=True)
            messages.info(request, f"Se archivaron {archivadas} notificación(es) leídas.")
            return redirect('notificaciones_lista')

        if accion == 'archivar_una':
            notif_id = request.POST.get('notificacion_id')
            notif = get_object_or_404(Notificacion, pk=notif_id, usuario=request.user)
            notif.leida = True
            notif.archivada = True
            notif.save(update_fields=['leida', 'archivada'])
            messages.info(request, "Notificación archivada.")
            return redirect('notificaciones_lista')

        if accion == 'desarchivar':
            notif_id = request.POST.get('notificacion_id')
            notif = get_object_or_404(Notificacion, pk=notif_id, usuario=request.user)
            notif.archivada = False
            notif.save(update_fields=['archivada'])
            messages.success(request, "Notificación restaurada.")
            return redirect(f"{reverse('notificaciones_lista')}?estado=archivadas")

        if accion == 'marcar_leida':
            notif_id = request.POST.get('notificacion_id')
            notif = get_object_or_404(Notificacion, pk=notif_id, usuario=request.user)
            if not notif.leida:
                notif.leida = True
                notif.save(update_fields=['leida'])
            if request.POST.get('ir_destino') == '1' and notif.url_destino:
                return redirect(notif.url_destino)
            return redirect('notificaciones_lista')

        return redirect('notificaciones_lista')


