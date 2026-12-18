"""
Señales de Django para auditoría automática y trazabilidad (AuditLog).
Captura modificaciones de campos críticos en el ciclo de vida de cada Tarea.
"""

from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver
from .models import Tarea, Proyecto, AmpliacionProyecto, ReconduccionTarea, EventoAgenda, Eje, AuditLog


# Campos sensibles a auditar en la Tarea
CAMPOS_AUDITABLES = [
    'estado',
    'prioridad',
    'prioritario_intendencia',
    'porcentaje_general',
    'porcentaje_fisico',
    'porcentaje_financiero',
    'presupuesto_oficial',
    'monto_adjudicado',
    'redeterminaciones',
    'ampliaciones',
    'monto_devengado',
    'monto_pagado',
    'pagos_en_tramite',
    'fecha_limite',
    'responsable_operativo',
    'barrio_principal',
    'observaciones',
    'archivado',
]


@receiver(pre_save, sender=Tarea)
def capturar_cambios_tarea(sender, instance, **kwargs):
    """
    Compara el estado previo del registro en la base de datos con los nuevos valores.
    Guarda los cambios detectados en una propiedad temporal `_cambios_auditoria`.
    """
    if not instance.pk:
        # Tarea nueva
        instance._cambios_auditoria = [{'accion': AuditLog.ACCION_CREACION, 'campo': 'id', 'anterior': None, 'nuevo': instance.titulo}]
        return

    try:
        instancia_anterior = Tarea.objects.get(pk=instance.pk)
    except Tarea.DoesNotExist:
        return

    cambios = []
    usuario = getattr(instance, '_current_user', None)

    for campo in CAMPOS_AUDITABLES:
        valor_antiguo = getattr(instancia_anterior, campo)
        valor_nuevo = getattr(instance, campo)

        # Si el campo es ForeignKey
        if hasattr(valor_antiguo, 'pk') or hasattr(valor_nuevo, 'pk'):
            valor_antiguo_str = str(valor_antiguo) if valor_antiguo else ''
            valor_nuevo_str = str(valor_nuevo) if valor_nuevo else ''
            ha_cambiado = (valor_antiguo_str != valor_nuevo_str)
        else:
            ha_cambiado = (valor_antiguo != valor_nuevo)
            valor_antiguo_str = str(valor_antiguo) if valor_antiguo is not None else ''
            valor_nuevo_str = str(valor_nuevo) if valor_nuevo is not None else ''

        if ha_cambiado:
            accion = AuditLog.ACCION_MODIFICACION
            if campo == 'archivado' and valor_nuevo is True:
                accion = AuditLog.ACCION_ARCHIVADO
            elif campo == 'archivado' and valor_nuevo is False:
                accion = AuditLog.ACCION_DESARCHIVADO
            elif campo == 'estado' and valor_nuevo == Tarea.ESTADO_FINALIZADA:
                accion = AuditLog.ACCION_VALIDACION

            cambios.append({
                'accion': accion,
                'campo': campo,
                'anterior': valor_antiguo_str,
                'nuevo': valor_nuevo_str,
                'usuario': usuario,
            })

    instance._cambios_auditoria = cambios


@receiver(post_save, sender=Tarea)
def registrar_audit_logs(sender, instance, created, **kwargs):
    """
    Persiste en la tabla inmutable AuditLog los cambios detectados en pre_save.
    """
    cambios = getattr(instance, '_cambios_auditoria', [])
    usuario = getattr(instance, '_current_user', None)

    for c in cambios:
        AuditLog.objects.create(
            entidad=AuditLog.ENTIDAD_TAREA,
            entidad_id=instance.pk,
            tarea=instance,
            usuario=c.get('usuario') or usuario,
            accion=c['accion'],
            campo_modificado=c['campo'],
            valor_anterior=c['anterior'],
            valor_nuevo=c['nuevo']
        )

    # Limpiar lista de cambios de la instancia
    instance._cambios_auditoria = []


