"""
Tests unitarios del Módulo Agenda (FASE 5):
- Permisos por rol (ASESORIA/DEV administran, INTENDENCIA solo ve, SECRETARIA/DIRECCION su ámbito, PUBLICO 403).
- Validación fecha_fin > fecha_inicio.
- Endpoint JSON /agenda/api/eventos/ y AuditLog entidad='evento'.
"""

from datetime import date, datetime, timedelta
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from gestion.models import (
    Area, Direccion, Eje, Proyecto, Tarea, EventoAgenda, PerfilUsuario, AuditLog, Notificacion
)
from gestion.forms import EventoAgendaForm


class AgendaModuloTestCase(TestCase):
    def setUp(self):
        self.area_obras = Area.objects.create(codigo='SEC_OBR', nombre='Obras', responsable_nombre='Ing. A')
        self.area_salud = Area.objects.create(codigo='SEC_SAL', nombre='Salud', responsable_nombre='Dra. B')
        self.dir_vial = Direccion.objects.create(area=self.area_obras, nombre='Dirección Vial')
        self.eje = Eje.objects.create(nombre='Eje Agenda Test')

        self.proy_obras = Proyecto.objects.create(
            eje=self.eje, nombre='Pavimento Agenda', secretaria_responsable=self.area_obras,
            fecha_programada=date.today() + timedelta(days=10)
        )
        self.proy_salud = Proyecto.objects.create(
            eje=self.eje, nombre='CAPS Agenda', secretaria_responsable=self.area_salud,
            fecha_programada=date.today() + timedelta(days=20)
        )

        self.u_ase = User.objects.create_user(username='ag.ase', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_ase, rol=PerfilUsuario.Rol.ASESORIA)

        self.u_int = User.objects.create_user(username='ag.int', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_int, rol=PerfilUsuario.Rol.INTENDENCIA)

        self.u_sec_obras = User.objects.create_user(username='ag.sec.obras', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_sec_obras, rol=PerfilUsuario.Rol.SECRETARIA, secretaria=self.area_obras)

        self.u_dir_vial = User.objects.create_user(username='ag.dir.vial', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_dir_vial, rol=PerfilUsuario.Rol.DIRECCION, secretaria=self.area_obras, direccion=self.dir_vial)

        self.u_pub = User.objects.create_user(username='ag.pub', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_pub, rol=PerfilUsuario.Rol.PUBLICO)

    def test_validacion_fechas_y_participantes(self):
        """fecha_fin debe ser posterior a fecha_inicio y participantes consolida roles."""
        ahora = timezone.now()
        ev_bad = EventoAgenda(
            proyecto=self.proy_obras,
            titulo='Evento Inválido',
            fecha_inicio=ahora,
            fecha_fin=ahora - timedelta(hours=1),
        )
        with self.assertRaises(ValidationError):
            ev_bad.clean()

        form_ok = EventoAgendaForm(data={
            'proyecto': self.proy_obras.pk,
            'titulo': 'Evento Form Sin Fecha Fin',
            'fecha_inicio': ahora.strftime('%Y-%m-%dT%H:%M'),
            'estado': EventoAgenda.Estado.PROGRAMADO,
        })
        self.assertTrue(form_ok.is_valid(), form_ok.errors)
        ev_form = form_ok.save()
        self.assertGreater(ev_form.fecha_fin, ev_form.fecha_inicio)

        ev_ok = EventoAgenda.objects.create(
            proyecto=self.proy_obras,
            titulo='Reunión Técnica',
            fecha_inicio=ahora,
            fecha_fin=ahora + timedelta(hours=2),
            requiere_intendente=True,
            creado_por=self.u_ase,
        )
        ev_ok.requiere_secretarios.add(self.u_sec_obras)
        ev_ok.requiere_directores.add(self.u_dir_vial)
        self.assertEqual(len(ev_ok.participantes), 3)
        self.assertTrue(
            AuditLog.objects.filter(entidad=AuditLog.ENTIDAD_EVENTO, entidad_id=ev_ok.pk).exists()
        )

    def test_permisos_y_api_eventos_por_rol(self):
        """Valida acceso CRUD, visibilidad por convocatoria y fechas de planificación según rol."""
        ahora = timezone.now()
        ev_obras = EventoAgenda.objects.create(
            proyecto=self.proy_obras, titulo='Visita Obra Vial',
            fecha_inicio=ahora, fecha_fin=ahora + timedelta(hours=1),
            requiere_intendente=True, creado_por=self.u_ase
        )
        ev_obras.requiere_secretarios.add(self.u_sec_obras)

        ev_salud = EventoAgenda.objects.create(
            proyecto=self.proy_salud, titulo='Reunión Salud',
            fecha_inicio=ahora, fecha_fin=ahora + timedelta(hours=1),
            requiere_intendente=False, creado_por=self.u_ase
        )
        # Invitar a u_dir_vial a ev_salud para comprobar visibilidad por participante
        ev_salud.requiere_directores.add(self.u_dir_vial)

        tarea_vial = Tarea.objects.create(
            proyecto=self.proy_obras,
            titulo='Bacheo Calle 1',
            area_principal=self.area_obras,
            direccion=self.dir_vial,
            fecha_limite=date.today() + timedelta(days=5),
        )

        # 1. PUBLICO recibe 403 en calendario, lista y API
        self.client.force_login(self.u_pub)
        self.assertEqual(self.client.get(reverse('gestion:agenda_calendar')).status_code, 403)
        self.assertEqual(self.client.get(reverse('gestion:agenda_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('gestion:agenda_api_eventos')).status_code, 403)

        # 2. INTENDENCIA ve solo eventos donde requiere_intendente=True o propios; puede crear pero 403 al editar ajenos
        self.client.force_login(self.u_int)
        self.assertEqual(self.client.get(reverse('gestion:agenda_calendar')).status_code, 200)
        self.assertEqual(self.client.get(reverse('gestion:evento_create')).status_code, 200)
        self.assertEqual(self.client.get(reverse('gestion:evento_update', kwargs={'pk': ev_obras.pk})).status_code, 403)
        resp_api_int = self.client.get(reverse('gestion:agenda_api_eventos'))
        self.assertEqual(resp_api_int.status_code, 200)
        titulos_int = [e['title'] for e in resp_api_int.json()]
        self.assertIn('Visita Obra Vial', titulos_int)
        self.assertNotIn('Reunión Salud', titulos_int)
        self.assertNotIn(f'Proyecto: {self.proy_obras.nombre}', titulos_int)
        self.assertNotIn(f'Tarea: {tarea_vial.titulo}', titulos_int)

        # 3. SECRETARIA de Obras ve ev_obras (convocado) + fechas planificadas de sus proyectos y tareas, NO ve ev_salud
        self.client.force_login(self.u_sec_obras)
        resp_api_sec = self.client.get(reverse('gestion:agenda_api_eventos'))
        self.assertEqual(resp_api_sec.status_code, 200)
        titulos_sec = [e['title'] for e in resp_api_sec.json()]
        self.assertIn('Visita Obra Vial', titulos_sec)
        self.assertIn(f'Proyecto: {self.proy_obras.nombre}', titulos_sec)
        self.assertIn(f'Tarea: {tarea_vial.titulo}', titulos_sec)
        self.assertNotIn('Reunión Salud', titulos_sec)

        # 4. DIRECCION u_dir_vial ve ev_salud (convocado) + su tarea planificada, NO ve ev_obras si no fue convocado
        self.client.force_login(self.u_dir_vial)
        resp_api_dir = self.client.get(reverse('gestion:agenda_api_eventos'))
        titulos_dir = [e['title'] for e in resp_api_dir.json()]
        self.assertIn('Reunión Salud', titulos_dir)
        self.assertIn(f'Tarea: {tarea_vial.titulo}', titulos_dir)
        self.assertNotIn('Visita Obra Vial', titulos_dir)

        # 4b. ASESORIA filtra API por tipo=eventos, direccion y rango de fechas
        self.client.force_login(self.u_ase)
        resp_solo_ev = self.client.get(reverse('gestion:agenda_api_eventos') + '?tipo=eventos')
        titulos_solo_ev = [e['title'] for e in resp_solo_ev.json()]
        self.assertIn('Visita Obra Vial', titulos_solo_ev)
        self.assertNotIn(f'Proyecto: {self.proy_obras.nombre}', titulos_solo_ev)

        resp_dir_ase = self.client.get(reverse('gestion:agenda_api_eventos') + f'?direccion={self.dir_vial.pk}')
        titulos_dir_ase = [e['title'] for e in resp_dir_ase.json()]
        self.assertIn(f'Tarea: {tarea_vial.titulo}', titulos_dir_ase)
        self.assertNotIn(f'Proyecto: {self.proy_salud.nombre}', titulos_dir_ase)

        # Filtro por estado de evento oculta capas de proyectos/tareas y filtra por estado
        resp_est = self.client.get(reverse('gestion:agenda_api_eventos') + f'?estado={EventoAgenda.Estado.REALIZADO}')
        self.assertEqual(len(resp_est.json()), 0)

        # Filtro por palabra clave q
        resp_q = self.client.get(reverse('gestion:agenda_api_eventos') + '?q=Pavimento')
        titulos_q = [e['title'] for e in resp_q.json()]
        self.assertIn(f'Proyecto: {self.proy_obras.nombre}', titulos_q)
        self.assertNotIn(f'Proyecto: {self.proy_salud.nombre}', titulos_q)

        # 5. ASESORIA crea evento vía POST y genera AuditLog
        self.client.force_login(self.u_ase)
        resp_create = self.client.post(reverse('gestion:evento_create'), {
            'proyecto': self.proy_obras.pk,
            'titulo': 'Inspección Final',
            'fecha_inicio': (ahora + timedelta(days=1)).strftime('%Y-%m-%dT%H:%M'),
            'fecha_fin': (ahora + timedelta(days=1, hours=2)).strftime('%Y-%m-%dT%H:%M'),
            'estado': EventoAgenda.Estado.PROGRAMADO,
            'requiere_intendente': True,
        })
        self.assertEqual(resp_create.status_code, 302)
        self.assertTrue(EventoAgenda.objects.filter(titulo='Inspección Final').exists())

    def test_cierre_automatico_proyecto_y_notificacion_asesoria(self):
        """Al finalizar todas las tareas: no prioritario -> FINALIZADO; prioritario -> PARA_VALIDAR; notifica a Asesoría."""
        from gestion.models import Notificacion
        # Caso 1: Proyecto NO prioritario
        t1 = Tarea.objects.create(
            proyecto=self.proy_obras, titulo='Única tarea obra',
            area_principal=self.area_obras, direccion=self.dir_vial,
            estado=Tarea.ESTADO_EN_EJECUCION,
        )
        self.client.force_login(self.u_sec_obras)
        resp = self.client.post(reverse('tarea_seguimiento', kwargs={'pk': t1.pk}), {
            'tipo_accion': 'actualizar_seguimiento',
            'estado': Tarea.ESTADO_FINALIZADA,
            'porcentaje_general': '100',
            'porcentaje_fisico': '100',
            'monto_devengado': '0',
            'monto_pagado': '0',
            'pagos_en_tramite': '0',
            'mensaje': 'Obra terminada al 100%',
        })
        self.assertEqual(resp.status_code, 302)
        self.proy_obras.refresh_from_db()
        self.assertEqual(self.proy_obras.estado, Proyecto.Estado.FINALIZADO)
        self.assertTrue(
            Notificacion.objects.filter(usuario=self.u_ase, tipo=Notificacion.Tipo.AGENDA).exists()
        )

        # Caso 2: Proyecto PRIORITARIO -> tarea prioritaria enviada a PARA_VALIDAR desde seguimiento notifica a Intendencia y Asesoría
        self.proy_salud.es_prioritario_intendencia = True
        self.proy_salud.save()
        t2 = Tarea.objects.create(
            proyecto=self.proy_salud, titulo='Tarea prioritaria salud',
            area_principal=self.area_salud,
            estado=Tarea.ESTADO_EN_EJECUCION,
            prioritario_intendencia=True,
        )
        self.client.force_login(self.u_ase)
        # Simula usuario operativo enviando a validar vía actualizar_seguimiento
        u_sec_salud = User.objects.create_user(username='ag.sec.salud', password='Password123!')
        PerfilUsuario.objects.create(user=u_sec_salud, rol=PerfilUsuario.Rol.SECRETARIA, secretaria=self.area_salud)
        self.client.force_login(u_sec_salud)
        resp_seg_val = self.client.post(reverse('tarea_seguimiento', kwargs={'pk': t2.pk}), {
            'tipo_accion': 'actualizar_seguimiento',
            'estado': Tarea.ESTADO_PARA_VALIDAR,
            'porcentaje_general': '100',
            'porcentaje_fisico': '100',
            'monto_devengado': '0',
            'monto_pagado': '0',
            'pagos_en_tramite': '0',
            'mensaje': 'Listo para validar',
        })
        self.assertEqual(resp_seg_val.status_code, 302)
        self.assertTrue(Notificacion.objects.filter(usuario=self.u_int, tipo=Notificacion.Tipo.PARA_VALIDAR).exists())
        self.assertTrue(Notificacion.objects.filter(usuario=self.u_ase, tipo=Notificacion.Tipo.PARA_VALIDAR).exists())

        self.client.force_login(self.u_int)
        resp_val_t = self.client.post(reverse('tarea_validar', kwargs={'pk': t2.pk}), {
            'accion_directa': 'aprobar',
        })
        self.assertEqual(resp_val_t.status_code, 302)
        self.proy_salud.refresh_from_db()
        self.assertEqual(self.proy_salud.estado, Proyecto.Estado.PARA_VALIDAR)

        self.client.force_login(self.u_ase)
        resp_ag = self.client.post(reverse('gestion:proyecto_accion', kwargs={'pk': self.proy_salud.pk}), {
            'accion': 'validar_aprobar',
            'ir_agenda': '1',
        })
        self.assertEqual(resp_ag.status_code, 302)
        self.assertIn(f'proyecto={self.proy_salud.pk}', resp_ag.url)
        self.proy_salud.refresh_from_db()
        self.assertEqual(self.proy_salud.estado, Proyecto.Estado.FINALIZADO)

        # Antes de crear evento, muestra botón Planificar evento en Agenda; luego de crearlo, desaparece
        resp_det_antes = self.client.get(reverse('gestion:proyecto_detail', kwargs={'pk': self.proy_salud.pk}))
        self.assertContains(resp_det_antes, 'Planificar evento en Agenda')

        EventoAgenda.objects.create(
            proyecto=self.proy_salud,
            titulo='Evento Cierre Salud',
            fecha_inicio=timezone.now() + timedelta(days=1),
            fecha_fin=timezone.now() + timedelta(days=1, hours=1),
            creado_por=self.u_ase,
        )
        resp_det_despues = self.client.get(reverse('gestion:proyecto_detail', kwargs={'pk': self.proy_salud.pk}))
        self.assertNotContains(resp_det_despues, 'Planificar evento en Agenda')

    def test_eventos_independientes_sin_proyecto_y_permisos_por_rol(self):
        fecha_ev = (timezone.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M')

        # 1. INTENDENCIA crea evento sin proyecto convocando a Secretaría y Dirección
        self.client.force_login(self.u_int)
        resp_int = self.client.post(reverse('gestion:evento_create'), {
            'proyecto': '',
            'estado': EventoAgenda.Estado.PROGRAMADO,
            'titulo': 'Acto Institucional Sin Proyecto',
            'descripcion': 'Reunión general',
            'fecha_inicio': fecha_ev,
            'ubicacion': 'Salón Municipal',
            'requiere_intendente': 'on',
            'requiere_secretarios': [self.u_sec_obras.pk],
            'requiere_directores': [self.u_dir_vial.pk],
        })
        self.assertEqual(resp_int.status_code, 302)
        ev_int = EventoAgenda.objects.get(titulo='Acto Institucional Sin Proyecto')
        self.assertIsNone(ev_int.proyecto)
        self.assertEqual(ev_int.fecha_fin, ev_int.fecha_inicio + timedelta(hours=1))
        self.assertTrue(Notificacion.objects.filter(usuario=self.u_sec_obras, tipo=Notificacion.Tipo.AGENDA).exists())
        self.assertTrue(Notificacion.objects.filter(usuario=self.u_dir_vial, tipo=Notificacion.Tipo.AGENDA).exists())

        # 2. SECRETARIA crea evento personal en su propia agenda (sin convocatoria externa)
        self.client.force_login(self.u_sec_obras)
        resp_sec_get = self.client.get(reverse('gestion:evento_create'))
        self.assertEqual(resp_sec_get.status_code, 200)
        self.assertNotContains(resp_sec_get, 'id_proyecto')
        self.assertNotContains(resp_sec_get, 'id_requiere_secretarios')

        resp_sec_post = self.client.post(reverse('gestion:evento_create'), {
            'estado': EventoAgenda.Estado.PROGRAMADO,
            'titulo': 'Reunión Interna Obras',
            'fecha_inicio': fecha_ev,
            'ubicacion': 'Oficina Obras',
        })
        self.assertEqual(resp_sec_post.status_code, 302)
        ev_sec = EventoAgenda.objects.get(titulo='Reunión Interna Obras')
        self.assertEqual(ev_sec.creado_por, self.u_sec_obras)

        # Puede editar su propio evento, pero recibe 403 al intentar editar el evento creado por Intendencia
        self.assertEqual(self.client.get(reverse('gestion:evento_update', kwargs={'pk': ev_sec.pk})).status_code, 200)
        self.assertEqual(self.client.get(reverse('gestion:evento_update', kwargs={'pk': ev_int.pk})).status_code, 403)

        # API y Lista renderizan sin errores cuando proyecto es None
        resp_api = self.client.get(reverse('gestion:agenda_api_eventos') + '?tipo=eventos')
        self.assertEqual(resp_api.status_code, 200)
        titulos = [e['title'] for e in resp_api.json()]
        self.assertIn('Acto Institucional Sin Proyecto', titulos)
        self.assertIn('Reunión Interna Obras', titulos)
        self.assertEqual(self.client.get(reverse('gestion:agenda_list')).status_code, 200)

        # Filtro alcance_ev=propios muestra solo el creado por u_sec_obras; sin_proyecto muestra los independientes
        titulos_propios = [e['title'] for e in self.client.get(reverse('gestion:agenda_api_eventos') + '?alcance_ev=propios').json()]
        self.assertEqual(titulos_propios, ['Reunión Interna Obras'])
        titulos_sin_proy = [e['title'] for e in self.client.get(reverse('gestion:agenda_api_eventos') + '?alcance_ev=sin_proyecto').json()]
        self.assertIn('Acto Institucional Sin Proyecto', titulos_sin_proy)
        self.assertIn('Reunión Interna Obras', titulos_sin_proy)
