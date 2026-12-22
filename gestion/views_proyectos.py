"""
Vistas basadas en clases para la gestión de Ejes Estratégicos, Proyectos,
Ampliaciones de Proyecto y Reconducciones de Tarea (FASE 2).
"""

from datetime import date
from decimal import Decimal
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import View, ListView, DetailView, CreateView, UpdateView

from .models import (
    Eje, Proyecto, AmpliacionProyecto, ReconduccionTarea, EventoAgenda,
    Tarea, ComentarioActualizacion, Area, Direccion, PerfilUsuario, Notificacion,
    MensajeProyecto, ArchivoChatProyecto, LecturaChatProyecto
)
from .forms import (
    EjeForm, ProyectoForm, AmpliacionProyectoForm, ReconduccionTareaForm
)
from .utils import (
    PermisoRequeridoMixin, puede, get_rol, es_dev,
    queryset_proyectos_visibles, queryset_tareas_visibles,
    usuarios_por_roles, usuarios_responsables_proyecto, notificar_usuarios,
    queryset_proyectos_propios, queryset_proyectos_compartidos,
    dependencias_permitidas_para_usuario,
    calcular_semaforo_proyecto,
    marcar_notificaciones_leidas_por_url,
    puede_participar_chat_proyecto,
)

ROLES_GESTION_PRIORIDAD = (
    PerfilUsuario.Rol.DEV,
    PerfilUsuario.Rol.INTENDENCIA,
    PerfilUsuario.Rol.ASESORIA,
)


# ==============================================================================
# 1. CRUD DE EJES ESTRATÉGICOS
# ==============================================================================
class EjeListView(PermisoRequeridoMixin, ListView):
    """Lista los ejes estratégicos activos con conteo de proyectos visibles."""
    model = Eje
    template_name = 'gestion/ejes/ejes_lista.html'
    context_object_name = 'ejes'
    permiso_requerido = 'ver_ejes'

    def get_queryset(self):
        qs = Eje.objects.filter(activo=True).order_by('nombre')
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(Q(nombre__icontains=q) | Q(descripcion__icontains=q))
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        proyectos_visibles = queryset_proyectos_visibles(self.request.user)
        ejes_info = []
        for eje in context['ejes']:
            proys_eje = proyectos_visibles.filter(eje=eje)
            ejes_info.append({
                'eje': eje,
                'total_proyectos': proys_eje.count(),
                'finalizados': proys_eje.filter(estado=Proyecto.Estado.FINALIZADO).count(),
                'en_ejecucion': proys_eje.filter(estado=Proyecto.Estado.EN_EJECUCION).count(),
            })
        context['ejes_info'] = ejes_info
        context['puede_gestionar_ejes'] = puede(self.request.user, 'configurar_catalogos')
        return context


class EjeDetailView(PermisoRequeridoMixin, DetailView):
    """Detalle de un Eje con proyectos asociados visibles y KPIs consolidados."""
    model = Eje
    template_name = 'gestion/ejes/eje_detalle.html'
    context_object_name = 'eje'
    permiso_requerido = 'ver_ejes'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        eje = self.object
        proyectos = queryset_proyectos_visibles(self.request.user).filter(eje=eje).select_related(
            'secretaria_responsable'
        )
        proyectos_ordenados = sorted(
            proyectos,
            key=lambda p: (p.prioridad_orden, p.fecha_programada or date.max)
        )
        total = len(proyectos_ordenados)
        finalizados = sum(1 for p in proyectos_ordenados if p.estado == Proyecto.Estado.FINALIZADO)
        en_ejecucion = sum(1 for p in proyectos_ordenados if p.estado == Proyecto.Estado.EN_EJECUCION)
        vencidos = sum(1 for p in proyectos_ordenados if p.esta_vencida)
        mca_total = sum((p.mca_calculado for p in proyectos_ordenados), Decimal('0.00'))

        context['proyectos'] = proyectos_ordenados
        context['kpis_eje'] = {
            'total': total,
            'finalizados': finalizados,
            'en_ejecucion': en_ejecucion,
            'vencidos': vencidos,
            'mca_total': mca_total,
        }
        context['puede_gestionar_ejes'] = puede(self.request.user, 'configurar_catalogos')
        return context


class EjeCreateView(PermisoRequeridoMixin, CreateView):
    """Creación de un Eje Estratégico (catálogo: solo DEV)."""
    model = Eje
    form_class = EjeForm
    template_name = 'gestion/ejes/eje_form.html'
    success_url = reverse_lazy('gestion:eje_list')
    permiso_requerido = 'configurar_catalogos'

    def form_valid(self, form):
        form.instance._current_user = self.request.user
        messages.success(self.request, f'Eje "{form.instance.nombre}" creado correctamente.')
        return super().form_valid(form)


