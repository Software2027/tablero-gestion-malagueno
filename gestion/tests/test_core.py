from django.test import TestCase
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from datetime import date, timedelta
from decimal import Decimal
from gestion.models import Area, Direccion, PerfilUsuario, Barrio, Tarea, Eje, Proyecto
from gestion.utils import (
    calcular_semaforo_area, consolidar_metricas_financieras,
    SEMAFORO_VERDE, SEMAFORO_AMARILLO, SEMAFORO_ROJO, SEMAFORO_GRIS
)
from gestion.forms import TareaForm, ValidacionResolucionForm


class ReglasNegocioTestCase(TestCase):
    def setUp(self):
        self.area_obras = Area.objects.create(
            codigo='SEC_OBRAS',
            nombre='Secretaría de Obras Públicas',
            responsable_nombre='Ing. Rossi'
        )
        self.barrio = Barrio.objects.create(
            nombre='Yocsina Test',
            cantidad_viviendas=100
        )
        self.user_secretario = User.objects.create_user(
            username='test.obras',
            password='Password123!'
        )
        self.perfil = PerfilUsuario.objects.create(
            user=self.user_secretario,
            rol=PerfilUsuario.ROL_SECRETARIA,
            area=self.area_obras
        )
        self.eje_default = Eje.objects.create(nombre='Eje Base Test')
        self.proyecto_default = Proyecto.objects.create(
            eje=self.eje_default,
            nombre='Proyecto Base Test',
            secretaria_responsable=self.area_obras,
            fecha_programada=date.today() + timedelta(days=30),
        )

    def test_calculo_financiero_y_beneficiarios(self):
        tarea = Tarea.objects.create(
            proyecto=self.proyecto_default,
            titulo='Obra Test Pavimento',
            area_principal=self.area_obras,
            monto_adjudicado=Decimal('10000000.00'),
            redeterminaciones=Decimal('1000000.00'),
            ampliaciones=Decimal('500000.00'),
            monto_devengado=Decimal('6000000.00'),
            monto_pagado=Decimal('4000000.00'),
            barrio_principal=self.barrio,
            modalidad_beneficiarios=Tarea.MODALIDAD_VIVIENDAS,
            cantidad_beneficiarios_input=200
        )

        # MCA = 10M + 1M + 0.5M = 11.5M
        self.assertEqual(tarea.monto_contractual_actualizado, Decimal('11500000.00'))
        # Devengado pendiente = 6M - 4M = 2M
        self.assertEqual(tarea.devengado_pendiente_pago, Decimal('2000000.00'))
        # Avance financiero = (4M / 11.5M) * 100 = 34.78%
        self.assertEqual(tarea.porcentaje_financiero, Decimal('34.78'))
        # Beneficiarios = 200 * 3.5 = 700
        self.assertEqual(tarea.beneficiarios_calculados, 700)

    def test_semaforo_salud_operativa(self):
        # 1. Al crear una tarea en ejecución con fecha a 30 días -> SEMAFORO_VERDE
        tarea = Tarea.objects.create(
            proyecto=self.proyecto_default,
            titulo='Obra Verde',
            area_principal=self.area_obras,
            estado=Tarea.ESTADO_EN_EJECUCION,
            fecha_limite=date.today() + timedelta(days=30)
        )
        res = calcular_semaforo_area(self.area_obras)
        self.assertEqual(res['estado'], SEMAFORO_VERDE)

        # 2. Si se bloquea -> SEMAFORO_AMARILLO
        tarea.estado = Tarea.ESTADO_BLOQUEADA
        tarea.observaciones = 'Bloqueo por lluvia extrema'
        tarea.save()
        res = calcular_semaforo_area(self.area_obras)
        self.assertEqual(res['estado'], SEMAFORO_AMARILLO)

        # 3. Si la fecha límite expiró -> SEMAFORO_ROJO
        tarea.fecha_limite = date.today() - timedelta(days=1)
        tarea.save()
        res = calcular_semaforo_area(self.area_obras)
        self.assertEqual(res['estado'], SEMAFORO_ROJO)

    def test_validacion_formulario_contable(self):
        # Monto pagado mayor a devengado debe dar error
        form_data = {
            'proyecto': self.proyecto_default.pk,
            'titulo': 'Tarea Inconsistente',
            'area_principal': self.area_obras.pk,
            'estado': Tarea.ESTADO_EN_EJECUCION,
            'monto_adjudicado': '100000.00',
            'monto_devengado': '50000.00',
            'monto_pagado': '80000.00',  # Pagado > Devengado: Inválido
        }
        form = TareaForm(data=form_data, usuario=self.user_secretario)
        self.assertFalse(form.is_valid())
        self.assertIn('monto_pagado', form.errors)

    def test_validacion_resolucion_rechazo(self):
        # Rechazar sin motivo debe ser inválido
        form = ValidacionResolucionForm(data={'accion': 'RECHAZAR', 'motivo_rechazo': ''})
        self.assertFalse(form.is_valid())
        self.assertIn('motivo_rechazo', form.errors)

        # Rechazar con motivo debe ser válido
        form_ok = ValidacionResolucionForm(data={'accion': 'RECHAZAR', 'motivo_rechazo': 'Falta certificación de obra'})
        self.assertTrue(form_ok.is_valid())

    def test_vistas_principales(self):
        # 1. Login público
        resp_login = self.client.get('/login/')
        self.assertEqual(resp_login.status_code, 200)

        # 2. Panel ejecutivo sin autenticación redirige al login
        resp_panel_anon = self.client.get('/')
        self.assertEqual(resp_panel_anon.status_code, 302)

        # 3. Autenticación y acceso a vistas
        self.client.login(username='test.obras', password='Password123!')

        resp_panel = self.client.get('/')
        self.assertEqual(resp_panel.status_code, 200)
        self.assertContains(resp_panel, 'Panel Ejecutivo de Control de Gestión')

        resp_tareas = self.client.get('/tareas/')
        self.assertEqual(resp_tareas.status_code, 200)
        self.assertContains(resp_tareas, 'Tareas y Proyectos de Gestión')

        resp_areas = self.client.get('/areas/')
        self.assertEqual(resp_areas.status_code, 200)
        self.assertContains(resp_areas, 'Directorio de Áreas y Secretarías')

    def test_audit_log_y_permisos_roles(self):
        # 1. Crear usuario Intendente y usuario otra secretaría
        area_hacienda = Area.objects.create(codigo='SEC_HACIENDA', nombre='Hacienda', responsable_nombre='Laura')
        user_hacienda = User.objects.create_user(username='test.hacienda', password='Password123!')
        PerfilUsuario.objects.create(user=user_hacienda, rol=PerfilUsuario.ROL_SECRETARIA, area=area_hacienda)

        user_intendente = User.objects.create_user(username='test.intendente', password='Password123!')
        PerfilUsuario.objects.create(user=user_intendente, rol=PerfilUsuario.ROL_INTENDENCIA)

        # Crear tarea en Obras
        tarea = Tarea.objects.create(
            proyecto=self.proyecto_default,
            titulo='Pavimento Obras',
            area_principal=self.area_obras,
            estado=Tarea.ESTADO_EN_EJECUCION,
            monto_adjudicado=Decimal('1000.00'),
            porcentaje_fisico=Decimal('20.00'),
        )

        # 2. Modificación con trazabilidad en AuditLog
        tarea._current_user = self.user_secretario
        tarea.porcentaje_fisico = Decimal('50.00')
        tarea.save()

        # Debe existir registro de auditoría para el campo porcentaje_fisico
        from gestion.models import AuditLog
        log = AuditLog.objects.filter(tarea=tarea, campo_modificado='porcentaje_fisico').first()
        self.assertIsNotNone(log)
        self.assertEqual(log.valor_anterior, '20.00')
        self.assertEqual(log.valor_nuevo, '50.00')
        self.assertEqual(log.usuario, self.user_secretario)

        # 3. Secretaría de Hacienda NO puede editar tarea de Obras (403 Forbidden)
        self.client.login(username='test.hacienda', password='Password123!')
        resp_forbidden = self.client.post(f'/tareas/{tarea.pk}/editar/', {
            'titulo': 'Hack intento',
            'area_principal': self.area_obras.pk,
            'estado': Tarea.ESTADO_EN_EJECUCION,
        })
        self.assertEqual(resp_forbidden.status_code, 403)

        # 4. Tarea prioritaria de Intendencia no puede ser validada por Secretaría
        tarea.prioritario_intendencia = True
        tarea.estado = Tarea.ESTADO_PARA_VALIDAR
        tarea.save()

        resp_val_sec = self.client.post(f'/tareas/{tarea.pk}/validar/', {'accion': 'APROBAR'})
        self.assertEqual(resp_val_sec.status_code, 403)

        # 5. Intendente sí puede validarla
        self.client.login(username='test.intendente', password='Password123!')
        resp_val_int = self.client.post(f'/tareas/{tarea.pk}/validar/', {'accion': 'APROBAR'})
        self.assertEqual(resp_val_int.status_code, 302)
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, Tarea.ESTADO_FINALIZADA)

    def test_reportes_exportaciones_y_respaldos(self):
        # 1. Crear usuario Intendente
        user_int = User.objects.create_user(username='admin.int', password='Password123!')
        PerfilUsuario.objects.create(user=user_int, rol=PerfilUsuario.ROL_INTENDENCIA)

        self.client.login(username='admin.int', password='Password123!')

        # Vista de Reportes
        resp_reportes = self.client.get('/reportes/')
        self.assertEqual(resp_reportes.status_code, 200)
        self.assertContains(resp_reportes, 'Reportes e Indicadores Consolidados')

        # Vista de Reporte Imprimible PDF
        resp_pdf = self.client.get('/reportes/imprimible/')
        self.assertEqual(resp_pdf.status_code, 200)

        # Exportar CSV
        resp_csv = self.client.get('/reportes/exportar/csv/')
        self.assertEqual(resp_csv.status_code, 200)
        self.assertIn('text/csv', resp_csv['Content-Type'])

        # Exportar JSON
        resp_json = self.client.get('/reportes/exportar/json/')
        self.assertEqual(resp_json.status_code, 200)
        self.assertIn('application/json', resp_json['Content-Type'])

        # Acceso a módulo de Respaldos (Intendencia: 200)
        resp_respaldo = self.client.get('/respaldo/')
        self.assertEqual(resp_respaldo.status_code, 200)

        # Generar respaldo completo JSON vía POST
        resp_dump = self.client.post('/respaldo/', {'accion': 'exportar_completo'})
        self.assertEqual(resp_dump.status_code, 200)
        self.assertIn('application/json', resp_dump['Content-Type'])

        # Secretaría bloqueada de acceder a /respaldo/ (403 Forbidden)
        self.client.login(username='test.obras', password='Password123!')
        resp_respaldo_sec = self.client.get('/respaldo/')
        self.assertEqual(resp_respaldo_sec.status_code, 403)

    def test_ciclo_vida_e2e_obra_publica(self):
        """
        Prueba Integral E2E:
        Pendiente -> En Ejecución -> Bloqueada -> En Ejecución -> Para Validar -> Finalizada
        """
        # 1. Crear usuario Intendente
        user_int = User.objects.create_user(username='intendente.e2e', password='Password123!')
        PerfilUsuario.objects.create(user=user_int, rol=PerfilUsuario.ROL_INTENDENCIA)

        # 2. Secretaría de Obras crea tarea
        self.client.login(username='test.obras', password='Password123!')
        resp_crear = self.client.post('/tareas/nueva/', {
            'proyecto': self.proyecto_default.pk,
            'titulo': 'Plan Asfalto Yocsina E2E',
            'area_principal': self.area_obras.pk,
            'estado': Tarea.ESTADO_PENDIENTE,
            'prioridad': Tarea.PRIORIDAD_ALTA,
            'fecha_limite': (date.today() + timedelta(days=15)).isoformat(),
            'monto_adjudicado': '10000000.00',
            'barrio_principal': self.barrio.pk,
            'modalidad_beneficiarios': Tarea.MODALIDAD_VIVIENDAS,
            'cantidad_beneficiarios_input': '100',
            'porcentaje_general': '0.00',
            'porcentaje_fisico': '0.00',
            'presupuesto_oficial': '0.00',
            'redeterminaciones': '0.00',
            'ampliaciones': '0.00',
            'monto_devengado': '0.00',
            'monto_pagado': '0.00',
            'pagos_en_tramite': '0.00',
        })
        self.assertEqual(resp_crear.status_code, 302)
        tarea = Tarea.objects.get(titulo='Plan Asfalto Yocsina E2E')
        self.assertEqual(tarea.estado, Tarea.ESTADO_PENDIENTE)

        # 3. Pasa a En Ejecución y carga de avances
        tarea.estado = Tarea.ESTADO_EN_EJECUCION
        tarea.porcentaje_fisico = Decimal('40.00')
        tarea.monto_devengado = Decimal('4000000.00')
        tarea.monto_pagado = Decimal('3000000.00')
        tarea.save()

        # 4. Bloqueo temporal por lluvia (con justificación)
        tarea.estado = Tarea.ESTADO_BLOQUEADA
        tarea.observaciones = 'Interrupción por intensas lluvias de 80mm'
        tarea.save()
        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, Tarea.ESTADO_BLOQUEADA)

        # 5. Finalización física de obra y pase a PARA_VALIDAR
        tarea.estado = Tarea.ESTADO_PARA_VALIDAR
        tarea.porcentaje_fisico = Decimal('100.00')
        tarea.monto_devengado = Decimal('10000000.00')
        tarea.monto_pagado = Decimal('10000000.00')
        tarea.prioritario_intendencia = True
        tarea.save()

        # 6. Secretaría intenta editar tarea en revisión -> redirigida con aviso (solo lectura)
        resp_edit_bloqueada = self.client.get(f'/tareas/{tarea.pk}/editar/')
        self.assertEqual(resp_edit_bloqueada.status_code, 302)

        # 7. Intendente valida y finaliza
        self.client.login(username='intendente.e2e', password='Password123!')
        resp_val = self.client.post(f'/tareas/{tarea.pk}/validar/', {'accion': 'APROBAR'})
        self.assertEqual(resp_val.status_code, 302)

        tarea.refresh_from_db()
        self.assertEqual(tarea.estado, Tarea.ESTADO_FINALIZADA)
        self.assertEqual(tarea.porcentaje_financiero, Decimal('100.00'))

    def test_limite_subida_archivos_40mb(self):
        """Valida rechazo de archivo > 40MB y aceptación de archivo permitido."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        from gestion.forms import ArchivoAdjuntoForm

        # Archivo simulado permitido (100 KB)
        archivo_valido = SimpleUploadedFile("acta.pdf", b"x" * 102400, content_type="application/pdf")
        form_ok = ArchivoAdjuntoForm(files={'archivo': archivo_valido})
        self.assertTrue(form_ok.is_valid())

        # Archivo simulado excedido (> 40MB = 45MB)
        archivo_pesado = SimpleUploadedFile("video_obra.mp4", b"dummy", content_type="video/mp4")
        archivo_pesado.size = 45 * 1024 * 1024  # 45 MB
        form_excedido = ArchivoAdjuntoForm(files={'archivo': archivo_pesado})
        self.assertFalse(form_excedido.is_valid())
        self.assertIn('archivo', form_excedido.errors)

    def test_secretaria_no_puede_finalizar_tarea_prioritaria(self):
        """Una secretaría no puede pasar directamente a FINALIZADA una tarea prioritaria para Intendencia."""
        from gestion.forms import TareaForm

        tarea_prioritaria = Tarea.objects.create(
            proyecto=self.proyecto_default,
            titulo="Obra Prioritaria Intendencia",
            area_principal=self.area_obras,
            prioritario_intendencia=True,
            estado=Tarea.ESTADO_EN_EJECUCION
        )

        form = TareaForm(
            data={
                'proyecto': self.proyecto_default.pk,
                'titulo': 'Obra Prioritaria Intendencia',
                'area_principal': self.area_obras.pk,
                'prioridad': Tarea.PRIORIDAD_ALTA,
                'estado': Tarea.ESTADO_FINALIZADA,  # Intento indebido
                'barrio_principal': self.barrio.pk,
                'modalidad_beneficiarios': Tarea.MODALIDAD_SIN_DATO,
            },
            instance=tarea_prioritaria,
            usuario=self.user_secretario
        )

        self.assertFalse(form.is_valid())
        self.assertIn('estado', form.errors)
        # Verificar que el selector excluye la opción FINALIZADA para la secretaría
        opciones_estado = [opt[0] for opt in form.fields['estado'].choices]
        self.assertNotIn(Tarea.ESTADO_FINALIZADA, opciones_estado)

    def test_admin_asignacion_rol_usuario(self):
        """Verifica que el admin permita asignar y visualizar el rol municipal de los usuarios."""
        from django.contrib.admin.sites import AdminSite
        from gestion.admin import CustomUserAdmin, PerfilUsuarioAdmin

        site = AdminSite()
        user_admin = CustomUserAdmin(User, site)
        perfil_admin = PerfilUsuarioAdmin(PerfilUsuario, site)

        # 1. El inline de PerfilUsuario está presente en CustomUserAdmin
        self.assertEqual(len(user_admin.inlines), 1)

        # 2. Métodos del list_display de CustomUserAdmin
        badge_html = user_admin.get_rol_badge(self.user_secretario)
        self.assertIn('Secretaría', badge_html)

        area_nombre = user_admin.get_area(self.user_secretario)
        self.assertEqual(area_nombre, self.area_obras.nombre)

        # 3. Edición directa en PerfilUsuarioAdmin
        self.assertIn('rol', perfil_admin.list_editable)
        self.assertIn('area', perfil_admin.list_editable)

    def test_fase0_jerarquia_eje_proyecto_tarea_y_roles(self):
        """Valida Eje -> Proyecto -> Tarea, Ampliaciones, Reconducciones, Roles y AuditLog."""
        from gestion.models import Eje, Proyecto, AmpliacionProyecto, ReconduccionTarea, AuditLog

        # 1. Rol DEV detectado por is_superuser sin perfil
        dev_user = User.objects.create_superuser(username='dev.admin', password='Password123!', email='dev@muni.gob.ar')
        self.assertEqual(PerfilUsuario.obtener_rol_efectivo(dev_user), PerfilUsuario.Rol.DEV)

        # 2. Crear Eje y Proyecto
        eje = Eje.objects.create(nombre='Infraestructura Urbana', descripcion='Obras viales y servicios')
        proyecto = Proyecto.objects.create(
            eje=eje,
            nombre='Pavimentación Integral',
            secretaria_responsable=self.area_obras,
            monto_base=Decimal('1000000.00'),
            fecha_programada=date.today() - timedelta(days=2),
            es_prioritario_intendencia=True,
            creado_por=dev_user
        )
        self.assertTrue(proyecto.esta_vencida)
        self.assertEqual(proyecto.prioridad_orden, 0)

        # 3. Tareas con distintos montos para validar avance_ponderado y prioridad_orden
        t1 = Tarea.objects.create(
            proyecto=proyecto,
            titulo='Tramo 1',
            area_principal=self.area_obras,
            monto_adjudicado=Decimal('300000.00'),
            porcentaje_general=Decimal('100.00'),
            estado=Tarea.ESTADO_FINALIZADA,
        )
        t2 = Tarea.objects.create(
            proyecto=proyecto,
            titulo='Tramo 2',
            area_principal=self.area_obras,
            monto_adjudicado=Decimal('100000.00'),
            porcentaje_general=Decimal('20.00'),
            estado=Tarea.ESTADO_EN_EJECUCION,
            es_otra=True,
        )
        # Avance ponderado = (100*300k + 20*100k) / 400k = 80.00
        self.assertEqual(proyecto.avance_ponderado, Decimal('80.00'))
        # t2 no vencida pero proyecto prioritario -> prioridad_orden = 1
        self.assertEqual(t2.prioridad_orden, 1)

        # 4. Ampliación y Reconducción sobre MCA calculado
        AmpliacionProyecto.objects.create(
            proyecto=proyecto,
            descripcion='Ampliación red pluvial',
            monto=Decimal('250000.00'),
            creado_por=dev_user
        )
        ReconduccionTarea.objects.create(
            tarea=t2,
            motivo='Ajuste de ítem',
            monto_ajuste=Decimal('-50000.00'),
            creado_por=dev_user
        )
        proyecto.limpiar_cache_financiero()
        # MCA = 1,000,000 + 250,000 + (-50,000) = 1,200,000
        self.assertEqual(proyecto.mca_calculado, Decimal('1200000.00'))

        # 5. AuditLog multi-entidad
        self.assertTrue(AuditLog.objects.filter(entidad=AuditLog.ENTIDAD_PROYECTO, entidad_id=proyecto.pk).exists())
        self.assertTrue(AuditLog.objects.filter(entidad=AuditLog.ENTIDAD_AMPLIACION).exists())
        self.assertTrue(AuditLog.objects.filter(entidad=AuditLog.ENTIDAD_RECONDUCCION).exists())

    def test_fase1_capa_rbac_permisos_y_vistas(self):
        """Valida matriz RBAC en utils.py, querysets filtrados, context processor y vistas."""
        from django.urls import reverse
        from gestion.models import Eje, Proyecto
        from gestion.utils import (
            get_rol, puede, queryset_proyectos_visibles, queryset_tareas_visibles
        )

        area_salud = Area.objects.create(codigo='SEC_SALUD', nombre='Secretaría de Salud', responsable_nombre='Dra. Gómez')
        dir_vial = Direccion.objects.create(area=self.area_obras, nombre='Dirección Vial')
        dir_hidraulica = Direccion.objects.create(area=self.area_obras, nombre='Dirección Hidráulica')

        u_dev = User.objects.create_superuser(username='rbac.dev', password='Password123!', email='d@m.ar')
        u_int = User.objects.create_user(username='rbac.int', password='Password123!')
        PerfilUsuario.objects.create(user=u_int, rol=PerfilUsuario.Rol.INTENDENCIA)

        u_ase = User.objects.create_user(username='rbac.ase', password='Password123!')
        PerfilUsuario.objects.create(user=u_ase, rol=PerfilUsuario.Rol.ASESORIA)

        u_dir = User.objects.create_user(username='rbac.dir', password='Password123!')
        PerfilUsuario.objects.create(user=u_dir, rol=PerfilUsuario.Rol.DIRECCION, secretaria=self.area_obras, direccion=dir_vial)

        u_pub = User.objects.create_user(username='rbac.pub', password='Password123!')
        PerfilUsuario.objects.create(user=u_pub, rol=PerfilUsuario.Rol.PUBLICO)

        u_sin_perfil = User.objects.create_user(username='rbac.sinperfil', password='Password123!')

        eje = Eje.objects.create(nombre='Eje RBAC')
        proy_salud = Proyecto.objects.create(
            eje=eje, nombre='Centro Salud', secretaria_responsable=area_salud,
            estado=Proyecto.Estado.FINALIZADO
        )
        proy_obras = Proyecto.objects.create(
            eje=eje, nombre='Pavimento Sur', secretaria_responsable=self.area_obras,
            estado=Proyecto.Estado.PARA_VALIDAR, es_prioritario_intendencia=True
        )

        # Tarea ajena a Obras pero con es_otra invitando a dir_vial (de Obras)
        t_otra = Tarea.objects.create(
            proyecto=proy_salud, titulo='Apoyo Vial en Centro Salud',
            area_principal=area_salud, es_otra=True, estado=Tarea.ESTADO_EN_EJECUCION
        )
        t_otra.direcciones_invitadas.add(dir_vial)

        # Tarea propia de dir_vial en proyecto prioritario
        t_dir = Tarea.objects.create(
            proyecto=proy_obras, titulo='Cordón Cuneta',
            area_principal=self.area_obras, direccion=dir_vial, estado=Tarea.ESTADO_FINALIZADA
        )
        # Tarea de otra dirección
        Tarea.objects.create(
            proyecto=proy_obras, titulo='Desagüe',
            area_principal=self.area_obras, direccion=dir_hidraulica, estado=Tarea.ESTADO_EN_EJECUCION
        )

        # 1. Roles y permisos clave
        self.assertEqual(get_rol(u_dev), PerfilUsuario.Rol.DEV)
        self.assertIsNone(get_rol(u_sin_perfil))
        self.assertTrue(puede(u_ase, 'gestionar_agenda'))
        self.assertFalse(puede(u_int, 'gestionar_agenda'))
        self.assertTrue(puede(u_int, 'ver_agenda'))
        self.assertFalse(puede(u_pub, 'ver_agenda'))

        # 2. Proyectos y tareas visibles
        self.assertIn(proy_salud, queryset_proyectos_visibles(u_pub))
        self.assertNotIn(proy_obras, queryset_proyectos_visibles(u_pub))
        self.assertIn(proy_salud, queryset_proyectos_visibles(self.user_secretario))  # invitado por es_otra
        self.assertIn(t_otra, queryset_tareas_visibles(u_dir))
        self.assertEqual(list(queryset_tareas_visibles(u_pub)), [t_dir])

        # 3. SECRETARIA no edita tarea es_otra ajena, pero sí actualiza seguimiento
        self.assertFalse(puede(self.user_secretario, 'editar_tarea', t_otra))
        self.assertTrue(puede(self.user_secretario, 'actualizar_seguimiento_tarea', t_otra))
        self.assertTrue(puede(u_dir, 'actualizar_seguimiento_tarea', t_otra))

        # 4. Prioritario intendencia no puede ser finalizado por SECRETARIA
        self.assertFalse(puede(self.user_secretario, 'finalizar_proyecto', proy_obras))
        self.assertTrue(puede(u_ase, 'validar_proyecto', proy_obras))

        # 5. Acceso HTTP a Datos y Respaldo (PUBLICO/SECRETARIA -> 403, INTENDENCIA -> 200)
        self.client.force_login(u_pub)
        resp_pub = self.client.get(reverse('datos_respaldo'))
        self.assertEqual(resp_pub.status_code, 403)

        self.client.force_login(u_int)
        resp_int = self.client.get(reverse('datos_respaldo'))
        self.assertEqual(resp_int.status_code, 200)

        # 6. Usuario sin perfil redirige a login
        self.client.force_login(u_sin_perfil)
        resp_sp = self.client.get(reverse('panel_ejecutivo'))
        self.assertEqual(resp_sp.status_code, 302)
        self.assertIn('/login/', resp_sp.url)

    def test_fase2_crud_ejes_proyectos_ampliaciones_reconducciones(self):
        """Valida vistas, forms, validaciones, URLs con namespace y signals de Fase 2."""
        from django.urls import reverse
        from gestion.models import Eje, Proyecto, AmpliacionProyecto, ReconduccionTarea, AuditLog

        u_dev = User.objects.create_superuser(username='f2.dev', email='f2@m.ar', password='Password123!')
        u_int = User.objects.create_user(username='f2.int', password='Password123!')
        PerfilUsuario.objects.create(user=u_int, rol=PerfilUsuario.Rol.INTENDENCIA)

        # 1. Backward-compat y namespace
        self.assertEqual(reverse('gestion:eje_list'), '/ejes/')
        self.assertEqual(reverse('gestion:proyecto_list'), '/proyectos/')
        self.assertEqual(reverse('panel_ejecutivo'), '/')

        # 2. SECRETARIA e INTENDENCIA no pueden crear Eje (403); DEV sí (catálogo)
        self.client.force_login(self.user_secretario)
        self.assertEqual(self.client.get(reverse('gestion:eje_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('gestion:eje_create')).status_code, 403)

        self.client.force_login(u_int)
        self.assertEqual(self.client.get(reverse('gestion:eje_create')).status_code, 403)

        self.client.force_login(u_dev)
        resp_eje = self.client.post(reverse('gestion:eje_create'), {
            'nombre': 'Eje Modernización',
            'descripcion': 'Digitalización',
            'activo': True,
        })
        self.assertEqual(resp_eje.status_code, 302)
        eje = Eje.objects.get(nombre='Eje Modernización')

        # 3. Crear Proyecto con validación obligatoria de eje, secretaría y fecha_programada
        self.client.force_login(u_int)
        resp_proy = self.client.post(reverse('gestion:proyecto_create'), {
            'eje': eje.pk,
            'nombre': 'Tablero Digital',
            'secretaria_responsable': self.area_obras.pk,
            'estado': Proyecto.Estado.EN_EJECUCION,
            'fecha_programada': (date.today() + timedelta(days=15)).isoformat(),
            'monto_base': '500000.00',
            'es_prioritario_intendencia': True,
        })
        self.assertEqual(resp_proy.status_code, 302)
        proyecto = Proyecto.objects.get(nombre='Tablero Digital')

        # 4. Ampliación positiva y validación de monto negativo rechazado
        resp_amp_bad = self.client.post(
            reverse('gestion:ampliacion_create', kwargs={'proyecto_pk': proyecto.pk}),
            {'descripcion': 'Inválida', 'monto': '-100.00', 'fecha': date.today().isoformat()}
        )
        self.assertEqual(resp_amp_bad.status_code, 200)  # Vuelve al form con error

        resp_amp_ok = self.client.post(
            reverse('gestion:ampliacion_create', kwargs={'proyecto_pk': proyecto.pk}),
            {'descripcion': 'Adicional etapa 2', 'monto': '100000.00', 'fecha': date.today().isoformat()}
        )
        self.assertEqual(resp_amp_ok.status_code, 302)
        proyecto.limpiar_cache_financiero()
        self.assertEqual(proyecto.mca_calculado, Decimal('600000.00'))
        self.assertTrue(AuditLog.objects.filter(entidad=AuditLog.ENTIDAD_AMPLIACION).exists())

        # 5. Reconducción en Tarea: rechaza si deja MCA negativo, acepta válida
        tarea = Tarea.objects.create(
            proyecto=proyecto, titulo='Módulo 1', area_principal=self.area_obras,
            monto_adjudicado=Decimal('200000.00')
        )
        resp_rec_bad = self.client.post(
            reverse('gestion:reconduccion_create', kwargs={'tarea_pk': tarea.pk}),
            {'motivo': 'Excedida', 'monto_ajuste': '-700000.00', 'fecha': date.today().isoformat()}
        )
        self.assertEqual(resp_rec_bad.status_code, 200)

        resp_rec_ok = self.client.post(
            reverse('gestion:reconduccion_create', kwargs={'tarea_pk': tarea.pk}),
            {'motivo': 'Ahorro licitación', 'monto_ajuste': '-50000.00', 'fecha': date.today().isoformat()}
        )
        self.assertEqual(resp_rec_ok.status_code, 302)
        proyecto.limpiar_cache_financiero()
        self.assertEqual(proyecto.mca_calculado, Decimal('550000.00'))
        self.assertTrue(AuditLog.objects.filter(entidad=AuditLog.ENTIDAD_RECONDUCCION).exists())

        # 6. SECRETARIA no puede finalizar proyecto prioritario, ni enviarlo a validar sin 100%
        self.client.force_login(self.user_secretario)
        resp_fin_sec = self.client.post(
            reverse('gestion:proyecto_accion', kwargs={'pk': proyecto.pk}),
            {'accion': 'finalizar'}
        )
        self.assertEqual(resp_fin_sec.status_code, 403)

        # Sin 100% no pasa a PARA_VALIDAR
        self.client.post(
            reverse('gestion:proyecto_accion', kwargs={'pk': proyecto.pk}),
            {'accion': 'enviar_validar'}
        )
        proyecto.refresh_from_db()
        self.assertNotEqual(proyecto.estado, Proyecto.Estado.PARA_VALIDAR)

        # Llevamos las tareas activas del proyecto al 100% y enviamos a validar
        proyecto.tareas.update(porcentaje_general=Decimal('100.00'))
        proyecto.limpiar_cache_financiero()
        self.client.post(
            reverse('gestion:proyecto_accion', kwargs={'pk': proyecto.pk}),
            {'accion': 'enviar_validar'}
        )
        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, Proyecto.Estado.PARA_VALIDAR)

        # 7. INTENDENCIA valida y finaliza, generando AuditLog de cambio de estado
        self.client.force_login(u_int)
        self.client.post(
            reverse('gestion:proyecto_accion', kwargs={'pk': proyecto.pk}),
            {'accion': 'validar_aprobar'}
        )
        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, Proyecto.Estado.FINALIZADO)
        self.assertTrue(
            AuditLog.objects.filter(
                entidad=AuditLog.ENTIDAD_PROYECTO,
                entidad_id=proyecto.pk,
                campo_modificado='estado',
                valor_nuevo=Proyecto.Estado.FINALIZADO
            ).exists()
        )

    def test_fase3_tareas_en_proyecto_validacion_y_comando(self):
        """Valida TareaForm con proyecto y es_otra, ordenamiento de lista, validar/rechazar y comando legado."""
        from django.core.management import call_command
        from django.urls import reverse
        from gestion.models import AuditLog

        # 1. Comando migrar_tareas_a_proyecto ejecuta sin errores
        call_command('migrar_tareas_a_proyecto')

        # 2. Proyecto prioritario impide finalizar tarea a SECRETARIA
        proy_prio = Proyecto.objects.create(
            eje=self.eje_default,
            nombre='Proyecto Prioritario F3',
            secretaria_responsable=self.area_obras,
            es_prioritario_intendencia=True,
            fecha_programada=date.today() + timedelta(days=10)
        )
        t_prio = Tarea.objects.create(
            proyecto=proy_prio,
            titulo='Tarea Prioritaria Individual',
            area_principal=self.area_obras,
            estado=Tarea.ESTADO_EN_EJECUCION,
            prioritario_intendencia=True,
        )
        form = TareaForm(
            data={
                'proyecto': proy_prio.pk,
                'titulo': 'Tarea Prioritaria Individual',
                'area_principal': self.area_obras.pk,
                'prioridad': Tarea.PRIORIDAD_ALTA,
                'estado': Tarea.ESTADO_FINALIZADA,
                'modalidad_beneficiarios': Tarea.MODALIDAD_SIN_DATO,
            },
            instance=t_prio,
            usuario=self.user_secretario
        )
        self.assertFalse(form.is_valid())
        self.assertIn('estado', form.errors)

        # 3. es_otra exige al menos una dirección invitada (habilitado para roles superiores)
        u_sup_otra = User.objects.create_superuser(username='f3.dev_otra', email='d@m.ar', password='Password123!')
        form_otra_bad = TareaForm(
            data={
                'proyecto': self.proyecto_default.pk,
                'titulo': 'Colaboración sin dirección',
                'area_principal': self.area_obras.pk,
                'prioridad': Tarea.PRIORIDAD_MEDIA,
                'estado': Tarea.ESTADO_PENDIENTE,
                'es_otra': True,
                'modalidad_beneficiarios': Tarea.MODALIDAD_SIN_DATO,
            },
            usuario=u_sup_otra
        )
        self.assertFalse(form_otra_bad.is_valid())
        self.assertIn('direcciones_invitadas', form_otra_bad.errors)

        # 4. Orden por prioridad_orden en TareasListView (vencida primero)
        t_vencida = Tarea.objects.create(
            proyecto=self.proyecto_default,
            titulo='Tarea Vencida F3',
            area_principal=self.area_obras,
            estado=Tarea.ESTADO_EN_EJECUCION,
            fecha_limite=date.today() - timedelta(days=3)
        )
        self.client.force_login(self.user_secretario)
        resp_lista = self.client.get(reverse('tareas_lista'))
        self.assertEqual(resp_lista.status_code, 200)
        tareas_en_context = list(resp_lista.context['tareas'])
        self.assertEqual(tareas_en_context[0].pk, t_vencida.pk)

        # 5. Flujo enviar a validar (requiere 100%) -> rechazar con motivo obligatorio -> aprobar con firma
        self.client.post(
            reverse('tarea_seguimiento', kwargs={'pk': t_prio.pk}),
            {'tipo_accion': 'enviar_validar'}
        )
        t_prio.refresh_from_db()
        self.assertNotEqual(t_prio.estado, Tarea.ESTADO_PARA_VALIDAR)

        t_prio.porcentaje_general = Decimal('100.00')
        t_prio.save()
        self.client.post(
            reverse('tarea_seguimiento', kwargs={'pk': t_prio.pk}),
            {'tipo_accion': 'enviar_validar'}
        )
        t_prio.refresh_from_db()
        self.assertEqual(t_prio.estado, Tarea.ESTADO_PARA_VALIDAR)

        u_ase = User.objects.create_user(username='f3.ase', password='Password123!')
        PerfilUsuario.objects.create(user=u_ase, rol=PerfilUsuario.Rol.ASESORIA)
        self.client.force_login(u_ase)

        # Rechazar sin motivo no cambia el estado
        self.client.post(reverse('tarea_rechazar', kwargs={'pk': t_prio.pk}), {'motivo_rechazo': ''})
        t_prio.refresh_from_db()
        self.assertEqual(t_prio.estado, Tarea.ESTADO_PARA_VALIDAR)

        # Rechazar con motivo vuelve a EN_EJECUCION y guarda en observaciones + AuditLog
        self.client.post(
            reverse('tarea_rechazar', kwargs={'pk': t_prio.pk}),
            {'motivo_rechazo': 'Falta certificado de obra'}
        )
        t_prio.refresh_from_db()
        self.assertEqual(t_prio.estado, Tarea.ESTADO_EN_EJECUCION)
        self.assertIn('Falta certificado de obra', t_prio.observaciones)
        self.assertTrue(
            AuditLog.objects.filter(entidad=AuditLog.ENTIDAD_TAREA, entidad_id=t_prio.pk, accion=AuditLog.ACCION_RECHAZO).exists()
        )

        # Aprobar finalización con firma en AuditLog
        t_prio.estado = Tarea.ESTADO_PARA_VALIDAR
        t_prio.save()
        self.client.post(
            reverse('tarea_validar', kwargs={'pk': t_prio.pk}),
            {'accion_directa': 'aprobar'}
        )
        t_prio.refresh_from_db()
        self.assertEqual(t_prio.estado, Tarea.ESTADO_FINALIZADA)
        self.assertTrue(
            AuditLog.objects.filter(
                entidad=AuditLog.ENTIDAD_TAREA,
                entidad_id=t_prio.pk,
                accion=AuditLog.ACCION_VALIDACION,
                campo_modificado='firma_validacion'
            ).exists()
        )