@receiver(pre_save, sender=Proyecto)
def capturar_cambios_proyecto(sender, instance, **kwargs):
    """Detecta cambios de estado y prioridad en Proyecto antes de guardar."""
    if not instance.pk:
        instance._proyecto_cambios = [{
            'accion': AuditLog.ACCION_CREACION,
            'campo': 'id',
            'anterior': None,
            'nuevo': f"{instance.nombre} ({instance.estado})",
        }]
        return

    try:
        anterior = Proyecto.objects.get(pk=instance.pk)
    except Proyecto.DoesNotExist:
        instance._proyecto_cambios = []
        return

    cambios = []
    if anterior.estado != instance.estado:
        accion = AuditLog.ACCION_VALIDACION if instance.estado == Proyecto.Estado.FINALIZADO else AuditLog.ACCION_MODIFICACION
        cambios.append({
            'accion': accion,
            'campo': 'estado',
            'anterior': anterior.estado,
            'nuevo': instance.estado,
        })
    if anterior.es_prioritario_intendencia != instance.es_prioritario_intendencia:
        cambios.append({
            'accion': AuditLog.ACCION_MODIFICACION,
            'campo': 'es_prioritario_intendencia',
            'anterior': str(anterior.es_prioritario_intendencia),
            'nuevo': str(instance.es_prioritario_intendencia),
        })
    if anterior.monto_base != instance.monto_base:
        cambios.append({
            'accion': AuditLog.ACCION_MODIFICACION,
            'campo': 'monto_base',
            'anterior': str(anterior.monto_base),
            'nuevo': str(instance.monto_base),
        })
    instance._proyecto_cambios = cambios


@receiver(post_save, sender=Proyecto)
def auditar_proyecto(sender, instance, created, **kwargs):
    """Registra en AuditLog la creación o cambios de estado/prioridad/monto de un Proyecto."""
    cambios = getattr(instance, '_proyecto_cambios', [])
    usuario = getattr(instance, '_current_user', None) or instance.creado_por
    for c in cambios:
        AuditLog.objects.create(
            entidad=AuditLog.ENTIDAD_PROYECTO,
            entidad_id=instance.pk,
            tarea=None,
            usuario=usuario,
            accion=c['accion'],
            campo_modificado=c['campo'],
            valor_anterior=c['anterior'],
            valor_nuevo=c['nuevo']
        )
    instance._proyecto_cambios = []


@receiver(post_save, sender=AmpliacionProyecto)
def auditar_ampliacion_proyecto(sender, instance, created, **kwargs):
    """Registra en AuditLog cada AmpliacionProyecto creada o modificada."""
    accion = AuditLog.ACCION_CREACION if created else AuditLog.ACCION_MODIFICACION
    AuditLog.objects.create(
        entidad=AuditLog.ENTIDAD_AMPLIACION,
        entidad_id=instance.pk,
        tarea=None,
        usuario=instance.creado_por,
        accion=accion,
        campo_modificado='monto',
        valor_anterior=None,
        valor_nuevo=f"Proyecto #{instance.proyecto_id}: ${instance.monto:,.2f} - {instance.descripcion[:120]}"
    )


@receiver(post_save, sender=ReconduccionTarea)
def auditar_reconduccion_tarea(sender, instance, created, **kwargs):
    """Registra en AuditLog cada ReconduccionTarea creada o modificada."""
    accion = AuditLog.ACCION_CREACION if created else AuditLog.ACCION_MODIFICACION
    AuditLog.objects.create(
        entidad=AuditLog.ENTIDAD_RECONDUCCION,
        entidad_id=instance.pk,
        tarea=instance.tarea,
        usuario=instance.creado_por,
        accion=accion,
        campo_modificado='monto_ajuste',
        valor_anterior=None,
        valor_nuevo=f"Tarea #{instance.tarea_id}: ${instance.monto_ajuste:,.2f} - {instance.motivo[:120]}"
    )