class EjeUpdateView(PermisoRequeridoMixin, UpdateView):
    """Edición de un Eje Estratégico (catálogo: solo DEV)."""
    model = Eje
    form_class = EjeForm
    template_name = 'gestion/ejes/eje_form.html'
    success_url = reverse_lazy('gestion:eje_list')
    permiso_requerido = 'configurar_catalogos'

    def form_valid(self, form):
        form.instance._current_user = self.request.user
        messages.success(self.request, f'Eje "{form.instance.nombre}" actualizado correctamente.')
        return super().form_valid(form)


class EjeDeleteView(PermisoRequeridoMixin, View):
    """Eliminación lógica (soft delete: activo=False) de un Eje (catálogo: solo DEV)."""
    permiso_requerido = 'configurar_catalogos'

    def post(self, request, pk):
        eje = get_object_or_404(Eje, pk=pk)
        eje._current_user = request.user
        eje.activo = False
        eje.save()
        messages.info(request, f'El eje "{eje.nombre}" fue desactivado (soft delete).')
        return redirect('gestion:eje_list')


# ==============================================================================
# 2. CRUD Y FLUJO DE PROYECTOS
# ==============================================================================
class ProyectoListView(PermisoRequeridoMixin, ListView):
    """
    Listado de Proyectos visibles según rol, con filtros completos y
    ordenamiento por prioridad (vencidos primero, luego prioritarios, luego fecha).
    """
    model = Proyecto
    template_name = 'gestion/proyectos/proyectos_lista.html'
    context_object_name = 'proyectos'
    paginate_by = 15
    permiso_requerido = 'ver_proyecto'

    def _usa_bandejas(self):
        return get_rol(self.request.user) in (
            PerfilUsuario.Rol.SECRETARIA,
            PerfilUsuario.Rol.DIRECCION,
            PerfilUsuario.Rol.SUBDIRECCION,
        )

    def get_queryset(self):
        if not self._usa_bandejas():
            qs = queryset_proyectos_visibles(self.request.user)
        else:
            bandeja = self.request.GET.get('bandeja', 'mia')
            if bandeja == 'compartidas':
                qs = queryset_proyectos_compartidos(self.request.user)
            else:
                qs = queryset_proyectos_propios(self.request.user)
        qs = qs.select_related(
            'eje', 'secretaria_responsable'
        ).prefetch_related('direcciones_intervinientes')

        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(Q(nombre__icontains=q) | Q(descripcion__icontains=q))

        eje_id = self.request.GET.get('eje')
        if eje_id:
            qs = qs.filter(eje_id=eje_id)

        sec_id = self.request.GET.get('secretaria')
        if sec_id:
            qs = qs.filter(secretaria_responsable_id=sec_id)

        dir_id = self.request.GET.get('direccion')
        if dir_id:
            qs = qs.filter(direcciones_intervinientes__id=dir_id).distinct()

        estado = self.request.GET.get('estado')
        if estado:
            qs = qs.filter(estado=estado)

        if self.request.GET.get('prioritario') == '1':
            qs = qs.filter(es_prioritario_intendencia=True)

        fecha_desde = self.request.GET.get('fecha_desde')
        if fecha_desde:
            qs = qs.filter(fecha_programada__gte=fecha_desde)

        fecha_hasta = self.request.GET.get('fecha_hasta')
        if fecha_hasta:
            qs = qs.filter(fecha_programada__lte=fecha_hasta)

        # Orden por estado operativo (Planificado -> En Ejecución -> Bloqueado -> Para Validar -> Finalizado -> Cancelado),
        # y dentro de cada estado por prioridad_orden y fecha_programada ascendente
        orden_estados = {
            Proyecto.Estado.PLANIFICADO: 0,
            Proyecto.Estado.EN_EJECUCION: 1,
            Proyecto.Estado.BLOQUEADO: 2,
            Proyecto.Estado.PARA_VALIDAR: 3,
            Proyecto.Estado.FINALIZADO: 4,
            Proyecto.Estado.CANCELADO: 5,
        }
        proyectos_ordenados = sorted(
            qs,
            key=lambda p: (orden_estados.get(p.estado, 9), p.prioridad_orden, p.fecha_programada or date.max, -p.id)
        )
        return proyectos_ordenados

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        usa_bandejas = self._usa_bandejas()
        bandeja = self.request.GET.get('bandeja', 'mia')
        context['usa_bandejas'] = usa_bandejas
        context['bandeja_activa'] = bandeja if bandeja in ('mia', 'compartidas') else 'mia'
        context['count_bandeja_mia'] = queryset_proyectos_propios(user).count() if usa_bandejas else 0
        context['count_bandeja_compartidas'] = queryset_proyectos_compartidos(user).count() if usa_bandejas else 0
        context['ejes'] = Eje.objects.filter(activo=True).order_by('nombre')
        context['secretarias'] = Area.objects.filter(activo=True).order_by('nombre')
        context['direcciones'] = Direccion.objects.filter(activo=True).select_related('area').order_by('area__nombre', 'nombre')
        context['estados'] = Proyecto.Estado.choices
        context['filtros_activos'] = self.request.GET
        context['proyectos_editables_ids'] = {
            p.pk for p in context['proyectos'] if puede(user, 'editar_proyecto', p)
        }
        params_sin_page = self.request.GET.copy()
        params_sin_page.pop('page', None)
        context['querystring_sin_page'] = params_sin_page.urlencode()
        return context


