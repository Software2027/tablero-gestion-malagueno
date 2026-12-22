"""
Formularios de Gestión y Validación del Tablero Municipal.
Aplica reglas de negocio por rol y validaciones contables y operativas.
"""

from django import forms
from django.core.exceptions import ValidationError
from decimal import Decimal
from .models import (
    Tarea, ComentarioActualizacion, ArchivoAdjunto, Area, Direccion,
    Barrio, PerfilUsuario, Eje, Proyecto, AmpliacionProyecto, ReconduccionTarea, EventoAgenda
)
from .utils import (
    get_rol, _get_secretaria_usuario, _get_direccion_usuario,
    queryset_proyectos_visibles, dependencias_permitidas_para_usuario,
    formatear_firmante_usuario,
)


def _date_input_widget():
    """Widget DateInput HTML5 con formato ISO YYYY-MM-DD para precarga correcta en edición."""
    return forms.DateInput(attrs={'class': 'form-input', 'type': 'date'}, format='%Y-%m-%d')


class TareaForm(forms.ModelForm):
    """
    Formulario integral de Tarea con adaptación dinámica de permisos por rol.
    """
    class Meta:
        model = Tarea
        fields = [
            # 1. Identificación
            'proyecto', 'titulo', 'descripcion', 'area_principal', 'direccion',
            'responsable_operativo', 'tipo_intervencion', 'prioridad',
            'prioritario_intendencia', 'es_otra', 'areas_intervinientes', 'direcciones_invitadas',
            # 2. Planificación
            'estado', 'fecha_limite', 'porcentaje_general', 'porcentaje_fisico',
            # 3. Finanzas
            'presupuesto_oficial', 'monto_adjudicado', 'redeterminaciones',
            'ampliaciones', 'monto_devengado', 'monto_pagado', 'pagos_en_tramite',
            # 4. Territorio
            'barrio_principal', 'barrios_adicionales', 'modalidad_beneficiarios',
            'viviendas_directas', 'viviendas_indirectas',
            'personas_directas', 'personas_indirectas',
            'cantidad_beneficiarios_input', 'link_google_maps',
            # 5. Observaciones
            'observaciones'
        ]
        widgets = {
            'proyecto': forms.Select(attrs={'class': 'form-select'}),
            'titulo': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej. Pavimentación Calle San Martín'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3, 'placeholder': 'Descripción detallada de la obra o acción...'}),
            'area_principal': forms.Select(attrs={'class': 'form-select'}),
            'direccion': forms.Select(attrs={'class': 'form-select'}),
            'responsable_operativo': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Nombre del Director o Encargado'}),
            'tipo_intervencion': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej: Infraestructura, Bacheo, Social'}),
            'prioridad': forms.Select(attrs={'class': 'form-select'}),
            'prioritario_intendencia': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
            'es_otra': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
            'areas_intervinientes': forms.SelectMultiple(attrs={'class': 'form-multiselect'}),
            'direcciones_invitadas': forms.SelectMultiple(attrs={'class': 'form-multiselect'}),
            'estado': forms.Select(attrs={'class': 'form-select'}),
            'fecha_limite': _date_input_widget(),
            'porcentaje_general': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'max': '100', 'step': '0.01'}),
            'porcentaje_fisico': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'max': '100', 'step': '0.01'}),
            'presupuesto_oficial': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'step': '0.01'}),
            'monto_adjudicado': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'step': '0.01'}),
            'redeterminaciones': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'step': '0.01'}),
            'ampliaciones': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'step': '0.01'}),
            'monto_devengado': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'step': '0.01'}),
            'monto_pagado': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'step': '0.01'}),
            'pagos_en_tramite': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'step': '0.01'}),
            'barrio_principal': forms.Select(attrs={'class': 'form-select'}),
            'barrios_adicionales': forms.SelectMultiple(attrs={'class': 'form-multiselect'}),
            'modalidad_beneficiarios': forms.Select(attrs={'class': 'form-select'}),
            'viviendas_directas': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'placeholder': '0'}),
            'viviendas_indirectas': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'placeholder': '0'}),
            'personas_directas': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'placeholder': 'Ej.: 35 asistentes'}),
            'personas_indirectas': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'placeholder': '0'}),
            'cantidad_beneficiarios_input': forms.HiddenInput(attrs={'min': '0'}),
            'link_google_maps': forms.URLInput(attrs={'class': 'form-input', 'placeholder': 'https://maps.google.com/...'}),
            'observaciones': forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3, 'placeholder': 'Motivo de bloqueo o notas de seguimiento...'}),
        }

    def __init__(self, *args, **kwargs):
        self.usuario = kwargs.pop('usuario', None)
        super().__init__(*args, **kwargs)

        rol = get_rol(self.usuario)
        area_usuario = _get_secretaria_usuario(self.usuario)
        dir_usuario = _get_direccion_usuario(self.usuario)
        es_secretaria = (rol == PerfilUsuario.Rol.SECRETARIA)
        es_direccion = rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION)
        es_operativo = es_secretaria or es_direccion

        # Proyecto obligatorio y filtrado a proyectos visibles según rol
        self.fields['proyecto'].required = True
        if self.usuario and self.usuario.is_authenticated:
            qs_proy = queryset_proyectos_visibles(self.usuario).select_related('eje')
            if es_operativo and not (self.instance and self.instance.pk):
                qs_proy = qs_proy.exclude(estado=Proyecto.Estado.FINALIZADO)
            self.fields['proyecto'].queryset = qs_proy
        else:
            self.fields['proyecto'].queryset = Proyecto.objects.select_related('eje').all()

        if self.usuario and self.usuario.is_authenticated:
            self.fields['direcciones_invitadas'].queryset = dependencias_permitidas_para_usuario(self.usuario)
        else:
            self.fields['direcciones_invitadas'].queryset = Direccion.objects.filter(activo=True).select_related('area')
        self.fields['direcciones_invitadas'].required = False
        if not (self.instance and self.instance.pk):
            self.fields['estado'].initial = Tarea.ESTADO_PENDIENTE
            for df in (
                'porcentaje_general', 'porcentaje_fisico', 'redeterminaciones',
                'ampliaciones', 'monto_devengado', 'monto_pagado', 'pagos_en_tramite',
            ):
                if df in self.fields:
                    self.fields[df].required = False
        self.fields['es_otra'].required = False

        # Configurar campos no obligatorios explícitamente como required = False
        campos_opcionales = [
            'presupuesto_oficial', 'monto_adjudicado', 'redeterminaciones',
            'ampliaciones', 'monto_devengado', 'monto_pagado', 'pagos_en_tramite',
            'porcentaje_general', 'porcentaje_fisico',
            'descripcion', 'direccion', 'responsable_operativo', 'tipo_intervencion',
            'viviendas_directas', 'viviendas_indirectas', 'personas_directas',
            'personas_indirectas', 'cantidad_beneficiarios_input',
            'link_google_maps', 'observaciones'
        ]
        for f in campos_opcionales:
            if f in self.fields:
                self.fields[f].required = False

        if 'fecha_limite' in self.fields:
            self.fields['fecha_limite'].required = True

        # Configurar Área Principal y Direcciones disponibles por defecto
        self.fields['area_principal'].queryset = Area.objects.filter(activo=True)
        self.fields['direccion'].queryset = Direccion.objects.filter(activo=True).select_related('area')

        # Si es una tarea nueva y el usuario tiene área asociada, preseleccionarla
        if not self.instance.pk and area_usuario:
            self.fields['area_principal'].initial = area_usuario

        # Para roles superiores (DEV / INTENDENCIA / ASESORIA), acotar Secretaría y Dirección al Proyecto seleccionado
        if not es_operativo:
            proyecto_obj = None
            proy_val = None
            if self.is_bound:
                proy_val = self.data.get(self.add_prefix('proyecto')) or self.data.get('proyecto')
            elif self.initial.get('proyecto'):
                proy_val = self.initial.get('proyecto')
            elif self.instance and self.instance.pk and self.instance.proyecto_id:
                proyecto_obj = self.instance.proyecto

            if proyecto_obj is None and proy_val:
                if isinstance(proy_val, Proyecto):
                    proyecto_obj = proy_val
                else:
                    try:
                        proyecto_obj = Proyecto.objects.select_related('secretaria_responsable').prefetch_related(
                            'direcciones_intervinientes'
                        ).get(pk=int(proy_val))
                    except (Proyecto.DoesNotExist, ValueError, TypeError):
                        proyecto_obj = None

            if proyecto_obj is not None:
                dirs_interv = list(proyecto_obj.direcciones_intervinientes.filter(activo=True))
                sec_ids = {proyecto_obj.secretaria_responsable_id} | {d.area_id for d in dirs_interv}
                if self.instance and self.instance.pk and self.instance.area_principal_id:
                    sec_ids.add(self.instance.area_principal_id)
                self.fields['area_principal'].queryset = Area.objects.filter(
                    pk__in=sec_ids, activo=True
                ).order_by('nombre')
                if not self.instance.pk and len(sec_ids) == 1:
                    self.fields['area_principal'].initial = proyecto_obj.secretaria_responsable_id

                if dirs_interv:
                    dir_ids = {d.pk for d in dirs_interv}
                    if self.instance and self.instance.pk and self.instance.direccion_id:
                        dir_ids.add(self.instance.direccion_id)
                    self.fields['direccion'].queryset = Direccion.objects.filter(
                        pk__in=dir_ids, activo=True
                    ).select_related('area').order_by('area__nombre', 'orden', 'nombre')
                else:
                    # Respaldo: si el proyecto no tiene intervinientes cargadas, usar las de su Secretaría Responsable
                    self.fields['direccion'].queryset = Direccion.objects.filter(
                        area_id=proyecto_obj.secretaria_responsable_id, activo=True
                    ).select_related('area').order_by('orden', 'nombre')

        # Regla de Seguridad para Secretarías y Direcciones:
        if es_operativo:
            # 1. No puede marcar o desmarcar "Prioritario para Intendencia" ni usar modalidad colaborativa intersecretarías
            self.fields['prioritario_intendencia'].disabled = True
            self.fields['areas_intervinientes'].queryset = Area.objects.none()
            self.fields['areas_intervinientes'].disabled = True
            self.fields['es_otra'].disabled = True
            self.fields['direcciones_invitadas'].queryset = Direccion.objects.none()
            self.fields['direcciones_invitadas'].disabled = True

            # 2. Solo puede crear y gestionar tareas de su propia Secretaría / Subdirecciones a cargo
            if area_usuario:
                self.fields['area_principal'].queryset = Area.objects.filter(pk=area_usuario.pk)
                self.fields['area_principal'].initial = area_usuario
                self.fields['direccion'].queryset = Direccion.objects.filter(area=area_usuario, activo=True)
            if rol == PerfilUsuario.Rol.DIRECCION and dir_usuario:
                qs_subs = dependencias_permitidas_para_usuario(self.usuario, incluir_propia=False)
                if self.instance.pk and self.instance.direccion_id == dir_usuario.pk:
                    qs_subs = Direccion.objects.filter(pk__in=dir_usuario.obtener_ids_jerarquia(), activo=True)
                elif not qs_subs.exists():
                    qs_subs = Direccion.objects.filter(pk=dir_usuario.pk)
                self.fields['direccion'].queryset = qs_subs
                if not self.instance.pk and qs_subs.count() == 1:
                    self.fields['direccion'].initial = qs_subs.first()
            elif rol == PerfilUsuario.Rol.SUBDIRECCION and dir_usuario:
                self.fields['direccion'].queryset = Direccion.objects.filter(pk=dir_usuario.pk)
                self.fields['direccion'].initial = dir_usuario

            # 3. Si ya existe y no es dueña, bloquear edición
            if self.instance.pk:
                es_dueno = (self.instance.area_principal == area_usuario) if es_secretaria else (
                    bool(dir_usuario and self.instance.direccion_id in dir_usuario.obtener_ids_jerarquia())
                )
                if not es_dueno:
                    for field_name in self.fields:
                        self.fields[field_name].disabled = True

            # 4. Regla Oficial de Negocio: Las tareas marcadas como prioritarias para Intendencia
            # no pueden ser finalizadas directamente por Secretaría/Dirección
            if self.instance.pk and self.instance.prioritario_intendencia and self.instance.estado != Tarea.ESTADO_FINALIZADA:
                self.fields['estado'].choices = [
                    c for c in Tarea.ESTADOS_CHOICES if c[0] != Tarea.ESTADO_FINALIZADA
                ]
                self.fields['estado'].help_text = (
                    "Prioritario para Intendencia: Al concluir los trabajos, "
                    "seleccione 'Para Validar' para que Intendencia/Asesoría audite y certifique su finalización formal."
                )

        # Regla 2: Si la tarea está en estado 'PARA_VALIDAR' o 'FINALIZADA' y es rol operativo, queda en solo lectura
        if self.instance.pk and self.instance.estado in (Tarea.ESTADO_PARA_VALIDAR, Tarea.ESTADO_FINALIZADA) and es_operativo:
            for field_name in self.fields:
                self.fields[field_name].disabled = True
            self.fields['observaciones'].help_text = "La tarea está en revisión (Solo Lectura) a la espera de validación superior."

    def clean_area_principal(self):
        area = self.cleaned_data.get('area_principal')
        if self.usuario and hasattr(self.usuario, 'perfil') and self.usuario.perfil.rol == PerfilUsuario.ROL_SECRETARIA:
            area_usuario = self.usuario.perfil.area
            if area_usuario and area != area_usuario:
                raise ValidationError("Una secretaría solo puede crear y gestionar tareas pertenecientes a su propia área.")
        return area

    def clean(self):
        cleaned_data = super().clean()
        estado = cleaned_data.get('estado')
        observaciones = cleaned_data.get('observaciones') or ''

        # Normalizar campos decimales vacíos a 0.00
        decimal_fields = [
            'presupuesto_oficial', 'monto_adjudicado', 'redeterminaciones',
            'ampliaciones', 'monto_devengado', 'monto_pagado', 'pagos_en_tramite',
            'porcentaje_general', 'porcentaje_fisico'
        ]
        for df in decimal_fields:
            if df in cleaned_data and cleaned_data[df] is None:
                cleaned_data[df] = Decimal('0.00')

        # 1. Justificación obligatoria para estado BLOQUEADA
        if estado == Tarea.ESTADO_BLOQUEADA and not observaciones.strip():
            self.add_error(
                'observaciones',
                'Es obligatorio justificar en el campo "Observaciones" el motivo por el cual la tarea queda Bloqueada.'
            )

        # 2. Control de Validación Superior para Tareas/Proyectos Prioritarios de Intendencia
        rol = get_rol(self.usuario)
        area_usuario = _get_secretaria_usuario(self.usuario)
        dir_usuario = _get_direccion_usuario(self.usuario)
        es_operativo = rol in (PerfilUsuario.Rol.SECRETARIA, PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION)

        proyecto_sel = cleaned_data.get('proyecto') or (self.instance.proyecto if self.instance.pk and self.instance.proyecto_id else None)
        if es_operativo and proyecto_sel and proyecto_sel.estado == Proyecto.Estado.FINALIZADO:
            self.add_error(
                'proyecto',
                'Este proyecto ya se encuentra Finalizado (solo lectura). No podés crear ni modificar tareas en él.'
            )
        fecha_limite = cleaned_data.get('fecha_limite')
        if proyecto_sel and proyecto_sel.fecha_programada and fecha_limite:
            if fecha_limite > proyecto_sel.fecha_programada:
                self.add_error(
                    'fecha_limite',
                    f"La fecha límite prevista ({fecha_limite.strftime('%d/%m/%Y')}) no puede superar la fecha programada del proyecto ({proyecto_sel.fecha_programada.strftime('%d/%m/%Y')})."
                )
        es_prioritaria = (
            (self.instance.pk and self.instance.prioritario_intendencia)
            or cleaned_data.get('prioritario_intendencia')
        )
        if es_operativo and es_prioritaria and estado == Tarea.ESTADO_FINALIZADA:
            self.add_error(
                'estado',
                'Las tareas dentro de un proyecto prioritario (o marcadas como prioritarias) no pueden ser finalizadas directamente. '
                'Debe enviar la tarea al estado "Para Validar" para que la finalización sea aprobada por Intendencia o Asesoría.'
            )

        if estado == Tarea.ESTADO_PARA_VALIDAR:
            pct_gen = cleaned_data.get('porcentaje_general') if 'porcentaje_general' in cleaned_data else (
                self.instance.porcentaje_general if self.instance.pk else Decimal('0.00')
            )
            if (pct_gen or Decimal('0.00')) < Decimal('100.00'):
                self.add_error(
                    'estado',
                    'Para pasar la tarea a "Para Validar", el Avance General debe estar al 100%.'
                )

        if estado == Tarea.ESTADO_PENDIENTE:
            pct_gen = cleaned_data.get('porcentaje_general') or Decimal('0.00')
            pct_fis = cleaned_data.get('porcentaje_fisico') or Decimal('0.00')
            dev = cleaned_data.get('monto_devengado') or Decimal('0.00')
            pag = cleaned_data.get('monto_pagado') or Decimal('0.00')
            if any(v > Decimal('0.00') for v in (pct_gen, pct_fis, dev, pag)):
                self.add_error(
                    'estado',
                    'Si la tarea ya registra avance o ejecución financiera, debe cambiar el estado a "En Ejecución".'
                )

        # 2b. Reglas de tarea colaborativa (es_otra)
        es_otra = cleaned_data.get('es_otra')
        dirs_invitadas = cleaned_data.get('direcciones_invitadas')
        areas_interv = cleaned_data.get('areas_intervinientes')
        if dirs_invitadas and dirs_invitadas.count() > 0:
            cleaned_data['es_otra'] = True
            # Vincular automáticamente las Secretarías padre de las direcciones colaboradoras
            sec_ids = set(dirs_invitadas.values_list('area_id', flat=True))
            if areas_interv is not None:
                sec_ids.update(areas_interv.values_list('pk', flat=True))
            cleaned_data['areas_intervinientes'] = Area.objects.filter(pk__in=sec_ids)
        elif es_otra:
            self.add_error(
                'direcciones_invitadas',
                'Debe seleccionar al menos una Dirección o Subdirección colaboradora.'
            )
            if proyecto_sel and es_operativo:
                if rol == PerfilUsuario.Rol.SECRETARIA and area_usuario and proyecto_sel.secretaria_responsable_id == area_usuario.pk:
                    self.add_error(
                        'es_otra',
                        'Su Secretaría es la dueña de este proyecto; no corresponde marcarla como tarea en segundo plano (es_otra).'
                    )
                if rol in (PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION) and dir_usuario and proyecto_sel.direcciones_intervinientes.filter(pk__in=dir_usuario.obtener_ids_jerarquia()).exists():
                    self.add_error(
                        'es_otra',
                        'Su Dirección ya interviene en este proyecto; no corresponde marcarla como es_otra.'
                    )

        # 3. Control Contable y Financiero
        adjudicado = cleaned_data.get('monto_adjudicado') or Decimal('0.00')
        redet = cleaned_data.get('redeterminaciones') or Decimal('0.00')
        ampl = cleaned_data.get('ampliaciones') or Decimal('0.00')
        devengado = cleaned_data.get('monto_devengado') or Decimal('0.00')
        pagado = cleaned_data.get('monto_pagado') or Decimal('0.00')
        en_tramite = cleaned_data.get('pagos_en_tramite') or Decimal('0.00')

        mca = adjudicado + redet + ampl

        if pagado > devengado:
            self.add_error(
                'monto_pagado',
                f'El Monto Pagado (${pagado:,.2f}) no puede superar al Monto Devengado (${devengado:,.2f}).'
            )

        if pagado + en_tramite > devengado:
            disponible = max(Decimal('0.00'), devengado - pagado)
            self.add_error(
                'pagos_en_tramite',
                f'Pagado + Pagos en trámite (${pagado + en_tramite:,.2f}) supera al Devengado (${devengado:,.2f}). Disponible pendiente de pago: ${disponible:,.2f}.'
            )

        if devengado > mca:
            self.add_error(
                'monto_devengado',
                f'El Monto Devengado (${devengado:,.2f}) no puede superar al Monto Contractual Actualizado (${mca:,.2f}).'
            )

        return cleaned_data


