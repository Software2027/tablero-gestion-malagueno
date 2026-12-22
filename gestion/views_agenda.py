"""
Vistas y endpoint JSON del Módulo Agenda (FASE 5).
- Asesoría Técnica y DEV administran (CRUD + estado + participantes).
- Intendencia visualiza todo en modo solo lectura.
- Secretaría y Dirección visualizan eventos donde participan o de sus proyectos.
- Público recibe 403 Forbidden.
"""

from datetime import datetime, date, time

from django.contrib import messages
from django.db.models import Q
from django.http import JsonResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import View, TemplateView, ListView, CreateView, UpdateView

from .models import EventoAgenda, Proyecto, Tarea, Eje, Area, Direccion, PerfilUsuario, Notificacion
from .forms import EventoAgendaForm
from .utils import (
    PermisoRequeridoMixin, puede, get_rol,
    queryset_eventos_visibles, queryset_proyectos_visibles, queryset_tareas_visibles,
    usuarios_por_roles, notificar_usuarios
)


class AgendaCalendarView(PermisoRequeridoMixin, TemplateView):
    """Vista principal de Calendario (FullCalendar) con capas según rol."""
    template_name = 'gestion/agenda/agenda_calendar.html'
    permiso_requerido = 'ver_agenda'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        rol = get_rol(user)
        es_intendencia = (rol == PerfilUsuario.Rol.INTENDENCIA)
        es_rol_global = rol in (
            PerfilUsuario.Rol.DEV,
            PerfilUsuario.Rol.ASESORIA,
            PerfilUsuario.Rol.INTENDENCIA,
        )
        context['es_intendencia_agenda'] = es_intendencia
        context['es_rol_global_agenda'] = es_rol_global
        context['ejes_filtro'] = Eje.objects.filter(activo=True).order_by('nombre')
        context['proyectos_filtro'] = queryset_proyectos_visibles(user).order_by('nombre')
        context['estados_evento'] = EventoAgenda.Estado.choices
        if es_rol_global:
            context['secretarias_filtro'] = Area.objects.filter(activo=True).order_by('nombre')
            context['direcciones_filtro'] = Direccion.objects.filter(activo=True).select_related('area', 'padre').order_by('area__nombre', 'orden', 'nombre')
        else:
            context['secretarias_filtro'] = Area.objects.none()
            context['direcciones_filtro'] = Direccion.objects.none()
        context['proximos_eventos'] = queryset_eventos_visibles(user).filter(
            fecha_fin__gte=timezone.now()
        ).order_by('fecha_inicio')[:10]

        if not es_intendencia:
            context['proyectos_programados'] = queryset_proyectos_visibles(user).filter(
                fecha_programada__isnull=False
            ).select_related('eje', 'secretaria_responsable').order_by('fecha_programada')
            context['tareas_programadas'] = queryset_tareas_visibles(user).filter(
                fecha_limite__isnull=False, archivado=False
            ).exclude(estado=Tarea.ESTADO_FINALIZADA).select_related(
                'proyecto', 'area_principal', 'direccion'
            ).order_by('fecha_limite')[:25]
        else:
            context['proyectos_programados'] = []
            context['tareas_programadas'] = []
        return context