@receiver(pre_save, sender=EventoAgenda)
def capturar_cambios_evento(sender, instance, **kwargs):
    """Captura cambios de estado y fechas en EventoAgenda."""
    if not instance.pk:
        instance._evento_cambios = [{
            'accion': AuditLog.ACCION_CREACION,
            'campo': 'id',
            'anterior': None,
            'nuevo': f"{instance.titulo} ({instance.estado})",
        }]
        return
    try:
        anterior = EventoAgenda.objects.get(pk=instance.pk)
    except EventoAgenda.DoesNotExist:
        instance._evento_cambios = []
        return

    cambios = []
    if anterior.estado != instance.estado:
        cambios.append({
            'accion': AuditLog.ACCION_MODIFICACION,
            'campo': 'estado',
            'anterior': anterior.estado,
            'nuevo': instance.estado,
        })
    if anterior.fecha_inicio != instance.fecha_inicio or anterior.fecha_fin != instance.fecha_fin:
        cambios.append({
            'accion': AuditLog.ACCION_MODIFICACION,
            'campo': 'fechas',
            'anterior': f"{anterior.fecha_inicio} -> {anterior.fecha_fin}",
            'nuevo': f"{instance.fecha_inicio} -> {instance.fecha_fin}",
        })
    instance._evento_cambios = cambios


@receiver(post_save, sender=EventoAgenda)
def auditar_evento_agenda(sender, instance, created, **kwargs):
    """Registra en AuditLog los cambios de EventoAgenda con entidad='evento'."""
    cambios = getattr(instance, '_evento_cambios', [])
    usuario = getattr(instance, '_current_user', None) or instance.creado_por
    for c in cambios:
        AuditLog.objects.create(
            entidad=AuditLog.ENTIDAD_EVENTO,
            entidad_id=instance.pk,
            tarea=None,
            usuario=usuario,
            accion=c['accion'],
            campo_modificado=c['campo'],
            valor_anterior=c['anterior'],
            valor_nuevo=c['nuevo']
        )
    instance._evento_cambios = []


@receiver(pre_save, sender=Eje)
def capturar_cambios_eje(sender, instance, **kwargs):
    """Captura cambios de nombre, tipo o estado activo en Eje."""
    if not instance.pk:
        instance._eje_cambios = [{
            'accion': AuditLog.ACCION_CREACION,
            'campo': 'nombre',
            'anterior': None,
            'nuevo': f"{instance.nombre} ({instance.get_tipo_display()})",
        }]
        return
    try:
        anterior = Eje.objects.get(pk=instance.pk)
    except Eje.DoesNotExist:
        instance._eje_cambios = []
        return
    cambios = []
    if anterior.nombre != instance.nombre:
        cambios.append({'accion': AuditLog.ACCION_MODIFICACION, 'campo': 'nombre', 'anterior': anterior.nombre, 'nuevo': instance.nombre})
    if anterior.tipo != instance.tipo:
        cambios.append({'accion': AuditLog.ACCION_MODIFICACION, 'campo': 'tipo', 'anterior': anterior.get_tipo_display(), 'nuevo': instance.get_tipo_display()})
    if anterior.activo != instance.activo:
        cambios.append({
            'accion': AuditLog.ACCION_MODIFICACION,
            'campo': 'activo',
            'anterior': 'Activo' if anterior.activo else 'Inactivo',
            'nuevo': 'Activo' if instance.activo else 'Inactivo',
        })
    instance._eje_cambios = cambios


@receiver(post_save, sender=Eje)
def auditar_eje(sender, instance, created, **kwargs):
    """Registra en AuditLog los cambios de Eje con entidad='eje'."""
    cambios = getattr(instance, '_eje_cambios', [])
    usuario = getattr(instance, '_current_user', None)
    for c in cambios:
        AuditLog.objects.create(
            entidad='eje',
            entidad_id=instance.pk,
            tarea=None,
            usuario=usuario,
            accion=c['accion'],
            campo_modificado=c['campo'],
            valor_anterior=c['anterior'],
            valor_nuevo=c['nuevo'],
        )
    instance._eje_cambios = []

