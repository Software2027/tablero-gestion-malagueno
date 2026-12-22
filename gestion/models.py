from django.db import models
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.functional import cached_property
from datetime import date
from decimal import Decimal


class Area(models.Model):
    """
    Representa una Secretaría u Órgano de gobierno municipal.
    """
    nombre = models.CharField(max_length=150, unique=True, verbose_name="Nombre del Área")
    codigo = models.CharField(max_length=30, unique=True, verbose_name="Código Identificador")
    responsable_nombre = models.CharField(max_length=150, verbose_name="Titular / Secretario")
    color_identificador = models.CharField(
        max_length=7,
        default="#338c33",
        verbose_name="Color Identificador (Hex)",
        help_text="Color corporativo en formato hexadecimal (ej. #338c33)"
    )
    activo = models.BooleanField(default=True, verbose_name="Activa")

    class Meta:
        verbose_name = "Área / Secretaría"
        verbose_name_plural = "Áreas y Secretarías"
        ordering = ['nombre']

    def __str__(self):
        return f"{self.nombre} ({self.codigo})"


class Direccion(models.Model):
    """
    Representa una dependencia operativa dentro de una Secretaría:
    Subsecretaría, Dirección General, Dirección, Subdirección, Unidad Asesora o Subjefatura.
    Soporta jerarquía padre-hijo mediante `padre`.
    """
    class TipoDependencia(models.TextChoices):
        SUBSECRETARIA = 'SUBSECRETARIA', 'Subsecretaría'
        DIRECCION_GENERAL = 'DIRECCION_GENERAL', 'Dirección General'
        DIRECCION = 'DIRECCION', 'Dirección'
        SUBDIRECCION = 'SUBDIRECCION', 'Subdirección'
        UNIDAD_ASESORA = 'UNIDAD_ASESORA', 'Unidad Asesora'
        SUBJEFATURA = 'SUBJEFATURA', 'Subjefatura'

    area = models.ForeignKey(
        Area,
        on_delete=models.CASCADE,
        related_name="direcciones",
        verbose_name="Área / Secretaría Superior"
    )
    padre = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subdependencias",
        verbose_name="Dependencia Superior (Padre)"
    )
    tipo = models.CharField(
        max_length=25,
        choices=TipoDependencia.choices,
        default=TipoDependencia.DIRECCION,
        verbose_name="Tipo de Dependencia"
    )
    nombre = models.CharField(max_length=150, verbose_name="Nombre de la Dependencia")
    responsable_nombre = models.CharField(max_length=150, blank=True, verbose_name="Responsable / Titular")
    orden = models.PositiveIntegerField(default=0, verbose_name="Orden Jerárquico")
    activo = models.BooleanField(default=True, verbose_name="Activa")

    class Meta:
        verbose_name = "Dirección / Subdirección"
        verbose_name_plural = "Direcciones y Subdirecciones"
        ordering = ['area', 'orden', 'id']

    def obtener_ids_jerarquia(self) -> list[int]:
        """Devuelve el ID propio y recursivamente los IDs de todas las subdependencias activas."""
        visitados = []
        cola = [self]
        while cola:
            actual = cola.pop(0)
            if actual.pk and actual.pk not in visitados:
                visitados.append(actual.pk)
                cola.extend(list(actual.subdependencias.filter(activo=True)))
        return visitados

    def __str__(self):
        if self.padre_id:
            return f"{self.nombre} ({self.padre.nombre} · {self.area.codigo})"
        return f"{self.nombre} - {self.area.codigo}"


class PerfilUsuario(models.Model):
    """
    Extensión del modelo auth.User para gestionar roles y dependencias organizativas.
    Nota: El rol DEV se detecta mediante `user.is_superuser=True` y no requiere perfil.
    """
    class Rol(models.TextChoices):
        DEV = 'DEV', 'Desarrollador (Superusuario)'
        INTENDENCIA = 'INTENDENCIA', 'Intendencia'
        ASESORIA = 'ASESORIA', 'Asesoría Técnica'
        SECRETARIA = 'SECRETARIA', 'Secretaría'
        DIRECCION = 'DIRECCION', 'Dirección'
        SUBDIRECCION = 'SUBDIRECCION', 'Subdirección'
        PUBLICO = 'PUBLICO', 'Público / Auditoría'

    # Alias de compatibilidad hacia atrás para vistas/formularios/tests de fases previas
    ROL_DEV = Rol.DEV
    ROL_INTENDENCIA = Rol.INTENDENCIA
    ROL_ASESORIA = Rol.ASESORIA
    ROL_SECRETARIA = Rol.SECRETARIA
    ROL_DIRECCION = Rol.DIRECCION
    ROL_SUBDIRECCION = Rol.SUBDIRECCION
    ROL_PUBLICO = Rol.PUBLICO
    ROLES_CHOICES = Rol.choices

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="perfil",
        verbose_name="Usuario del Sistema"
    )
    rol = models.CharField(
        max_length=20,
        choices=Rol.choices,
        default=Rol.SECRETARIA,
        verbose_name="Rol Operativo"
    )
    area = models.ForeignKey(
        Area,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="usuarios",
        verbose_name="Área Asignada (Legacy)"
    )
    secretaria = models.ForeignKey(
        Area,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="perfiles_secretaria",
        verbose_name="Secretaría Asignada"
    )
    direccion = models.ForeignKey(
        Direccion,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="usuarios",
        verbose_name="Dirección Asignada"
    )
    telefono = models.CharField(max_length=50, blank=True, verbose_name="Teléfono de Contacto")
    activo = models.BooleanField(default=True, verbose_name="Usuario Activo")

    class Meta:
        verbose_name = "Perfil de Usuario"
        verbose_name_plural = "Perfiles de Usuario"

    @property
    def es_dev(self) -> bool:
        """DEV se detecta automáticamente por user.is_superuser (no requiere perfil)."""
        return bool(self.user_id and self.user.is_superuser) or self.rol == self.Rol.DEV

    @classmethod
    def obtener_rol_efectivo(cls, user) -> str | None:
        """Devuelve el rol efectivo del usuario, priorizando is_superuser -> DEV."""
        if not user or not user.is_authenticated:
            return None
        if user.is_superuser:
            return cls.Rol.DEV
        perfil = getattr(user, 'perfil', None)
        if perfil and perfil.activo:
            return perfil.rol
        return None

    def __str__(self):
        dep = self.secretaria or self.area
        area_str = dep.codigo if dep else 'Global'
        return f"{self.user.get_full_name() or self.user.username} [{self.get_rol_display()} - {area_str}]"