class SeguimientoRapidoForm(forms.ModelForm):
    """
    Formulario unificado dentro de Seguimiento para actualizar en un solo paso:
    estado, avance general, avance físico, devengado, pagado, pagos en trámite,
    comentario obligatorio, firmante, requiere respuesta y evidencias adjuntas.
    """
    mensaje = forms.CharField(
        required=True,
        label="Comentario / Detalle del seguimiento",
        widget=forms.Textarea(attrs={
            'class': 'form-textarea',
            'rows': 3,
            'placeholder': 'Describí el avance realizado, documentación respaldatoria o motivo de bloqueo (obligatorio)...'
        })
    )
    quien_comenta = forms.CharField(
        required=False,
        max_length=150,
        label="Quién registra / Área",
        widget=forms.TextInput(attrs={
            'class': 'form-input',
            'placeholder': 'Ej.: Subdirección de Tránsito / Asesoría Técnica'
        })
    )
    requiere_respuesta = forms.BooleanField(
        required=False,
        label="Requiere respuesta",
        widget=forms.CheckboxInput(attrs={'class': 'form-checkbox'})
    )

    class Meta:
        model = Tarea
        fields = [
            'estado', 'porcentaje_general', 'porcentaje_fisico',
            'monto_devengado', 'monto_pagado', 'pagos_en_tramite',
        ]
        widgets = {
            'estado': forms.Select(attrs={'class': 'form-select'}),
            'porcentaje_general': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'max': '100', 'step': '1'}),
            'porcentaje_fisico': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'max': '100', 'step': '1'}),
            'monto_devengado': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'step': '0.01'}),
            'monto_pagado': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'step': '0.01'}),
            'pagos_en_tramite': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'step': '0.01'}),
        }

    def __init__(self, *args, **kwargs):
        self.usuario = kwargs.pop('usuario', None)
        super().__init__(*args, **kwargs)

        for df in (
            'porcentaje_general', 'porcentaje_fisico',
            'monto_devengado', 'monto_pagado', 'pagos_en_tramite',
        ):
            self.fields[df].required = False

        rol = get_rol(self.usuario)
        es_operativo = rol in (
            PerfilUsuario.Rol.SECRETARIA,
            PerfilUsuario.Rol.DIRECCION,
            PerfilUsuario.Rol.SUBDIRECCION,
        )
        if self.instance and self.instance.pk:
            if not self.instance.prioritario_intendencia and self.instance.estado != Tarea.ESTADO_PARA_VALIDAR:
                self.fields['estado'].choices = [
                    c for c in self.fields['estado'].choices if c[0] != Tarea.ESTADO_PARA_VALIDAR
                ]
            if es_operativo:
                if self.instance.prioritario_intendencia and self.instance.estado != Tarea.ESTADO_FINALIZADA:
                    self.fields['estado'].choices = [
                        c for c in self.fields['estado'].choices if c[0] != Tarea.ESTADO_FINALIZADA
                    ]
                if self.instance.estado in (Tarea.ESTADO_PARA_VALIDAR, Tarea.ESTADO_FINALIZADA):
                    for fn in self.fields:
                        self.fields[fn].disabled = True

        if self.usuario and getattr(self.usuario, 'is_authenticated', False):
            self.fields['quien_comenta'].initial = formatear_firmante_usuario(self.usuario)
            self.fields['quien_comenta'].disabled = True

    def clean(self):
        cleaned = super().clean()
        for df in (
            'porcentaje_general', 'porcentaje_fisico',
            'monto_devengado', 'monto_pagado', 'pagos_en_tramite',
        ):
            if cleaned.get(df) is None:
                cleaned[df] = Decimal('0.00')

        mensaje = (cleaned.get('mensaje') or '').strip()
        if not mensaje:
            self.add_error('mensaje', 'El comentario es obligatorio para registrar y documentar el seguimiento.')

        estado = cleaned.get('estado')
        if (
            self.instance
            and self.instance.pk
            and self.instance.estado == Tarea.ESTADO_PENDIENTE
            and estado == Tarea.ESTADO_PENDIENTE
        ):
            self.add_error(
                'estado',
                'La tarea está en estado "Pendiente" (0%). Al modificarla debe cambiar el estado a "En Ejecución" (o al estado correspondiente).'
            )
        if estado == Tarea.ESTADO_PARA_VALIDAR and (cleaned.get('porcentaje_general') or Decimal('0.00')) < Decimal('100.00'):
            self.add_error('porcentaje_general', 'Para enviar la tarea a "Para Validar", el Avance General debe estar al 100%.')

        pct_gral = cleaned.get('porcentaje_general') or Decimal('0.00')
        if self.instance and self.instance.pk and pct_gral >= Decimal('100.00'):
            if self.instance.prioritario_intendencia:
                if estado not in (Tarea.ESTADO_PARA_VALIDAR, Tarea.ESTADO_FINALIZADA):
                    self.add_error(
                        'estado',
                        'Al alcanzar el 100% de avance en una tarea prioritaria, debe cambiar el estado a "Para Validar".'
                    )
            else:
                if estado != Tarea.ESTADO_FINALIZADA:
                    self.add_error(
                        'estado',
                        'Al alcanzar el 100% de avance, debe cambiar el estado a "Finalizada".'
                    )

        devengado = cleaned.get('monto_devengado') or Decimal('0.00')
        pagado = cleaned.get('monto_pagado') or Decimal('0.00')
        en_tramite = cleaned.get('pagos_en_tramite') or Decimal('0.00')
        mca = self.instance.monto_contractual_actualizado if (self.instance and self.instance.pk) else Decimal('0.00')

        if pagado > devengado:
            self.add_error('monto_pagado', f'El Monto Pagado (${pagado:,.2f}) no puede superar al Devengado (${devengado:,.2f}).')
        if pagado + en_tramite > devengado:
            disponible = max(Decimal('0.00'), devengado - pagado)
            self.add_error(
                'pagos_en_tramite',
                f'Pagado + Pagos en trámite (${pagado + en_tramite:,.2f}) supera al Devengado (${devengado:,.2f}). Disponible pendiente de pago: ${disponible:,.2f}.'
            )
        if devengado > mca:
            msg_mca = (
                f'El Monto Devengado (${devengado:,.2f}) no puede superar al MCA de la tarea (${mca:,.2f}).'
                if mca > Decimal('0.00')
                else 'La tarea tiene un MCA de $0,00; no se puede cargar Monto Devengado sin presupuesto asignado.'
            )
            self.add_error('monto_devengado', msg_mca)

        return cleaned


