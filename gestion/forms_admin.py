"""
Formularios del Módulo de Administración Técnica (exclusivo rol DEV).
Permite gestionar usuarios operativos con cascada organizacional, Secretarías,
Direcciones/Subdirecciones y Barrios sin usar el Admin de Django.
"""

import re
from django import forms
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import Area, Direccion, Barrio, PerfilUsuario

ROLES_OPERATIVOS_CHOICES = [
    (PerfilUsuario.Rol.INTENDENCIA, 'Intendencia'),
    (PerfilUsuario.Rol.ASESORIA, 'Asesoría Técnica'),
    (PerfilUsuario.Rol.SECRETARIA, 'Secretaría'),
    (PerfilUsuario.Rol.DIRECCION, 'Dirección'),
    (PerfilUsuario.Rol.SUBDIRECCION, 'Subdirección'),
    (PerfilUsuario.Rol.PUBLICO, 'Público / Auditoría'),
]


class _BaseUsuarioOperativoForm(forms.Form):
    """Base compartida para alta y edición unificada de User + PerfilUsuario."""
    username = forms.CharField(
        max_length=150,
        label="Nombre de usuario",
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej. juan.perez'})
    )
    first_name = forms.CharField(
        max_length=150, required=False, label="Nombre",
        widget=forms.TextInput(attrs={'class': 'form-input'})
    )
    last_name = forms.CharField(
        max_length=150, required=False, label="Apellido",
        widget=forms.TextInput(attrs={'class': 'form-input'})
    )
    email = forms.EmailField(
        required=False, label="Email",
        widget=forms.EmailInput(attrs={'class': 'form-input', 'placeholder': 'usuario@malagueno.gob.ar'})
    )
    rol = forms.ChoiceField(
        choices=ROLES_OPERATIVOS_CHOICES,
        label="Rol Operativo",
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_rol_admin_tec'})
    )
    secretaria = forms.ModelChoiceField(
        queryset=Area.objects.filter(activo=True).order_by('nombre'),
        required=False,
        label="Secretaría Asignada",
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_secretaria_admin_tec'})
    )
    direccion = forms.ModelChoiceField(
        queryset=Direccion.objects.filter(activo=True).exclude(
            tipo=Direccion.TipoDependencia.SUBDIRECCION
        ).select_related('area').order_by('area__nombre', 'orden', 'nombre'),
        required=False,
        label="Dirección Asignada",
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_direccion_admin_tec'})
    )
    subdireccion = forms.ModelChoiceField(
        queryset=Direccion.objects.filter(
            activo=True, tipo=Direccion.TipoDependencia.SUBDIRECCION
        ).select_related('area', 'padre').order_by('area__nombre', 'orden', 'nombre'),
        required=False,
        label="Subdirección Asignada",
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_subdireccion_admin_tec'})
    )
    telefono = forms.CharField(
        max_length=30, required=False, label="Teléfono",
        widget=forms.TextInput(attrs={'class': 'form-input'})
    )
    is_active = forms.BooleanField(
        required=False, initial=True, label="Usuario Activo",
        widget=forms.CheckboxInput(attrs={'class': 'form-checkbox'})
    )

    def _validar_jerarquia(self, cleaned):
        rol = cleaned.get('rol')
        sec = cleaned.get('secretaria')
        dir_sel = cleaned.get('direccion')
        sub_sel = cleaned.get('subdireccion')

        if rol in (PerfilUsuario.Rol.SECRETARIA, PerfilUsuario.Rol.DIRECCION, PerfilUsuario.Rol.SUBDIRECCION) and not sec:
            self.add_error('secretaria', 'Debe seleccionar una Secretaría para este rol.')
        if rol == PerfilUsuario.Rol.DIRECCION and not dir_sel:
            self.add_error('direccion', 'Debe seleccionar una Dirección para el rol Dirección.')
        if rol == PerfilUsuario.Rol.SUBDIRECCION and not sub_sel:
            self.add_error('subdireccion', 'Debe seleccionar una Subdirección para el rol Subdirección.')

        if dir_sel and sec and dir_sel.area_id != sec.pk:
            self.add_error('direccion', 'La Dirección elegida no pertenece a la Secretaría seleccionada.')
        if sub_sel and sec and sub_sel.area_id != sec.pk:
            self.add_error('subdireccion', 'La Subdirección elegida no pertenece a la Secretaría seleccionada.')
        if sub_sel and dir_sel and sub_sel.padre_id != dir_sel.pk:
            self.add_error('subdireccion', 'La Subdirección elegida no depende de la Dirección seleccionada.')

        return cleaned

    def _resolver_dependencia_y_area(self, cleaned):
        rol = cleaned.get('rol')
        sec = cleaned.get('secretaria')
        dir_sel = cleaned.get('direccion')
        sub_sel = cleaned.get('subdireccion')
        if rol in (PerfilUsuario.Rol.INTENDENCIA, PerfilUsuario.Rol.ASESORIA, PerfilUsuario.Rol.PUBLICO):
            return None, None
        if rol == PerfilUsuario.Rol.SECRETARIA:
            return sec, None
        if rol == PerfilUsuario.Rol.DIRECCION:
            return sec, dir_sel
        if rol == PerfilUsuario.Rol.SUBDIRECCION:
            return sec, sub_sel
        return sec, dir_sel