class Eje(models.Model):
    """
    Eje estratégico de gestión municipal (nivel superior global que agrupa proyectos de varias secretarías).
    """
    class TipoEje(models.TextChoices):
        GESTION = 'GESTION', 'De Gestión'
        CAMPANA = 'CAMPANA', 'De Campaña'
        NUEVO = 'NUEVO', 'Nuevo / Estratégico'
        OTRO = 'OTRO', 'Otro'

    nombre = models.CharField(max_length=200, unique=True, verbose_name="Nombre del Eje")
    tipo = models.CharField(
        max_length=20,
        choices=TipoEje.choices,
        default=TipoEje.GESTION,
        verbose_name="Tipo de Eje"
    )
    descripcion = models.TextField(blank=True, verbose_name="Descripción")
    responsables = models.ManyToManyField(
        Area,
        blank=True,
        related_name="ejes_responsables",
        verbose_name="Secretarías Responsables"
    )
    activo = models.BooleanField(default=True, verbose_name="Activo")
    creado_en = models.DateTimeField(auto_now_add=True, verbose_name="Creado el")
    actualizado_en = models.DateTimeField(auto_now=True, verbose_name="Actualizado el")

    class Meta:
        verbose_name = "Eje Estratégico"
        verbose_name_plural = "Ejes Estratégicos"
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class Proyecto(models.Model):
    """
    Proyecto municipal perteneciente a un Eje estratégico y liderado por una Secretaría responsable.
    Agrupa múltiples Tareas operativas y puede recibir ampliaciones presupuestarias.
    """
    class Estado(models.TextChoices):
        PLANIFICADO = 'PLANIFICADO', 'Planificado'
        EN_EJECUCION = 'EN_EJECUCION', 'En Ejecución'
        BLOQUEADO = 'BLOQUEADO', 'Bloqueado'
        PARA_VALIDAR = 'PARA_VALIDAR', 'Para Validar'
        FINALIZADO = 'FINALIZADO', 'Finalizado'
        CANCELADO = 'CANCELADO', 'Cancelado'

    eje = models.ForeignKey(
        Eje,
        on_delete=models.PROTECT,
        related_name="proyectos",
        verbose_name="Eje Estratégico"
    )
    nombre = models.CharField(max_length=255, verbose_name="Nombre del Proyecto")
    descripcion = models.TextField(blank=True, verbose_name="Descripción")
    secretaria_responsable = models.ForeignKey(
        Area,
        on_delete=models.PROTECT,
        related_name="proyectos_responsable",
        verbose_name="Secretaría Responsable"
    )
    direcciones_intervinientes = models.ManyToManyField(
        Direccion,
        blank=True,
        related_name="proyectos_intervinientes",
        verbose_name="Direcciones Intervinientes"
    )
    fecha_programada = models.DateField(null=True, blank=True, verbose_name="Fecha Programada")
    fecha_inicio_real = models.DateField(null=True, blank=True, verbose_name="Fecha de Inicio Real")
    fecha_fin_real = models.DateField(null=True, blank=True, verbose_name="Fecha de Fin Real")
    latitud = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        verbose_name="Latitud"
    )
    longitud = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        verbose_name="Longitud"
    )
    ubicacion_referencia = models.CharField(
        max_length=255,
        blank=True,
        verbose_name="Referencia de Ubicación"
    )
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.PLANIFICADO,
        verbose_name="Estado del Proyecto"
    )
    es_prioritario_intendencia = models.BooleanField(
        default=False,
        verbose_name="Prioritario para Intendencia",
        help_text="Si está activo, el cierre requiere validación por Asesoría Técnica o Intendencia"
    )
    monto_base = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="Monto Presupuestado ($)"
    )
    monto_ejecutado_inicial = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="Monto Ejecutado Inicial ($)"
    )
    monto_pagado_inicial = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="Monto Pagado Inicial ($)"
    )
    monto_financiamiento_propio = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="Financiamiento Propio ($)"
    )
    monto_financiamiento_mixto = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="Financiamiento Mixto ($)"
    )
    monto_financiamiento_provincial = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="Financiamiento Provincial ($)"
    )
    concepto_financiamiento = models.TextField(
        blank=True,
        verbose_name="Concepto (Financiamiento Mixto / Provincial)"
    )
    observaciones = models.TextField(blank=True, verbose_name="Observaciones")
    creado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="proyectos_creados",
        verbose_name="Creado por"
    )
    creado_en = models.DateTimeField(auto_now_add=True, verbose_name="Creado el")
    actualizado_en = models.DateTimeField(auto_now=True, verbose_name="Actualizado el")

    class Meta:
        verbose_name = "Proyecto"
        verbose_name_plural = "Proyectos"
        ordering = ['-creado_en']

    def __str__(self):
        return f"{self.nombre} [{self.eje.nombre}]"

    @property
    def esta_vencida(self) -> bool:
        """True si fecha_programada < hoy y el proyecto no está finalizado ni cancelado."""
        if self.fecha_programada and self.estado not in (self.Estado.FINALIZADO, self.Estado.CANCELADO):
            return self.fecha_programada < date.today()
        return False

    @property
    def prioridad_orden(self) -> int:
        """Orden de prioridad: 0 = vencido y no finalizado, 1 = prioritario manual, 2 = resto."""
        if self.esta_vencida:
            return 0
        if self.es_prioritario_intendencia:
            return 1
        return 2

    @cached_property
    def total_ampliaciones(self) -> Decimal:
        if not self.pk:
            return Decimal('0.00')
        return sum(
            ((a.monto or Decimal('0.00')) for a in self.ampliaciones.all()),
            Decimal('0.00')
        )

    @cached_property
    def total_reconducciones(self) -> Decimal:
        if not self.pk:
            return Decimal('0.00')
        return sum(
            ((r.monto_ajuste or Decimal('0.00')) for r in ReconduccionTarea.objects.filter(tarea__proyecto=self)),
            Decimal('0.00')
        )

    @cached_property
    def mca_calculado(self) -> Decimal:
        """
        MCA calculado del proyecto:
        monto_base + total_ampliaciones + total_reconducciones (puede ser negativa).
        Validado >= 0 en clean().
        """
        base = self.monto_base or Decimal('0.00')
        return base + self.total_ampliaciones + self.total_reconducciones

    @property
    def total_financiamiento(self) -> Decimal:
        return (
            (self.monto_financiamiento_propio or Decimal('0.00'))
            + (self.monto_financiamiento_mixto or Decimal('0.00'))
            + (self.monto_financiamiento_provincial or Decimal('0.00'))
        )

    @property
    def todas_tareas_finalizadas(self) -> bool:
        """True si el proyecto tiene al menos una tarea activa y todas están FINALIZADAS."""
        if not self.pk:
            return False
        tareas_activas = self.tareas.filter(archivado=False)
        if not tareas_activas.exists():
            return False
        return not tareas_activas.exclude(estado=Tarea.ESTADO_FINALIZADA).exists()

    @property
    def fecha_finalizacion_real_calculada(self):
        """Devuelve fecha_fin_real explícita o la fecha de finalización de la última tarea."""
        if self.fecha_fin_real:
            return self.fecha_fin_real
        if self.todas_tareas_finalizadas:
            ultima = self.tareas.filter(archivado=False, estado=Tarea.ESTADO_FINALIZADA).order_by('-updated_at').first()
            if ultima and ultima.updated_at:
                return ultima.updated_at.date()
        return None

    @cached_property
    def total_devengado(self) -> Decimal:
        if self.pk:
            suma_tareas = sum(
                ((t.monto_devengado or Decimal('0.00')) for t in self.tareas.filter(archivado=False)),
                Decimal('0.00')
            )
            if suma_tareas > Decimal('0.00'):
                return suma_tareas
        return self.monto_ejecutado_inicial or Decimal('0.00')

    @cached_property
    def total_pagado(self) -> Decimal:
        if self.pk:
            suma_tareas = sum(
                ((t.monto_pagado or Decimal('0.00')) for t in self.tareas.filter(archivado=False)),
                Decimal('0.00')
            )
            if suma_tareas > Decimal('0.00'):
                return suma_tareas
        return self.monto_pagado_inicial or Decimal('0.00')

    @property
    def porcentaje_avance_financiero(self) -> Decimal:
        mca = self.mca_calculado
        if mca <= Decimal('0.00'):
            return Decimal('0.00')
        return round((self.total_pagado / mca) * Decimal('100.00'), 2)

    @cached_property
    def deuda_flotante(self) -> Decimal:
        """Deuda flotante consolidada del proyecto: total_devengado - total_pagado."""
        return self.total_devengado - self.total_pagado

    @cached_property
    def avance_ponderado(self) -> Decimal:
        """
        Promedio de avance general de sus tareas activas (excluye archivadas y CANCELADAS)
        ponderado por el monto de cada tarea. Si todas tienen monto 0, promedio simple.
        """
        if not self.pk:
            return Decimal('0.00')
        tareas_activas = list(
            self.tareas.filter(archivado=False).exclude(estado__in=['CANCELADA', 'CANCELADO'])
        )
        if not tareas_activas:
            return Decimal('0.00')

        montos = [t.monto_contractual_actualizado for t in tareas_activas]
        total_monto = sum(montos, Decimal('0.00'))

        if total_monto > Decimal('0.00'):
            suma_ponderada = sum(
                (t.porcentaje_general or Decimal('0.00')) * m
                for t, m in zip(tareas_activas, montos)
            )
            return round(suma_ponderada / total_monto, 2)

        suma_simple = sum(
            (t.porcentaje_general or Decimal('0.00')) for t in tareas_activas
        )
        return round(suma_simple / Decimal(len(tareas_activas)), 2)

    def limpiar_cache_financiero(self):
        """Invalida las propiedades cacheadas en memoria de esta instancia."""
        for attr in (
            'total_ampliaciones', 'total_reconducciones', 'mca_calculado',
            'total_devengado', 'total_pagado', 'deuda_flotante', 'avance_ponderado'
        ):
            self.__dict__.pop(attr, None)

    def clean(self):
        super().clean()
        from .utils import validar_regla_contable

        self.limpiar_cache_financiero()
        for campo_monto, etiqueta in (
            ('monto_base', 'monto presupuestado'),
            ('monto_ejecutado_inicial', 'monto ejecutado inicial'),
            ('monto_pagado_inicial', 'monto pagado inicial'),
            ('monto_financiamiento_propio', 'financiamiento propio'),
            ('monto_financiamiento_mixto', 'financiamiento mixto'),
            ('monto_financiamiento_provincial', 'financiamiento provincial'),
        ):
            val = getattr(self, campo_monto) or Decimal('0.00')
            if val < Decimal('0.00'):
                raise ValidationError({campo_monto: f'El {etiqueta} del proyecto no puede ser negativo.'})

        if (
            (self.monto_financiamiento_mixto or Decimal('0.00')) > Decimal('0.00')
            or (self.monto_financiamiento_provincial or Decimal('0.00')) > Decimal('0.00')
        ) and not (self.concepto_financiamiento or '').strip():
            raise ValidationError({
                'concepto_financiamiento': 'Debe especificar el concepto cuando el financiamiento incluye aporte Mixto o Provincial.'
            })

        mca = self.mca_calculado
        if mca < Decimal('0.00'):
            raise ValidationError(
                f"El MCA calculado del proyecto (${mca:,.2f}) no puede ser negativo."
            )

        try:
            validar_regla_contable(
                self.monto_pagado_inicial or Decimal('0.00'),
                self.monto_ejecutado_inicial or Decimal('0.00'),
                mca,
                entidad="proyecto"
            )
        except ValidationError as exc:
            if hasattr(exc, 'message_dict'):
                mapped = {}
                for k, v in exc.message_dict.items():
                    if k == 'monto_pagado':
                        mapped['monto_pagado_inicial'] = v
                    elif k == 'monto_devengado':
                        mapped['monto_ejecutado_inicial'] = v
                    else:
                        mapped[k] = v
                raise ValidationError(mapped)
            raise

        if self.pk:
            try:
                validar_regla_contable(self.total_pagado, self.total_devengado, mca, entidad="proyecto")
            except ValidationError as exc:
                if hasattr(exc, 'message_dict'):
                    raise ValidationError([msg for msgs in exc.message_dict.values() for msg in msgs])
                raise