class ValidacionResolucionForm(forms.Form):
    """
    Formulario para resolver tareas en estado 'PARA_VALIDAR'.
    Permite Aprobar (Finalizada) o Rechazar (Vuelve a En Ejecución con motivo obligatorio).
    """
    ACCION_APROBAR = 'APROBAR'
    ACCION_RECHAZAR = 'RECHAZAR'

    ACCIONES = [
        (ACCION_APROBAR, 'Aprobar y Finalizar Tarea'),
        (ACCION_RECHAZAR, 'Rechazar Validación (Regresa a Ejecución)'),
    ]

    accion = forms.ChoiceField(
        choices=ACCIONES,
        widget=forms.RadioSelect(attrs={'class': 'form-radio'}),
        label="Resolución"
    )
    motivo_rechazo = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-textarea',
            'rows': 3,
            'placeholder': 'Obligatorio en caso de rechazo: explique qué observaciones o documentación faltan...'
        }),
        label="Motivo / Observaciones del Rechazo"
    )

    def clean(self):
        cleaned_data = super().clean()
        accion = cleaned_data.get('accion')
        motivo = cleaned_data.get('motivo_rechazo') or ''

        if accion == self.ACCION_RECHAZAR and not motivo.strip():
            self.add_error(
                'motivo_rechazo',
                'Debe ingresar obligatoriamente un motivo para rechazar la validación de la tarea.'
            )

        return cleaned_data