class UsuarioOperativoCreateForm(_BaseUsuarioOperativoForm):
    """Alta unificada de usuario operativo y su PerfilUsuario."""
    password = forms.CharField(
        min_length=6,
        label="Contraseña inicial",
        widget=forms.PasswordInput(attrs={'class': 'form-input'})
    )
    password_confirm = forms.CharField(
        min_length=6,
        label="Confirmar contraseña",
        widget=forms.PasswordInput(attrs={'class': 'form-input'})
    )

    def clean_username(self):
        username = (self.cleaned_data.get('username') or '').strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("Ya existe un usuario con ese nombre de usuario.")
        return username

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('password')
        p2 = cleaned.get('password_confirm')
        if p1 and p2 and p1 != p2:
            self.add_error('password_confirm', 'Las contraseñas no coinciden.')
        return self._validar_jerarquia(cleaned)

    @transaction.atomic
    def save(self):
        cd = self.cleaned_data
        activo = bool(cd.get('is_active', True))
        user = User.objects.create_user(
            username=cd['username'],
            password=cd['password'],
            first_name=cd.get('first_name', '').strip(),
            last_name=cd.get('last_name', '').strip(),
            email=cd.get('email', '').strip(),
        )
        user.is_active = activo
        user.is_staff = False
        user.is_superuser = False
        user.save(update_fields=['is_active', 'is_staff', 'is_superuser'])

        sec, dep = self._resolver_dependencia_y_area(cd)
        PerfilUsuario.objects.create(
            user=user,
            rol=cd['rol'],
            secretaria=sec,
            area=sec,
            direccion=dep,
            telefono=cd.get('telefono', '').strip(),
            activo=activo,
        )
        return user


class UsuarioOperativoUpdateForm(_BaseUsuarioOperativoForm):
    """Edición unificada de usuario operativo y su PerfilUsuario."""
    def __init__(self, *args, user_instance: User, **kwargs):
        self.user_instance = user_instance
        perfil = getattr(user_instance, 'perfil', None)
        initial = kwargs.setdefault('initial', {})
        if not kwargs.get('data') and not args:
            initial.setdefault('username', user_instance.username)
            initial.setdefault('first_name', user_instance.first_name)
            initial.setdefault('last_name', user_instance.last_name)
            initial.setdefault('email', user_instance.email)
            initial.setdefault('is_active', user_instance.is_active)
            if perfil:
                initial.setdefault('rol', perfil.rol)
                initial.setdefault('secretaria', perfil.secretaria_id or perfil.area_id)
                initial.setdefault('telefono', perfil.telefono)
                if perfil.direccion_id:
                    if perfil.direccion.tipo == Direccion.TipoDependencia.SUBDIRECCION:
                        initial.setdefault('subdireccion', perfil.direccion_id)
                        initial.setdefault('direccion', perfil.direccion.padre_id)
                    else:
                        initial.setdefault('direccion', perfil.direccion_id)
        super().__init__(*args, **kwargs)

    def clean_username(self):
        username = (self.cleaned_data.get('username') or '').strip()
        if User.objects.filter(username__iexact=username).exclude(pk=self.user_instance.pk).exists():
            raise ValidationError("Ya existe otro usuario con ese nombre de usuario.")
        return username

    def clean(self):
        cleaned = super().clean()
        return self._validar_jerarquia(cleaned)

    @transaction.atomic
    def save(self):
        cd = self.cleaned_data
        u = self.user_instance
        activo = bool(cd.get('is_active', True))
        u.username = cd['username']
        u.first_name = cd.get('first_name', '').strip()
        u.last_name = cd.get('last_name', '').strip()
        u.email = cd.get('email', '').strip()
        u.is_active = activo
        u.save(update_fields=['username', 'first_name', 'last_name', 'email', 'is_active'])

        sec, dep = self._resolver_dependencia_y_area(cd)
        perfil, _ = PerfilUsuario.objects.get_or_create(user=u)
        perfil.rol = cd['rol']
        perfil.secretaria = sec
        perfil.area = sec
        perfil.direccion = dep
        perfil.telefono = cd.get('telefono', '').strip()
        perfil.activo = activo
        perfil.save()
        return u


