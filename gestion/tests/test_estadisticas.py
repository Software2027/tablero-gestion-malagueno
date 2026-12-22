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

from gestion.models import Area, Direccion, Eje, Proyecto, Tarea, Barrio, PerfilUsuario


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
        self.assertIn('Nivel Secretaría', data['presupuesto_por_secretaria']['labels'])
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

    def test_filtro_alcance_propias_vs_compartidas(self):
        dir_obras = Direccion.objects.create(area=self.area_obras, nombre='Dir. Obras Est')
        self.proy_salud.direcciones_intervinientes.add(dir_obras)
        self.t_salud.es_otra = True
        self.t_salud.save(update_fields=['es_otra'])
        self.t_salud.direcciones_invitadas.add(dir_obras)

        self.client.login(username='est.int', password='Password123!')

        # Filtrando secretaría Obras + alcance propias -> 1 proyecto, 1 tarea
        resp_propias = self.client.get(
            reverse('gestion:estadisticas_dashboard'),
            {'secretaria': self.area_obras.pk, 'alcance': 'propias'},
        )
        self.assertEqual(resp_propias.status_code, 200)
        self.assertEqual(resp_propias.context['total_proyectos'], 1)
        self.assertEqual(resp_propias.context['total_tareas'], 1)

        # Filtrando secretaría Obras + alcance compartidas -> proyecto de Salud donde colabora Obras
        resp_comp = self.client.get(
            reverse('gestion:estadisticas_dashboard'),
            {'secretaria': self.area_obras.pk, 'alcance': 'compartidas'},
        )
        self.assertEqual(resp_comp.status_code, 200)
        self.assertEqual(resp_comp.context['total_proyectos'], 1)
        self.assertEqual(resp_comp.context['total_tareas'], 1)

        # Matriz sin filtro de alcance muestra desglose Propias vs Compartidas para Obras
        resp_todas = self.client.get(reverse('gestion:estadisticas_dashboard'))
        fila_obras = next(f for f in resp_todas.context['matriz_areas'] if f['area'].pk == self.area_obras.pk)
        self.assertEqual(fila_obras['propias_proyectos'], 1)
        self.assertEqual(fila_obras['compartidos_proyectos'], 1)
        self.assertEqual(fila_obras['propias_tareas'], 1)
        self.assertEqual(fila_obras['compartidas_tareas'], 1)

    def test_aislamiento_estricto_direccion_y_secretaria(self):
        dir_a1 = Direccion.objects.create(area=self.area_obras, nombre='Dirección Modernización Est')
        dir_a2 = Direccion.objects.create(area=self.area_obras, nombre='Dirección Otra Obras Est')
        barrio_otro = Barrio.objects.create(nombre='Barrio Ajeno Est', cantidad_viviendas=20)

        self.t_obras.direccion = dir_a1
        self.t_obras.save(update_fields=['direccion'])

        t_otra_dir = Tarea.objects.create(
            proyecto=self.proy_obras,
            titulo='Tarea Otra Dir Obras',
            area_principal=self.area_obras,
            direccion=dir_a2,
            barrio_principal=barrio_otro,
            estado=Tarea.ESTADO_PENDIENTE,
            monto_adjudicado=Decimal('99000.00'),
        )

        u_dir1 = User.objects.create_user(username='est.dir1', password='Password123!')
        PerfilUsuario.objects.create(
            user=u_dir1,
            rol=PerfilUsuario.Rol.DIRECCION,
            secretaria=self.area_obras,
            direccion=dir_a1,
        )

        # 1. Dirección sin subdirecciones solo ve su propia dirección y NO ve la pestaña de Semáforo de áreas
        self.client.login(username='est.dir1', password='Password123!')
        resp = self.client.get(reverse('gestion:estadisticas_dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['total_tareas'], 1)
        self.assertFalse(resp.context['mostrar_tab_semaforo'])
        self.assertNotContains(resp, 'id="tab-areas"')
        barrios_ids = {b['barrio'].pk for b in resp.context['matriz_barrios']}
        self.assertEqual(barrios_ids, {self.barrio.pk})
        self.assertNotIn(barrio_otro.pk, barrios_ids)

        # Dirección CON subdirección hija sí ve la pestaña de Subdirecciones y Semáforo
        sub_a1 = Direccion.objects.create(
            area=self.area_obras,
            tipo=Direccion.TipoDependencia.SUBDIRECCION,
            padre=dir_a1,
            nombre='Subdir Modernización Est',
        )
        resp_con_sub = self.client.get(reverse('gestion:estadisticas_dashboard'))
        self.assertTrue(resp_con_sub.context['mostrar_tab_semaforo'])
        self.assertEqual(resp_con_sub.context['titulo_tab_semaforo'], 'Subdirecciones y Semáforo')
        self.assertEqual([s['dependencia'].pk for s in resp_con_sub.context['semaforos']], [sub_a1.pk])

        # API JSON para Dirección adapta el título de presupuesto y solo incluye su monto
        resp_api = self.client.get(reverse('gestion:estadisticas_api'))
        self.assertEqual(resp_api.status_code, 200)
        payload = resp_api.json()
        self.assertEqual(payload['resumen']['total_tareas'], 1)
        self.assertEqual(payload['presupuesto_por_secretaria']['title'], 'Presupuesto de tu Área (Propias vs. Compartidas)')
        self.assertEqual(payload['presupuesto_por_secretaria']['labels'], ['Dirección Modernización Est'])

        # 2. Secretaría ve sus Direcciones y Subdirecciones en la pestaña de Semáforo, pero nada de Salud
        self.client.login(username='est.sec.obras', password='Password123!')
        resp_sec = self.client.get(reverse('gestion:estadisticas_dashboard'))
        self.assertEqual(resp_sec.status_code, 200)
        self.assertEqual(resp_sec.context['total_tareas'], 2)
        self.assertTrue(resp_sec.context['mostrar_tab_semaforo'])
        self.assertEqual(resp_sec.context['titulo_tab_semaforo'], 'Direcciones y Semáforo')
        self.assertEqual(len(resp_sec.context['semaforos']), 3)
        self.assertEqual(len(resp_sec.context['matriz_areas']), 1)
        self.assertEqual(resp_sec.context['matriz_areas'][0]['area'].pk, self.area_obras.pk)
        resp_sec_api = self.client.get(reverse('gestion:estadisticas_api')).json()
        self.assertEqual(resp_sec_api['presupuesto_por_secretaria']['title'], 'Presupuesto por Dirección / Subdirección')
        self.assertIn('Dirección Modernización Est', resp_sec_api['presupuesto_por_secretaria']['labels'])
        self.assertIn('Dirección Otra Obras Est', resp_sec_api['presupuesto_por_secretaria']['labels'])

    def test_mapa_proyectos_leaflet_y_aislamiento_por_rol(self):
        from gestion.forms import ProyectoForm

        # Guardar proyecto con coordenadas opcionales vía ProyectoForm
        form = ProyectoForm(usuario=self.u_int, data={
            'eje': self.eje1.pk,
            'nombre': 'Obra Georreferenciada',
            'secretaria_responsable': self.area_obras.pk,
            'estado': Proyecto.Estado.EN_EJECUCION,
            'fecha_programada': (date.today() + timedelta(days=12)).isoformat(),
            'latitud': '-31.466700',
            'longitud': '-64.355000',
            'ubicacion_referencia': 'Bv. España y San Martín',
        })
        self.assertTrue(form.is_valid(), form.errors)
        proy_geo = form.save()

        # Proyecto finalizado en Salud con coordenadas
        self.proy_salud.latitud = Decimal('-31.470000')
        self.proy_salud.longitud = Decimal('-64.360000')
        self.proy_salud.estado = Proyecto.Estado.FINALIZADO
        self.proy_salud.save(update_fields=['latitud', 'longitud', 'estado'])

        # 1. Intendencia ve ambos proyectos georreferenciados con colores de secretaría y estado
        self.client.login(username='est.int', password='Password123!')
        resp_int = self.client.get(reverse('gestion:estadisticas_api')).json()
        nombres_int = {m['nombre'] for m in resp_int['mapa_proyectos']}
        self.assertEqual(nombres_int, {'Obra Georreferenciada', 'Vacunación Est'})
        pin_geo = next(m for m in resp_int['mapa_proyectos'] if m['nombre'] == 'Obra Georreferenciada')
        self.assertEqual(pin_geo['ubicacion'], 'Bv. España y San Martín')
        self.assertTrue(pin_geo['url'])

        # 2. Secretaría de Obras solo ve el de Obras
        self.client.login(username='est.sec.obras', password='Password123!')
        resp_sec = self.client.get(reverse('gestion:estadisticas_api')).json()
        self.assertEqual([m['nombre'] for m in resp_sec['mapa_proyectos']], ['Obra Georreferenciada'])

        # 3. Público solo ve finalizados y sin URL de detalle
        self.client.login(username='est.pub', password='Password123!')
        resp_pub = self.client.get(reverse('gestion:estadisticas_api')).json()
        self.assertEqual([m['nombre'] for m in resp_pub['mapa_proyectos']], ['Vacunación Est'])
        self.assertEqual(resp_pub['mapa_proyectos'][0]['url'], '')
