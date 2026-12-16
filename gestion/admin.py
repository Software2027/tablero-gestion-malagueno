from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from .models import (
    Area, Direccion, PerfilUsuario, Eje, Proyecto,
    AmpliacionProyecto, ReconduccionTarea, EventoAgenda, Barrio, Tarea,
    ComentarioActualizacion, ArchivoAdjunto, AuditLog, Notificacion
)


class PerfilUsuarioAdminForm(forms.ModelForm):
    """Formulario de Admin con soporte para cascada Secretaría -> Dirección -> Subdirección."""
    subdireccion = forms.ModelChoiceField(
        queryset=Direccion.objects.filter(activo=True, padre__isnull=False),
        required=False,
        label="Subdirección",
        help_text="Opcional: seleccione una Subdirección dependiente de la Dirección elegida."
    )

    class Meta:
        model = PerfilUsuario
        fields = ('user', 'rol', 'secretaria', 'direccion', 'subdireccion', 'telefono', 'activo')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['secretaria'].queryset = Area.objects.filter(activo=True).order_by('nombre')
        self.fields['direccion'].queryset = Direccion.objects.filter(activo=True).order_by('orden', 'nombre')
        self.fields['subdireccion'].queryset = Direccion.objects.filter(
            activo=True, padre__isnull=False
        ).order_by('orden', 'nombre')

        inst = getattr(self, 'instance', None)
        if inst and inst.pk:
            if not inst.secretaria_id and inst.area_id:
                self.initial['secretaria'] = inst.area_id
            if inst.direccion_id and inst.direccion.padre_id:
                self.initial['direccion'] = inst.direccion.padre_id
                self.initial['subdireccion'] = inst.direccion_id
                if not self.initial.get('secretaria') and not inst.secretaria_id:
                    self.initial['secretaria'] = inst.direccion.area_id

    def clean(self):
        cleaned = super().clean()
        rol = cleaned.get('rol')
        sec = cleaned.get('secretaria')
        dir_sel = cleaned.get('direccion')
        subdir_sel = cleaned.get('subdireccion')

        if subdir_sel:
            if dir_sel and subdir_sel.padre_id != dir_sel.pk:
                self.add_error('subdireccion', "La Subdirección seleccionada no pertenece a la Dirección elegida.")
            if sec and subdir_sel.area_id != sec.pk:
                self.add_error('subdireccion', "La Subdirección seleccionada no pertenece a la Secretaría elegida.")
            cleaned['direccion'] = subdir_sel
        elif dir_sel:
            if sec and dir_sel.area_id != sec.pk:
                self.add_error('direccion', "La Dirección seleccionada no pertenece a la Secretaría elegida.")

        if rol == PerfilUsuario.Rol.SUBDIRECCION:
            dep_final = cleaned.get('direccion')
            if not dep_final or not dep_final.padre_id:
                self.add_error('subdireccion', "Para el rol Subdirección debés seleccionar una Subdirección.")

        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.area = instance.secretaria
        if commit:
            instance.save()
        return instance


class PerfilUsuarioInline(admin.StackedInline):
    model = PerfilUsuario
    form = PerfilUsuarioAdminForm
    can_delete = False
    verbose_name = "Perfil y Rol Municipal"
    verbose_name_plural = "Perfil y Rol Municipal"
    fk_name = 'user'
    fields = ('rol', 'secretaria', 'direccion', 'subdireccion', 'telefono', 'activo')

    def get_extra(self, request, obj=None):
        if obj:
            try:
                if hasattr(obj, 'perfil') and obj.perfil:
                    return 0
            except Exception:
                return 1
            return 1
        return 1


# Desregistrar y volver a registrar User con el Inline de Perfil y Rol
admin.site.unregister(User)


