"""
Vistas del Módulo de Administración Técnica (exclusivo rol DEV).
Centraliza la gestión de Usuarios Operativos, Organigrama, Barrios y Auditoría
sin depender del panel /admin/ de Django (que queda como respaldo técnico).
"""

from datetime import datetime, date, time

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.generic import View, TemplateView

from .models import Area, Direccion, Barrio, PerfilUsuario, AuditLog
from .forms_admin import (
    UsuarioOperativoCreateForm,
    UsuarioOperativoUpdateForm,
    UsuarioPasswordForm,
    AreaAdminForm,
    DireccionAdminForm,
    BarrioAdminForm,
    ROLES_OPERATIVOS_CHOICES,
)
from .utils import es_dev, denegar_permiso


def _registrar_auditoria_admin(usuario, entidad, entidad_id, accion, campo, anterior=None, nuevo=None):
    """Registra en AuditLog los movimientos realizados desde Administración Técnica por DEV."""
    AuditLog.objects.create(
        entidad=entidad,
        entidad_id=entidad_id,
        tarea=None,
        usuario=usuario,
        accion=accion,
        campo_modificado=campo,
        valor_anterior=anterior,
        valor_nuevo=nuevo,
    )


class SoloDevMixin(LoginRequiredMixin):
    """Restringe el acceso exclusivamente al superusuario técnico (DEV)."""
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not es_dev(request.user):
            return denegar_permiso(
                request,
                "Acceso restringido exclusivamente al Administrador Técnico (DEV)."
            )
        return super().dispatch(request, *args, **kwargs)


class AdminTecnicoHomeView(SoloDevMixin, TemplateView):
    """Portada del Módulo de Administración Técnica."""
    template_name = 'gestion/admin_tecnico/home.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['usuarios_activos'] = User.objects.filter(is_superuser=False, is_active=True).count()
        ctx['usuarios_inactivos'] = User.objects.filter(is_superuser=False, is_active=False).count()
        ctx['secretarias_activas'] = Area.objects.filter(activo=True).count()
        ctx['direcciones_activas'] = Direccion.objects.filter(activo=True).count()
        ctx['barrios_total'] = Barrio.objects.count()
        ctx['auditoria_total'] = AuditLog.objects.count()
        ctx['ultimos_logs'] = AuditLog.objects.select_related('usuario', 'usuario__perfil', 'tarea').all()[:10]
        return ctx


# ==============================================================================
# 1. USUARIOS OPERATIVOS Y PERFILES
# ==============================================================================
class AdminUsuariosListView(SoloDevMixin, View):
    def get(self, request):
        qs = User.objects.select_related(
            'perfil', 'perfil__secretaria', 'perfil__area', 'perfil__direccion', 'perfil__direccion__padre'
        ).order_by('-is_superuser', 'username')

        q = request.GET.get('q', '').strip()
        rol_f = request.GET.get('rol', '').strip()
        sec_f = request.GET.get('secretaria', '').strip()
        estado_f = request.GET.get('estado', 'activos').strip()

        if q:
            qs = qs.filter(
                Q(username__icontains=q)
                | Q(first_name__icontains=q)
                | Q(last_name__icontains=q)
                | Q(email__icontains=q)
            )
        if rol_f:
            if rol_f == 'DEV':
                qs = qs.filter(is_superuser=True)
            else:
                qs = qs.filter(perfil__rol=rol_f)
        if sec_f:
            qs = qs.filter(Q(perfil__secretaria_id=sec_f) | Q(perfil__area_id=sec_f))
        if estado_f == 'activos':
            qs = qs.filter(is_active=True)
        elif estado_f == 'inactivos':
            qs = qs.filter(is_active=False)

        paginator = Paginator(qs, 15)
        page_obj = paginator.get_page(request.GET.get('page'))
        params_sin_page = request.GET.copy()
        params_sin_page.pop('page', None)

        return render(request, 'gestion/admin_tecnico/usuarios_lista.html', {
            'usuarios': page_obj.object_list,
            'page_obj': page_obj,
            'querystring_sin_page': params_sin_page.urlencode(),
            'roles_choices': ROLES_OPERATIVOS_CHOICES,
            'secretarias': Area.objects.order_by('nombre'),
            'filtros': {'q': q, 'rol': rol_f, 'secretaria': sec_f, 'estado': estado_f},
        })


