"""Tests unitarios de prioridad manual (es_prioritario_intendencia) y automática por vencimiento."""

from datetime import date, timedelta
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from gestion.models import Area, Eje, Proyecto, Tarea, PerfilUsuario


class PrioridadYValidacionTestCase(TestCase):
    def setUp(self):
        self.area = Area.objects.create(codigo='PR_OBR', nombre='Obras PR', responsable_nombre='Ing')
        self.eje = Eje.objects.create(nombre='Eje PR')
        self.u_sec = User.objects.create_user(username='pr.sec', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_sec, rol=PerfilUsuario.Rol.SECRETARIA, secretaria=self.area)
        self.u_ase = User.objects.create_user(username='pr.ase', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_ase, rol=PerfilUsuario.Rol.ASESORIA)

    def test_proyecto_prioritario_flujo_secretaria_a_asesoria(self):
        proy = Proyecto.objects.create(
            eje=self.eje, nombre='Proy Prioritario', secretaria_responsable=self.area,
            es_prioritario_intendencia=True, estado=Proyecto.Estado.EN_EJECUCION,
            fecha_programada=date.today() + timedelta(days=5)
        )
        # SECRETARIA no puede finalizarlo directamente (403)
        self.client.force_login(self.u_sec)
        resp_forb = self.client.post(reverse('gestion:proyecto_accion', kwargs={'pk': proy.pk}), {'accion': 'finalizar'})
        self.assertEqual(resp_forb.status_code, 403)

        # SECRETARIA lo envía a PARA_VALIDAR (requiere 100% de avance)
        Tarea.objects.create(
            proyecto=proy, titulo='Tarea 100%', area_principal=self.area,
            porcentaje_general=100, estado=Tarea.ESTADO_EN_EJECUCION
        )
        proy.limpiar_cache_financiero()
        self.client.post(reverse('gestion:proyecto_accion', kwargs={'pk': proy.pk}), {'accion': 'enviar_validar'})
        proy.refresh_from_db()
        self.assertEqual(proy.estado, Proyecto.Estado.PARA_VALIDAR)

        # ASESORIA valida y finaliza
        self.client.force_login(self.u_ase)
        self.client.post(reverse('gestion:proyecto_accion', kwargs={'pk': proy.pk}), {'accion': 'validar_aprobar'})
        proy.refresh_from_db()
        self.assertEqual(proy.estado, Proyecto.Estado.FINALIZADO)

    def test_prioridad_orden_vencida_primero(self):
        proy_ok = Proyecto.objects.create(
            eje=self.eje, nombre='Proy Al Día', secretaria_responsable=self.area,
            es_prioritario_intendencia=True, fecha_programada=date.today() + timedelta(days=10)
        )
        t_vencida = Tarea.objects.create(
            proyecto=proy_ok, titulo='Vencida', area_principal=self.area,
            fecha_limite=date.today() - timedelta(days=1), estado=Tarea.ESTADO_EN_EJECUCION
        )
        t_prio = Tarea.objects.create(
            proyecto=proy_ok, titulo='Prioritaria', area_principal=self.area,
            fecha_limite=date.today() + timedelta(days=5), estado=Tarea.ESTADO_EN_EJECUCION
        )
        self.assertEqual(t_vencida.prioridad_orden, 0)
        self.assertEqual(t_prio.prioridad_orden, 1)