@admin.register(User)
class CustomUserAdmin(BaseUserAdmin):
    inlines = (PerfilUsuarioInline,)
    list_display = ('username', 'get_nombre_completo', 'email', 'get_rol_badge', 'get_area', 'is_staff', 'is_active')
    list_filter = ('perfil__rol', 'perfil__area', 'is_staff', 'is_superuser', 'is_active')
    search_fields = ('username', 'first_name', 'last_name', 'email')

    class Media:
        js = ('js/admin/perfil_cascada.js',)

    def get_nombre_completo(self, obj):
        return obj.get_full_name() or obj.username
    get_nombre_completo.short_description = "Nombre y Apellido"

    def get_rol_badge(self, obj):
        if obj.is_superuser:
            return mark_safe(
                '<span style="background:#0f172a; color:#fff; padding:3px 9px; border-radius:12px; font-weight:700; font-size:11px; text-transform:uppercase;">DEV (Superuser)</span>'
            )
        try:
            if hasattr(obj, 'perfil') and obj.perfil:
                colores = {
                    'DEV': '#0f172a',
                    'INTENDENCIA': '#0C3613',
                    'ASESORIA': '#246da8',
                    'SECRETARIA': '#338c33',
                    'DIRECCION': '#0284c7',
                    'SUBDIRECCION': '#0ea5e9',
                    'PUBLICO': '#64748b',
                }
                color = colores.get(obj.perfil.rol, '#64748b')
                return format_html(
                    '<span style="background:{}; color:#fff; padding:3px 9px; border-radius:12px; font-weight:700; font-size:11px; text-transform:uppercase;">{}</span>',
                    color,
                    obj.perfil.get_rol_display()
                )
        except Exception:
            pass
        return mark_safe('<span style="color:#94a3b8; font-style:italic;">Sin perfil</span>')
    get_rol_badge.short_description = "Rol Municipal"

    def get_area(self, obj):
        try:
            if hasattr(obj, 'perfil') and obj.perfil:
                dep = obj.perfil.secretaria or obj.perfil.area
                if dep:
                    return dep.nombre
        except Exception:
            pass
        return "—"
    get_area.short_description = "Secretaría / Área"


class DireccionInline(admin.TabularInline):
    model = Direccion
    extra = 1
    fields = ('nombre', 'responsable_nombre', 'activo')


@admin.register(Area)
class AreaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'codigo', 'responsable_nombre', 'color_badge', 'activo')
    list_filter = ('activo',)
    search_fields = ('nombre', 'codigo', 'responsable_nombre')
    inlines = [DireccionInline]

    def color_badge(self, obj):
        return format_html(
            '<span style="display:inline-block; width:18px; height:18px; background-color:{}; border-radius:3px; vertical-align:middle; margin-right:6px; border:1px solid #ccc;"></span>{}',
            obj.color_identificador,
            obj.color_identificador
        )
    color_badge.short_description = "Color Identificador"


@admin.register(Direccion)
class DireccionAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'tipo', 'padre', 'area', 'orden', 'responsable_nombre', 'activo')
    list_filter = ('tipo', 'area', 'activo')
    search_fields = ('nombre', 'responsable_nombre', 'area__nombre', 'padre__nombre')


@admin.register(PerfilUsuario)
class PerfilUsuarioAdmin(admin.ModelAdmin):
    form = PerfilUsuarioAdminForm
    fields = ('user', 'rol', 'secretaria', 'direccion', 'subdireccion', 'telefono', 'activo')
    list_display = ('user', 'rol_badge', 'rol', 'secretaria', 'area', 'direccion', 'activo', 'telefono')
    list_editable = ('rol', 'area', 'secretaria', 'activo')
    list_filter = ('rol', 'activo', 'secretaria', 'area')
    search_fields = ('user__username', 'user__first_name', 'user__last_name', 'user__email', 'telefono')
    raw_id_fields = ('user',)

    class Media:
        js = ('js/admin/perfil_cascada.js',)

    def rol_badge(self, obj):
        colores = {
            'DEV': '#0f172a',
            'INTENDENCIA': '#0C3613',
            'ASESORIA': '#246da8',
            'SECRETARIA': '#338c33',
            'DIRECCION': '#0284c7',
            'SUBDIRECCION': '#0ea5e9',
            'PUBLICO': '#64748b',
        }
        color = colores.get(obj.rol, '#64748b')
        return format_html(
            '<span style="background:{}; color:#fff; padding:3px 9px; border-radius:12px; font-weight:700; font-size:11px; text-transform:uppercase;">{}</span>',
            color,
            obj.get_rol_display()
        )
    rol_badge.short_description = "Estado Rol"