class AgendaListView(PermisoRequeridoMixin, ListView):
    """Listado tabular de eventos de Agenda con filtros por proyecto, eje, secretaría, rol y fechas."""
    model = EventoAgenda
    template_name = 'gestion/agenda/agenda_lista.html'
    context_object_name = 'eventos'
    paginate_by = 20
    permiso_requerido = 'ver_agenda'

    def get_queryset(self):
        qs = queryset_eventos_visibles(self.request.user)

        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(Q(titulo__icontains=q) | Q(descripcion__icontains=q) | Q(ubicacion__icontains=q))

        proyecto_id = self.request.GET.get('proyecto')
        if proyecto_id:
            qs = qs.filter(proyecto_id=proyecto_id)

        eje_id = self.request.GET.get('eje')
        if eje_id:
            qs = qs.filter(proyecto__eje_id=eje_id)

        sec_id = self.request.GET.get('secretaria')
        if sec_id:
            qs = qs.filter(proyecto__secretaria_responsable_id=sec_id)

        dir_id = self.request.GET.get('direccion')
        if dir_id:
            qs = qs.filter(
                Q(proyecto__direcciones_intervinientes__id=dir_id)
                | Q(proyecto__tareas__direccion_id=dir_id)
                | Q(requiere_directores__perfil__direccion_id=dir_id)
            ).distinct()

        rol_part = self.request.GET.get('rol_participante')
        if rol_part == 'intendente':
            qs = qs.filter(requiere_intendente=True)
        elif rol_part == 'secretario':
            qs = qs.filter(requiere_secretarios__isnull=False).distinct()
        elif rol_part == 'director':
            qs = qs.filter(requiere_directores__isnull=False).distinct()

        estado = self.request.GET.get('estado')
        if estado:
            qs = qs.filter(estado=estado)

        alcance_ev = self.request.GET.get('alcance_ev', '').strip()
        if alcance_ev == 'oficiales':
            qs = qs.filter(
                Q(proyecto__isnull=False)
                | Q(creado_por__is_superuser=True)
                | Q(creado_por__perfil__rol__in=[PerfilUsuario.Rol.ASESORIA, PerfilUsuario.Rol.INTENDENCIA])
            ).distinct()
        elif alcance_ev == 'propios':
            qs = qs.filter(creado_por=self.request.user)
        elif alcance_ev == 'sin_proyecto':
            qs = qs.filter(proyecto__isnull=True)
        elif alcance_ev == 'con_proyecto':
            qs = qs.filter(proyecto__isnull=False)

        fecha_desde = self.request.GET.get('fecha_desde')
        if fecha_desde:
            try:
                dt_desde = timezone.make_aware(datetime.combine(date.fromisoformat(fecha_desde[:10]), time.min))
                qs = qs.filter(fecha_inicio__gte=dt_desde)
            except ValueError:
                pass

        fecha_hasta = self.request.GET.get('fecha_hasta')
        if fecha_hasta:
            try:
                dt_hasta = timezone.make_aware(datetime.combine(date.fromisoformat(fecha_hasta[:10]), time.max))
                qs = qs.filter(fecha_inicio__lte=dt_hasta)
            except ValueError:
                pass

        return qs.order_by('fecha_inicio')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['proyectos'] = queryset_proyectos_visibles(self.request.user).order_by('nombre')
        context['ejes'] = Eje.objects.filter(activo=True).order_by('nombre')
        context['secretarias'] = Area.objects.filter(activo=True).order_by('nombre')
        context['estados'] = EventoAgenda.Estado.choices
        context['filtros_activos'] = self.request.GET
        for ev in context.get('eventos', []):
            ev.puede_editar = puede(self.request.user, 'editar_evento_agenda', ev)
        return context