class ComentarioForm(forms.ModelForm):
    """
    Formulario para agregar comentarios y requerimientos al timeline.
    """
    class Meta:
        model = ComentarioActualizacion
        fields = ['mensaje', 'quien_comenta', 'requiere_respuesta']
        widgets = {
            'mensaje': forms.Textarea(attrs={
                'class': 'form-textarea',
                'rows': 4,
                'placeholder': 'Ej.: Visita de obra. Se completó el adoquinado del primer tramo...'
            }),
            'quien_comenta': forms.TextInput(attrs={
                'class': 'form-input',
                'placeholder': 'Ej.: Asesoría Técnica / Secretaría de Obras'
            }),
            'requiere_respuesta': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
        }


class ActualizacionSeguimientoForm(forms.ModelForm):
    """
    Formulario unificado para registrar la novedad/comentario junto con evidencias multimedia.
    """
    class Meta:
        model = ComentarioActualizacion
        fields = ['mensaje', 'quien_comenta', 'requiere_respuesta']
        widgets = {
            'mensaje': forms.Textarea(attrs={
                'class': 'form-textarea',
                'rows': 4,
                'placeholder': 'Ej.: Visita de obra. Se completó el adoquinado del primer tramo...'
            }),
            'quien_comenta': forms.TextInput(attrs={
                'class': 'form-input',
                'placeholder': 'Ej.: Asesoría Técnica / Secretaría de Obras'
            }),
            'requiere_respuesta': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
        }