class ProyectoDetailView(PermisoRequeridoMixin, DetailView):
    """
    Ficha detallada del Proyecto: datos generales, direcciones intervinientes M2M,
    tareas asociadas, ampliaciones, reconducciones de sus tareas y acciones de flujo.
    """
    model = Proyecto
    template_name = 'gestion/proyectos/proyecto_detalle.html'
    context_object_name = 'proyecto'

    def dispatch(self, request, *args, **kwargs):
        res = super().dispatch(request, *args, **kwargs)
        if res.status_code != 200 and request.method == 'GET':
            return res
        proyecto = self.get_object()
        if not puede(request.user, 'ver_proyecto', proyecto):
            return HttpResponseForbidden("No tiene permisos para ver este proyecto.")
        return res

    def post(self, request, *args, **kwargs):
        """Permite actualizar direcciones_intervinientes M2M desde el detalle."""
        proyecto = self.get_object()
        if not puede(request.user, 'editar_proyecto', proyecto):
            return HttpResponseForbidden("No tiene permisos para modificar direcciones de este proyecto.")

        accion = request.POST.get('accion')
        if accion == 'actualizar_direcciones':
            dir_ids = request.POST.getlist('direcciones_intervinientes')
            proyecto.direcciones_intervinientes.set(dir_ids)
            messages.success(request, "Direcciones intervinientes actualizadas correctamente.")
        return redirect('gestion:proyecto_detail', pk=proyecto.pk)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        proyecto = self.object
        usuario = self.request.user
        rol = get_rol(usuario)
        marcar_notificaciones_leidas_por_url(
            usuario,
            reverse('gestion:proyecto_detail', kwargs={'pk': proyecto.pk})
        )

        tareas_proy = proyecto.tareas.filter(archivado=False).select_related(
            'area_principal', 'direccion', 'barrio_principal'
        )
        if rol == PerfilUsuario.Rol.PUBLICO:
            tareas_proy = tareas_proy.filter(estado=Tarea.ESTADO_FINALIZADA)

        tareas_participa_ids = set(
            queryset_tareas_visibles(usuario).filter(proyecto=proyecto).values_list('pk', flat=True)
        )
        context['tareas_participa_ids'] = tareas_participa_ids
        context['tareas'] = sorted(
            tareas_proy,
            key=lambda t: (0 if t.pk in tareas_participa_ids else 1, t.prioridad_orden, t.fecha_limite or date.max)
        )
        context['tareas_editables_ids'] = {
            t.pk for t in context['tareas'] if puede(usuario, 'editar_tarea', t)
        }
        context['ampliaciones'] = proyecto.ampliaciones.select_related('creado_por').all()
        context['reconducciones'] = ReconduccionTarea.objects.filter(
            tarea__proyecto=proyecto
        ).select_related('tarea', 'creado_por').order_by('-fecha', '-creado_en')

        context['ampliacion_form'] = AmpliacionProyectoForm(proyecto=proyecto, initial={'fecha': date.today()})
        context['direcciones_disponibles'] = Direccion.objects.filter(activo=True).select_related('area')
        context['direcciones_seleccionadas_ids'] = list(
            proyecto.direcciones_intervinientes.values_list('id', flat=True)
        )

        context['puede_editar'] = puede(usuario, 'editar_proyecto', proyecto)
        context['puede_finalizar'] = puede(usuario, 'finalizar_proyecto', proyecto)
        context['puede_validar'] = puede(usuario, 'validar_proyecto', proyecto)
        context['puede_marcar_prioritario'] = rol in ROLES_GESTION_PRIORIDAD
        context['puede_usar_chat'] = puede_participar_chat_proyecto(usuario, proyecto)
        context['semaforo_proyecto'] = calcular_semaforo_proyecto(proyecto)
        context['es_colaborador_proyecto'] = (
            not context['puede_editar']
            and rol in (PerfilUsuario.Rol.SECRETARIA, PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION)
        )
        context['tiene_evento_agenda'] = proyecto.eventos_agenda.exclude(
            estado=EventoAgenda.Estado.CANCELADO
        ).exists()
        if puede(usuario, 'ver_agenda'):
            context['eventos_agenda'] = proyecto.eventos_agenda.order_by('fecha_inicio')
        else:
            context['eventos_agenda'] = []

        total_fin = proyecto.total_financiamiento
        if total_fin > 0:
            context['pct_fin_propio'] = round((float(proyecto.monto_financiamiento_propio) / float(total_fin)) * 100, 1)
            context['pct_fin_mixto'] = round((float(proyecto.monto_financiamiento_mixto) / float(total_fin)) * 100, 1)
            context['pct_fin_provincial'] = round((float(proyecto.monto_financiamiento_provincial) / float(total_fin)) * 100, 1)
        else:
            context['pct_fin_propio'] = context['pct_fin_mixto'] = context['pct_fin_provincial'] = 0
        return context