@admin.register(Eje)
class EjeAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'activo', 'creado_en', 'actualizado_en')
    list_filter = ('activo',)
    search_fields = ('nombre', 'descripcion')


class AmpliacionProyectoInline(admin.TabularInline):
    model = AmpliacionProyecto
    extra = 0
    fields = ('descripcion', 'monto', 'fecha', 'creado_por')


@admin.register(Proyecto)
class ProyectoAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'nombre', 'eje', 'secretaria_responsable',
        'estado', 'es_prioritario_intendencia', 'fecha_programada', 'monto_base'
    )
    list_filter = ('estado', 'es_prioritario_intendencia', 'eje', 'secretaria_responsable')
    search_fields = ('nombre', 'descripcion', 'eje__nombre', 'secretaria_responsable__nombre')
    filter_horizontal = ('direcciones_intervinientes',)
    readonly_fields = ('creado_en', 'actualizado_en')
    inlines = [AmpliacionProyectoInline]


@admin.register(AmpliacionProyecto)
class AmpliacionProyectoAdmin(admin.ModelAdmin):
    list_display = ('id', 'proyecto', 'monto', 'fecha', 'creado_por', 'creado_en')
    list_filter = ('fecha', 'proyecto__eje')
    search_fields = ('proyecto__nombre', 'descripcion', 'creado_por__username')
    readonly_fields = ('creado_en',)


@admin.register(ReconduccionTarea)
class ReconduccionTareaAdmin(admin.ModelAdmin):
    list_display = ('id', 'tarea', 'monto_ajuste', 'fecha', 'creado_por', 'creado_en')
    list_filter = ('fecha',)
    search_fields = ('tarea__titulo', 'motivo', 'creado_por__username')
    readonly_fields = ('creado_en',)


@admin.register(Barrio)
class BarrioAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'cantidad_viviendas', 'poblacion_estimada')
    search_fields = ('nombre',)


class ComentarioInline(admin.StackedInline):
    model = ComentarioActualizacion
    extra = 0
    readonly_fields = ('autor', 'created_at')


class ArchivoInline(admin.TabularInline):
    model = ArchivoAdjunto
    extra = 0
    readonly_fields = ('subido_el', 'tamano_bytes')


@admin.register(Tarea)
class TareaAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'titulo', 'proyecto', 'area_principal', 'es_otra', 'estado_badge',
        'prioridad_badge', 'prioritario_intendencia_icon',
        'fecha_limite', 'avance_general_progreso', 'archivado'
    )
    list_filter = (
        'estado', 'prioridad', 'prioritario_intendencia', 'es_otra',
        'area_principal', 'proyecto', 'archivado', 'barrio_principal'
    )
    search_fields = ('titulo', 'descripcion', 'responsable_operativo', 'proyecto__nombre')
    inlines = [ComentarioInline, ArchivoInline]
    filter_horizontal = ('areas_intervinientes', 'direcciones_invitadas', 'barrios_adicionales')
    readonly_fields = ('created_at', 'updated_at')

    fieldsets = (
        ('1. Identificación y Responsables', {
            'fields': (
                'proyecto', 'titulo', 'descripcion', 'area_principal', 'direccion',
                'responsable_operativo', 'tipo_intervencion', 'prioridad',
                'prioritario_intendencia', 'es_otra',
                'areas_intervinientes', 'direcciones_invitadas'
            )
        }),
        ('2. Planificación y Avances', {
            'fields': (
                'estado', 'fecha_limite', 'porcentaje_general',
                'porcentaje_fisico', 'porcentaje_financiero'
            )
        }),
        ('3. Matriz Económica y Presupuesto', {
            'fields': (
                'presupuesto_oficial', 'monto_adjudicado', 'redeterminaciones',
                'ampliaciones', 'monto_devengado', 'monto_pagado', 'pagos_en_tramite'
            )
        }),
        ('4. Territorialidad y Beneficiarios', {
            'fields': (
                'barrio_principal', 'barrios_adicionales',
                'modalidad_beneficiarios', 'cantidad_beneficiarios_input',
                'link_google_maps'
            )
        }),
        ('5. Observaciones y Control', {
            'fields': ('observaciones', 'archivado', 'created_at', 'updated_at')
        }),
    )

    def estado_badge(self, obj):
        colores = {
            'PENDIENTE': '#64748b',
            'EN_EJECUCION': '#0284c7',
            'BLOQUEADA': '#d97706',
            'PARA_VALIDAR': '#7c3aed',
            'FINALIZADA': '#338c33',
        }
        color = colores.get(obj.estado, '#64748b')
        return format_html(
            '<span style="background:{}; color:#fff; padding:3px 8px; border-radius:4px; font-weight:600; font-size:11px;">{}</span>',
            color,
            obj.get_estado_display()
        )
    estado_badge.short_description = "Estado"

    def prioridad_badge(self, obj):
        colores = {
            'BAJA': '#94a3b8',
            'MEDIA': '#3b82f6',
            'ALTA': '#f97316',
            'CRITICA': '#ef4444',
        }
        color = colores.get(obj.prioridad, '#94a3b8')
        return format_html(
            '<span style="color:{}; font-weight:bold;">{}</span>',
            color,
            obj.get_prioridad_display()
        )
    prioridad_badge.short_description = "Prioridad"

    def prioritario_intendencia_icon(self, obj):
        if obj.prioritario_intendencia:
            return mark_safe('<span style="color:#338c33; font-size:13px; font-weight:bold;">SÍ (Prioritario)</span>')
        return mark_safe('<span style="color:#94a3b8;">—</span>')
    prioritario_intendencia_icon.short_description = "Intendencia"

    def avance_general_progreso(self, obj):
        return format_html(
            '<div style="width:100px; background:#e2e8f0; border-radius:4px; overflow:hidden;">'
            '<div style="width:{}%; background:#338c33; height:14px; text-align:center; color:#fff; font-size:9px; line-height:14px;">{}%</div>'
            '</div>',
            float(obj.porcentaje_general),
            float(obj.porcentaje_general)
        )
    avance_general_progreso.short_description = "% Avance"


