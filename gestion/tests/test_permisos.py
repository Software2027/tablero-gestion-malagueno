"""Tests unitarios parametrizados de la matriz completa de permisos por rol."""

from datetime import date, timedelta
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from gestion.models import Area, Direccion, Eje, Proyecto, Tarea, PerfilUsuario, Notificacion
from gestion.utils import puede, es_dev, queryset_tareas_visibles, dependencias_permitidas_para_usuario
from gestion.admin import PerfilUsuarioAdminForm
from gestion.forms import ProyectoForm


class MatrizPermisosTestCase(TestCase):
    def setUp(self):
        self.area_a = Area.objects.create(codigo='PM_A', nombre='Sec A', responsable_nombre='A')
        self.area_b = Area.objects.create(codigo='PM_B', nombre='Sec B', responsable_nombre='B')
        self.dir_a = Direccion.objects.create(area=self.area_a, nombre='Dir A')
        self.eje = Eje.objects.create(nombre='Eje PM')

        self.proy_a = Proyecto.objects.create(
            eje=self.eje, nombre='Proy A', secretaria_responsable=self.area_a,
            estado=Proyecto.Estado.PARA_VALIDAR, es_prioritario_intendencia=True,
            fecha_programada=date.today() + timedelta(days=5)
        )
        self.proy_fin = Proyecto.objects.create(
            eje=self.eje, nombre='Proy Fin', secretaria_responsable=self.area_b,
            estado=Proyecto.Estado.FINALIZADO
        )
        self.tarea_a = Tarea.objects.create(
            proyecto=self.proy_a, titulo='Tarea A', area_principal=self.area_a, direccion=self.dir_a
        )

        self.u_dev = User.objects.create_superuser('pm.dev', 'd@m.ar', 'Password123!')
        self.u_int = User.objects.create_user('pm.int', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_int, rol=PerfilUsuario.Rol.INTENDENCIA)
        self.u_ase = User.objects.create_user('pm.ase', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_ase, rol=PerfilUsuario.Rol.ASESORIA)
        self.u_sec = User.objects.create_user('pm.sec', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_sec, rol=PerfilUsuario.Rol.SECRETARIA, secretaria=self.area_a)
        self.u_dir = User.objects.create_user('pm.dir', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_dir, rol=PerfilUsuario.Rol.DIRECCION, secretaria=self.area_a, direccion=self.dir_a)
        self.u_pub = User.objects.create_user('pm.pub', password='Password123!')
        PerfilUsuario.objects.create(user=self.u_pub, rol=PerfilUsuario.Rol.PUBLICO)

    def test_matriz_permisos_parametrizada(self):
        casos = [
            (self.u_dev, 'ver_todo', None, True),
            (self.u_int, 'ver_todo', None, True),
            (self.u_ase, 'ver_todo', None, True),
            (self.u_sec, 'ver_todo', None, False),
            (self.u_dir, 'ver_todo', None, False),
            (self.u_pub, 'ver_todo', None, False),

            (self.u_ase, 'gestionar_agenda', None, True),
            (self.u_int, 'gestionar_agenda', None, False),
            (self.u_int, 'ver_agenda', None, True),
            (self.u_pub, 'ver_agenda', None, False),

            (self.u_int, 'ver_datos_respaldo', None, True),
            (self.u_sec, 'ver_datos_respaldo', None, False),
            (self.u_dir, 'ver_datos_respaldo', None, False),
            (self.u_pub, 'ver_datos_respaldo', None, False),

            (self.u_sec, 'editar_proyecto', self.proy_a, True),
            (self.u_sec, 'editar_proyecto', self.proy_fin, False),
            (self.u_ase, 'validar_proyecto', self.proy_a, True),
            (self.u_dev, 'validar_proyecto', self.proy_a, False),
            (self.u_sec, 'validar_proyecto', self.proy_a, False),

            (self.u_dev, 'configurar_catalogos', None, True),
            (self.u_int, 'configurar_catalogos', None, False),
            (self.u_ase, 'configurar_catalogos', None, False),

            (self.u_dev, 'acceder_admin_django', None, True),
            (self.u_int, 'acceder_admin_django', None, False),

            (self.u_pub, 'ver_proyecto', self.proy_fin, False),
            (self.u_pub, 'ver_proyecto', self.proy_a, False),
            (self.u_dir, 'actualizar_seguimiento_tarea', self.tarea_a, True),
            (self.u_pub, 'actualizar_seguimiento_tarea', self.tarea_a, False),

            (self.u_dev, 'ver_ejes', None, True),
            (self.u_int, 'ver_ejes', None, True),
            (self.u_ase, 'ver_ejes', None, True),
            (self.u_sec, 'ver_ejes', None, True),
            (self.u_dir, 'ver_ejes', None, False),
            (self.u_pub, 'ver_ejes', None, False),
            (self.u_dir, 'crear_proyecto', None, True),
            (self.u_pub, 'crear_proyecto', None, False),
        ]
        for user, accion, obj, esperado in casos:
            with self.subTest(user=user.username, accion=accion):
                self.assertEqual(puede(user, accion, obj), esperado)

    def test_separacion_dev_vs_intendencia_en_validacion_admin_y_catalogos(self):
        """DEV no valida negocio (403); INTENDENCIA no entra a Admin ni configura catálogos (403)."""
        self.assertTrue(es_dev(self.u_dev))
        self.assertFalse(es_dev(self.u_int))

        # 1. DEV bloqueado en validación de proyecto y tarea (403 con mensaje exacto)
        self.tarea_a.estado = Tarea.ESTADO_PARA_VALIDAR
        self.tarea_a.save()

        self.client.force_login(self.u_dev)
        resp_val_p = self.client.post(
            reverse('gestion:proyecto_accion', kwargs={'pk': self.proy_a.pk}),
            {'accion': 'validar_aprobar'}
        )
        self.assertEqual(resp_val_p.status_code, 403)
        self.assertIn('El superusuario no participa del circuito de validación de negocio', resp_val_p.content.decode('utf-8'))

        resp_val_t = self.client.post(reverse('tarea_validar', kwargs={'pk': self.tarea_a.pk}), {'accion_directa': 'aprobar'})
        self.assertEqual(resp_val_t.status_code, 403)
        self.assertIn('El superusuario no participa del circuito de validación de negocio', resp_val_t.content.decode('utf-8'))

        resp_rech_t = self.client.post(reverse('tarea_rechazar', kwargs={'pk': self.tarea_a.pk}), {'motivo_rechazo': 'Test'})
        self.assertEqual(resp_rech_t.status_code, 403)

        # DEV sí accede a /admin/ y a catálogos
        self.assertEqual(self.client.get('/admin/').status_code, 200)
        self.assertEqual(self.client.get('/admin/auth/user/').status_code, 200)
        self.assertEqual(self.client.get('/admin/gestion/tarea/').status_code, 200)
        self.assertEqual(self.client.get(reverse('gestion:eje_create')).status_code, 200)

        # 2. INTENDENCIA y ASESORIA no acceden a /admin/ ni a catálogos, pero SÍ validan negocio
        self.client.force_login(self.u_ase)
        self.assertEqual(self.client.get(reverse('gestion:eje_create')).status_code, 403)
        self.assertNotEqual(self.client.get('/admin/').status_code, 200)

        self.client.force_login(self.u_int)
        resp_admin_int = self.client.get('/admin/')
        self.assertNotEqual(resp_admin_int.status_code, 200)  # Redirige a login de admin por has_permission=False
        self.assertEqual(self.client.get(reverse('gestion:eje_create')).status_code, 403)

        resp_int_val = self.client.post(
            reverse('gestion:proyecto_accion', kwargs={'pk': self.proy_a.pk}),
            {'accion': 'validar_aprobar'}
        )
        self.assertEqual(resp_int_val.status_code, 302)
        self.proy_a.refresh_from_db()
        self.assertEqual(self.proy_a.estado, Proyecto.Estado.FINALIZADO)

    def test_jerarquia_direccion_y_subdireccion(self):
        """DIRECCION hereda visibilidad/edición de su SUBDIRECCION hija; SUBDIRECCION solo ve lo suyo."""
        subdir_1 = Direccion.objects.create(
            area=self.area_a,
            nombre='Subdir 1',
            tipo=Direccion.TipoDependencia.SUBDIRECCION,
            padre=self.dir_a,
        )
        subdir_2 = Direccion.objects.create(
            area=self.area_a,
            nombre='Subdir 2',
            tipo=Direccion.TipoDependencia.SUBDIRECCION,
            padre=self.dir_a,
        )
        u_sub1 = User.objects.create_user('pm.sub1', password='Password123!')
        PerfilUsuario.objects.create(
            user=u_sub1,
            rol=PerfilUsuario.Rol.SUBDIRECCION,
            secretaria=self.area_a,
            direccion=subdir_1,
        )

        tarea_sub1 = Tarea.objects.create(
            proyecto=self.proy_a, titulo='Tarea Subdir 1',
            area_principal=self.area_a, direccion=subdir_1
        )
        tarea_sub2 = Tarea.objects.create(
            proyecto=self.proy_a, titulo='Tarea Subdir 2',
            area_principal=self.area_a, direccion=subdir_2
        )

        # DIRECCION padre ve y edita tareas propias y de todas sus subdirecciones hijas
        qs_dir = queryset_tareas_visibles(self.u_dir)
        self.assertIn(self.tarea_a, qs_dir)
        self.assertIn(tarea_sub1, qs_dir)
        self.assertIn(tarea_sub2, qs_dir)
        self.assertTrue(puede(self.u_dir, 'editar_tarea', tarea_sub1))

        # SUBDIRECCION 1 solo ve y edita sus propias tareas; no ve la de subdir_2 ni la del padre
        qs_sub1 = queryset_tareas_visibles(u_sub1)
        self.assertIn(tarea_sub1, qs_sub1)
        self.assertNotIn(tarea_sub2, qs_sub1)
        self.assertNotIn(self.tarea_a, qs_sub1)
        self.assertTrue(puede(u_sub1, 'editar_tarea', tarea_sub1))
        self.assertFalse(puede(u_sub1, 'editar_tarea', tarea_sub2))
        self.assertFalse(puede(u_sub1, 'editar_tarea', self.tarea_a))

        # SUBDIRECCION puede actualizar avance y montos directo en Seguimiento con comentario obligatorio
        self.client.force_login(u_sub1)
        # Sin comentario no debe actualizar
        self.client.post(reverse('tarea_seguimiento', kwargs={'pk': tarea_sub1.pk}), {
            'tipo_accion': 'actualizar_seguimiento',
            'estado': Tarea.ESTADO_EN_EJECUCION,
            'porcentaje_general': '75',
            'mensaje': '',
        })
        tarea_sub1.refresh_from_db()
        self.assertEqual(int(tarea_sub1.porcentaje_general), 0)

        resp_seg = self.client.post(reverse('tarea_seguimiento', kwargs={'pk': tarea_sub1.pk}), {
            'tipo_accion': 'actualizar_seguimiento',
            'estado': Tarea.ESTADO_EN_EJECUCION,
            'porcentaje_general': '75',
            'porcentaje_fisico': '80',
            'monto_devengado': '0.00',
            'monto_pagado': '0.00',
            'pagos_en_tramite': '0.00',
            'mensaje': 'Avance verificado en obra',
            'quien_comenta': 'Subdir 1',
        })
        self.assertEqual(resp_seg.status_code, 302)
        tarea_sub1.refresh_from_db()
        self.assertEqual(tarea_sub1.estado, Tarea.ESTADO_EN_EJECUCION)
        self.assertEqual(int(tarea_sub1.porcentaje_general), 75)
        self.assertTrue(tarea_sub1.comentarios.filter(mensaje__icontains='Avance verificado en obra').exists())

        # Enviar a validar al 100% notifica a INTENDENCIA y ASESORIA; aprobar notifica al encargado
        tarea_sub1.porcentaje_general = 100
        tarea_sub1.save()
        self.client.post(reverse('tarea_seguimiento', kwargs={'pk': tarea_sub1.pk}), {
            'tipo_accion': 'enviar_validar',
        })
        self.assertTrue(
            Notificacion.objects.filter(
                usuario=self.u_int, tipo=Notificacion.Tipo.PARA_VALIDAR
            ).exists()
        )

        self.client.force_login(self.u_int)
        resp_notif = self.client.get(reverse('notificaciones_lista'))
        self.assertEqual(resp_notif.status_code, 200)

        self.client.post(reverse('tarea_validar', kwargs={'pk': tarea_sub1.pk}), {'accion_directa': 'aprobar'})
        self.assertTrue(
            Notificacion.objects.filter(
                usuario=u_sub1, tipo=Notificacion.Tipo.VALIDACION_APROBADA
            ).exists()
        )

    def test_alcance_ejes_y_proyectos_por_jerarquia(self):
        """Valida ver_ejes y filtrado jerárquico de direcciones al crear proyectos."""
        dir_hermana = Direccion.objects.create(area=self.area_a, nombre='Dir Hermana A')
        dir_otra_sec = Direccion.objects.create(area=self.area_b, nombre='Dir Sec B')
        subdir_1 = Direccion.objects.create(
            area=self.area_a, nombre='Subdir Hija A',
            tipo=Direccion.TipoDependencia.SUBDIRECCION, padre=self.dir_a
        )
        u_sub = User.objects.create_user('pm.sub.p', password='Password123!')
        PerfilUsuario.objects.create(
            user=u_sub, rol=PerfilUsuario.Rol.SUBDIRECCION,
            secretaria=self.area_a, direccion=subdir_1
        )

        # 1. Ver Ejes: SECRETARIA sí (200), DIRECCION y SUBDIRECCION no (403)
        self.client.force_login(self.u_sec)
        self.assertEqual(self.client.get(reverse('gestion:eje_list')).status_code, 200)
        self.client.force_login(self.u_dir)
        self.assertEqual(self.client.get(reverse('gestion:eje_list')).status_code, 403)
        self.client.force_login(u_sub)
        self.assertEqual(self.client.get(reverse('gestion:eje_list')).status_code, 403)

        # 2. SECRETARIA solo incluye direcciones de su secretaría
        deps_sec = set(dependencias_permitidas_para_usuario(self.u_sec).values_list('pk', flat=True))
        self.assertIn(self.dir_a.pk, deps_sec)
        self.assertIn(dir_hermana.pk, deps_sec)
        self.assertNotIn(dir_otra_sec.pk, deps_sec)

        # 3. DIRECCION solo incluye su dirección y sus subdirecciones hijas (no dir_hermana);
        # con incluir_propia=False solo devuelve sus subdirecciones a cargo
        deps_dir = set(dependencias_permitidas_para_usuario(self.u_dir).values_list('pk', flat=True))
        self.assertIn(self.dir_a.pk, deps_dir)
        self.assertIn(subdir_1.pk, deps_dir)
        self.assertNotIn(dir_hermana.pk, deps_dir)
        deps_dir_hijas = set(dependencias_permitidas_para_usuario(self.u_dir, incluir_propia=False).values_list('pk', flat=True))
        self.assertEqual(deps_dir_hijas, {subdir_1.pk})

        # En proyecto_create, SUBDIRECCION no ve el campo Direcciones Intervinientes;
        # en tarea_crear, DIRECCION no ve Modalidad Colaborativa
        self.client.force_login(u_sub)
        resp_sub_proy = self.client.get(reverse('gestion:proyecto_create'))
        self.assertEqual(resp_sub_proy.status_code, 200)
        self.assertNotIn('id_direcciones_intervinientes', resp_sub_proy.content.decode('utf-8'))

        self.client.force_login(self.u_dir)
        resp_dir_t = self.client.get(reverse('tarea_crear'))
        self.assertEqual(resp_dir_t.status_code, 200)
        self.assertNotIn('Modalidad Colaborativa', resp_dir_t.content.decode('utf-8'))

        # 4. SUBDIRECCION crea proyecto exclusivamente para su subdirección
        form_sub = ProyectoForm(usuario=u_sub, data={
            'eje': self.eje.pk,
            'secretaria_responsable': self.area_a.pk,
            'nombre': 'Proyecto Subdir',
            'estado': Proyecto.Estado.PLANIFICADO,
            'fecha_programada': (date.today() + timedelta(days=10)).isoformat(),
            'direcciones_intervinientes': [subdir_1.pk],
        })
        self.assertTrue(form_sub.is_valid(), form_sub.errors)
        proy_sub = form_sub.save()
        self.assertEqual(list(proy_sub.direcciones_intervinientes.values_list('pk', flat=True)), [subdir_1.pk])

        # 5. Supervisión: ASESORIA crea proyecto en area_a incluyendo a dir_otra_sec (de area_b)
        u_sec_b = User.objects.create_user('pm.sec_b', password='Password123!')
        PerfilUsuario.objects.create(user=u_sec_b, rol=PerfilUsuario.Rol.SECRETARIA, secretaria=self.area_b)
        self.client.force_login(self.u_ase)
        resp_superv = self.client.post(reverse('gestion:proyecto_create'), {
            'eje': self.eje.pk,
            'secretaria_responsable': self.area_a.pk,
            'nombre': 'Proyecto Supervisión B',
            'estado': Proyecto.Estado.EN_EJECUCION,
            'fecha_programada': (date.today() + timedelta(days=20)).isoformat(),
            'direcciones_intervinientes': [dir_otra_sec.pk],
        })
        self.assertEqual(resp_superv.status_code, 302)
        proy_sup = Proyecto.objects.get(nombre='Proyecto Supervisión B')

        # SECRETARIA de area_b lo ve en supervisión y recibe notificación, pero no puede editarlo
        self.assertTrue(puede(u_sec_b, 'ver_proyecto', proy_sup))
        self.assertFalse(puede(u_sec_b, 'editar_proyecto', proy_sup))
        self.assertTrue(Notificacion.objects.filter(usuario=u_sec_b).exists())

        self.client.force_login(u_sec_b)
        resp_list = self.client.get(reverse('gestion:proyecto_list') + '?bandeja=compartidas')
        self.assertContains(resp_list, 'EN SUPERVISIÓN')

        # 6. Bandejas Mi Bandeja vs Tareas Compartidas para Dirección colaboradora
        u_dir_b = User.objects.create_user('pm.dir_b', password='Password123!')
        PerfilUsuario.objects.create(
            user=u_dir_b, rol=PerfilUsuario.Rol.DIRECCION,
            secretaria=self.area_b, direccion=dir_otra_sec
        )
        t_ajena = Tarea.objects.create(
            proyecto=proy_sup, titulo='Tarea Ajena A', area_principal=self.area_a, direccion=self.dir_a
        )
        t_colab = Tarea.objects.create(
            proyecto=proy_sup, titulo='Tarea Colab B', area_principal=self.area_a, direccion=self.dir_a, es_otra=True
        )
        t_colab.direcciones_invitadas.add(dir_otra_sec)

        self.client.force_login(u_dir_b)
        resp_mia = self.client.get(reverse('tareas_lista') + '?bandeja=mia')
        self.assertNotContains(resp_mia, 'Tarea Ajena A')
        self.assertNotContains(resp_mia, 'Tarea Colab B')

        resp_comp = self.client.get(reverse('tareas_lista') + '?bandeja=compartidas')
        self.assertContains(resp_comp, 'Tarea Colab B')
        self.assertNotContains(resp_comp, 'Tarea Ajena A')

        self.assertFalse(puede(u_dir_b, 'editar_proyecto', proy_sup))
        self.assertEqual(self.client.get(reverse('gestion:proyecto_update', kwargs={'pk': proy_sup.pk})).status_code, 403)

        resp_proy_det = self.client.get(reverse('gestion:proyecto_detail', kwargs={'pk': proy_sup.pk}))
        self.assertContains(resp_proy_det, 'Tarea Ajena A')
        self.assertContains(resp_proy_det, 'Solo lectura')
        self.assertContains(resp_proy_det, 'Modo Colaborador')
        self.assertNotContains(resp_proy_det, 'Editar Proyecto')

        # 7. Bandeja Supervisión: DIRECCION ve su tarea en Mi Bandeja y la de su subdirección en Supervisión
        t_dir_propia = Tarea.objects.create(
            proyecto=proy_sup, titulo='Tarea Propia Dir A', area_principal=self.area_a, direccion=self.dir_a
        )
        t_subdir_hija = Tarea.objects.create(
            proyecto=proy_sup, titulo='Tarea Subdir Hija', area_principal=self.area_a, direccion=subdir_1
        )
        self.client.force_login(self.u_dir)
        resp_dir_mia = self.client.get(reverse('tareas_lista') + '?bandeja=mia')
        self.assertContains(resp_dir_mia, t_dir_propia.titulo)
        self.assertNotContains(resp_dir_mia, t_subdir_hija.titulo)
        self.assertContains(resp_dir_mia, 'Supervisión')

        resp_dir_sup = self.client.get(reverse('tareas_lista') + '?bandeja=supervision')
        self.assertContains(resp_dir_sup, t_subdir_hija.titulo)
        self.assertNotContains(resp_dir_sup, t_dir_propia.titulo)

        # SUBDIRECCION no ve pestaña Supervisión
        self.client.force_login(u_sub)
        resp_sub_mia = self.client.get(reverse('tareas_lista') + '?bandeja=mia')
        self.assertNotContains(resp_sub_mia, '?bandeja=supervision')

        # SECRETARIA ve tareas de sus direcciones/subdirecciones en Supervisión por defecto
        self.client.force_login(self.u_sec)
        resp_sec_def = self.client.get(reverse('tareas_lista'))
        self.assertContains(resp_sec_def, t_dir_propia.titulo)
        self.assertContains(resp_sec_def, t_subdir_hija.titulo)

        # SECRETARIA de area_b supervisa la tarea colaborativa de su dirección (no en Tareas Compartidas)
        self.client.force_login(u_sec_b)
        resp_sec_b_sup = self.client.get(reverse('tareas_lista') + '?bandeja=supervision')
        self.assertContains(resp_sec_b_sup, t_colab.titulo)
        resp_sec_b_comp = self.client.get(reverse('tareas_lista') + '?bandeja=compartidas')
        self.assertNotContains(resp_sec_b_comp, t_colab.titulo)

        # INTENDENCIA / ASESORIA / DEV ven listado unificado sin pestañas de bandeja
        self.client.force_login(self.u_int)
        resp_int_t = self.client.get(reverse('tareas_lista'))
        self.assertNotContains(resp_int_t, 'Mi Bandeja')
        self.assertContains(resp_int_t, t_dir_propia.titulo)
        self.assertContains(resp_int_t, t_colab.titulo)
        resp_int_p = self.client.get(reverse('gestion:proyecto_list'))
        self.assertNotContains(resp_int_p, 'Mis Proyectos')
        self.assertContains(resp_int_p, proy_sup.nombre)

    def test_admin_cascada_dependencias(self):
        """Endpoint de cascada, vista de alta de usuario y PerfilUsuarioAdminForm funcionan correctamente."""
        subdir = Direccion.objects.create(
            area=self.area_a,
            nombre='Subdirección de Tránsito y Transporte',
            tipo=Direccion.TipoDependencia.SUBDIRECCION,
            padre=self.dir_a,
        )
        self.client.force_login(self.u_dev)

        resp_add = self.client.get('/admin/auth/user/add/')
        self.assertEqual(resp_add.status_code, 200)
        self.assertIn('perfil_cascada.js', resp_add.content.decode('utf-8'))

        resp_api = self.client.get(reverse('api_dependencias_cascada'))
        self.assertEqual(resp_api.status_code, 200)
        deps = resp_api.json()['dependencias']
        item_sub = next((d for d in deps if d['id'] == subdir.pk), None)
        self.assertIsNotNone(item_sub)
        self.assertEqual(item_sub['padre_id'], self.dir_a.pk)
        self.assertEqual(item_sub['area_id'], self.area_a.pk)

        u_nuevo = User.objects.create_user('pm.transito', password='Password123!')
        form = PerfilUsuarioAdminForm(data={
            'user': u_nuevo.pk,
            'rol': PerfilUsuario.Rol.SUBDIRECCION,
            'secretaria': self.area_a.pk,
            'direccion': self.dir_a.pk,
            'subdireccion': subdir.pk,
            'telefono': '',
            'activo': True,
        })
        self.assertTrue(form.is_valid(), form.errors)
        perfil = form.save()
        self.assertEqual(perfil.direccion_id, subdir.pk)
        self.assertEqual(perfil.area_id, self.area_a.pk)

        form_edit = PerfilUsuarioAdminForm(instance=perfil)
        self.assertEqual(form_edit.initial['direccion'], self.dir_a.pk)
        self.assertEqual(form_edit.initial['subdireccion'], subdir.pk)

    def test_limpiar_y_cargar_organigrama(self):
        """El comando limpia todo excepto superusuarios y carga el organigrama oficial."""
        call_command('limpiar_y_cargar_organigrama')

        self.assertTrue(User.objects.filter(username='pm.dev', is_superuser=True).exists())
        self.assertEqual(User.objects.filter(is_superuser=False).count(), 0)
        self.assertEqual(Area.objects.count(), 6)

        sub_transito = Direccion.objects.get(nombre='Subdirección de Tránsito y Transporte')
        self.assertIsNotNone(sub_transito.padre)
        self.assertEqual(sub_transito.padre.nombre, 'Dirección General de Servicios Públicos')
        self.assertEqual(sub_transito.tipo, Direccion.TipoDependencia.SUBDIRECCION)

    def test_seguimiento_exige_cambio_de_pendiente(self):
        """Al registrar seguimiento de una tarea en Pendiente (0%), exige cambiar el estado."""
        from decimal import Decimal
        from gestion.forms import SeguimientoRapidoForm
        t = Tarea.objects.create(
            proyecto=self.proy_a,
            titulo='Tarea en cero',
            area_principal=self.area_a,
            direccion=self.dir_a,
            estado=Tarea.ESTADO_PENDIENTE,
        )
        form_err = SeguimientoRapidoForm(instance=t, data={
            'estado': Tarea.ESTADO_PENDIENTE,
            'porcentaje_general': '20',
            'porcentaje_fisico': '20',
            'monto_devengado': '0',
            'monto_pagado': '0',
            'pagos_en_tramite': '0',
            'mensaje': 'Inicio de trabajos',
        })
        self.assertFalse(form_err.is_valid())
        self.assertIn('estado', form_err.errors)

        form_ok = SeguimientoRapidoForm(instance=t, data={
            'estado': Tarea.ESTADO_EN_EJECUCION,
            'porcentaje_general': '20',
            'porcentaje_fisico': '20',
            'monto_devengado': '0',
            'monto_pagado': '0',
            'pagos_en_tramite': '0',
            'mensaje': 'Inicio de trabajos',
        })
        self.assertTrue(form_ok.is_valid(), form_ok.errors)

        form_sin_mca = SeguimientoRapidoForm(instance=t, data={
            'estado': Tarea.ESTADO_EN_EJECUCION,
            'porcentaje_general': '20',
            'porcentaje_fisico': '20',
            'monto_devengado': '1000',
            'monto_pagado': '0',
            'pagos_en_tramite': '0',
            'mensaje': 'Intento con MCA cero',
        })
        self.assertFalse(form_sin_mca.is_valid())
        self.assertIn('monto_devengado', form_sin_mca.errors)

        t_con_mca = Tarea.objects.create(
            proyecto=self.proy_a,
            titulo='Tarea con MCA',
            area_principal=self.area_a,
            direccion=self.dir_a,
            estado=Tarea.ESTADO_EN_EJECUCION,
            presupuesto_oficial=Decimal('1000.00'),
            monto_adjudicado=Decimal('1000.00'),
        )
        form_tramite_err = SeguimientoRapidoForm(instance=t_con_mca, data={
            'estado': Tarea.ESTADO_EN_EJECUCION,
            'porcentaje_general': '100',
            'porcentaje_fisico': '100',
            'monto_devengado': '1000',
            'monto_pagado': '1000',
            'pagos_en_tramite': '2',
            'mensaje': 'Intento con tramite excedido',
        })
        self.assertFalse(form_tramite_err.is_valid())
        self.assertIn('pagos_en_tramite', form_tramite_err.errors)

        form_tramite_ok = SeguimientoRapidoForm(instance=t_con_mca, data={
            'estado': Tarea.ESTADO_EN_EJECUCION,
            'porcentaje_general': '80',
            'porcentaje_fisico': '80',
            'monto_devengado': '1000',
            'monto_pagado': '800',
            'pagos_en_tramite': '200',
            'mensaje': 'Tramite dentro del devengado',
        })
        self.assertTrue(form_tramite_ok.is_valid(), form_tramite_ok.errors)

        t_fin_prio = Tarea.objects.create(
            proyecto=self.proy_a,
            titulo='Tarea Prio Finalizada',
            area_principal=self.area_a,
            direccion=self.dir_a,
            estado=Tarea.ESTADO_FINALIZADA,
            prioritario_intendencia=True,
        )
        form_fin = SeguimientoRapidoForm(instance=t_fin_prio, usuario=self.u_sec)
        choices_dict = dict(form_fin.fields['estado'].choices)
        self.assertIn(Tarea.ESTADO_FINALIZADA, choices_dict)
        self.assertTrue(form_fin.fields['estado'].disabled)

        # SECRETARIA no ve el formulario editable en tarea FINALIZADA; ASESORIA sí
        self.client.force_login(self.u_sec)
        resp_fin_sec = self.client.get(reverse('tarea_seguimiento', kwargs={'pk': t_fin_prio.pk}))
        self.assertNotContains(resp_fin_sec, 'Registrar Seguimiento')
        self.assertContains(resp_fin_sec, 'Finalizada')

        self.client.force_login(self.u_ase)
        resp_fin_ase = self.client.get(reverse('tarea_seguimiento', kwargs={'pk': t_fin_prio.pk}))
        self.assertContains(resp_fin_ase, 'Registrar Seguimiento')

    def test_panel_ejecutivo_filtros_por_rol_y_limite_columnas(self):
        """PanelEjecutivoView filtra según rol, limita a 5 por columna con 'Ver los N' y restringe a PUBLICO."""
        for i in range(6):
            Proyecto.objects.create(
                eje=self.eje,
                nombre=f'Proy En Ejecucion {i}',
                secretaria_responsable=self.area_a,
                estado=Proyecto.Estado.EN_EJECUCION,
            )

        # 1. INTENDENCIA: ve filtros globales, límite 5 de 6 y link 'Ver los 6'
        self.client.force_login(self.u_int)
        resp_int = self.client.get(reverse('panel_ejecutivo'))
        self.assertEqual(resp_int.status_code, 200)
        self.assertContains(resp_int, 'panelFiltroSecretaria')
        self.assertContains(resp_int, 'Mostrando 5 de 6')
        self.assertContains(resp_int, 'Ver los 6')

        # Con filtro por otra secretaría no debe mostrar los 6 proyectos EN_EJECUCION de area_a
        resp_int_fil = self.client.get(reverse('panel_ejecutivo') + f'?secretaria={self.area_b.pk}')
        grupo_en_ej = next(g for g in resp_int_fil.context['proyectos_por_estado'] if g['codigo'] == Proyecto.Estado.EN_EJECUCION)
        self.assertEqual(grupo_en_ej['total'], 0)

        # 2. SECRETARIA: ve filtro de Alcance y NO ve selector de Secretaría global
        self.client.force_login(self.u_sec)
        resp_sec = self.client.get(reverse('panel_ejecutivo'))
        self.assertEqual(resp_sec.status_code, 200)
        self.assertNotContains(resp_sec, 'id="panelFiltroSecretaria"')
        self.assertContains(resp_sec, 'Solo Mi Bandeja / Propios')

        # 3. PUBLICO: solo accede a Estadísticas (Panel redirige a Estadísticas y módulos operativos devuelven 403)
        self.client.force_login(self.u_pub)
        resp_pub = self.client.get(reverse('panel_ejecutivo'))
        self.assertRedirects(resp_pub, reverse('gestion:estadisticas_dashboard'))
        self.assertEqual(self.client.get(reverse('gestion:proyecto_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('tareas_lista')).status_code, 403)
        self.assertEqual(self.client.get(reverse('notificaciones_lista')).status_code, 403)
        self.assertEqual(self.client.get(reverse('gestion:estadisticas_dashboard')).status_code, 200)

    def test_flujo_notificaciones_autolectura_y_respuestas(self):
        """Valida notificación de 'requiere_respuesta', auto-lectura al abrir destino y filtros del centro."""
        from gestion.models import ComentarioActualizacion
        proy_plan = Proyecto.objects.create(
            eje=self.eje,
            nombre='Proyecto Planificado Inicio Auto',
            secretaria_responsable=self.area_a,
            estado=Proyecto.Estado.PLANIFICADO,
        )
        t_notif = Tarea.objects.create(
            proyecto=proy_plan,
            titulo='Tarea Notif Respuesta',
            area_principal=self.area_a,
            direccion=self.dir_a,
            estado=Tarea.ESTADO_PENDIENTE,
        )

        # 1. Dirección envía seguimiento marcando requiere_respuesta=True -> notifica a Secretaría y pasa proyecto a EN_EJECUCION
        self.client.force_login(self.u_dir)
        resp_seg = self.client.post(reverse('tarea_seguimiento', kwargs={'pk': t_notif.pk}), {
            'tipo_accion': 'actualizar_seguimiento',
            'estado': Tarea.ESTADO_EN_EJECUCION,
            'porcentaje_general': '30',
            'porcentaje_fisico': '30',
            'monto_devengado': '0',
            'monto_pagado': '0',
            'pagos_en_tramite': '0',
            'mensaje': 'Necesitamos definición técnica',
            'requiere_respuesta': 'on',
        })
        self.assertEqual(resp_seg.status_code, 302)
        proy_plan.refresh_from_db()
        self.assertEqual(proy_plan.estado, Proyecto.Estado.EN_EJECUCION)
        self.assertIsNotNone(proy_plan.fecha_inicio_real)
        self.assertTrue(
            Notificacion.objects.filter(usuario=self.u_sec, leida=False, tipo=Notificacion.Tipo.SEGUIMIENTO).exists()
        )
        self.assertFalse(
            Notificacion.objects.filter(usuario=self.u_ase, tipo=Notificacion.Tipo.SEGUIMIENTO).exists()
        )

        # 2. Al abrir directamente la tarea, la notificación se marca leída automáticamente
        self.client.force_login(self.u_sec)
        self.client.get(reverse('tarea_seguimiento', kwargs={'pk': t_notif.pk}))
        self.assertFalse(
            Notificacion.objects.filter(
                usuario=self.u_sec,
                leida=False,
                url_destino=reverse('tarea_seguimiento', kwargs={'pk': t_notif.pk}),
            ).exists()
        )

        # 3. Al resolver el requerimiento, notifica al autor (u_dir)
        com = ComentarioActualizacion.objects.filter(tarea=t_notif, requiere_respuesta=True).first()
        self.client.post(reverse('tarea_seguimiento', kwargs={'pk': t_notif.pk}), {
            'tipo_accion': 'resolver_requerimiento',
            'comentario_id': com.pk,
        })
        self.assertTrue(
            Notificacion.objects.filter(usuario=self.u_dir, leida=False, titulo__icontains='Requerimiento resuelto').exists()
        )

        # 4. Filtros, paginación y archivar_leidas en Centro de Notificaciones
        resp_pend = self.client.get(reverse('notificaciones_lista') + '?estado=pendientes')
        self.assertEqual(resp_pend.status_code, 200)
        self.assertContains(resp_pend, 'Pendientes sin leer')
        self.client.force_login(self.u_sec)
        self.client.post(reverse('notificaciones_lista'), {'accion': 'archivar_leidas'})
        self.assertFalse(Notificacion.objects.filter(usuario=self.u_sec, leida=True, archivada=False).exists())
        resp_arch = self.client.get(reverse('notificaciones_lista') + '?estado=archivadas')
        self.assertEqual(resp_arch.status_code, 200)
        self.assertContains(resp_arch, 'Archivadas (')

        # 5. Roles globales (INTENDENCIA / ASESORIA) pueden filtrar notificaciones por secretaría, dirección y proyecto
        proy_b_fil = Proyecto.objects.create(
            eje=self.eje,
            nombre='Proyecto B Filtro Notif',
            secretaria_responsable=self.area_b,
        )
        Notificacion.objects.create(
            usuario=self.u_int,
            tipo=Notificacion.Tipo.PARA_VALIDAR,
            titulo='Validar Proyecto A',
            mensaje='Detalle A',
            url_destino=reverse('gestion:proyecto_detail', kwargs={'pk': proy_plan.pk}),
        )
        Notificacion.objects.create(
            usuario=self.u_int,
            tipo=Notificacion.Tipo.PARA_VALIDAR,
            titulo='Validar Proyecto B',
            mensaje='Detalle B',
            url_destino=reverse('gestion:proyecto_detail', kwargs={'pk': proy_b_fil.pk}),
        )
        self.client.force_login(self.u_int)
        resp_int_fil = self.client.get(reverse('notificaciones_lista') + f'?secretaria={self.area_a.pk}&proyecto={proy_plan.pk}')
        self.assertContains(resp_int_fil, 'Validar Proyecto A')
        self.assertNotContains(resp_int_fil, 'Validar Proyecto B')

    def test_tarea_form_acotado_a_proyecto_para_roles_superiores(self):
        from gestion.forms import TareaForm

        dir_a2 = Direccion.objects.create(area=self.area_a, nombre='Dirección A2 No Vinculada')
        dir_b1 = Direccion.objects.create(area=self.area_b, nombre='Dirección B1 Vinculada')

        # 1. Proyecto con direcciones intervinientes explícitas (dir_a y dir_b1)
        proy_con_interv = Proyecto.objects.create(
            eje=self.eje,
            nombre='Proyecto Con Intervinientes',
            secretaria_responsable=self.area_a,
        )
        proy_con_interv.direcciones_intervinientes.add(self.dir_a, dir_b1)

        form_ase = TareaForm(usuario=self.u_ase, initial={'proyecto': proy_con_interv.pk})
        areas_ids = set(form_ase.fields['area_principal'].queryset.values_list('pk', flat=True))
        dirs_ids = set(form_ase.fields['direccion'].queryset.values_list('pk', flat=True))
        self.assertEqual(areas_ids, {self.area_a.pk, self.area_b.pk})
        self.assertEqual(dirs_ids, {self.dir_a.pk, dir_b1.pk})
        self.assertNotIn(dir_a2.pk, dirs_ids)

        # 2. Respaldo: Proyecto SIN direcciones intervinientes cargadas -> usa direcciones de Secretaria Responsable
        proy_sin_interv = Proyecto.objects.create(
            eje=self.eje,
            nombre='Proyecto Sin Intervinientes',
            secretaria_responsable=self.area_a,
        )
        form_respaldo = TareaForm(usuario=self.u_ase, initial={'proyecto': proy_sin_interv.pk})
        self.assertEqual(
            set(form_respaldo.fields['area_principal'].queryset.values_list('pk', flat=True)),
            {self.area_a.pk},
        )
        dirs_respaldo = set(form_respaldo.fields['direccion'].queryset.values_list('pk', flat=True))
        self.assertIn(self.dir_a.pk, dirs_respaldo)
        self.assertIn(dir_a2.pk, dirs_respaldo)
        self.assertNotIn(dir_b1.pk, dirs_respaldo)

    def test_tarea_form_fecha_limite_obligatoria_y_no_supera_proyecto(self):
        from gestion.forms import TareaForm

        hoy = date.today()
        proy = Proyecto.objects.create(
            eje=self.eje,
            nombre='Proyecto Tope Fecha',
            secretaria_responsable=self.area_a,
            fecha_programada=hoy + timedelta(days=10),
        )

        # 1. Sin fecha_limite -> inválido
        form_sin_fecha = TareaForm(usuario=self.u_ase, data={
            'proyecto': proy.pk,
            'titulo': 'Tarea sin fecha',
            'area_principal': self.area_a.pk,
            'estado': Tarea.ESTADO_PENDIENTE,
            'prioridad': 'MEDIA',
            'modalidad_beneficiarios': Tarea.MODALIDAD_VIVIENDAS,
            'viviendas_directas': 10,
        })
        self.assertFalse(form_sin_fecha.is_valid())
        self.assertIn('fecha_limite', form_sin_fecha.errors)

        # 2. fecha_limite posterior a fecha_programada del proyecto -> inválido
        form_pasada = TareaForm(usuario=self.u_ase, data={
            'proyecto': proy.pk,
            'titulo': 'Tarea fecha pasada',
            'area_principal': self.area_a.pk,
            'estado': Tarea.ESTADO_PENDIENTE,
            'prioridad': 'MEDIA',
            'modalidad_beneficiarios': Tarea.MODALIDAD_VIVIENDAS,
            'viviendas_directas': 10,
            'fecha_limite': (hoy + timedelta(days=15)).isoformat(),
        })
        self.assertFalse(form_pasada.is_valid())
        self.assertIn('fecha_limite', form_pasada.errors)

        # 3. fecha_limite <= fecha_programada del proyecto -> válido
        form_ok = TareaForm(usuario=self.u_ase, data={
            'proyecto': proy.pk,
            'titulo': 'Tarea fecha ok',
            'area_principal': self.area_a.pk,
            'estado': Tarea.ESTADO_PENDIENTE,
            'prioridad': 'MEDIA',
            'modalidad_beneficiarios': Tarea.MODALIDAD_VIVIENDAS,
            'viviendas_directas': 10,
            'fecha_limite': (hoy + timedelta(days=10)).isoformat(),
        })
        self.assertTrue(form_ok.is_valid(), form_ok.errors)

    def test_expiracion_sesion_por_inactividad(self):
        import time

        self.client.force_login(self.u_ase)
        # Simular última actividad hace 31 minutos (> 1800s)
        session = self.client.session
        session['_last_activity_ts'] = int(time.time()) - 1860
        session.save()

        resp = self.client.get(reverse('panel_ejecutivo'), follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.context['user'].is_authenticated)
        self.assertContains(resp, '30 minutos de inactividad')