class UsuarioPasswordForm(forms.Form):
    """Restablecimiento de contraseña para usuarios operativos."""
    nueva_password = forms.CharField(
        min_length=6, label="Nueva contraseña",
        widget=forms.PasswordInput(attrs={'class': 'form-input'})
    )
    confirmar_password = forms.CharField(
        min_length=6, label="Confirmar nueva contraseña",
        widget=forms.PasswordInput(attrs={'class': 'form-input'})
    )

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('nueva_password')
        p2 = cleaned.get('confirmar_password')
        if p1 and p2 and p1 != p2:
            self.add_error('confirmar_password', 'Las contraseñas no coinciden.')
        return cleaned


class AreaAdminForm(forms.ModelForm):
    """Formulario de alta y edición de Secretarías."""
    class Meta:
        model = Area
        fields = ['nombre', 'codigo', 'responsable_nombre', 'color_identificador', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-input'}),
            'codigo': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej. OBRAS_SERV'}),
            'responsable_nombre': forms.TextInput(attrs={'class': 'form-input'}),
            'color_identificador': forms.TextInput(attrs={
                'class': 'form-input',
                'id': 'id_color_hex_admin',
                'placeholder': '#338c33',
                'maxlength': '7',
            }),
            'activo': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
        }

    def clean_color_identificador(self):
        valor = (self.cleaned_data.get('color_identificador') or '').strip()
        if not valor:
            return '#338c33'
        if not valor.startswith('#'):
            valor = f'#{valor}'
        # Expandir formato corto #RGB a #RRGGBB
        if re.fullmatch(r'#[0-9a-fA-F]{3}', valor):
            valor = '#' + ''.join(ch * 2 for ch in valor[1:])
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', valor):
            raise ValidationError('Ingresá un código de color hexadecimal válido (ej. #338c33).')
        return valor.lower()


class DireccionAdminForm(forms.ModelForm):
    """Formulario de alta y edición de Direcciones y Subdirecciones."""
    class Meta:
        model = Direccion
        fields = ['area', 'tipo', 'padre', 'nombre', 'responsable_nombre', 'orden', 'activo']
        widgets = {
            'area': forms.Select(attrs={'class': 'form-select', 'id': 'id_area_dir_admin'}),
            'tipo': forms.Select(attrs={'class': 'form-select', 'id': 'id_tipo_dir_admin'}),
            'padre': forms.Select(attrs={'class': 'form-select', 'id': 'id_padre_dir_admin'}),
            'nombre': forms.TextInput(attrs={'class': 'form-input'}),
            'responsable_nombre': forms.TextInput(attrs={'class': 'form-input'}),
            'orden': forms.NumberInput(attrs={'class': 'form-input', 'min': 0}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['area'].queryset = Area.objects.order_by('nombre')
        qs_padre = Direccion.objects.exclude(tipo=Direccion.TipoDependencia.SUBDIRECCION).select_related('area')
        if self.instance and self.instance.pk:
            qs_padre = qs_padre.exclude(pk=self.instance.pk)
        self.fields['padre'].queryset = qs_padre.order_by('area__nombre', 'orden', 'nombre')

    def clean(self):
        cleaned = super().clean()
        area = cleaned.get('area')
        tipo = cleaned.get('tipo')
        padre = cleaned.get('padre')
        if tipo == Direccion.TipoDependencia.SUBDIRECCION and not padre:
            self.add_error('padre', 'Una Subdirección debe tener una Dirección superior (padre) asignada.')
        if padre and area and padre.area_id != area.pk:
            self.add_error('padre', 'La Dirección superior debe pertenecer a la misma Secretaría.')
        return cleaned


class BarrioAdminForm(forms.ModelForm):
    """Formulario de alta y edición de Barrios."""
    class Meta:
        model = Barrio
        fields = ['nombre', 'tipo_urbanizacion', 'cantidad_viviendas', 'poblacion_estimada']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-input'}),
            'tipo_urbanizacion': forms.Select(attrs={'class': 'form-select'}),
            'cantidad_viviendas': forms.NumberInput(attrs={'class': 'form-input', 'min': 0}),
            'poblacion_estimada': forms.NumberInput(attrs={'class': 'form-input', 'min': 0}),
        }
