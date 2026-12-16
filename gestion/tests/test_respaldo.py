"""
Tests unitarios de Reportes actualizados (5 secciones PDF, filtros Eje/Proyecto)
y Respaldo JSON round-trip + compatibilidad hacia atrás (FASE 7).
"""

import json
from datetime import date, timedelta
from decimal import Decimal
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from gestion.models import (
    Area, Direccion, Barrio, Eje, Proyecto, Tarea,
    AmpliacionProyecto, ReconduccionTarea, EventoAgenda, PerfilUsuario
)


class RespaldoYReportesTestCase(TestCase):
    def setUp(self):
        self.area = Area.objects.create(codigo='RES_OBR', nombre='Obras Respaldo', responsable_nombre='Ing. R')
        self.direccion = Direccion.objects.create(area=self.area, nombre='Dirección Obras Viales')
        self.barrio = Barrio.objects.create(nombre='Barrio Norte Respaldo', cantidad_viviendas=80)
        self.eje = Eje.objects.create(nombre='Eje Respaldo Test', descripcion='Infraestructura')

        self.proyecto = Proyecto.objects.create(
            eje=self.eje, nombre='Pavimento Respaldo', secretaria_responsable=self.area,
            fecha_programada=date.today() + timedelta(days=10),
            es_prioritario_intendencia=True, monto_base=Decimal('500000.00')
        )
        self.tarea = Tarea.objects.create(
            proyecto=self.proyecto, titulo='Cordón Cuneta Respaldo', area_principal=self.area,
            direccion=self.direccion, barrio_principal=self.barrio,
            estado=Tarea.ESTADO_BLOQUEADA, observaciones='Lluvia',
            monto_adjudicado=Decimal('200000.00'), fecha_limite=date.today() - timedelta(days=1)
        )
        AmpliacionProyecto.objects.create(
            proyecto=self.proyecto, descripcion='Amp Respaldo', monto=Decimal('50000.00'), fecha=date.today()
        )
        ReconduccionTarea.objects.create(
            tarea=self.tarea, motivo='Rec Respaldo', monto_ajuste=Decimal('-10000.00'), fecha=date.today()
        )
        ahora = timezone.now()
        EventoAgenda.objects.create(
            proyecto=self.proyecto, titulo='Evento Respaldo',
            fecha_inicio=ahora, fecha_fin=ahora + timedelta(hours=1)
        )

        self.u_ase = User.objects.create_user(username='res.ase', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_ase, rol=PerfilUsuario.Rol.ASESORIA)

        self.u_sec = User.objects.create_user(username='res.sec', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_sec, rol=PerfilUsuario.Rol.SECRETARIA, secretaria=self.area)

        self.u_dir = User.objects.create_user(username='res.dir', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_dir, rol=PerfilUsuario.Rol.DIRECCION, secretaria=self.area, direccion=self.direccion)

        self.u_pub = User.objects.create_user(username='res.pub', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_pub, rol=PerfilUsuario.Rol.PUBLICO)

    def test_permisos_respaldo_y_reportes_5_secciones(self):
        """Solo ASESORIA/INTENDENCIA/DEV acceden a respaldo; reportes muestran 5 secciones y filtros."""
        for u in (self.u_sec, self.u_dir, self.u_pub):
            self.client.force_login(u)
            self.assertEqual(self.client.get(reverse('datos_respaldo')).status_code, 403)

        self.client.force_login(self.u_ase)
        self.assertEqual(self.client.get(reverse('datos_respaldo')).status_code, 200)

        resp_rep = self.client.get(reverse('reportes'), {'eje': self.eje.pk, 'proyecto': self.proyecto.pk})
        self.assertEqual(resp_rep.status_code, 200)
        self.assertContains(resp_rep, 'Comparativa Eje vs Eje')
        self.assertContains(resp_rep, 'Eje Respaldo Test')

        resp_pdf = self.client.get(reverse('reportes_imprimible'))
        self.assertEqual(resp_pdf.status_code, 200)
        self.assertContains(resp_pdf, '1. Resumen ejecutivo')
        self.assertContains(resp_pdf, '2. Estado por Eje')
        self.assertContains(resp_pdf, '3. Proyectos prioritarios para Intendencia')
        self.assertContains(resp_pdf, '4. Matriz de inversión por Barrio')
        self.assertContains(resp_pdf, '5. Anexo de tareas vencidas y bloqueadas')

    def test_round_trip_respaldo_json_y_compatibilidad_vieja(self):
        """Exporta JSON completo, vacía modelos nuevos, reimporta y verifica integridad; prueba formato viejo."""
        self.client.force_login(self.u_ase)

        # 1. Exportar JSON
        resp_exp = self.client.post(reverse('datos_respaldo'), {'accion': 'exportar_completo'})
        self.assertEqual(resp_exp.status_code, 200)
        payload = json.loads(resp_exp.content.decode('utf-8'))

        for clave in ('ejes', 'proyectos', 'tareas', 'ampliaciones', 'reconducciones', 'eventos_agenda'):
            self.assertIn(clave, payload)
            self.assertGreaterEqual(len(payload[clave]), 1)

        # 2. Borrar registros para simular restauración
        EventoAgenda.objects.all().delete()
        ReconduccionTarea.objects.all().delete()
        AmpliacionProyecto.objects.all().delete()
        Tarea.objects.all().delete()
        Proyecto.objects.all().delete()
        Eje.objects.all().delete()

        # 3. Reimportar JSON
        archivo = SimpleUploadedFile(
            'respaldo_test.json',
            resp_exp.content,
            content_type='application/json'
        )
        resp_imp = self.client.post(
            reverse('datos_respaldo'),
            {'accion': 'importar_respaldo', 'archivo_respaldo': archivo},
            follow=True
        )
        self.assertEqual(resp_imp.status_code, 200)
        self.assertEqual(Eje.objects.count(), 1)
        self.assertEqual(Proyecto.objects.count(), 1)
        self.assertEqual(Tarea.objects.count(), 1)
        self.assertEqual(AmpliacionProyecto.objects.count(), 1)
        self.assertEqual(ReconduccionTarea.objects.count(), 1)
        self.assertEqual(EventoAgenda.objects.count(), 1)

        # 4. Compatibilidad con respaldo viejo (solo areas y barrios)
        viejo_json = json.dumps({
            'areas': [{'codigo': 'VIEJA', 'nombre': 'Secretaría Antigua'}],
            'barrios': [{'nombre': 'Barrio Antiguo', 'cantidad_viviendas': 10}],
        }).encode('utf-8')
        archivo_viejo = SimpleUploadedFile('viejo.json', viejo_json, content_type='application/json')
        resp_viejo = self.client.post(
            reverse('datos_respaldo'),
            {'accion': 'importar_respaldo', 'archivo_respaldo': archivo_viejo},
            follow=True
        )
        self.assertEqual(resp_viejo.status_code, 200)
        self.assertTrue(Area.objects.filter(codigo='VIEJA').exists())
        self.assertContains(resp_viejo, 'formato anterior')