class ArchivoAdjuntoForm(forms.ModelForm):
    """
    Formulario de carga de archivos adjuntos con validación estricta de 40MB.
    """
    class Meta:
        model = ArchivoAdjunto
        fields = ['archivo']
        widgets = {
            'archivo': forms.FileInput(attrs={
                'class': 'form-file-input',
                'accept': '.pdf,.jpg,.jpeg,.png,.webp,.mp4,.mov,.xlsx,.docx'
            })
        }

    def clean_archivo(self):
        archivo = self.cleaned_data.get('archivo')
        if archivo:
            # Límite de 40MB (40 * 1024 * 1024 bytes)
            LIMITE_40MB = 40 * 1024 * 1024
            if archivo.size > LIMITE_40MB:
                raise ValidationError(
                    f'El archivo "{archivo.name}" supera el tamaño máximo permitido de 40MB (tamaño: {archivo.size / (1024*1024):.1f}MB).'
                )
        return archivo


# ==============================================================================
# FORMULARIOS DE EJE, PROYECTO, AMPLIACIÓN Y RECONDUCCIÓN (FASE 2)
# ==============================================================================
class EjeForm(forms.ModelForm):
    """Formulario de creación y edición de Ejes Estratégicos."""
    class Meta:
        model = Eje
        fields = ['nombre', 'tipo', 'descripcion', 'responsables', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej. Infraestructura y Obra Pública'}),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3, 'placeholder': 'Descripción estratégica del eje...'}),
            'responsables': forms.SelectMultiple(attrs={'class': 'form-multiselect'}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo'].required = False
        self.fields['responsables'].queryset = Area.objects.filter(activo=True).order_by('nombre')
        self.fields['responsables'].required = False

    def clean_tipo(self):
        return self.cleaned_data.get('tipo') or Eje.TipoEje.GESTION


class ProyectoForm(forms.ModelForm):
    """
    Formulario integral de Proyecto con 5 secciones y control de permisos por rol.
    Exige eje, secretaria_responsable y fecha_programada obligatorios.
    """
    # Campo opcional informativo de territorio (Sección 4) para el modal de 5 secciones
    referencia_territorial = forms.CharField(
        required=False,
        label="Referencia territorial / Barrios estimados (opcional)",
        widget=forms.TextInput(attrs={
            'class': 'form-input',
            'placeholder': 'Ej. Zona Centro / B° 1° de Mayo (opcional)'
        })
    )

    class Meta:
        model = Proyecto
        fields = [
            # 1. Identificación
            'eje', 'nombre', 'descripcion', 'secretaria_responsable', 'direcciones_intervinientes',
            # 2. Planificación
            'estado', 'fecha_programada', 'fecha_inicio_real', 'fecha_fin_real', 'es_prioritario_intendencia',
            # 3. Financiero base y financiamiento
            'monto_base',
            'monto_financiamiento_propio', 'monto_financiamiento_mixto',
            'monto_financiamiento_provincial', 'concepto_financiamiento',
            # 4. Territorio / Ubicación en Mapa (Opcional)
            'latitud', 'longitud', 'ubicacion_referencia',
            # 5. Observaciones
            'observaciones',
        ]
        widgets = {
            'eje': forms.Select(attrs={'class': 'form-select'}),
            'nombre': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej. Plan Integral de Pavimentación Av. San Martín'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3, 'placeholder': 'Alcance y objetivos del proyecto...'}),
            'secretaria_responsable': forms.Select(attrs={'class': 'form-select'}),
            'direcciones_intervinientes': forms.SelectMultiple(attrs={'class': 'form-multiselect'}),
            'estado': forms.Select(attrs={'class': 'form-select'}),
            'fecha_programada': _date_input_widget(),
            'fecha_inicio_real': _date_input_widget(),
            'fecha_fin_real': _date_input_widget(),
            'es_prioritario_intendencia': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
            'monto_base': forms.NumberInput(attrs={
                'class': 'form-input', 'min': '0', 'step': '0.01',
                'readonly': 'readonly',
                'style': 'background: #f8fafc; font-weight: 700; color: #12395f; cursor: default;'
            }),
            'monto_financiamiento_propio': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'step': '0.01'}),
            'monto_financiamiento_mixto': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'step': '0.01'}),
            'monto_financiamiento_provincial': forms.NumberInput(attrs={'class': 'form-input', 'min': '0', 'step': '0.01'}),
            'concepto_financiamiento': forms.Textarea(attrs={'class': 'form-textarea', 'rows': 2, 'placeholder': 'Indique convenio, programa o concepto del aporte mixto/provincial...'}),
            'latitud': forms.NumberInput(attrs={
                'class': 'form-input', 'step': '0.000001', 'id': 'id_proy_latitud',
                'placeholder': 'Ej. -31.466700'
            }),
            'longitud': forms.NumberInput(attrs={
                'class': 'form-input', 'step': '0.000001', 'id': 'id_proy_longitud',
                'placeholder': 'Ej. -64.355000'
            }),
            'ubicacion_referencia': forms.TextInput(attrs={
                'class': 'form-input', 'id': 'id_proy_ubicacion_ref',
                'placeholder': 'Ej. Bv. España esq. Av. San Martín / Barrio Centro'
            }),
            'observaciones': forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3, 'placeholder': 'Observaciones generales o notas de gestión...'}),
        }

    def __init__(self, *args, **kwargs):
        self.usuario = kwargs.pop('usuario', None)
        super().__init__(*args, **kwargs)

        self.fields['eje'].queryset = Eje.objects.filter(activo=True)
        self.fields['eje'].required = True
        self.fields['secretaria_responsable'].queryset = Area.objects.filter(activo=True)
        self.fields['secretaria_responsable'].required = True
        self.fields['fecha_programada'].required = True
        if self.usuario and self.usuario.is_authenticated:
            self.fields['direcciones_intervinientes'].queryset = dependencias_permitidas_para_usuario(
                self.usuario, incluir_propia=False
            )
        else:
            self.fields['direcciones_intervinientes'].queryset = Direccion.objects.filter(activo=True).select_related('area')
        for campo_f in (
            'monto_base',
            'monto_financiamiento_propio', 'monto_financiamiento_mixto',
            'monto_financiamiento_provincial', 'concepto_financiamiento',
            'latitud', 'longitud', 'ubicacion_referencia',
        ):
            self.fields[campo_f].required = False

        if not (self.instance and self.instance.pk):
            self.fields['estado'].initial = Proyecto.Estado.PLANIFICADO

        rol = get_rol(self.usuario)
        sec_usuario = _get_secretaria_usuario(self.usuario)
        dir_usuario = _get_direccion_usuario(self.usuario)
        es_operativo_proy = rol in (
            PerfilUsuario.Rol.SECRETARIA,
            PerfilUsuario.Rol.DIRECCION,
            PerfilUsuario.Rol.SUBDIRECCION,
        )

        if es_operativo_proy:
            if sec_usuario:
                self.fields['secretaria_responsable'].queryset = Area.objects.filter(pk=sec_usuario.pk)
                self.fields['secretaria_responsable'].initial = sec_usuario
            if rol == PerfilUsuario.Rol.SUBDIRECCION and dir_usuario and not (self.instance and self.instance.pk):
                self.fields['direcciones_intervinientes'].initial = [dir_usuario.pk]

            # Restringir marcador prioritario a Intendencia / Asesoría / DEV
            self.fields['es_prioritario_intendencia'].disabled = True
            self.fields['es_prioritario_intendencia'].help_text = "Marcador exclusivo de Intendencia / Asesoría Técnica."

            # Si el proyecto es prioritario para Intendencia, rol operativo no puede finalizarlo directo
            if self.instance and self.instance.pk and self.instance.es_prioritario_intendencia:
                self.fields['estado'].choices = [
                    (k, v) for k, v in Proyecto.Estado.choices if k != Proyecto.Estado.FINALIZADO
                ]
                self.fields['estado'].help_text = (
                    "Proyecto Prioritario para Intendencia: seleccione 'Para Validar' para su certificación formal."
                )

    def clean_monto_base(self):
        val = self.cleaned_data.get('monto_base')
        if val in (None, ''):
            return Decimal('0.00')
        if val < Decimal('0.00'):
            raise ValidationError("El monto base no puede ser negativo.")
        return val

    def clean(self):
        cleaned = super().clean()
        for campo_dec in (
            'monto_base',
            'monto_financiamiento_propio', 'monto_financiamiento_mixto',
            'monto_financiamiento_provincial',
        ):
            if cleaned.get(campo_dec) in (None, ''):
                cleaned[campo_dec] = Decimal('0.00')

        total_fin = (
            cleaned.get('monto_financiamiento_propio', Decimal('0.00'))
            + cleaned.get('monto_financiamiento_mixto', Decimal('0.00'))
            + cleaned.get('monto_financiamiento_provincial', Decimal('0.00'))
        )
        if total_fin > Decimal('0.00'):
            cleaned['monto_base'] = total_fin

        rol = get_rol(self.usuario)
        sec_usuario = _get_secretaria_usuario(self.usuario)
        dir_usuario = _get_direccion_usuario(self.usuario)
        es_operativo_proy = rol in (
            PerfilUsuario.Rol.SECRETARIA,
            PerfilUsuario.Rol.DIRECCION,
            PerfilUsuario.Rol.SUBDIRECCION,
        )

        if es_operativo_proy:
            if sec_usuario and cleaned.get('secretaria_responsable') != sec_usuario:
                raise ValidationError({'secretaria_responsable': 'Solo puede gestionar proyectos de su Secretaría.'})

            dirs_sel = cleaned.get('direcciones_intervinientes')
            if dirs_sel is not None:
                permitidas_ids = set(
                    dependencias_permitidas_para_usuario(self.usuario).values_list('pk', flat=True)
                )
                fuera_alcance = [d.nombre for d in dirs_sel if d.pk not in permitidas_ids]
                if fuera_alcance:
                    raise ValidationError({
                        'direcciones_intervinientes': f"No tiene permisos para incluir estas dependencias: {', '.join(fuera_alcance)}."
                    })

            if rol == PerfilUsuario.Rol.SUBDIRECCION and dir_usuario:
                cleaned['direcciones_intervinientes'] = Direccion.objects.filter(pk=dir_usuario.pk)

            if self.instance and self.instance.pk:
                cleaned['es_prioritario_intendencia'] = self.instance.es_prioritario_intendencia
            else:
                cleaned['es_prioritario_intendencia'] = False

            if cleaned.get('es_prioritario_intendencia') and cleaned.get('estado') == Proyecto.Estado.FINALIZADO:
                raise ValidationError({
                    'estado': 'Un proyecto prioritario para Intendencia no puede ser finalizado directamente. Seleccione "Para Validar".'
                })
        return cleaned