class AmpliacionProyecto(models.Model):
    """
    Ampliación presupuestaria asociada a un Proyecto. Impacta el MCA del proyecto.
    """
    proyecto = models.ForeignKey(
        Proyecto,
        on_delete=models.CASCADE,
        related_name="ampliaciones",
        verbose_name="Proyecto"
    )
    descripcion = models.TextField(verbose_name="Descripción de la Ampliación")
    monto = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        verbose_name="Monto de Ampliación ($)"
    )
    fecha = models.DateField(default=date.today, verbose_name="Fecha")
    creado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ampliaciones_creadas",
        verbose_name="Creado por"
    )
    creado_en = models.DateTimeField(auto_now_add=True, verbose_name="Creado el")

    class Meta:
        verbose_name = "Ampliación de Proyecto"
        verbose_name_plural = "Ampliaciones de Proyectos"
        ordering = ['-fecha', '-creado_en']

    def __str__(self):
        return f"Ampliación ${self.monto:,.2f} - {self.proyecto.nombre}"


class Barrio(models.Model):
    """
    Barrio o paraje catastral del ejido municipal de Malagueño.
    """
    TIPO_ABIERTO = 'ABIERTO'
    TIPO_CERRADO = 'CERRADO'
    TIPO_CHOICES = [
        (TIPO_ABIERTO, 'Abierto'),
        (TIPO_CERRADO, 'Cerrado'),
    ]

    nombre = models.CharField(max_length=120, unique=True, verbose_name="Nombre del Barrio")
    tipo_urbanizacion = models.CharField(
        max_length=20,
        choices=TIPO_CHOICES,
        default=TIPO_ABIERTO,
        verbose_name="Tipo de Urbanización"
    )
    cantidad_viviendas = models.PositiveIntegerField(default=0, verbose_name="Cantidad de Viviendas Estimadas")
    poblacion_estimada = models.PositiveIntegerField(default=0, verbose_name="Población Estimada")
    poligono_geografico = models.JSONField(null=True, blank=True, verbose_name="Datos GeoJSON / Polígono")

    class Meta:
        verbose_name = "Barrio"
        verbose_name_plural = "Barrios"
        ordering = ['nombre']

    def __str__(self):
        return f"{self.nombre} ({self.get_tipo_urbanizacion_display()})"