class EventoAgendaCreateView(PermisoRequeridoMixin, CreateView):
    """Creación de evento en Agenda (compartidos: DEV/INTENDENCIA/ASESORIA; propios: resto salvo PUBLICO)."""
    model = EventoAgenda
    form_class = EventoAgendaForm
    template_name = 'gestion/agenda/evento_agenda_modal.html'
    success_url = reverse_lazy('gestion:agenda_calendar')
    permiso_requerido = 'crear_evento_agenda'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['usuario'] = self.request.user
        return kwargs

    def get_initial(self):
        initial = super().get_initial()
        proyecto_id = self.request.GET.get('proyecto')
        if proyecto_id:
            initial['proyecto'] = proyecto_id
        return initial

    def form_valid(self, form):
        form.instance.creado_por = self.request.user
        form.instance._current_user = self.request.user
        response = super().form_valid(form)
        if form.puede_convocar_roles:
            receptores = list(self.object.requiere_secretarios.all()) + list(self.object.requiere_directores.all())
            if self.object.requiere_intendente:
                receptores.extend(usuarios_por_roles(PerfilUsuario.Rol.INTENDENCIA))
            if receptores:
                proy_txt = (
                    f"vinculado al proyecto '{self.object.proyecto.nombre}'"
                    if self.object.proyecto_id else "sin proyecto vinculado"
                )
                notificar_usuarios(
                    receptores,
                    Notificacion.Tipo.AGENDA,
                    f"Convocatoria a Agenda: {self.object.titulo}",
                    f"Evento programado para el {self.object.fecha_inicio:%d/%m/%Y %H:%M} ({proy_txt}).",
                    url_destino=reverse('gestion:agenda_calendar'),
                    excluir_user=self.request.user,
                )
        messages.success(self.request, f'Evento "{self.object.titulo}" programado en la Agenda.')
        return response


class EventoAgendaUpdateView(PermisoRequeridoMixin, UpdateView):
    """Edición de evento en Agenda (ASESORIA/DEV cualquiera; demás roles solo eventos propios)."""
    model = EventoAgenda
    form_class = EventoAgendaForm
    template_name = 'gestion/agenda/evento_agenda_modal.html'
    success_url = reverse_lazy('gestion:agenda_calendar')
    permiso_requerido = 'editar_evento_agenda'

    def get_objeto_permiso(self):
        return self.get_object()

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['usuario'] = self.request.user
        return kwargs

    def get_initial(self):
        initial = super().get_initial()
        proyecto_id = self.request.GET.get('proyecto')
        if proyecto_id:
            initial['proyecto'] = proyecto_id
        return initial

    def form_valid(self, form):
        form.instance._current_user = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, f'Evento "{self.object.titulo}" actualizado.')
        return response


class EventoAgendaDeleteView(PermisoRequeridoMixin, View):
    """Eliminación de evento en Agenda (ASESORIA/DEV cualquiera; demás roles solo eventos propios)."""
    permiso_requerido = 'ver_agenda'

    def post(self, request, pk):
        evento = get_object_or_404(EventoAgenda, pk=pk)
        if not puede(request.user, 'editar_evento_agenda', evento):
            return denegar_permiso(request, "No tenés permisos para eliminar este evento de la Agenda.")
        titulo = evento.titulo
        evento.delete()
        messages.info(request, f'El evento "{titulo}" fue eliminado de la Agenda.')
        return redirect('gestion:agenda_calendar')