class AdminUsuarioCreateView(SoloDevMixin, View):
    def get(self, request):
        form = UsuarioOperativoCreateForm()
        return render(request, 'gestion/admin_tecnico/usuario_form.html', {
            'form': form,
            'es_edicion': False,
        })

    def post(self, request):
        form = UsuarioOperativoCreateForm(request.POST)
        if form.is_valid():
            u = form.save()
            _registrar_auditoria_admin(
                request.user, 'usuario', u.pk, AuditLog.ACCION_CREACION,
                'username', None, f"@{u.username} ({u.perfil.get_rol_display()})"
            )
            messages.success(request, f'Usuario operativo "{u.username}" creado correctamente.')
            return redirect('admin_tecnico_usuarios')
        return render(request, 'gestion/admin_tecnico/usuario_form.html', {
            'form': form,
            'es_edicion': False,
        })


class AdminUsuarioUpdateView(SoloDevMixin, View):
    def get(self, request, pk):
        usuario_obj = get_object_or_404(User, pk=pk)
        if usuario_obj.is_superuser:
            messages.warning(request, 'El superusuario técnico (DEV) no se modifica desde usuarios operativos.')
            return redirect('admin_tecnico_usuarios')
        form = UsuarioOperativoUpdateForm(user_instance=usuario_obj)
        return render(request, 'gestion/admin_tecnico/usuario_form.html', {
            'form': form,
            'usuario_obj': usuario_obj,
            'es_edicion': True,
        })

    def post(self, request, pk):
        usuario_obj = get_object_or_404(User, pk=pk)
        if usuario_obj.is_superuser:
            return denegar_permiso(request, 'El superusuario técnico (DEV) no puede editarse como usuario operativo.')
        form = UsuarioOperativoUpdateForm(request.POST, user_instance=usuario_obj)
        if form.is_valid():
            u = form.save()
            _registrar_auditoria_admin(
                request.user, 'usuario', u.pk, AuditLog.ACCION_MODIFICACION,
                'perfil', None, f"@{u.username} ({u.perfil.get_rol_display()})"
            )
            messages.success(request, f'Usuario "{u.username}" actualizado correctamente.')
            return redirect('admin_tecnico_usuarios')
        return render(request, 'gestion/admin_tecnico/usuario_form.html', {
            'form': form,
            'usuario_obj': usuario_obj,
            'es_edicion': True,
        })


class AdminUsuarioPasswordView(SoloDevMixin, View):
    def get(self, request, pk):
        usuario_obj = get_object_or_404(User, pk=pk)
        if usuario_obj.is_superuser:
            messages.warning(request, 'El superusuario técnico (DEV) se gestiona desde /admin/.')
            return redirect('admin_tecnico_usuarios')
        return render(request, 'gestion/admin_tecnico/usuario_password.html', {
            'usuario_obj': usuario_obj,
            'form': UsuarioPasswordForm(),
        })

    def post(self, request, pk):
        usuario_obj = get_object_or_404(User, pk=pk)
        if usuario_obj.is_superuser:
            return denegar_permiso(request, 'No se puede restablecer la clave de DEV desde aquí.')
        form = UsuarioPasswordForm(request.POST)
        if form.is_valid():
            usuario_obj.set_password(form.cleaned_data['nueva_password'])
            usuario_obj.save(update_fields=['password'])
            _registrar_auditoria_admin(
                request.user, 'usuario', usuario_obj.pk, AuditLog.ACCION_MODIFICACION,
                'password', None, f"Clave restablecida para @{usuario_obj.username}"
            )
            messages.success(request, f'Contraseña actualizada para "{usuario_obj.username}".')
            return redirect('admin_tecnico_usuarios')
        return render(request, 'gestion/admin_tecnico/usuario_password.html', {
            'usuario_obj': usuario_obj,
            'form': form,
        })


