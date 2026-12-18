from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from gestion.models import Area, AuditLog, Barrio, Direccion, Eje, PerfilUsuario


class AdminTecnicoTests(TestCase):
    """Pruebas del Módulo de Administración Técnica exclusivo para rol DEV."""

    def setUp(self):
        self.dev_user = User.objects.create_superuser(
            username='dev_admin',
            email='dev@malagueno.gob.ar',
            password='devpassword123',
        )
        self.area = Area.objects.create(
            nombre='Secretaría de Obras',
            codigo='OBRAS',
            responsable_nombre='Sec. Test',
            activo=True,
        )
        self.direccion = Direccion.objects.create(
            area=self.area,
            tipo=Direccion.TipoDependencia.DIRECCION,
            nombre='Dirección de Vialidad',
            activo=True,
        )
        self.subdireccion = Direccion.objects.create(
            area=self.area,
            tipo=Direccion.TipoDependencia.SUBDIRECCION,
            padre=self.direccion,
            nombre='Subdirección de Señalización',
            activo=True,
        )

    def _crear_usuario_rol(self, username, rol, secretaria=None, direccion=None):
        u = User.objects.create_user(username=username, password='pass123456')
        PerfilUsuario.objects.create(
            user=u,
            rol=rol,
            secretaria=secretaria,
            area=secretaria,
            direccion=direccion,
            activo=True,
        )
        return u

    def test_acceso_restringido_solo_dev(self):
        roles_no_dev = [
            ('u_intendencia', PerfilUsuario.Rol.INTENDENCIA, None, None),
            ('u_asesoria', PerfilUsuario.Rol.ASESORIA, None, None),
            ('u_secretaria', PerfilUsuario.Rol.SECRETARIA, self.area, None),
            ('u_direccion', PerfilUsuario.Rol.DIRECCION, self.area, self.direccion),
            ('u_publico', PerfilUsuario.Rol.PUBLICO, None, None),
        ]
        url_home = reverse('admin_tecnico_home')
        for uname, rol, sec, dep in roles_no_dev:
            self._crear_usuario_rol(uname, rol, sec, dep)
            self.client.login(username=uname, password='pass123456')
            resp = self.client.get(url_home)
            self.assertEqual(resp.status_code, 403, f"El rol {rol} debería recibir 403")
            self.client.logout()

        self.client.login(username='dev_admin', password='devpassword123')
        resp_dev = self.client.get(url_home)
        self.assertEqual(resp_dev.status_code, 200)

    def test_crud_y_toggle_usuario_operativo_con_cascada(self):
        self.client.login(username='dev_admin', password='devpassword123')

        # Alta con rol SUBDIRECCION y cascada completa
        resp_create = self.client.post(
            reverse('admin_tecnico_usuario_create'),
            data={
                'username': 'operador.sub',
                'first_name': 'Lucía',
                'last_name': 'Gómez',
                'email': 'lucia@malagueno.gob.ar',
                'telefono': '3511234567',
                'rol': PerfilUsuario.Rol.SUBDIRECCION,
                'secretaria': self.area.pk,
                'direccion': self.direccion.pk,
                'subdireccion': self.subdireccion.pk,
                'password': 'claveInicial123',
                'password_confirm': 'claveInicial123',
                'is_active': 'on',
            },
            follow=True,
        )
        self.assertEqual(resp_create.status_code, 200)

        nuevo_user = User.objects.get(username='operador.sub')
        self.assertFalse(nuevo_user.is_superuser)
        self.assertFalse(nuevo_user.is_staff)
        self.assertTrue(nuevo_user.is_active)
        self.assertEqual(nuevo_user.perfil.rol, PerfilUsuario.Rol.SUBDIRECCION)
        self.assertEqual(nuevo_user.perfil.secretaria_id, self.area.pk)
        self.assertEqual(nuevo_user.perfil.direccion_id, self.subdireccion.pk)

        # Edición cambiando a rol DIRECCION
        resp_edit = self.client.post(
            reverse('admin_tecnico_usuario_update', args=[nuevo_user.pk]),
            data={
                'username': 'operador.sub',
                'first_name': 'Lucía Editada',
                'last_name': 'Gómez',
                'email': 'lucia@malagueno.gob.ar',
                'telefono': '3519999999',
                'rol': PerfilUsuario.Rol.DIRECCION,
                'secretaria': self.area.pk,
                'direccion': self.direccion.pk,
                'subdireccion': '',
                'is_active': 'on',
            },
            follow=True,
        )
        self.assertEqual(resp_edit.status_code, 200)
        nuevo_user.refresh_from_db()
        nuevo_user.perfil.refresh_from_db()
        self.assertEqual(nuevo_user.first_name, 'Lucía Editada')
        self.assertEqual(nuevo_user.perfil.rol, PerfilUsuario.Rol.DIRECCION)
        self.assertEqual(nuevo_user.perfil.direccion_id, self.direccion.pk)

        # Cambio de contraseña
        resp_pw = self.client.post(
            reverse('admin_tecnico_usuario_password', args=[nuevo_user.pk]),
            data={
                'nueva_password': 'NuevaClave456!',
                'confirmar_password': 'NuevaClave456!',
            },
            follow=True,
        )
        self.assertEqual(resp_pw.status_code, 200)
        nuevo_user.refresh_from_db()
        self.assertTrue(nuevo_user.check_password('NuevaClave456!'))

        # Toggle desactivación lógica
        resp_toggle = self.client.post(
            reverse('admin_tecnico_usuario_toggle', args=[nuevo_user.pk]),
            follow=True,
        )
        self.assertEqual(resp_toggle.status_code, 200)
        nuevo_user.refresh_from_db()
        nuevo_user.perfil.refresh_from_db()
        self.assertFalse(nuevo_user.is_active)
        self.assertFalse(nuevo_user.perfil.activo)

    def test_organigrama_barrios_y_auditoria_eje(self):
        self.client.login(username='dev_admin', password='devpassword123')

        # Alta y edición de Secretaría
        resp_sec = self.client.post(
            reverse('admin_tecnico_area_create'),
            data={
                'nombre': 'Secretaría de Ambiente',
                'codigo': 'AMB',
                'responsable_nombre': 'Ana Ruiz',
                'color_identificador': '#16a34a',
                'activo': 'on',
            },
            follow=True,
        )
        self.assertEqual(resp_sec.status_code, 200)
        sec_amb = Area.objects.get(codigo='AMB')

        # Edición de Secretaría ingresando color por código hexadecimal sin '#'
        resp_sec_edit = self.client.post(
            reverse('admin_tecnico_area_update', args=[sec_amb.pk]),
            data={
                'nombre': 'Secretaría de Ambiente',
                'codigo': 'AMB',
                'responsable_nombre': 'Ana Ruiz',
                'color_identificador': '2563EB',
                'activo': 'on',
            },
            follow=True,
        )
        self.assertEqual(resp_sec_edit.status_code, 200)
        sec_amb.refresh_from_db()
        self.assertEqual(sec_amb.color_identificador, '#2563eb')

        # Toggle Secretaría
        self.client.post(reverse('admin_tecnico_area_toggle', args=[sec_amb.pk]))
        sec_amb.refresh_from_db()
        self.assertFalse(sec_amb.activo)

        # Alta de Dirección y Subdirección
        resp_dir = self.client.post(
            reverse('admin_tecnico_dir_create'),
            data={
                'area': sec_amb.pk,
                'tipo': Direccion.TipoDependencia.DIRECCION,
                'padre': '',
                'nombre': 'Dirección de Parques',
                'responsable_nombre': 'Carlos Paz',
                'orden': 1,
                'activo': 'on',
            },
            follow=True,
        )
        self.assertEqual(resp_dir.status_code, 200)
        dir_parques = Direccion.objects.get(nombre='Dirección de Parques')

        resp_sub = self.client.post(
            reverse('admin_tecnico_dir_create'),
            data={
                'area': sec_amb.pk,
                'tipo': Direccion.TipoDependencia.SUBDIRECCION,
                'padre': dir_parques.pk,
                'nombre': 'Subdirección de Arbolado',
                'responsable_nombre': 'Marta López',
                'orden': 2,
                'activo': 'on',
            },
            follow=True,
        )
        self.assertEqual(resp_sub.status_code, 200)
        sub_arb = Direccion.objects.get(nombre='Subdirección de Arbolado')

        # Toggle Subdirección
        self.client.post(reverse('admin_tecnico_dir_toggle', args=[sub_arb.pk]))
        sub_arb.refresh_from_db()
        self.assertFalse(sub_arb.activo)

        # Alta y edición de Barrio
        resp_barrio = self.client.post(
            reverse('admin_tecnico_barrio_create'),
            data={
                'nombre': 'Barrio Nuevo Test',
                'tipo_urbanizacion': Barrio.TIPO_ABIERTO,
                'cantidad_viviendas': 120,
                'poblacion_estimada': 450,
            },
            follow=True,
        )
        self.assertEqual(resp_barrio.status_code, 200)
        barrio = Barrio.objects.get(nombre='Barrio Nuevo Test')
        self.client.post(
            reverse('admin_tecnico_barrio_update', args=[barrio.pk]),
            data={
                'nombre': 'Barrio Nuevo Actualizado',
                'tipo_urbanizacion': Barrio.TIPO_ABIERTO,
                'cantidad_viviendas': 130,
                'poblacion_estimada': 480,
            },
            follow=True,
        )
        barrio.refresh_from_db()
        self.assertEqual(barrio.nombre, 'Barrio Nuevo Actualizado')

        # Auditoría automática de Eje
        eje = Eje.objects.create(nombre='Eje Ambiental', descripcion='Eje de prueba', activo=True)
        eje.nombre = 'Eje Ambiental Actualizado'
        eje.activo = False
        eje.save()

        self.assertTrue(AuditLog.objects.filter(entidad='eje', entidad_id=eje.pk, accion=AuditLog.ACCION_CREACION).exists())
        self.assertTrue(AuditLog.objects.filter(entidad='eje', entidad_id=eje.pk, campo_modificado='activo').exists())

        # Vista de auditoría filtrada por entidad eje
        resp_aud = self.client.get(reverse('admin_tecnico_auditoria'), {'entidad': 'eje'})
        self.assertEqual(resp_aud.status_code, 200)
        self.assertContains(resp_aud, f'#{eje.pk}')

        # Los movimientos de DEV (usuarios, áreas, direcciones, barrios) quedan registrados con usuario=DEV
        self.assertTrue(AuditLog.objects.filter(usuario=self.dev_user, entidad='area', entidad_id=sec_amb.pk).exists())
        self.assertTrue(AuditLog.objects.filter(usuario=self.dev_user, entidad='direccion', entidad_id=dir_parques.pk).exists())
        self.assertTrue(AuditLog.objects.filter(usuario=self.dev_user, entidad='barrio', entidad_id=barrio.pk).exists())
        resp_aud_dev = self.client.get(reverse('admin_tecnico_auditoria'), {'usuario': self.dev_user.pk})
        self.assertEqual(resp_aud_dev.status_code, 200)
        self.assertContains(resp_aud_dev, 'DEV · Superusuario')