class Tarea(models.Model):
    """
    Entidad nuclear del Tablero de Gestión.
    Centraliza el seguimiento general, físico, financiero y territorial de las intervenciones.
    """
    # Estados de flujo de trabajo
    ESTADO_PENDIENTE = 'PENDIENTE'
    ESTADO_EN_EJECUCION = 'EN_EJECUCION'
    ESTADO_BLOQUEADA = 'BLOQUEADA'
    ESTADO_PARA_VALIDAR = 'PARA_VALIDAR'
    ESTADO_FINALIZADA = 'FINALIZADA'

    ESTADOS_CHOICES = [
        (ESTADO_PENDIENTE, 'Pendiente'),
        (ESTADO_EN_EJECUCION, 'En Ejecución'),
        (ESTADO_BLOQUEADA, 'Bloqueada'),
        (ESTADO_PARA_VALIDAR, 'Para Validar'),
        (ESTADO_FINALIZADA, 'Finalizada'),
    ]

    # Prioridades
    PRIORIDAD_BAJA = 'BAJA'
    PRIORIDAD_MEDIA = 'MEDIA'
    PRIORIDAD_ALTA = 'ALTA'
    PRIORIDAD_CRITICA = 'CRITICA'

    PRIORIDADES_CHOICES = [
        (PRIORIDAD_BAJA, 'Baja'),
        (PRIORIDAD_MEDIA, 'Media'),
        (PRIORIDAD_ALTA, 'Alta'),
        (PRIORIDAD_CRITICA, 'Crítica'),
    ]

    # Modalidad de beneficiarios
    MODALIDAD_VIVIENDAS = 'VIVIENDAS'
    MODALIDAD_PERSONAS = 'PERSONAS'
    MODALIDAD_SIN_DATO = 'SIN_DATO'

    MODALIDADES_BENEFICIARIOS = [
        (MODALIDAD_VIVIENDAS, 'Por viviendas alcanzadas (estimación de habitantes × 3,5)'),
        (MODALIDAD_PERSONAS, 'Por personas individuales (capacitaciones, salud, programas sociales)'),
        (MODALIDAD_SIN_DATO, 'Sin beneficiarios cuantificados por el momento'),
    ]

    # 1. Datos Generales
    proyecto = models.ForeignKey(
        Proyecto,
        on_delete=models.PROTECT,
        related_name="tareas",
        verbose_name="Proyecto"
    )
    titulo = models.CharField(max_length=255, verbose_name="Título de la Tarea / Proyecto")
    descripcion = models.TextField(blank=True, verbose_name="Descripción Detallada")
    area_principal = models.ForeignKey(
        Area,
        on_delete=models.PROTECT,
        related_name="tareas_principales",
        verbose_name="Secretaría / Área Principal"
    )
    direccion = models.ForeignKey(
        Direccion,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tareas",
        verbose_name="Dirección Ejecutora"
    )
    responsable_operativo = models.CharField(
        max_length=150,
        blank=True,
        verbose_name="Responsable Operativo",
        help_text="Director, técnico o coordinador a cargo (sin usuario propio en esta etapa)"
    )
    tipo_intervencion = models.CharField(
        max_length=100,
        blank=True,
        verbose_name="Tipo de Intervención",
        help_text="Ej: Infraestructura, Bacheo, Alumbrado, Gestión Social, Administrativo"
    )
    prioridad = models.CharField(
        max_length=20,
        choices=PRIORIDADES_CHOICES,
        default=PRIORIDAD_MEDIA,
        verbose_name="Nivel de Prioridad"
    )
    prioritario_intendencia = models.BooleanField(
        default=False,
        verbose_name="Prioritario para Intendencia",
        help_text="Marcador exclusivo de Intendencia / Asesoría Técnica"
    )

    # 2. Articulación Interáreas y Tareas Colaborativas (es_otra)
    es_otra = models.BooleanField(
        default=False,
        verbose_name="Tarea en Segundo Plano / Invitación (es_otra)",
        help_text="Habilita que Secretarías o Direcciones invitadas colaboren aunque no sean dueñas del proyecto"
    )
    areas_intervinientes = models.ManyToManyField(
        Area,
        blank=True,
        related_name="tareas_intervinientes",
        verbose_name="Áreas Intervinientes / Secundarias"
    )
    direcciones_invitadas = models.ManyToManyField(
        Direccion,
        blank=True,
        related_name="tareas_invitadas",
        verbose_name="Direcciones Invitadas (aplica si es_otra=True)"
    )

    # 3. Planificación y Avances
    estado = models.CharField(
        max_length=20,
        choices=ESTADOS_CHOICES,
        default=ESTADO_PENDIENTE,
        verbose_name="Estado de Gestión"
    )
    fecha_limite = models.DateField(null=True, blank=True, verbose_name="Fecha Límite Prevista")
    porcentaje_general = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="% Avance General"
    )
    porcentaje_fisico = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="% Avance Físico"
    )
    porcentaje_financiero = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="% Avance Financiero"
    )

    # 4. Gestión Presupuestaria y Financiera
    presupuesto_oficial = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="Presupuesto Oficial ($)"
    )
    monto_adjudicado = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="Monto Adjudicado ($)"
    )
    redeterminaciones = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="Redeterminaciones ($)"
    )
    ampliaciones = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="Ampliaciones ($)"
    )
    monto_devengado = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="Monto Devengado ($)"
    )
    monto_pagado = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="Monto Pagado ($)"
    )
    pagos_en_tramite = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal('0.00'),
        blank=True,
        verbose_name="Pagos en Trámite ($)"
    )

    # 5. Territorio y Beneficiarios
    barrio_principal = models.ForeignKey(
        Barrio,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tareas_principales",
        verbose_name="Barrio Principal (Absorbe 100% de la inversión)"
    )
    barrios_adicionales = models.ManyToManyField(
        Barrio,
        blank=True,
        related_name="tareas_adicionales",
        verbose_name="Barrios Adicionales Alcanzados (Sin duplicación monetaria)"
    )
    modalidad_beneficiarios = models.CharField(
        max_length=20,
        choices=MODALIDADES_BENEFICIARIOS,
        default=MODALIDAD_SIN_DATO,
        verbose_name="Modalidad de Cómputo de Beneficiarios"
    )
    viviendas_directas = models.PositiveIntegerField(
        default=0,
        blank=True,
        verbose_name="Viviendas beneficiadas directamente"
    )
    viviendas_indirectas = models.PositiveIntegerField(
        default=0,
        blank=True,
        verbose_name="Viviendas beneficiadas indirectamente"
    )
    personas_directas = models.PositiveIntegerField(
        default=0,
        blank=True,
        verbose_name="Personas beneficiadas directamente"
    )
    personas_indirectas = models.PositiveIntegerField(
        default=0,
        blank=True,
        verbose_name="Personas beneficiadas indirectamente"
    )
    cantidad_beneficiarios_input = models.PositiveIntegerField(
        default=0,
        blank=True,
        verbose_name="Cantidad Ingresada (Total)",
        help_text="Total unificado de beneficiarios directos e indirectos"
    )
    link_google_maps = models.URLField(max_length=500, blank=True, verbose_name="Ubicación en Google Maps")

    # 6. Observaciones y Control
    observaciones = models.TextField(
        blank=True,
        verbose_name="Observaciones / Justificación",
        help_text="Obligatorio documentar el motivo si el estado es BLOQUEADA"
    )
    archivado = models.BooleanField(
        default=False,
        verbose_name="Archivado (Soft Delete)",
        help_text="Las tareas archivadas no se eliminan físicamente de la base de datos"
    )

    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Fecha de Creación")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Última Actualización")

    class Meta:
        verbose_name = "Tarea de Gestión"
        verbose_name_plural = "Tareas de Gestión"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.titulo} [{self.area_principal.codigo}]"

    # ==========================================
    # CÁLCULOS FINANCIEROS Y FÓRMULAS DE NEGOCIO
    # ==========================================
    @property
    def monto_contractual_actualizado(self) -> Decimal:
        """MCA = max(0, Adjudicado + Redeterminaciones + Ampliaciones + sum(Reconducciones))"""
        adjudicado = self.monto_adjudicado or Decimal('0.00')
        redet = self.redeterminaciones or Decimal('0.00')
        ampl = self.ampliaciones or Decimal('0.00')
        total_rec = Decimal('0.00')
        if self.pk:
            total_rec = sum(
                ((r.monto_ajuste or Decimal('0.00')) for r in self.reconducciones.all()),
                Decimal('0.00'),
            )
        mca = adjudicado + redet + ampl + total_rec
        return mca if mca > Decimal('0.00') else Decimal('0.00')

    @property
    def devengado_pendiente_pago(self) -> Decimal:
        """DPP = max(0, Devengado - Pagado)"""
        devengado = self.monto_devengado or Decimal('0.00')
        pagado = self.monto_pagado or Decimal('0.00')
        pendiente = devengado - pagado
        return pendiente if pendiente > Decimal('0.00') else Decimal('0.00')

    def calcular_avance_financiero_real(self) -> Decimal:
        """(Pagado / MCA) * 100"""
        mca = self.monto_contractual_actualizado
        if mca > Decimal('0.00'):
            pagado = self.monto_pagado or Decimal('0.00')
            calc = (pagado / mca) * Decimal('100.00')
            return round(min(calc, Decimal('100.00')), 2)
        return Decimal('0.00')

    @property
    def habitantes_directos(self) -> int:
        if self.modalidad_beneficiarios == self.MODALIDAD_VIVIENDAS:
            viv = self.viviendas_directas or (self.cantidad_beneficiarios_input if not self.viviendas_indirectas else 0)
            return int(round(viv * 3.5))
        elif self.modalidad_beneficiarios == self.MODALIDAD_PERSONAS:
            pers = self.personas_directas or (self.cantidad_beneficiarios_input if not self.personas_indirectas else 0)
            return pers
        return 0

    @property
    def habitantes_indirectos(self) -> int:
        if self.modalidad_beneficiarios == self.MODALIDAD_VIVIENDAS:
            return int(round(self.viviendas_indirectas * 3.5))
        elif self.modalidad_beneficiarios == self.MODALIDAD_PERSONAS:
            return self.personas_indirectas
        return 0

    @property
    def beneficiarios_calculados(self) -> int:
        """
        Cálculo de habitantes totales alcanzados (directos + indirectos)
        """
        return self.habitantes_directos + self.habitantes_indirectos

    @property
    def esta_vencida(self) -> bool:
        """
        Una tarea está vencida si su fecha límite < hoy, no está finalizada y no está archivada.
        """
        if self.fecha_limite and self.estado != self.ESTADO_FINALIZADA and not self.archivado:
            return self.fecha_limite < date.today()
        return False

    @property
    def prioridad_orden(self) -> int:
        """
        Prioridad de ordenamiento en listados:
        0 = vencida y no finalizada
        1 = prioridad manual (prioritario_intendencia en tarea o proyecto)
        2 = resto
        """
        if self.esta_vencida:
            return 0
        es_prio_proyecto = bool(self.proyecto_id and self.proyecto.es_prioritario_intendencia)
        if self.prioritario_intendencia or es_prio_proyecto:
            return 1
        return 2

    @property
    def dias_para_vencer(self) -> int | None:
        """Días restantes para la fecha límite (negativo si está vencida)."""
        if self.fecha_limite:
            delta = self.fecha_limite - date.today()
            return delta.days
        return None

    # ==========================================
    # VALIDACIONES DE NEGOCIO
    # ==========================================
    def clean(self):
        super().clean()

        # 1. Justificación obligatoria para estado BLOQUEADA
        if self.estado == self.ESTADO_BLOQUEADA and not self.observaciones.strip():
            raise ValidationError({
                'observaciones': 'Es obligatorio documentar la justificación o impedimento en el campo "Observaciones" cuando la tarea está Bloqueada.'
            })

        # 2. Restricción financiera blindada: Pagado <= Devengado <= MCA
        from .utils import validar_regla_contable
        pagado = self.monto_pagado or Decimal('0.00')
        devengado = self.monto_devengado or Decimal('0.00')
        mca = self.monto_contractual_actualizado
        validar_regla_contable(pagado, devengado, mca, entidad="tarea")

    def save(self, *args, **kwargs):
        # Actualizar automáticamente el porcentaje financiero antes de persistir
        if self.monto_contractual_actualizado > Decimal('0.00'):
            self.porcentaje_financiero = self.calcular_avance_financiero_real()

        # Sincronizar cantidad_beneficiarios_input para compatibilidad hacia atrás
        if self.modalidad_beneficiarios == self.MODALIDAD_VIVIENDAS:
            if not self.viviendas_directas and not self.viviendas_indirectas and self.cantidad_beneficiarios_input:
                self.viviendas_directas = self.cantidad_beneficiarios_input
            else:
                self.cantidad_beneficiarios_input = (self.viviendas_directas or 0) + (self.viviendas_indirectas or 0)
        elif self.modalidad_beneficiarios == self.MODALIDAD_PERSONAS:
            if not self.personas_directas and not self.personas_indirectas and self.cantidad_beneficiarios_input:
                self.personas_directas = self.cantidad_beneficiarios_input
            else:
                self.cantidad_beneficiarios_input = (self.personas_directas or 0) + (self.personas_indirectas or 0)
        else:
            self.cantidad_beneficiarios_input = 0

        self.clean()
        super().save(*args, **kwargs)