class AdminUsuarioToggleActivoView(SoloDevMixin, View):
    def post(self, request, pk):
        usuario_obj = get_object_or_404(User, pk=pk)
        if usuario_obj.is_superuser or usuario_obj.pk == request.user.pk:
            messages.error(request, 'No se puede desactivar al usuario administrador técnico (DEV).')
            return redirect('admin_tecnico_usuarios')
        nuevo_estado = not usuario_obj.is_active
        usuario_obj.is_active = nuevo_estado
        usuario_obj.save(update_fields=['is_active'])
        if hasattr(usuario_obj, 'perfil'):
            usuario_obj.perfil.activo = nuevo_estado
            usuario_obj.perfil.save(update_fields=['activo'])
        estado_txt = 'reactivado' if nuevo_estado else 'desactivado'
        _registrar_auditoria_admin(
            request.user, 'usuario', usuario_obj.pk, AuditLog.ACCION_MODIFICACION,
            'activo', 'Inactivo' if nuevo_estado else 'Activo', 'Activo' if nuevo_estado else 'Inactivo'
        )
        messages.info(request, f'Usuario "{usuario_obj.username}" {estado_txt}.')
        return redirect('admin_tecnico_usuarios')


# ==============================================================================
# 2. ORGANIGRAMA MUNICIPAL (SECRETARÍAS, DIRECCIONES Y SUBDIRECCIONES)
# ==============================================================================
class AdminOrganigramaListView(SoloDevMixin, View):
    def get(self, request):
        secretarias = Area.objects.prefetch_related('direcciones', 'direcciones__padre').order_by('-activo', 'nombre')
        estructura = []
        for sec in secretarias:
            deps = list(sec.direcciones.all().order_by('-activo', 'orden', 'nombre'))
            padres = [d for d in deps if d.padre_id is None]
            hijas_por_padre = {}
            for d in deps:
                if d.padre_id is not None:
                    hijas_por_padre.setdefault(d.padre_id, []).append(d)
            rama = []
            for p in padres:
                rama.append({'dep': p, 'hijas': hijas_por_padre.get(p.pk, [])})
            estructura.append({'secretaria': sec, 'rama': rama})

        return render(request, 'gestion/admin_tecnico/organigrama_lista.html', {
            'estructura': estructura,
        })


class AdminAreaCreateView(SoloDevMixin, View):
    def get(self, request):
        return render(request, 'gestion/admin_tecnico/area_form.html', {
            'form': AreaAdminForm(), 'es_edicion': False,
        })

    def post(self, request):
        form = AreaAdminForm(request.POST)
        if form.is_valid():
            sec = form.save()
            _registrar_auditoria_admin(
                request.user, 'area', sec.pk, AuditLog.ACCION_CREACION,
                'nombre', None, f"{sec.nombre} ({sec.codigo})"
            )
            messages.success(request, f'Secretaría "{sec.nombre}" creada correctamente.')
            return redirect('admin_tecnico_organigrama')
        return render(request, 'gestion/admin_tecnico/area_form.html', {
            'form': form, 'es_edicion': False,
        })


class AdminAreaUpdateView(SoloDevMixin, View):
    def get(self, request, pk):
        sec = get_object_or_404(Area, pk=pk)
        return render(request, 'gestion/admin_tecnico/area_form.html', {
            'form': AreaAdminForm(instance=sec), 'area_obj': sec, 'es_edicion': True,
        })

    def post(self, request, pk):
        sec = get_object_or_404(Area, pk=pk)
        form = AreaAdminForm(request.POST, instance=sec)
        if form.is_valid():
            form.save()
            _registrar_auditoria_admin(
                request.user, 'area', sec.pk, AuditLog.ACCION_MODIFICACION,
                'nombre', None, f"{sec.nombre} ({sec.codigo}) · {sec.color_identificador}"
            )
            messages.success(request, f'Secretaría "{sec.nombre}" actualizada.')
            return redirect('admin_tecnico_organigrama')
        return render(request, 'gestion/admin_tecnico/area_form.html', {
            'form': form, 'area_obj': sec, 'es_edicion': True,
        })


class AdminAreaToggleActivoView(SoloDevMixin, View):
    def post(self, request, pk):
        sec = get_object_or_404(Area, pk=pk)
        sec.activo = not sec.activo
        sec.save(update_fields=['activo'])
        _registrar_auditoria_admin(
            request.user, 'area', sec.pk, AuditLog.ACCION_MODIFICACION,
            'activo', 'Inactiva' if sec.activo else 'Activa', 'Activa' if sec.activo else 'Inactiva'
        )
        messages.info(request, f'Secretaría "{sec.nombre}" {"activada" if sec.activo else "desactivada"}.')
        return redirect('admin_tecnico_organigrama')