class ProyectoCreateView(PermisoRequeridoMixin, CreateView):
    """Creación de un nuevo Proyecto (modal/formulario de 5 secciones)."""
    model = Proyecto
    form_class = ProyectoForm
    template_name = 'gestion/proyectos/proyecto_form_modal.html'
    permiso_requerido = 'crear_proyecto'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['usuario'] = self.request.user
        return kwargs

    def form_valid(self, form):
        form.instance.creado_por = self.request.user
        form.instance._current_user = self.request.user
        response = super().form_valid(form)
        notificar_usuarios(
            usuarios_responsables_proyecto(self.object),
            Notificacion.Tipo.PROYECTO_PLANIFICADO,
            f"Nuevo proyecto asignado: {self.object.nombre}",
            f"Se creó el proyecto '{self.object.nombre}' en estado {self.object.get_estado_display()}.",
            url_destino=reverse('gestion:proyecto_detail', kwargs={'pk': self.object.pk}),
            excluir_user=self.request.user,
        )
        messages.success(self.request, f'Proyecto "{self.object.nombre}" creado correctamente.')
        return response

    def get_success_url(self):
        return reverse('gestion:proyecto_detail', kwargs={'pk': self.object.pk})


class ProyectoUpdateView(PermisoRequeridoMixin, UpdateView):
    """Edición de un Proyecto existente."""
    model = Proyecto
    form_class = ProyectoForm
    template_name = 'gestion/proyectos/proyecto_form_modal.html'

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        proyecto = self.get_object()
        if not puede(request.user, 'editar_proyecto', proyecto):
            return HttpResponseForbidden("No tiene permisos para editar este proyecto.")
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['usuario'] = self.request.user
        return kwargs

    def form_valid(self, form):
        proyecto_previo = Proyecto.objects.get(pk=self.object.pk)
        anteriores_ids = {u.pk for u in usuarios_responsables_proyecto(proyecto_previo)}

        form.instance._current_user = self.request.user
        response = super().form_valid(form)

        nuevos_usuarios = [
            u for u in usuarios_responsables_proyecto(self.object)
            if u.pk not in anteriores_ids
        ]
        if nuevos_usuarios:
            notificar_usuarios(
                nuevos_usuarios,
                Notificacion.Tipo.PROYECTO_PLANIFICADO,
                f"Incorporado al proyecto: {self.object.nombre}",
                f"Tu área fue incorporada al proyecto '{self.object.nombre}' (estado: {self.object.get_estado_display()}).",
                url_destino=reverse('gestion:proyecto_detail', kwargs={'pk': self.object.pk}),
                excluir_user=self.request.user,
            )

        messages.success(self.request, f'Proyecto "{self.object.nombre}" actualizado correctamente.')
        return response

    def get_success_url(self):
        return reverse('gestion:proyecto_detail', kwargs={'pk': self.object.pk})