class ReconduccionTarea(models.Model):
    """
    Reconducción presupuestaria o de alcance sobre una Tarea.
    Impacta el MCA del proyecto y el seguimiento de avance.
    """
    tarea = models.ForeignKey(
        Tarea,
        on_delete=models.CASCADE,
        related_name="reconducciones",
        verbose_name="Tarea"
    )
    motivo = models.TextField(verbose_name="Motivo de Reconducción")
    monto_ajuste = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        verbose_name="Monto de Ajuste ($)",
        help_text="Puede ser negativo o positivo según la reconducción"
    )
    fecha = models.DateField(default=date.today, verbose_name="Fecha")
    creado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reconducciones_creadas",
        verbose_name="Creado por"
    )
    creado_en = models.DateTimeField(auto_now_add=True, verbose_name="Creado el")

    class Meta:
        verbose_name = "Reconducción de Tarea"
        verbose_name_plural = "Reconducciones de Tareas"
        ordering = ['-fecha', '-creado_en']

    def __str__(self):
        return f"Reconducción ${self.monto_ajuste:,.2f} - {self.tarea.titulo}"


def ruta_archivo_seguimiento(instance, filename):
    """
    Genera la ruta de almacenamiento estructurada y normalizada:
    media/seguimiento/<nombre_tarea_normalizado>/%Y/%m/<archivo_normalizado.ext>
    Reglas de sanitización:
    - Todo a minúsculas.
    - Espacios reemplazados por guiones bajos '_'.
    - Eliminación de acentos, tildes y caracteres especiales.
    """
    import os
    import re
    import unicodedata
    from datetime import datetime

    # 1. Normalizar nombre de la tarea para la subcarpeta
    if instance.tarea and instance.tarea.titulo:
        titulo_tarea = instance.tarea.titulo
    else:
        titulo_tarea = f"tarea_{instance.tarea_id or 'general'}"

    titulo_norm = unicodedata.normalize('NFKD', str(titulo_tarea)).encode('ascii', 'ignore').decode('utf-8').lower()
    titulo_norm = re.sub(r'\s+', '_', titulo_norm)
    titulo_norm = re.sub(r'[^a-z0-9_-]', '', titulo_norm)
    titulo_norm = re.sub(r'_+', '_', titulo_norm).strip('_')
    subcarpeta_tarea = titulo_norm[:60] or f"tarea_{instance.tarea_id or 'general'}"

    # 2. Normalizar nombre del archivo
    nombre_base, extension = os.path.splitext(filename)
    extension_norm = extension.lower()

    base_norm = unicodedata.normalize('NFKD', str(nombre_base)).encode('ascii', 'ignore').decode('utf-8').lower()
    base_norm = re.sub(r'\s+', '_', base_norm)
    base_norm = re.sub(r'[^a-z0-9_.-]', '', base_norm)
    base_norm = re.sub(r'_+', '_', base_norm).strip('_')
    if not base_norm:
        base_norm = "archivo"

    ahora = datetime.now()
    anio = ahora.strftime('%Y')
    mes = ahora.strftime('%m')
    nombre_final = f"{base_norm}{extension_norm}"

    # Django antepone settings.MEDIA_ROOT automáticamente
    return f"seguimiento/{subcarpeta_tarea}/{anio}/{mes}/{nombre_final}"


