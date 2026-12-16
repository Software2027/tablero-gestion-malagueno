"""Tests unitarios de AuditLog inmutable para Tarea, Proyecto, Ampliación, Reconducción y EventoAgenda."""

from datetime import date, timedelta
from decimal import Decimal
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from gestion.models import (
    Area, Eje, Proyecto, Tarea, AmpliacionProyecto, ReconduccionTarea, EventoAgenda, AuditLog
)


class AuditLogIntegridadTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('aud.dev', 'a@m.ar', 'Password123!')
        self.area = Area.objects.create(codigo='AUD_OBR', nombre='Obras Aud', responsable_nombre='Ing')
        self.eje = Eje.objects.create(nombre='Eje Aud')

    def test_todas_las_entidades_criticas_generan_auditlog(self):
        proy = Proyecto.objects.create(
            eje=self.eje, nombre='Proy Aud', secretaria_responsable=self.area,
            monto_base=Decimal('100000.00'), creado_por=self.user
        )
        proy._current_user = self.user
        proy.estado = Proyecto.Estado.EN_EJECUCION
        proy.save()

        tarea = Tarea.objects.create(
            proyecto=proy, titulo='Tarea Aud', area_principal=self.area, estado=Tarea.ESTADO_PENDIENTE
        )
        tarea._current_user = self.user
        tarea.estado = Tarea.ESTADO_EN_EJECUCION
        tarea.save()

        AmpliacionProyecto.objects.create(
            proyecto=proy, descripcion='Amp Aud', monto=Decimal('10000.00'), creado_por=self.user
        )
        ReconduccionTarea.objects.create(
            tarea=tarea, motivo='Rec Aud', monto_ajuste=Decimal('-5000.00'), creado_por=self.user
        )
        ahora = timezone.now()
        EventoAgenda.objects.create(
            proyecto=proy, titulo='Ev Aud', fecha_inicio=ahora, fecha_fin=ahora + timedelta(hours=1),
            creado_por=self.user
        )

        self.assertTrue(AuditLog.objects.filter(entidad=AuditLog.ENTIDAD_PROYECTO, entidad_id=proy.pk, campo_modificado='estado').exists())
        self.assertTrue(AuditLog.objects.filter(entidad=AuditLog.ENTIDAD_TAREA, entidad_id=tarea.pk, campo_modificado='estado').exists())
        self.assertTrue(AuditLog.objects.filter(entidad=AuditLog.ENTIDAD_AMPLIACION).exists())
        self.assertTrue(AuditLog.objects.filter(entidad=AuditLog.ENTIDAD_RECONDUCCION).exists())
        self.assertTrue(AuditLog.objects.filter(entidad=AuditLog.ENTIDAD_EVENTO).exists())