class ProyectoAccionView(PermisoRequeridoMixin, View):
    """
    Ejecuta transiciones de estado y prioridad sobre un Proyecto:
    - finalizar (respeta regla es_prioritario_intendencia)
    - enviar_validar
    - validar_aprobar / validar_rechazar (solo ASESORIA/INTENDENCIA/DEV)
    - toggle_prioritario (solo ASESORIA/INTENDENCIA/DEV)
    """
    def post(self, request, pk):
        proyecto = get_object_or_404(Proyecto, pk=pk)
        accion = request.POST.get('accion')
        rol = get_rol(request.user)
        proyecto._current_user = request.user

        if accion == 'finalizar':
            if proyecto.es_prioritario_intendencia and es_dev(request.user):
                return HttpResponseForbidden("El superusuario no participa del circuito de validación de negocio.")
            if not puede(request.user, 'finalizar_proyecto', proyecto):
                return HttpResponseForbidden(
                    "Los proyectos prioritarios para Intendencia deben enviarse a 'Para Validar' para su cierre formal."
                )
            proyecto.estado = Proyecto.Estado.FINALIZADO
            if not proyecto.fecha_fin_real:
                proyecto.fecha_fin_real = date.today()
            proyecto.save()
            messages.success(request, f'Proyecto "{proyecto.nombre}" finalizado correctamente.')

        elif accion == 'enviar_validar':
            if not puede(request.user, 'editar_proyecto', proyecto):
                return HttpResponseForbidden("No tiene permisos para enviar a validar este proyecto.")
            if proyecto.avance_ponderado < Decimal('100.00'):
                messages.error(
                    request,
                    f'El proyecto "{proyecto.nombre}" debe alcanzar el 100% de avance antes de enviarse a validar (actual: {proyecto.avance_ponderado}%).'
                )
                return redirect('gestion:proyecto_detail', pk=proyecto.pk)
            proyecto.estado = Proyecto.Estado.PARA_VALIDAR
            proyecto.save()
            notificar_usuarios(
                usuarios_por_roles(PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA),
                Notificacion.Tipo.PARA_VALIDAR,
                f"Proyecto para validar: {proyecto.nombre}",
                f"El proyecto '{proyecto.nombre}' fue enviado a validación por {request.user.get_full_name() or request.user.username}.",
                url_destino=reverse('gestion:proyecto_detail', kwargs={'pk': proyecto.pk}),
                excluir_user=request.user,
            )
            messages.info(request, f'Proyecto "{proyecto.nombre}" enviado a revisión ("Para Validar").')

        elif accion == 'validar_aprobar':
            if es_dev(request.user):
                return HttpResponseForbidden("El superusuario no participa del circuito de validación de negocio.")
            if not puede(request.user, 'validar_proyecto', proyecto):
                return HttpResponseForbidden("Solo Asesoría Técnica o Intendencia pueden validar proyectos en estado PARA_VALIDAR.")
            proyecto.estado = Proyecto.Estado.FINALIZADO
            if not proyecto.fecha_fin_real:
                proyecto.fecha_fin_real = date.today()
            proyecto.save()
            notificar_usuarios(
                usuarios_responsables_proyecto(proyecto),
                Notificacion.Tipo.VALIDACION_APROBADA,
                f"Proyecto validado: {proyecto.nombre}",
                f"El cierre del proyecto '{proyecto.nombre}' fue aprobado por {request.user.get_full_name() or request.user.username}.",
                url_destino=reverse('gestion:proyecto_detail', kwargs={'pk': proyecto.pk}),
                excluir_user=request.user,
            )
            messages.success(request, f'Proyecto "{proyecto.nombre}" validado y FINALIZADO.')

        elif accion == 'validar_rechazar':
            if es_dev(request.user):
                return HttpResponseForbidden("El superusuario no participa del circuito de validación de negocio.")
            if not puede(request.user, 'validar_proyecto', proyecto):
                return HttpResponseForbidden("Solo Asesoría Técnica o Intendencia pueden rechazar validaciones.")
            motivo = request.POST.get('motivo_rechazo', '').strip()
            proyecto.estado = Proyecto.Estado.EN_EJECUCION
            if motivo:
                nota = f"\n[VALIDACIÓN RECHAZADA {date.today():%d/%m/%Y}]: {motivo}"
                proyecto.observaciones = (proyecto.observaciones or '') + nota
            proyecto.save()
            notificar_usuarios(
                usuarios_responsables_proyecto(proyecto),
                Notificacion.Tipo.VALIDACION_RECHAZADA,
                f"Validación de proyecto rechazada: {proyecto.nombre}",
                f"El proyecto '{proyecto.nombre}' regresó a En Ejecución. Motivo: {motivo or 'Sin detalle.'}",
                url_destino=reverse('gestion:proyecto_detail', kwargs={'pk': proyecto.pk}),
                excluir_user=request.user,
            )
            messages.warning(request, f'Validación rechazada. El proyecto regresó a "En Ejecución".')

        elif accion == 'toggle_prioritario':
            if rol not in ROLES_GESTION_PRIORIDAD:
                return HttpResponseForbidden("Solo Intendencia, Asesoría Técnica o DEV pueden marcar prioridad estratégica.")
            proyecto.es_prioritario_intendencia = not proyecto.es_prioritario_intendencia
            proyecto.save()
            estado_prio = "marcado como PRIORITARIO" if proyecto.es_prioritario_intendencia else "desmarcado como prioritario"
            messages.success(request, f'Proyecto {estado_prio} para Intendencia.')

        if accion in ('finalizar', 'validar_aprobar') and proyecto.estado == Proyecto.Estado.FINALIZADO:
            notificar_usuarios(
                usuarios_por_roles(PerfilUsuario.Rol.ASESORIA),
                Notificacion.Tipo.AGENDA,
                f"Proyecto finalizado — Evaluar Agenda: {proyecto.nombre}",
                f"El proyecto '{proyecto.nombre}' fue finalizado. Podés programar un evento en Agenda si aplica.",
                url_destino=f"{reverse('gestion:evento_create')}?proyecto={proyecto.pk}",
                excluir_user=request.user,
            )

        if accion in ('finalizar', 'validar_aprobar') and request.POST.get('ir_agenda') == '1' and puede(request.user, 'gestionar_agenda'):
            return redirect(f"{reverse('gestion:evento_create')}?proyecto={proyecto.pk}")

        return redirect('gestion:proyecto_detail', pk=proyecto.pk)