class ComentarioActualizacion(models.Model):
    """
    Registro cronológico de comentarios, novedades y pedidos de respuesta para la línea de tiempo.
    """
    tarea = models.ForeignKey(
        Tarea,
        on_delete=models.CASCADE,
        related_name="comentarios",
        verbose_name="Tarea"
    )
    autor = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="comentarios_gestion",
        verbose_name="Autor del Comentario"
    )
    quien_comenta = models.CharField(
        max_length=150,
        blank=True,
        default="",
        verbose_name="Quién Comenta",
        help_text="Área, dependencia o cargo de quien emite el comentario (ej. Asesoría Técnica, Secretaría de Obras)"
    )
    mensaje = models.TextField(verbose_name="Contenido / Novedad")
    requiere_respuesta = models.BooleanField(
        default=False,
        verbose_name="Requiere Respuesta",
        help_text="Marca si esta novedad necesita atención o respuesta de otra área/autoridad"
    )
    resuelto = models.BooleanField(
        default=False,
        verbose_name="Requerimiento Resuelto"
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Fecha y Hora de Publicación")

    class Meta:
        verbose_name = "Comentario de Seguimiento"
        verbose_name_plural = "Comentarios de Seguimiento"
        ordering = ['created_at']

    def __str__(self):
        firmante = self.quien_comenta or self.autor.username
        return f"Comentario de {firmante} en {self.tarea.titulo} ({self.created_at:%d/%m/%Y %H:%M})"


class ArchivoAdjunto(models.Model):
    """
    Archivos multimedia adjuntos a una tarea o comentario (fotos, videos, PDFs con límite de 40MB).
    """
    tarea = models.ForeignKey(
        Tarea,
        on_delete=models.CASCADE,
        related_name="archivos",
        verbose_name="Tarea"
    )
    comentario = models.ForeignKey(
        ComentarioActualizacion,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="archivos",
        verbose_name="Comentario Vinculado (Opcional)"
    )
    archivo = models.FileField(
        upload_to=ruta_archivo_seguimiento,
        max_length=500,
        verbose_name="Archivo Adjunto"
    )
    nombre_original = models.CharField(max_length=255, verbose_name="Nombre Original del Archivo")
    tipo_mime = models.CharField(max_length=100, blank=True, verbose_name="Tipo MIME")
    tamano_bytes = models.PositiveIntegerField(default=0, verbose_name="Tamaño en Bytes")
    subido_el = models.DateTimeField(auto_now_add=True, verbose_name="Fecha de Subida")

    class Meta:
        verbose_name = "Archivo Adjunto"
        verbose_name_plural = "Archivos Adjuntos"
        ordering = ['-subido_el']

    def __str__(self):
        return f"{self.nombre_original} ({self.tamano_megabytes:.1f} MB)"

    @property
    def tamano_megabytes(self) -> float:
        return self.tamano_bytes / (1024 * 1024) if self.tamano_bytes else 0.0

    def clean(self):
        super().clean()
        # Validación de 40MB = 41943040 bytes
        LIMITE_40MB = 40 * 1024 * 1024
        if self.archivo and hasattr(self.archivo, 'size') and self.archivo.size > LIMITE_40MB:
            raise ValidationError(
                f"El archivo supera el tamaño máximo permitido de 40MB ({self.archivo.size / (1024*1024):.1f} MB)."
            )


class AuditLog(models.Model):
    """
    Registro inmutable de trazabilidad y auditoría de cambios para cumplimiento normativo.
    """
    ACCION_CREACION = 'CREACION'
    ACCION_MODIFICACION = 'MODIFICACION'
    ACCION_ARCHIVADO = 'ARCHIVADO'
    ACCION_DESARCHIVADO = 'DESARCHIVADO'
    ACCION_VALIDACION = 'VALIDACION'
    ACCION_RECHAZO = 'RECHAZO'

    ACCIONES_CHOICES = [
        (ACCION_CREACION, 'Creación'),
        (ACCION_MODIFICACION, 'Modificación'),
        (ACCION_ARCHIVADO, 'Archivado'),
        (ACCION_DESARCHIVADO, 'Desarchivado'),
        (ACCION_VALIDACION, 'Validación / Aprobación'),
        (ACCION_RECHAZO, 'Rechazo de Validación'),
    ]

    ENTIDAD_TAREA = 'tarea'
    ENTIDAD_PROYECTO = 'proyecto'
    ENTIDAD_AMPLIACION = 'ampliacion'
    ENTIDAD_RECONDUCCION = 'reconduccion'
    ENTIDAD_EVENTO = 'evento'

    ENTIDADES_CHOICES = [
        (ENTIDAD_TAREA, 'Tarea'),
        (ENTIDAD_PROYECTO, 'Proyecto'),
        (ENTIDAD_AMPLIACION, 'Ampliación de Proyecto'),
        (ENTIDAD_RECONDUCCION, 'Reconducción de Tarea'),
        (ENTIDAD_EVENTO, 'Evento de Agenda'),
    ]

    entidad = models.CharField(
        max_length=20,
        choices=ENTIDADES_CHOICES,
        default=ENTIDAD_TAREA,
        verbose_name="Entidad Auditada"
    )
    entidad_id = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="ID de Entidad"
    )
    tarea = models.ForeignKey(
        Tarea,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="auditorias",
        verbose_name="Tarea Afectada"
    )
    usuario = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="auditorias_registradas",
        verbose_name="Usuario Responsable"
    )
    accion = models.CharField(max_length=50, choices=ACCIONES_CHOICES, verbose_name="Acción Realizada")
    campo_modificado = models.CharField(max_length=100, blank=True, verbose_name="Campo Modificado")
    valor_anterior = models.TextField(null=True, blank=True, verbose_name="Valor Anterior")
    valor_nuevo = models.TextField(null=True, blank=True, verbose_name="Valor Nuevo")
    timestamp = models.DateTimeField(auto_now_add=True, verbose_name="Fecha y Hora")

    class Meta:
        verbose_name = "Registro de Auditoría"
        verbose_name_plural = "Registros de Auditoría"
        ordering = ['-timestamp']

    def save(self, *args, **kwargs):
        if self.tarea_id and not self.entidad_id:
            self.entidad = self.ENTIDAD_TAREA
            self.entidad_id = self.tarea_id
        super().save(*args, **kwargs)

    def __str__(self):
        usuario_str = self.usuario.username if self.usuario else "Sistema"
        ref_id = self.entidad_id or self.tarea_id or '-'
        return f"[{self.timestamp:%d/%m/%Y %H:%M:%S}] {usuario_str} - {self.get_accion_display()} en {self.entidad} #{ref_id}"