class AgendaApiEventosView(PermisoRequeridoMixin, View):
    """
    Endpoint JSON para FullCalendar (/agenda/api/eventos/).
    Devuelve dos capas respetando permisos:
    1. Fechas programadas de proyectos (solo lectura, no editable).
    2. Eventos de Agenda visibles para el usuario.
    """
    permiso_requerido = 'ver_agenda'

    def get(self, request):
        user = request.user
        rol = get_rol(user)
        puede_gestionar = puede(user, 'gestionar_agenda')
        incluir_planificacion = (rol != PerfilUsuario.Rol.INTENDENCIA)
        start = request.GET.get('start')
        end = request.GET.get('end')

        tipo_filtro = request.GET.get('tipo', 'todos').strip()
        if tipo_filtro not in ('todos', 'eventos', 'proyectos', 'tareas'):
            tipo_filtro = 'todos'
        fecha_desde = request.GET.get('fecha_desde', '').strip()
        fecha_hasta = request.GET.get('fecha_hasta', '').strip()
        eje_id = request.GET.get('eje', '').strip()
        proyecto_id = request.GET.get('proyecto', '').strip()
        secretaria_id = request.GET.get('secretaria', '').strip()
        direccion_id = request.GET.get('direccion', '').strip()
        estado_ev = request.GET.get('estado', '').strip()
        alcance_ev = request.GET.get('alcance_ev', '').strip()
        q_texto = request.GET.get('q', '').strip()

        eventos_json = []

        if incluir_planificacion and not estado_ev and not alcance_ev and tipo_filtro in ('todos', 'proyectos'):
            # Capa 1A: Fechas programadas de proyectos (solo lectura)
            proyectos = queryset_proyectos_visibles(user).filter(fecha_programada__isnull=False).select_related('eje', 'secretaria_responsable')
            if q_texto:
                proyectos = proyectos.filter(Q(nombre__icontains=q_texto) | Q(descripcion__icontains=q_texto))
            if start:
                proyectos = proyectos.filter(fecha_programada__gte=start[:10])
            if end:
                proyectos = proyectos.filter(fecha_programada__lte=end[:10])
            if fecha_desde:
                proyectos = proyectos.filter(fecha_programada__gte=fecha_desde[:10])
            if fecha_hasta:
                proyectos = proyectos.filter(fecha_programada__lte=fecha_hasta[:10])
            if eje_id:
                proyectos = proyectos.filter(eje_id=eje_id)
            if proyecto_id:
                proyectos = proyectos.filter(pk=proyecto_id)
            if secretaria_id:
                proyectos = proyectos.filter(
                    Q(secretaria_responsable_id=secretaria_id)
                    | Q(direcciones_intervinientes__area_id=secretaria_id)
                ).distinct()
            if direccion_id:
                proyectos = proyectos.filter(
                    Q(direcciones_intervinientes__id=direccion_id)
                    | Q(tareas__direccion_id=direccion_id)
                    | Q(tareas__direcciones_invitadas__id=direccion_id)
                ).distinct()

            for p in proyectos:
                fecha_real = p.fecha_finalizacion_real_calculada
                crear_ev_url = (
                    f"{reverse('gestion:evento_create')}?proyecto={p.pk}"
                    if (puede_gestionar and p.todas_tareas_finalizadas)
                    else ''
                )
                desc_extra = (
                    f"Fecha límite planificada del proyecto (todas sus tareas finalizaron el {fecha_real.strftime('%d/%m/%Y')})."
                    if fecha_real
                    else "Fecha límite planificada del proyecto (solo lectura)."
                )
                eventos_json.append({
                    'id': f'proy-{p.pk}',
                    'title': f'Proyecto: {p.nombre}',
                    'start': p.fecha_programada.isoformat(),
                    'allDay': True,
                    'color': '#d97706' if p.esta_vencida else '#64748b',
                    'editable': False,
                    'extendedProps': {
                        'tipo': 'proyecto_programado',
                        'proyecto_id': p.pk,
                        'proyecto_nombre': p.nombre,
                        'proyecto_url': reverse('gestion:proyecto_detail', kwargs={'pk': p.pk}),
                        'crear_evento_url': crear_ev_url,
                        'estado': p.get_estado_display(),
                        'secretaria': p.secretaria_responsable.nombre,
                        'descripcion': desc_extra,
                        'participantes': [],
                        'editable': False,
                    }
                })

                if fecha_real:
                    eventos_json.append({
                        'id': f'proy-real-{p.pk}',
                        'title': f'Cierre Real: {p.nombre}',
                        'start': fecha_real.isoformat(),
                        'allDay': True,
                        'color': '#16a34a',
                        'editable': False,
                        'extendedProps': {
                            'tipo': 'proyecto_cierre_real',
                            'proyecto_id': p.pk,
                            'proyecto_nombre': p.nombre,
                            'proyecto_url': reverse('gestion:proyecto_detail', kwargs={'pk': p.pk}),
                            'crear_evento_url': crear_ev_url,
                            'estado': 'Tareas 100% Finalizadas',
                            'secretaria': p.secretaria_responsable.nombre,
                            'descripcion': 'Todas las tareas de este proyecto fueron finalizadas. Listo para planificar evento en Agenda.',
                            'participantes': [],
                            'editable': False,
                        }
                    })

        if incluir_planificacion and not estado_ev and not alcance_ev and tipo_filtro in ('todos', 'tareas'):
            # Capa 1B: Fechas de planificación de tareas visibles
            tareas_plan = queryset_tareas_visibles(user).filter(
                fecha_limite__isnull=False, archivado=False
            ).exclude(estado=Tarea.ESTADO_FINALIZADA).select_related('proyecto', 'area_principal', 'direccion')
            if q_texto:
                tareas_plan = tareas_plan.filter(Q(titulo__icontains=q_texto) | Q(proyecto__nombre__icontains=q_texto))
            if start:
                tareas_plan = tareas_plan.filter(fecha_limite__gte=start[:10])
            if end:
                tareas_plan = tareas_plan.filter(fecha_limite__lte=end[:10])
            if fecha_desde:
                tareas_plan = tareas_plan.filter(fecha_limite__gte=fecha_desde[:10])
            if fecha_hasta:
                tareas_plan = tareas_plan.filter(fecha_limite__lte=fecha_hasta[:10])
            if eje_id:
                tareas_plan = tareas_plan.filter(proyecto__eje_id=eje_id)
            if proyecto_id:
                tareas_plan = tareas_plan.filter(proyecto_id=proyecto_id)
            if secretaria_id:
                tareas_plan = tareas_plan.filter(
                    Q(area_principal_id=secretaria_id)
                    | Q(areas_intervinientes__id=secretaria_id)
                    | Q(direcciones_invitadas__area_id=secretaria_id)
                ).distinct()
            if direccion_id:
                tareas_plan = tareas_plan.filter(
                    Q(direccion_id=direccion_id) | Q(direcciones_invitadas__id=direccion_id)
                ).distinct()

            for t in tareas_plan:
                dep_txt = t.direccion.nombre if t.direccion else t.area_principal.nombre
                eventos_json.append({
                    'id': f'tarea-{t.pk}',
                    'title': f'Tarea: {t.titulo}',
                    'start': t.fecha_limite.isoformat(),
                    'allDay': True,
                    'color': '#dc2626' if t.esta_vencida else '#7c3aed',
                    'editable': False,
                    'extendedProps': {
                        'tipo': 'tarea_programada',
                        'proyecto_id': t.proyecto_id,
                        'proyecto_nombre': t.proyecto.nombre if t.proyecto else 'Sin proyecto',
                        'proyecto_url': reverse('tarea_seguimiento', kwargs={'pk': t.pk}),
                        'link_label': 'Ir a Seguimiento de Tarea',
                        'crear_evento_url': '',
                        'estado': f"{t.get_estado_display()} · {t.porcentaje_general}%",
                        'secretaria': dep_txt,
                        'descripcion': f"Fecha límite planificada de tarea ({t.area_principal.codigo}).",
                        'participantes': [],
                        'editable': False,
                    }
                })

        # Capa 2: Eventos de Agenda (validados por Asesoría)
        if tipo_filtro in ('todos', 'eventos'):
            colores_estado = {
                EventoAgenda.Estado.PROGRAMADO: '#338c33',
                EventoAgenda.Estado.REALIZADO: '#0284c7',
                EventoAgenda.Estado.REPROGRAMADO: '#d97706',
                EventoAgenda.Estado.CANCELADO: '#dc2626',
            }
            eventos = queryset_eventos_visibles(user).prefetch_related('requiere_secretarios', 'requiere_directores')
            if start:
                try:
                    dt_start = timezone.make_aware(datetime.combine(date.fromisoformat(start[:10]), time.min))
                    eventos = eventos.filter(fecha_fin__gte=dt_start)
                except ValueError:
                    pass
            if end:
                try:
                    dt_end = timezone.make_aware(datetime.combine(date.fromisoformat(end[:10]), time.max))
                    eventos = eventos.filter(fecha_inicio__lte=dt_end)
                except ValueError:
                    pass
            if fecha_desde:
                try:
                    dt_fd = timezone.make_aware(datetime.combine(date.fromisoformat(fecha_desde[:10]), time.min))
                    eventos = eventos.filter(fecha_fin__gte=dt_fd)
                except ValueError:
                    pass
            if fecha_hasta:
                try:
                    dt_fh = timezone.make_aware(datetime.combine(date.fromisoformat(fecha_hasta[:10]), time.max))
                    eventos = eventos.filter(fecha_inicio__lte=dt_fh)
                except ValueError:
                    pass
            if eje_id:
                eventos = eventos.filter(proyecto__eje_id=eje_id)
            if proyecto_id:
                eventos = eventos.filter(proyecto_id=proyecto_id)
            if secretaria_id:
                eventos = eventos.filter(
                    Q(proyecto__secretaria_responsable_id=secretaria_id)
                    | Q(proyecto__direcciones_intervinientes__area_id=secretaria_id)
                ).distinct()
            if direccion_id:
                eventos = eventos.filter(
                    Q(proyecto__direcciones_intervinientes__id=direccion_id)
                    | Q(proyecto__tareas__direccion_id=direccion_id)
                    | Q(requiere_directores__perfil__direccion_id=direccion_id)
                ).distinct()
            if estado_ev:
                eventos = eventos.filter(estado=estado_ev)
            if alcance_ev == 'oficiales':
                eventos = eventos.filter(
                    Q(proyecto__isnull=False)
                    | Q(creado_por__is_superuser=True)
                    | Q(creado_por__perfil__rol__in=[PerfilUsuario.Rol.ASESORIA, PerfilUsuario.Rol.INTENDENCIA])
                ).distinct()
            elif alcance_ev == 'propios':
                eventos = eventos.filter(creado_por=user)
            elif alcance_ev == 'sin_proyecto':
                eventos = eventos.filter(proyecto__isnull=True)
            elif alcance_ev == 'con_proyecto':
                eventos = eventos.filter(proyecto__isnull=False)
            if q_texto:
                eventos = eventos.filter(
                    Q(titulo__icontains=q_texto)
                    | Q(proyecto__nombre__icontains=q_texto)
                    | Q(ubicacion__icontains=q_texto)
                )

            for ev in eventos:
                editable_ev = puede(user, 'editar_evento_agenda', ev)
                eventos_json.append({
                    'id': f'ev-{ev.pk}',
                    'title': ev.titulo,
                    'start': timezone.localtime(ev.fecha_inicio).isoformat(),
                    'end': timezone.localtime(ev.fecha_fin).isoformat(),
                    'color': colores_estado.get(ev.estado, '#338c33'),
                    'editable': False,
                    'extendedProps': {
                        'tipo': 'evento_agenda',
                        'evento_id': ev.pk,
                        'proyecto_id': ev.proyecto_id,
                        'proyecto_nombre': ev.proyecto.nombre if ev.proyecto_id else 'Sin proyecto vinculado (Evento independiente)',
                        'proyecto_url': reverse('gestion:proyecto_detail', kwargs={'pk': ev.proyecto_id}) if ev.proyecto_id else '',
                        'edit_url': reverse('gestion:evento_update', kwargs={'pk': ev.pk}) if editable_ev else '',
                        'delete_url': reverse('gestion:evento_delete', kwargs={'pk': ev.pk}) if editable_ev else '',
                        'estado': ev.get_estado_display(),
                        'ubicacion': ev.ubicacion or 'A confirmar',
                        'descripcion': ev.descripcion or '',
                        'participantes': ev.participantes,
                        'editable': editable_ev,
                    }
                })

        return JsonResponse(eventos_json, safe=False)