# ==============================================================================
# 3. AMPLIACIONES DE PROYECTO Y RECONDUCCIONES DE TAREA
# ==============================================================================
class AmpliacionProyectoCreateView(PermisoRequeridoMixin, View):
    """
    Crea una AmpliacionProyecto desde el modal del detalle del proyecto.
    Al guardar, recalcula mca_calculado y registra AuditLog(entidad='ampliacion').
    """
    def get(self, request, proyecto_pk):
        proyecto = get_object_or_404(Proyecto, pk=proyecto_pk)
        if not puede(request.user, 'editar_proyecto', proyecto):
            return HttpResponseForbidden("No tiene permisos para ampliar este proyecto.")
        form = AmpliacionProyectoForm(proyecto=proyecto, initial={'fecha': date.today()})
        return render(request, 'gestion/proyectos/ampliacion_modal.html', {
            'proyecto': proyecto,
            'form': form,
        })

    def post(self, request, proyecto_pk):
        proyecto = get_object_or_404(Proyecto, pk=proyecto_pk)
        if not puede(request.user, 'editar_proyecto', proyecto):
            return HttpResponseForbidden("No tiene permisos para ampliar este proyecto.")

        form = AmpliacionProyectoForm(request.POST, proyecto=proyecto)
        if form.is_valid():
            ampliacion = form.save(commit=False)
            ampliacion.proyecto = proyecto
            ampliacion.creado_por = request.user
            ampliacion.save()
            messages.success(
                request,
                f'Ampliación de ${ampliacion.monto:,.2f} registrada. Nuevo MCA: ${proyecto.mca_calculado:,.2f}.'
            )
            return redirect('gestion:proyecto_detail', pk=proyecto.pk)

        return render(request, 'gestion/proyectos/ampliacion_modal.html', {
            'proyecto': proyecto,
            'form': form,
        })


class ReconduccionTareaCreateView(PermisoRequeridoMixin, View):
    """
    Crea una ReconduccionTarea desde el modal de la tarea.
    Recalcula el MCA del proyecto asociado y registra AuditLog(entidad='reconduccion').
    """
    def get(self, request, tarea_pk):
        tarea = get_object_or_404(Tarea, pk=tarea_pk)
        if not (puede(request.user, 'editar_tarea', tarea) or puede(request.user, 'actualizar_seguimiento_tarea', tarea)):
            return HttpResponseForbidden("No tiene permisos para reconducir esta tarea.")
        form = ReconduccionTareaForm(tarea=tarea, initial={'fecha': date.today()})
        return render(request, 'gestion/tareas/reconduccion_modal.html', {
            'tarea': tarea,
            'form': form,
        })


    def post(self, request, tarea_pk):
        tarea = get_object_or_404(Tarea, pk=tarea_pk)
        if not (puede(request.user, 'editar_tarea', tarea) or puede(request.user, 'actualizar_seguimiento_tarea', tarea)):
            return HttpResponseForbidden("No tiene permisos para reconducir esta tarea.")

        form = ReconduccionTareaForm(request.POST, tarea=tarea)
        if form.is_valid():
            reconduccion = form.save(commit=False)
            reconduccion.tarea = tarea
            reconduccion.creado_por = request.user
            reconduccion.save()
            ComentarioActualizacion.objects.create(
                tarea=tarea,
                autor=request.user,
                quien_comenta=request.user.get_full_name() or request.user.username,
                mensaje=(
                    f"[Reconducción de Tarea | Ajuste: ${reconduccion.monto_ajuste:,.2f} | "
                    f"Nuevo MCA Tarea: ${tarea.monto_contractual_actualizado:,.2f}]\n"
                    f"Motivo: {reconduccion.motivo}"
                ),
            )
            messages.success(request, f'Reconducción (${reconduccion.monto_ajuste:,.2f}) registrada correctamente.')
            if tarea.proyecto_id:
                return redirect('gestion:proyecto_detail', pk=tarea.proyecto_id)
            return redirect('tarea_seguimiento', pk=tarea.pk)

        return render(request, 'gestion/tareas/reconduccion_modal.html', {
            'tarea': tarea,
            'form': form,
        })


def _serializar_mensaje_chat(msg: MensajeProyecto, usuario_actual):
    """Serializa un MensajeProyecto con sus datos de autor, área y adjuntos."""
    autor = msg.autor
    perfil = getattr(autor, 'perfil', None)
    if autor.is_superuser:
        rol_txt = 'DEV'
        area_txt = 'Administración Técnica'
        color_sec = '#0C3613'
    elif perfil:
        rol_txt = perfil.get_rol_display()
        sec = perfil.secretaria or perfil.area
        area_txt = perfil.direccion.nombre if perfil.direccion_id else (sec.nombre if sec else '')
        color_sec = sec.color_identificador if sec and sec.color_identificador else '#338c33'
    else:
        rol_txt = ''
        area_txt = ''
        color_sec = '#338c33'

    exts_img = {'.jpg', '.jpeg', '.png', '.webp', '.gif'}
    exts_vid = {'.mp4', '.mov', '.webm'}
    archivos_list = []
    for a in msg.archivos.all():
        nombre_l = (a.nombre_original or '').lower()
        es_img = any(nombre_l.endswith(ext) for ext in exts_img)
        es_vid = any(nombre_l.endswith(ext) for ext in exts_vid)
        archivos_list.append({
            'id': a.pk,
            'nombre': a.nombre_original,
            'url': a.archivo.url,
            'tamano_mb': a.tamano_megabytes,
            'es_imagen': es_img,
            'es_video': es_vid,
        })

    return {
        'id': msg.pk,
        'autor_nombre': autor.get_full_name() or autor.username,
        'autor_username': autor.username,
        'rol': rol_txt,
        'area': area_txt,
        'color_sec': color_sec,
        'es_mio': (autor.pk == usuario_actual.pk),
        'contenido': msg.contenido,
        'creado_en': timezone.localtime(msg.creado_en).strftime('%d/%m/%Y %H:%M'),
        'archivos': archivos_list,
    }