class EventoAgenda(models.Model):
    """
    Evento institucional en la Agenda de Gestión Municipal, vinculado a un Proyecto.
    Administrado exclusivamente por Asesoría Técnica y DEV.
    """
    class Estado(models.TextChoices):
        PROGRAMADO = 'PROGRAMADO', 'Programado'
        REALIZADO = 'REALIZADO', 'Realizado'
        CANCELADO = 'CANCELADO', 'Cancelado'
        REPROGRAMADO = 'REPROGRAMADO', 'Reprogramado'

    proyecto = models.ForeignKey(
        Proyecto,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="eventos_agenda",
        verbose_name="Proyecto Vinculado"
    )
    titulo = models.CharField(max_length=255, verbose_name="Título del Evento")
    descripcion = models.TextField(blank=True, verbose_name="Descripción / Temario")
    fecha_inicio = models.DateTimeField(verbose_name="Fecha y Hora de Inicio")
    fecha_fin = models.DateTimeField(verbose_name="Fecha y Hora de Fin")
    ubicacion = models.CharField(max_length=255, blank=True, verbose_name="Ubicación / Lugar")
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.PROGRAMADO,
        verbose_name="Estado"
    )
    requiere_intendente = models.BooleanField(
        default=False,
        verbose_name="Requiere presencia del Intendente"
    )
    requiere_secretarios = models.ManyToManyField(
        User,
        blank=True,
        related_name="eventos_secretarios",
        verbose_name="Secretarios Requeridos"
    )
    requiere_directores = models.ManyToManyField(
        User,
        blank=True,
        related_name="eventos_directores",
        verbose_name="Directores Requeridos"
    )
    creado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos_creados",
        verbose_name="Creado por"
    )
    creado_en = models.DateTimeField(auto_now_add=True, verbose_name="Creado el")
    actualizado_en = models.DateTimeField(auto_now=True, verbose_name="Actualizado el")

    class Meta:
        verbose_name = "Evento de Agenda"
        verbose_name_plural = "Eventos de Agenda"
        ordering = ['fecha_inicio']

    def clean(self):
        super().clean()
        if self.fecha_inicio and self.fecha_fin and self.fecha_fin <= self.fecha_inicio:
            raise ValidationError({
                'fecha_fin': 'La fecha y hora de fin debe ser posterior a la fecha y hora de inicio.'
            })

    @property
    def participantes(self):
        """
        Consolida todos los participantes requeridos (Intendente + Secretarios + Directores).
        """
        lista = []
        if self.requiere_intendente:
            lista.append({'tipo': 'INTENDENTE', 'nombre': 'Intendente Municipal'})
        if self.pk:
            for u in self.requiere_secretarios.all():
                lista.append({'tipo': 'SECRETARIA', 'id': u.pk, 'nombre': u.get_full_name() or u.username})
            for u in self.requiere_directores.all():
                lista.append({'tipo': 'DIRECCION', 'id': u.pk, 'nombre': u.get_full_name() or u.username})
        return lista

    def __str__(self):
        return f"{self.titulo} ({self.fecha_inicio:%d/%m/%Y %H:%M})"