class AdminDireccionCreateView(SoloDevMixin, View):
    def get(self, request):
        initial = {}
        area_id = request.GET.get('area')
        if area_id:
            initial['area'] = area_id
        return render(request, 'gestion/admin_tecnico/direccion_form.html', {
            'form': DireccionAdminForm(initial=initial), 'es_edicion': False,
        })

    def post(self, request):
        form = DireccionAdminForm(request.POST)
        if form.is_valid():
            dep = form.save()
            _registrar_auditoria_admin(
                request.user, 'direccion', dep.pk, AuditLog.ACCION_CREACION,
                'nombre', None, f"{dep.nombre} ({dep.area.codigo})"
            )
            messages.success(request, f'Dependencia "{dep.nombre}" creada correctamente.')
            return redirect('admin_tecnico_organigrama')
        return render(request, 'gestion/admin_tecnico/direccion_form.html', {
            'form': form, 'es_edicion': False,
        })


class AdminDireccionUpdateView(SoloDevMixin, View):
    def get(self, request, pk):
        dep = get_object_or_404(Direccion, pk=pk)
        return render(request, 'gestion/admin_tecnico/direccion_form.html', {
            'form': DireccionAdminForm(instance=dep), 'dir_obj': dep, 'es_edicion': True,
        })

    def post(self, request, pk):
        dep = get_object_or_404(Direccion, pk=pk)
        form = DireccionAdminForm(request.POST, instance=dep)
        if form.is_valid():
            form.save()
            _registrar_auditoria_admin(
                request.user, 'direccion', dep.pk, AuditLog.ACCION_MODIFICACION,
                'nombre', None, f"{dep.nombre} ({dep.area.codigo})"
            )
            messages.success(request, f'Dependencia "{dep.nombre}" actualizada.')
            return redirect('admin_tecnico_organigrama')
        return render(request, 'gestion/admin_tecnico/direccion_form.html', {
            'form': form, 'dir_obj': dep, 'es_edicion': True,
        })


class AdminDireccionToggleActivoView(SoloDevMixin, View):
    def post(self, request, pk):
        dep = get_object_or_404(Direccion, pk=pk)
        dep.activo = not dep.activo
        dep.save(update_fields=['activo'])
        _registrar_auditoria_admin(
            request.user, 'direccion', dep.pk, AuditLog.ACCION_MODIFICACION,
            'activo', 'Inactiva' if dep.activo else 'Activa', 'Activa' if dep.activo else 'Inactiva'
        )
        messages.info(request, f'Dependencia "{dep.nombre}" {"activada" if dep.activo else "desactivada"}.')
        return redirect('admin_tecnico_organigrama')


# ==============================================================================
# 3. CATÁLOGO DE BARRIOS
# ==============================================================================
class AdminBarriosListView(SoloDevMixin, View):
    def get(self, request):
        qs = Barrio.objects.order_by('nombre')
        q = request.GET.get('q', '').strip()
        tipo_f = request.GET.get('tipo', '').strip()
        if q:
            qs = qs.filter(nombre__icontains=q)
        if tipo_f:
            qs = qs.filter(tipo_urbanizacion=tipo_f)

        paginator = Paginator(qs, 15)
        page_obj = paginator.get_page(request.GET.get('page'))
        params_sin_page = request.GET.copy()
        params_sin_page.pop('page', None)

        return render(request, 'gestion/admin_tecnico/barrios_lista.html', {
            'barrios': page_obj.object_list,
            'page_obj': page_obj,
            'querystring_sin_page': params_sin_page.urlencode(),
            'tipos_barrio': Barrio.TIPO_CHOICES,
            'filtros': {'q': q, 'tipo': tipo_f},
        })


class AdminBarrioCreateView(SoloDevMixin, View):
    def get(self, request):
        return render(request, 'gestion/admin_tecnico/barrio_form.html', {
            'form': BarrioAdminForm(), 'es_edicion': False,
        })

    def post(self, request):
        form = BarrioAdminForm(request.POST)
        if form.is_valid():
            b = form.save()
            _registrar_auditoria_admin(
                request.user, 'barrio', b.pk, AuditLog.ACCION_CREACION,
                'nombre', None, b.nombre
            )
            messages.success(request, f'Barrio "{b.nombre}" creado correctamente.')
            return redirect('admin_tecnico_barrios')
        return render(request, 'gestion/admin_tecnico/barrio_form.html', {
            'form': form, 'es_edicion': False,
        })