class ProyectoChatMensajesView(PermisoRequeridoMixin, View):
    """Lista los mensajes del chat interno de un proyecto (polling AJAX)."""
    def get(self, request, pk):
        proyecto = get_object_or_404(Proyecto, pk=pk)
        if not puede_participar_chat_proyecto(request.user, proyecto):
            return JsonResponse({'error': 'No tenés permiso para acceder al chat de este proyecto.'}, status=403)

        desde_id = request.GET.get('desde_id')
        qs = MensajeProyecto.objects.filter(proyecto=proyecto).select_related(
            'autor', 'autor__perfil', 'autor__perfil__secretaria',
            'autor__perfil__area', 'autor__perfil__direccion'
        ).prefetch_related('archivos')
        if desde_id and desde_id.isdigit():
            qs = qs.filter(pk__gt=int(desde_id))

        if request.GET.get('marcar_leido') == '1':
            ultimo_id = (
                MensajeProyecto.objects.filter(proyecto=proyecto)
                .order_by('-pk')
                .values_list('pk', flat=True)
                .first()
                or 0
            )
            if ultimo_id:
                LecturaChatProyecto.objects.update_or_create(
                    proyecto=proyecto,
                    usuario=request.user,
                    defaults={'ultimo_mensaje_id': ultimo_id},
                )

        mensajes_data = [_serializar_mensaje_chat(m, request.user) for m in qs[:100]]
        return JsonResponse({'mensajes': mensajes_data})


class ProyectoChatEnviarView(PermisoRequeridoMixin, View):
    """Publica un mensaje (y adjuntos opcionales hasta 40 MB) en el chat del proyecto."""
    EXTS_PERMITIDAS = {'.pdf', '.jpg', '.jpeg', '.png', '.webp', '.mp4', '.mov', '.xlsx', '.docx'}
    LIMITE_40MB = 40 * 1024 * 1024

    def post(self, request, pk):
        import os

        proyecto = get_object_or_404(Proyecto, pk=pk)
        if not puede_participar_chat_proyecto(request.user, proyecto):
            return JsonResponse({'error': 'No tenés permiso para enviar mensajes en este proyecto.'}, status=403)

        contenido = (request.POST.get('contenido') or '').strip()
        archivos = request.FILES.getlist('archivos')

        if not contenido and not archivos:
            return JsonResponse({'error': 'Escribí un mensaje o adjuntá al menos un archivo.'}, status=400)

        for arch in archivos:
            _, ext = os.path.splitext(arch.name or '')
            if ext.lower() not in self.EXTS_PERMITIDAS:
                return JsonResponse(
                    {'error': f'Formato no permitido ({arch.name}). Permitidos: {", ".join(sorted(self.EXTS_PERMITIDAS))}.'},
                    status=400,
                )
            if arch.size > self.LIMITE_40MB:
                return JsonResponse(
                    {'error': f'El archivo "{arch.name}" supera el límite de 40 MB.'},
                    status=400,
                )

        msg = MensajeProyecto.objects.create(
            proyecto=proyecto,
            autor=request.user,
            contenido=contenido,
        )
        for arch in archivos:
            ArchivoChatProyecto.objects.create(
                mensaje=msg,
                archivo=arch,
                nombre_original=arch.name,
                tipo_mime=getattr(arch, 'content_type', '') or '',
                tamano_bytes=arch.size or 0,
            )

        LecturaChatProyecto.objects.update_or_create(
            proyecto=proyecto,
            usuario=request.user,
            defaults={'ultimo_mensaje_id': msg.pk},
        )
        msg_refrescado = MensajeProyecto.objects.select_related(
            'autor', 'autor__perfil', 'autor__perfil__secretaria',
            'autor__perfil__area', 'autor__perfil__direccion'
        ).prefetch_related('archivos').get(pk=msg.pk)

        return JsonResponse({'mensaje': _serializar_mensaje_chat(msg_refrescado, request.user)}, status=201)