class AmpliacionProyectoForm(forms.ModelForm):
    """
    Formulario modal para registrar ampliaciones presupuestarias de un Proyecto.
    Valida monto positivo y fecha >= fecha de creación del proyecto.
    """
    class Meta:
        model = AmpliacionProyecto
        fields = ['descripcion', 'monto', 'fecha']
        widgets = {
            'descripcion': forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3, 'placeholder': 'Motivo o decreto de ampliación...'}),
            'monto': forms.NumberInput(attrs={'class': 'form-input', 'min': '0.01', 'step': '0.01', 'placeholder': '0.00'}),
            'fecha': _date_input_widget(),
        }

    def __init__(self, *args, **kwargs):
        self.proyecto = kwargs.pop('proyecto', None)
        super().__init__(*args, **kwargs)

    def clean_monto(self):
        monto = self.cleaned_data.get('monto')
        if monto is None or monto <= Decimal('0.00'):
            raise ValidationError("El monto de la ampliación debe ser mayor a cero (positivo).")
        return monto

    def clean_fecha(self):
        fecha = self.cleaned_data.get('fecha')
        if fecha and self.proyecto and self.proyecto.creado_en:
            fecha_creacion = self.proyecto.creado_en.date()
            if fecha < fecha_creacion:
                raise ValidationError(
                    f"La fecha de ampliación ({fecha:%d/%m/%Y}) no puede ser anterior a la creación del proyecto ({fecha_creacion:%d/%m/%Y})."
                )
        return fecha