class Notificacion(models.Model):
    """
    Notificación dirigida a un usuario específico del sistema
    (Intendente, Asesoría, Secretaría, Dirección, Subdirección).
    """
    class Tipo(models.TextChoices):
        PROYECTO_PLANIFICADO = 'PROYECTO_PLANIFICADO', 'Proyecto Planificado'
        TAREA_PENDIENTE = 'TAREA_PENDIENTE', 'Tarea Asignada / Pendiente'
        PARA_VALIDAR = 'PARA_VALIDAR', 'Solicitud de Validación'
        VALIDACION_APROBADA = 'VALIDACION_APROBADA', 'Validación Aprobada'
        VALIDACION_RECHAZADA = 'VALIDACION_RECHAZADA', 'Validación Rechazada'
        SEGUIMIENTO = 'SEGUIMIENTO', 'Actualización / Requerimiento'
        AGENDA = 'AGENDA', 'Convocatoria de Agenda'
        CHAT_PROYECTO = 'CHAT_PROYECTO', 'Chat Interno de Proyecto'

    usuario = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="notificaciones",
        verbose_name="Receptor"
    )
    tipo = models.CharField(
        max_length=30,
        choices=Tipo.choices,
        default=Tipo.SEGUIMIENTO,
        verbose_name="Tipo"
    )
    titulo = models.CharField(max_length=200, verbose_name="Título")
    mensaje = models.TextField(verbose_name="Detalle")
    url_destino = models.CharField(max_length=255, blank=True, verbose_name="Enlace de destino")
    leida = models.BooleanField(default=False, verbose_name="Leída")
    archivada = models.BooleanField(default=False, verbose_name="Archivada")
    creada_en = models.DateTimeField(auto_now_add=True, verbose_name="Fecha y hora")

    class Meta:
        verbose_name = "Notificación"
        verbose_name_plural = "Notificaciones"
        ordering = ['leida', '-creada_en']

    def __str__(self):
        estado = "Leída" if self.leida else "Nueva"
        return f"[{estado}] {self.usuario.username}: {self.titulo}"


def ruta_archivo_chat_proyecto(instance, filename):
    """
    Genera la ruta estructurada para archivos del chat interno:
    media/chat_proyectos/proyecto_<id>_<nombre_normalizado>/%Y/%m/<archivo_normalizado.ext>
    """
    import os
    import re
    import unicodedata
    from datetime import datetime

    proy = instance.mensaje.proyecto if instance.mensaje_id else None
    nombre_proy = proy.nombre if proy and proy.nombre else f"proyecto_{proy.pk if proy else 'general'}"

    def _norm(txt):
        s = unicodedata.normalize('NFKD', str(txt)).encode('ascii', 'ignore').decode('utf-8').lower()
        s = re.sub(r'\s+', '_', s)
        s = re.sub(r'[^a-z0-9_-]', '', s)
        return re.sub(r'_+', '_', s).strip('_')

    subcarpeta = _norm(nombre_proy)[:50] or 'general'
    proy_id = proy.pk if proy else '0'
    base, ext = os.path.splitext(filename or 'archivo')
    archivo_norm = (_norm(base)[:80] or 'archivo') + ext.lower()
    hoy = datetime.now()
    return f"chat_proyectos/proyecto_{proy_id}_{subcarpeta}/{hoy:%Y}/{hoy:%m}/{archivo_norm}"


class MensajeProyecto(models.Model):
    """Mensaje inmutable del chat interno de un Proyecto (integrantes e invitados)."""
    proyecto = models.ForeignKey(
        Proyecto,
        on_delete=models.CASCADE,
        related_name="mensajes_chat",
        verbose_name="Proyecto"
    )
    autor = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="mensajes_chat_proyecto",
        verbose_name="Autor"
    )
    contenido = models.TextField(blank=True, verbose_name="Mensaje")
    creado_en = models.DateTimeField(auto_now_add=True, verbose_name="Fecha y Hora")

    class Meta:
        verbose_name = "Mensaje de Chat del Proyecto"
        verbose_name_plural = "Mensajes de Chat del Proyecto"
        ordering = ['creado_en', 'id']

    def __str__(self):
        return f"Chat #{self.proyecto_id} - {self.autor.username} ({self.creado_en:%d/%m/%Y %H:%M})"


class ArchivoChatProyecto(models.Model):
    """Archivo multimedia o documento adjunto a un mensaje del chat del proyecto."""
    mensaje = models.ForeignKey(
        MensajeProyecto,
        on_delete=models.CASCADE,
        related_name="archivos",
        verbose_name="Mensaje"
    )
    archivo = models.FileField(
        upload_to=ruta_archivo_chat_proyecto,
        max_length=500,
        verbose_name="Archivo Adjunto"
    )
    nombre_original = models.CharField(max_length=255, verbose_name="Nombre Original")
    tipo_mime = models.CharField(max_length=100, blank=True, verbose_name="Tipo MIME")
    tamano_bytes = models.PositiveIntegerField(default=0, verbose_name="Tamaño en Bytes")
    subido_el = models.DateTimeField(auto_now_add=True, verbose_name="Fecha de Subida")

    class Meta:
        verbose_name = "Archivo de Chat"
        verbose_name_plural = "Archivos de Chat"
        ordering = ['subido_el']

    @property
    def tamano_megabytes(self):
        return round(self.tamano_bytes / (1024 * 1024), 2)

    def clean(self):
        super().clean()
        if self.archivo and self.archivo.size > 40 * 1024 * 1024:
            raise ValidationError({'archivo': 'El archivo excede el límite permitido de 40 MB.'})

    def __str__(self):
        return self.nombre_original


class LecturaChatProyecto(models.Model):
    """Registro liviano de última lectura de chat por usuario y proyecto."""
    proyecto = models.ForeignKey(
        Proyecto,
        on_delete=models.CASCADE,
        related_name="lecturas_chat",
        verbose_name="Proyecto",
    )
    usuario = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="lecturas_chat_proyecto",
        verbose_name="Usuario",
    )
    ultimo_mensaje_id = models.PositiveIntegerField(default=0, verbose_name="Último Mensaje Leído ID")
    actualizado_en = models.DateTimeField(auto_now=True, verbose_name="Última Lectura")

    class Meta:
        verbose_name = "Lectura de Chat de Proyecto"
        verbose_name_plural = "Lecturas de Chat de Proyecto"
        unique_together = ('proyecto', 'usuario')

    def __str__(self):
        return f"Lectura Chat #{self.proyecto_id} - {self.usuario.username} (msg {self.ultimo_mensaje_id})"

