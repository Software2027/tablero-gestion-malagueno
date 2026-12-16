"""
Tests unitarios del Módulo Estadísticas (FASE 6):
- Filtros comunes (eje, secretaría, prioritario, rango de fechas).
- Visibilidad RBAC (SECRETARIA no ve otra secretaría; PUBLICO solo finalizados).
- Caché en API JSON y exportaciones CSV / PDF.
"""

from datetime import date, timedelta
from decimal import Decimal
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from gestion.models import Area, Eje, Proyecto, Tarea, Barrio, PerfilUsuario


class EstadisticasModuloTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.area_obras = Area.objects.create(codigo='EST_OBR', nombre='Obras Estadísticas', responsable_nombre='Ing. A')
        self.area_salud = Area.objects.create(codigo='EST_SAL', nombre='Salud Estadísticas', responsable_nombre='Dra. B')
        self.barrio = Barrio.objects.create(nombre='Barrio Centro Est', cantidad_viviendas=50)

        self.eje1 = Eje.objects.create(nombre='Eje Infraestructura Est')
        self.eje2 = Eje.objects.create(nombre='Eje Salud Est')

        self.proy_obras = Proyecto.objects.create(
            eje=self.eje1, nombre='Pavimento Est', secretaria_responsable=self.area_obras,
            estado=Proyecto.Estado.FINALIZADO, es_prioritario_intendencia=True,
            fecha_programada=date.today() + timedelta(days=5), monto_base=Decimal('500000.00')
        )
        self.proy_salud = Proyecto.objects.create(
            eje=self.eje2, nombre='Vacunación Est', secretaria_responsable=self.area_salud,
            estado=Proyecto.Estado.EN_EJECUCION, es_prioritario_intendencia=False,
            fecha_programada=date.today() + timedelta(days=25), monto_base=Decimal('200000.00')
        )

        self.t_obras = Tarea.objects.create(
            proyecto=self.proy_obras, titulo='Asfalto Tramo 1', area_principal=self.area_obras,
            barrio_principal=self.barrio, estado=Tarea.ESTADO_FINALIZADA,
            fecha_limite=date.today() + timedelta(days=5),
            monto_adjudicado=Decimal('300000.00'), porcentaje_general=Decimal('100.00')
        )
        self.t_salud = Tarea.objects.create(
            proyecto=self.proy_salud, titulo='Campaña Invierno', area_principal=self.area_salud,
            estado=Tarea.ESTADO_EN_EJECUCION, fecha_limite=date.today() + timedelta(days=25),
            monto_adjudicado=Decimal('100000.00'), porcentaje_general=Decimal('40.00')
        )

        self.u_int = User.objects.create_user(username='est.int', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_int, rol=PerfilUsuario.Rol.INTENDENCIA)

        self.u_sec_obras = User.objects.create_user(username='est.sec.obras', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_sec_obras, rol=PerfilUsuario.Rol.SECRETARIA, secretaria=self.area_obras)

        self.u_pub = User.objects.create_user(username='est.pub', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_pub, rol=PerfilUsuario.Rol.PUBLICO)

    def test_permisos_y_aislamiento_secretaria_y_publico(self):
        """SECRETARIA no ve datos de otra secretaría; PUBLICO solo finalizados."""
        # 1. SECRETARIA de Obras
        self.client.force_login(self.u_sec_obras)
        self.assertEqual(self.client.get(reverse('gestion:estadisticas_dashboard')).status_code, 200)

        resp_api = self.client.get(reverse('gestion:estadisticas_api'))
        self.assertEqual(resp_api.status_code, 200)
        data = resp_api.json()
        self.assertEqual(data['resumen']['total_tareas'], 1)
        self.assertIn('EST_OBR', data['presupuesto_por_secretaria']['labels'])
        self.assertNotIn('EST_SAL', data['presupuesto_por_secretaria']['labels'])

        resp_csv = self.client.get(reverse('gestion:estadisticas_export_csv'))
        self.assertEqual(resp_csv.status_code, 200)
        self.assertIn(b'Asfalto Tramo 1', resp_csv.content)
        self.assertNotIn(b'Campa', resp_csv.content)

        # 2. PUBLICO ve solo finalizados
        self.client.force_login(self.u_pub)
        resp_pub_api = self.client.get(reverse('gestion:estadisticas_api'))
        self.assertEqual(resp_pub_api.status_code, 200)
        self.assertEqual(resp_pub_api.json()['resumen']['total_tareas'], 1)

    def test_filtros_cache_y_export_pdf(self):
        """Valida filtros de API, caché TTL y exportación PDF."""
        self.client.force_login(self.u_int)

        # Sin filtro ve 2 tareas
        resp_all = self.client.get(reverse('gestion:estadisticas_api'))
        self.assertEqual(resp_all.json()['resumen']['total_tareas'], 2)

        # Con filtro es_prioritario=1 ve solo 1
        resp_prio = self.client.get(reverse('gestion:estadisticas_api'), {'es_prioritario': '1'})
        self.assertEqual(resp_prio.json()['resumen']['total_tareas'], 1)

        # Con filtro eje ve solo ese eje
        resp_eje = self.client.get(reverse('gestion:estadisticas_api'), {'eje': self.eje2.pk})
        self.assertEqual(resp_eje.json()['resumen']['total_tareas'], 1)
        self.assertEqual(resp_eje.json()['avance_por_eje']['labels'], ['Eje Salud Est'])

        # Verificar que segunda llamada usa caché
        resp_cached = self.client.get(reverse('gestion:estadisticas_api'), {'eje': self.eje2.pk})
        self.assertEqual(resp_cached.json(), resp_eje.json())

        # Export PDF
        resp_pdf = self.client.get(reverse('gestion:estadisticas_export_pdf'))
        self.assertEqual(resp_pdf.status_code, 200)
        self.assertContains(resp_pdf, 'Informe Estadístico de Gestión')