class ReconduccionTareaForm(forms.ModelForm):
    """
    Formulario modal para registrar reconducciones sobre una Tarea.
    Permite monto_ajuste negativo, pero valida que el MCA del proyecto no quede negativo.
    """
    class Meta:
        model = ReconduccionTarea
        fields = ['motivo', 'monto_ajuste', 'fecha']
        widgets = {
            'motivo': forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3, 'placeholder': 'Justificación técnica o presupuestaria de la reconducción...'}),
            'monto_ajuste': forms.NumberInput(attrs={'class': 'form-input', 'step': '0.01', 'placeholder': 'Ej. 50000.00 o -25000.00'}),
            'fecha': _date_input_widget(),
        }

    def __init__(self, *args, **kwargs):
        self.tarea = kwargs.pop('tarea', None)
        super().__init__(*args, **kwargs)

    def clean_fecha(self):
        fecha = self.cleaned_data.get('fecha')
        if fecha and self.tarea:
            if self.tarea.proyecto and self.tarea.proyecto.creado_en:
                fecha_ref = self.tarea.proyecto.creado_en.date()
                if fecha < fecha_ref:
                    raise ValidationError(
                        f"La fecha de reconducción ({fecha:%d/%m/%Y}) no puede ser anterior a la creación del proyecto ({fecha_ref:%d/%m/%Y})."
                    )
            elif self.tarea.created_at and fecha < self.tarea.created_at.date():
                raise ValidationError(
                    f"La fecha de reconducción ({fecha:%d/%m/%Y}) no puede ser anterior a la creación de la tarea ({self.tarea.created_at.date():%d/%m/%Y})."
                )
        return fecha

    def clean(self):
        cleaned = super().clean()
        monto_ajuste = cleaned.get('monto_ajuste')
        if monto_ajuste is not None and self.tarea and self.tarea.proyecto:
            self.tarea.proyecto.limpiar_cache_financiero()
            mca_actual = self.tarea.proyecto.mca_calculado
            # Fórmula consolidada: mca = monto_base + total_ampliaciones + total_reconducciones
            nuevo_mca = mca_actual + monto_ajuste
            if nuevo_mca < Decimal('0.00'):
                raise ValidationError({
                    'monto_ajuste': f"Este ajuste dejaría el MCA total del proyecto en negativo (${nuevo_mca:,.2f})."
                })
        return cleaned