@admin.register(ComentarioActualizacion)
class ComentarioActualizacionAdmin(admin.ModelAdmin):
    list_display = ('tarea', 'autor', 'requiere_respuesta', 'resuelto', 'created_at')
    list_filter = ('requiere_respuesta', 'resuelto', 'created_at')
    search_fields = ('mensaje', 'tarea__titulo', 'autor__username')


@admin.register(ArchivoAdjunto)
class ArchivoAdjuntoAdmin(admin.ModelAdmin):
    list_display = ('nombre_original', 'tarea', 'tipo_mime', 'tamano_mb_display', 'subido_el')
    list_filter = ('subido_el',)
    search_fields = ('nombre_original', 'tarea__titulo')

    def tamano_mb_display(self, obj):
        return f"{obj.tamano_megabytes:.2f} MB"
    tamano_mb_display.short_description = "Tamaño"


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('timestamp', 'usuario', 'entidad', 'entidad_id', 'accion', 'tarea', 'campo_modificado')
    list_filter = ('entidad', 'accion', 'timestamp')
    search_fields = ('tarea__titulo', 'usuario__username', 'campo_modificado', 'valor_anterior', 'valor_nuevo')
    readonly_fields = ('timestamp', 'usuario', 'entidad', 'entidad_id', 'accion', 'tarea', 'campo_modificado', 'valor_anterior', 'valor_nuevo')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(EventoAgenda)
class EventoAgendaAdmin(admin.ModelAdmin):
    list_display = ('id', 'titulo', 'proyecto', 'fecha_inicio', 'fecha_fin', 'estado', 'requiere_intendente')
    list_filter = ('estado', 'requiere_intendente', 'fecha_inicio')
    search_fields = ('titulo', 'descripcion', 'ubicacion', 'proyecto__nombre')
    filter_horizontal = ('requiere_secretarios', 'requiere_directores')
    readonly_fields = ('creado_en', 'actualizado_en')


@admin.register(Notificacion)
class NotificacionAdmin(admin.ModelAdmin):
    list_display = ('id', 'usuario', 'tipo', 'titulo', 'leida', 'creada_en')
    list_filter = ('tipo', 'leida', 'creada_en')
    search_fields = ('usuario__username', 'titulo', 'mensaje')
    readonly_fields = ('creada_en',)