class AdminBarrioUpdateView(SoloDevMixin, View):
    def get(self, request, pk):
        barrio = get_object_or_404(Barrio, pk=pk)
        return render(request, 'gestion/admin_tecnico/barrio_form.html', {
            'form': BarrioAdminForm(instance=barrio), 'barrio_obj': barrio, 'es_edicion': True,
        })

    def post(self, request, pk):
        barrio = get_object_or_404(Barrio, pk=pk)
        form = BarrioAdminForm(request.POST, instance=barrio)
        if form.is_valid():
            form.save()
            _registrar_auditoria_admin(
                request.user, 'barrio', barrio.pk, AuditLog.ACCION_MODIFICACION,
                'nombre', None, barrio.nombre
            )
            messages.success(request, f'Barrio "{barrio.nombre}" actualizado.')
            return redirect('admin_tecnico_barrios')
        return render(request, 'gestion/admin_tecnico/barrio_form.html', {
            'form': form, 'barrio_obj': barrio, 'es_edicion': True,
        })


# ==============================================================================
# 4. VISOR DE AUDITORÍA Y REGISTROS DEL SISTEMA
# ==============================================================================
class AdminAuditoriaListView(SoloDevMixin, View):
    def get(self, request):
        qs = AuditLog.objects.select_related(
            'usuario', 'usuario__perfil', 'usuario__perfil__secretaria',
            'usuario__perfil__area', 'usuario__perfil__direccion', 'tarea'
        ).all()

        q = request.GET.get('q', '').strip()
        entidad_f = request.GET.get('entidad', '').strip()
        accion_f = request.GET.get('accion', '').strip()
        usuario_f = request.GET.get('usuario', '').strip()
        fecha_desde = request.GET.get('fecha_desde', '').strip()
        fecha_hasta = request.GET.get('fecha_hasta', '').strip()

        if q:
            qs = qs.filter(
                Q(campo_modificado__icontains=q)
                | Q(valor_anterior__icontains=q)
                | Q(valor_nuevo__icontains=q)
                | Q(usuario__username__icontains=q)
                | Q(usuario__first_name__icontains=q)
                | Q(usuario__last_name__icontains=q)
            )
        if entidad_f:
            qs = qs.filter(entidad=entidad_f)
        if accion_f:
            qs = qs.filter(accion=accion_f)
        if usuario_f:
            qs = qs.filter(usuario_id=usuario_f)
        if fecha_desde:
            try:
                dt_fd = timezone.make_aware(datetime.combine(date.fromisoformat(fecha_desde[:10]), time.min))
                qs = qs.filter(timestamp__gte=dt_fd)
            except ValueError:
                pass
        if fecha_hasta:
            try:
                dt_fh = timezone.make_aware(datetime.combine(date.fromisoformat(fecha_hasta[:10]), time.max))
                qs = qs.filter(timestamp__lte=dt_fh)
            except ValueError:
                pass

        paginator = Paginator(qs, 25)
        page_obj = paginator.get_page(request.GET.get('page'))
        params_sin_page = request.GET.copy()
        params_sin_page.pop('page', None)

        entidades_choices = list(AuditLog.ENTIDADES_CHOICES) + [
            ('eje', 'Eje Estratégico'),
            ('usuario', 'Usuario Operativo'),
            ('area', 'Secretaría'),
            ('direccion', 'Dirección / Subdirección'),
            ('barrio', 'Barrio'),
        ]

        return render(request, 'gestion/admin_tecnico/auditoria_lista.html', {
            'logs': page_obj.object_list,
            'page_obj': page_obj,
            'querystring_sin_page': params_sin_page.urlencode(),
            'entidades_choices': entidades_choices,
            'acciones_choices': AuditLog.ACCIONES_CHOICES,
            'usuarios_filtro': User.objects.order_by('username'),
            'filtros': {
                'q': q, 'entidad': entidad_f, 'accion': accion_f,
                'usuario': usuario_f, 'fecha_desde': fecha_desde, 'fecha_hasta': fecha_hasta,
            },
        })