class CentroComunicacionApiView(PermisoRequeridoMixin, View):
    """Resumen unificado de notificaciones recientes y chats de proyectos para la burbuja global."""
    def get(self, request):
        if get_rol(request.user) == PerfilUsuario.Rol.PUBLICO:
            return JsonResponse({'error': 'Acceso no permitido.'}, status=403)

        notifs_qs = Notificacion.objects.filter(usuario=request.user, archivada=False).exclude(
            tipo=Notificacion.Tipo.CHAT_PROYECTO
        )
        no_leidas_count = notifs_qs.filter(leida=False).count()
        notifs_recientes = notifs_qs.order_by('leida', '-creada_en')[:12]

        notificaciones_data = [
            {
                'id': n.pk,
                'tipo': n.tipo,
                'tipo_display': n.get_tipo_display(),
                'titulo': n.titulo,
                'mensaje': n.mensaje,
                'url_destino': n.url_destino or '',
                'leida': n.leida,
                'creada_en': timezone.localtime(n.creada_en).strftime('%d/%m %H:%M'),
            }
            for n in notifs_recientes
        ]

        proyectos = list(
            queryset_proyectos_visibles(request.user)
            .select_related('secretaria_responsable')
            .order_by('-actualizado_en', '-pk')[:40]
        )
        proyectos = [p for p in proyectos if puede_participar_chat_proyecto(request.user, p)]
        proy_ids = [p.pk for p in proyectos]

        conteo_por_proy = {}
        ultimo_por_proy = {}
        no_leidos_por_proy = {}
        lecturas_map = {}
        if proy_ids:
            lecturas_map = dict(
                LecturaChatProyecto.objects.filter(
                    usuario=request.user,
                    proyecto_id__in=proy_ids,
                ).values_list('proyecto_id', 'ultimo_mensaje_id')
            )
            mensajes_qs = (
                MensajeProyecto.objects
                .filter(proyecto_id__in=proy_ids)
                .select_related('autor')
                .order_by('-creado_en', '-pk')
            )
            for m in mensajes_qs:
                pid = m.proyecto_id
                conteo_por_proy[pid] = conteo_por_proy.get(pid, 0) + 1
                if m.pk > lecturas_map.get(pid, 0) and m.autor_id != request.user.pk:
                    no_leidos_por_proy[pid] = no_leidos_por_proy.get(pid, 0) + 1
                if pid not in ultimo_por_proy:
                    ultimo_por_proy[pid] = m

        proyectos_chat = []
        for p in proyectos:
            url_proy = reverse('gestion:proyecto_detail', kwargs={'pk': p.pk})
            ult = ultimo_por_proy.get(p.pk)
            if ult:
                ult_txt = (ult.contenido or '').strip()
                if not ult_txt:
                    ult_txt = 'Archivo adjunto'
                ult_autor = ult.autor.get_full_name() or ult.autor.username
                ult_fecha = timezone.localtime(ult.creado_en).strftime('%d/%m %H:%M')
                ult_ts = ult.creado_en.timestamp()
            else:
                ult_txt = ''
                ult_autor = ''
                ult_fecha = ''
                ult_ts = 0

            no_leidos_cnt = no_leidos_por_proy.get(p.pk, 0)
            sec_obj = p.secretaria_responsable
            proyectos_chat.append({
                'id': p.pk,
                'nombre': p.nombre,
                'secretaria_codigo': sec_obj.codigo if sec_obj else '',
                'secretaria_color': (sec_obj.color_identificador if sec_obj and sec_obj.color_identificador else '#338c33'),
                'ultimo_mensaje': ult_txt[:90],
                'ultimo_autor': ult_autor,
                'ultima_fecha': ult_fecha,
                'total_mensajes': conteo_por_proy.get(p.pk, 0),
                'mensajes_no_leidos': no_leidos_cnt,
                'tiene_no_leidos': no_leidos_cnt > 0,
                'mensajes_url': reverse('gestion:proyecto_chat_mensajes', kwargs={'pk': p.pk}),
                'enviar_url': reverse('gestion:proyecto_chat_enviar', kwargs={'pk': p.pk}),
                'detalle_url': url_proy,
                '_sort_ts': ult_ts,
                '_sort_unread': 1 if no_leidos_cnt > 0 else 0,
            })

        proyectos_chat.sort(key=lambda x: (x['_sort_unread'], x['_sort_ts'], x['id']), reverse=True)
        for item in proyectos_chat:
            item.pop('_sort_ts', None)
            item.pop('_sort_unread', None)

        return JsonResponse({
            'no_leidas_count': no_leidas_count,
            'chats_no_leidos_count': sum(no_leidos_por_proy.values()),
            'notificaciones': notificaciones_data,
            'proyectos_chat': proyectos_chat,
        })


class NotificacionMarcarLeidaApiView(PermisoRequeridoMixin, View):
    """Marca una notificación individual como leída vía AJAX."""
    def post(self, request, pk):
        if get_rol(request.user) == PerfilUsuario.Rol.PUBLICO:
            return JsonResponse({'error': 'Acceso no permitido.'}, status=403)
        Notificacion.objects.filter(pk=pk, usuario=request.user).update(leida=True)
        no_leidas = (
            Notificacion.objects.filter(usuario=request.user, archivada=False, leida=False)
            .exclude(tipo=Notificacion.Tipo.CHAT_PROYECTO)
            .count()
        )
        return JsonResponse({'ok': True, 'no_leidas_count': no_leidas})