class EventoAgendaForm(forms.ModelForm):
    """
    Formulario para crear/editar eventos de Agenda (exclusivo Asesoría Técnica y DEV).
    """
    class Meta:
        model = EventoAgenda
        fields = [
            'proyecto', 'titulo', 'descripcion', 'fecha_inicio',
            'ubicacion', 'estado', 'requiere_intendente',
            'requiere_secretarios', 'requiere_directores',
        ]
        widgets = {
            'proyecto': forms.Select(attrs={'class': 'form-select'}),
            'titulo': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej. Reunión de seguimiento Av. San Martín'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-textarea', 'rows': 3, 'placeholder': 'Temario u objetivos de la reunión...'}),
            'fecha_inicio': forms.DateTimeInput(
                attrs={'class': 'form-input', 'type': 'datetime-local'},
                format='%Y-%m-%dT%H:%M'
            ),
            'ubicacion': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej. Sala de Intendencia / Obra'}),
            'estado': forms.Select(attrs={'class': 'form-select'}),
            'requiere_intendente': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
            'requiere_secretarios': forms.SelectMultiple(attrs={'class': 'form-multiselect'}),
            'requiere_directores': forms.SelectMultiple(attrs={'class': 'form-multiselect'}),
        }

    def __init__(self, *args, **kwargs):
        self.usuario = kwargs.pop('usuario', None)
        super().__init__(*args, **kwargs)
        from django.contrib.auth.models import User

        rol = get_rol(self.usuario)
        self.puede_convocar_roles = rol in (
            PerfilUsuario.Rol.DEV,
            PerfilUsuario.Rol.INTENDENCIA,
            PerfilUsuario.Rol.ASESORIA,
        )

        if self.puede_convocar_roles or self.usuario is None:
            self.fields['proyecto'].queryset = Proyecto.objects.select_related('eje').all().order_by('nombre')
        elif self.usuario.is_authenticated:
            self.fields['proyecto'].queryset = queryset_proyectos_visibles(self.usuario).select_related('eje').order_by('nombre')
        else:
            self.fields['proyecto'].queryset = Proyecto.objects.none()
        self.fields['proyecto'].required = False
        self.fields['proyecto'].empty_label = '— Sin proyecto vinculado (evento independiente) —'

        self.fields['fecha_inicio'].input_formats = ['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M']
        self.fields['requiere_secretarios'].queryset = User.objects.filter(
            is_active=True, perfil__rol=PerfilUsuario.Rol.SECRETARIA, perfil__activo=True
        ).order_by('username')
        self.fields['requiere_directores'].queryset = User.objects.filter(
            is_active=True,
            perfil__rol__in=[PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION],
            perfil__activo=True
        ).order_by('username')

        if not self.puede_convocar_roles:
            self.fields.pop('proyecto', None)
            for f_conv in ('requiere_intendente', 'requiere_secretarios', 'requiere_directores'):
                self.fields[f_conv].required = False
                self.fields[f_conv].disabled = True

    def save(self, commit=True):
        from datetime import timedelta
        instance = super().save(commit=False)
        if instance.fecha_inicio:
            instance.fecha_fin = instance.fecha_inicio + timedelta(hours=1)
        if commit:
            instance.save()
            self.save_m2m()
        return instance

