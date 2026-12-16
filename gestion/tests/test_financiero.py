"""
Tests unitarios de consolidación financiera a nivel Proyecto,
avance ponderado, regla contable blindada y semáforo de Proyecto (FASE 4).
"""

from datetime import date, timedelta
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from gestion.models import (
    Area, Eje, Proyecto, AmpliacionProyecto, ReconduccionTarea,
    Tarea, PerfilUsuario
)
from gestion.utils import (
    calcular_semaforo_proyecto, validar_regla_contable,
    SEMAFORO_VERDE, SEMAFORO_AMARILLO, SEMAFORO_ROJO
)


class ConsolidacionFinancieraProyectoTestCase(TestCase):
    def setUp(self):
        self.area = Area.objects.create(
            codigo='SEC_INFRA',
            nombre='Secretaría de Infraestructura',
            responsable_nombre='Ing. López'
        )
        self.eje = Eje.objects.create(nombre='Eje Financiero Test')
        self.user_int = User.objects.create_user(username='fin.int', password='Password123!')
        PerfilUsuario.objects.create(user=self.user_int, rol=PerfilUsuario.Rol.INTENDENCIA)

    def test_mca_con_ampliaciones_y_reconducciones_y_deuda_flotante(self):
        """Valida properties cacheadas de Proyecto: MCA, devengado, pagado y deuda flotante."""
        proyecto = Proyecto.objects.create(
            eje=self.eje,
            nombre='Obra Pluvial Central',
            secretaria_responsable=self.area,
            monto_base=Decimal('1000000.00'),
            fecha_programada=date.today() + timedelta(days=30),
        )
        AmpliacionProyecto.objects.create(
            proyecto=proyecto,
            descripcion='Ampliación Tramo Norte',
            monto=Decimal('300000.00'),
        )
        t1 = Tarea.objects.create(
            proyecto=proyecto,
            titulo='Excavación',
            area_principal=self.area,
            monto_adjudicado=Decimal('600000.00'),
            monto_devengado=Decimal('500000.00'),
            monto_pagado=Decimal('400000.00'),
            porcentaje_general=Decimal('80.00'),
        )
        t2 = Tarea.objects.create(
            proyecto=proyecto,
            titulo='Entubado',
            area_principal=self.area,
            monto_adjudicado=Decimal('400000.00'),
            monto_devengado=Decimal('200000.00'),
            monto_pagado=Decimal('150000.00'),
            porcentaje_general=Decimal('50.00'),
        )
        ReconduccionTarea.objects.create(
            tarea=t2,
            motivo='Reducción de traza',
            monto_ajuste=Decimal('-100000.00'),
        )

        # Refrescar instancia para limpiar @cached_property
        proyecto.limpiar_cache_financiero()
        self.assertEqual(proyecto.total_ampliaciones, Decimal('300000.00'))
        self.assertEqual(proyecto.total_reconducciones, Decimal('-100000.00'))
        # MCA = 1,000,000 + 300,000 + (-100,000) = 1,200,000
        self.assertEqual(proyecto.mca_calculado, Decimal('1200000.00'))
        self.assertEqual(proyecto.total_devengado, Decimal('700000.00'))
        self.assertEqual(proyecto.total_pagado, Decimal('550000.00'))
        self.assertEqual(proyecto.deuda_flotante, Decimal('150000.00'))

    def test_regla_contable_blindada_tarea_y_proyecto(self):
        """Valida que pagado <= devengado <= MCA se aplique en utils, Tarea y Proyecto."""
        # 1. Validador directo
        with self.assertRaises(ValidationError):
            validar_regla_contable(Decimal('200.00'), Decimal('100.00'), Decimal('500.00'), entidad="tarea")
        with self.assertRaises(ValidationError):
            validar_regla_contable(Decimal('100.00'), Decimal('600.00'), Decimal('500.00'), entidad="proyecto")
        with self.assertRaises(ValidationError):
            validar_regla_contable(Decimal('0.00'), Decimal('0.00'), Decimal('-10.00'), entidad="proyecto")

        # 2. En Tarea.save() / clean()
        proyecto = Proyecto.objects.create(
            eje=self.eje,
            nombre='Proyecto Validación Contable',
            secretaria_responsable=self.area,
            monto_base=Decimal('500000.00'),
            fecha_programada=date.today() + timedelta(days=20),
        )
        with self.assertRaises(ValidationError):
            Tarea.objects.create(
                proyecto=proyecto,
                titulo='Tarea Inválida Pagado > Devengado',
                area_principal=self.area,
                monto_adjudicado=Decimal('300000.00'),
                monto_devengado=Decimal('100000.00'),
                monto_pagado=Decimal('150000.00'),
            )

        # 3. En Proyecto.clean() cuando total_devengado de tareas > mca_calculado del proyecto
        Tarea.objects.create(
            proyecto=proyecto,
            titulo='Tarea Grande',
            area_principal=self.area,
            monto_adjudicado=Decimal('700000.00'),
            monto_devengado=Decimal('600000.00'),  # Supera monto_base 500k del proyecto
            monto_pagado=Decimal('500000.00'),
        )
        with self.assertRaises(ValidationError):
            proyecto.clean()

    def test_avance_ponderado_y_exclusion_canceladas(self):
        """Valida avance ponderado por monto, promedio simple en monto 0 y exclusión de CANCELADAS."""
        proyecto = Proyecto.objects.create(
            eje=self.eje,
            nombre='Proyecto Avance Ponderado',
            secretaria_responsable=self.area,
            monto_base=Decimal('1000000.00'),
        )
        # 2 tareas con montos distintos + 1 tarea CANCELADA que debe excluirse
        Tarea.objects.create(
            proyecto=proyecto, titulo='T1', area_principal=self.area,
            monto_adjudicado=Decimal('300000.00'), porcentaje_general=Decimal('100.00'),
            estado=Tarea.ESTADO_FINALIZADA
        )
        Tarea.objects.create(
            proyecto=proyecto, titulo='T2', area_principal=self.area,
            monto_adjudicado=Decimal('100000.00'), porcentaje_general=Decimal('20.00'),
            estado=Tarea.ESTADO_EN_EJECUCION
        )
        Tarea.objects.create(
            proyecto=proyecto, titulo='T Cancelada', area_principal=self.area,
            monto_adjudicado=Decimal('500000.00'), porcentaje_general=Decimal('0.00'),
            estado='CANCELADA'
        )
        proyecto.limpiar_cache_financiero()
        # Ponderado = (100*300k + 20*100k) / 400k = 80.00 (la cancelada no afecta)
        self.assertEqual(proyecto.avance_ponderado, Decimal('80.00'))

        # Proyecto con todas las tareas con monto 0 -> promedio simple
        proy_simple = Proyecto.objects.create(
            eje=self.eje, nombre='Proyecto Sin Montos', secretaria_responsable=self.area
        )
        Tarea.objects.create(
            proyecto=proy_simple, titulo='TS1', area_principal=self.area,
            porcentaje_general=Decimal('60.00')
        )
        Tarea.objects.create(
            proyecto=proy_simple, titulo='TS2', area_principal=self.area,
            porcentaje_general=Decimal('40.00')
        )
        self.assertEqual(proy_simple.avance_ponderado, Decimal('50.00'))

    def test_semaforo_proyecto_y_reportes(self):
        """Valida semáforo verde/amarillo/rojo de proyecto y presencia en reportes."""
        proyecto = Proyecto.objects.create(
            eje=self.eje, nombre='Proyecto Semáforo', secretaria_responsable=self.area,
            monto_base=Decimal('500000.00'), fecha_programada=date.today() + timedelta(days=20)
        )
        t = Tarea.objects.create(
            proyecto=proyecto, titulo='T Saludable', area_principal=self.area,
            estado=Tarea.ESTADO_EN_EJECUCION, fecha_limite=date.today() + timedelta(days=15),
            monto_adjudicado=Decimal('100000.00'), monto_devengado=Decimal('100000.00'), monto_pagado=Decimal('90000.00')
        )
        self.assertEqual(calcular_semaforo_proyecto(proyecto)['estado'], SEMAFORO_VERDE)

        # Próxima a vencer <= 7 días -> AMARILLO
        t.fecha_limite = date.today() + timedelta(days=3)
        t.save()
        proyecto.limpiar_cache_financiero()
        self.assertEqual(calcular_semaforo_proyecto(proyecto)['estado'], SEMAFORO_AMARILLO)

        # Deuda flotante > 30% -> ROJO
        t.monto_pagado = Decimal('50000.00')  # deuda 50k / 100k = 50% > 30%
        t.save()
        proyecto.limpiar_cache_financiero()
        self.assertEqual(calcular_semaforo_proyecto(proyecto)['estado'], SEMAFORO_ROJO)

        # Verificar reportes HTML, PDF y CSV con nivel Proyecto
        self.client.force_login(self.user_int)
        self.assertEqual(self.client.get(reverse('reportes')).status_code, 200)
        self.assertEqual(self.client.get(reverse('reportes_imprimible')).status_code, 200)
        resp_csv = self.client.get(reverse('reportes_exportar_csv'))
        self.assertEqual(resp_csv.status_code, 200)
        self.assertIn(b'MCA Proyecto', resp_csv.content)

    def test_financiamiento_desglosado_eje_y_cierre_real(self):
        """Valida Eje con tipo/responsables, financiamiento mixto/provincial, cierre real y panel ejecutivo."""
        self.eje.tipo = Eje.TipoEje.CAMPANA
        self.eje.save()
        self.eje.responsables.add(self.area)
        self.assertEqual(self.eje.responsables.count(), 1)

        # Financiamiento mixto sin concepto debe fallar clean()
        proy_bad = Proyecto(
            eje=self.eje,
            nombre='Proyecto Sin Concepto',
            secretaria_responsable=self.area,
            monto_base=Decimal('17000.00'),
            monto_financiamiento_propio=Decimal('10000.00'),
            monto_financiamiento_mixto=Decimal('5000.00'),
            monto_financiamiento_provincial=Decimal('2000.00'),
            fecha_programada=date.today() + timedelta(days=10),
        )
        with self.assertRaises(ValidationError):
            proy_bad.clean()

        proy_ok = Proyecto.objects.create(
            eje=self.eje,
            nombre='Proyecto Mixto OK',
            secretaria_responsable=self.area,
            monto_base=Decimal('17000.00'),
            monto_ejecutado_inicial=Decimal('5000.00'),
            monto_pagado_inicial=Decimal('2500.00'),
            monto_financiamiento_propio=Decimal('10000.00'),
            monto_financiamiento_mixto=Decimal('5000.00'),
            monto_financiamiento_provincial=Decimal('2000.00'),
            concepto_financiamiento='Convenio Provincia FOCOM',
            fecha_programada=date.today() + timedelta(days=10),
        )
        proy_ok.clean()
        self.assertEqual(proy_ok.total_financiamiento, Decimal('17000.00'))
        self.assertEqual(proy_ok.total_devengado, Decimal('5000.00'))
        self.assertEqual(proy_ok.total_pagado, Decimal('2500.00'))

        # Al finalizar todas sus tareas, detecta cierre real y habilita evento en Agenda
        Tarea.objects.create(
            proyecto=proy_ok,
            titulo='Única tarea',
            area_principal=self.area,
            estado=Tarea.ESTADO_FINALIZADA,
        )
        self.assertTrue(proy_ok.todas_tareas_finalizadas)
        self.assertIsNotNone(proy_ok.fecha_finalizacion_real_calculada)

        self.client.force_login(self.user_int)
        # Crear proyecto vía POST dejando los campos numéricos opcionales vacíos
        resp_post = self.client.post(reverse('gestion:proyecto_create'), {
            'eje': self.eje.pk,
            'secretaria_responsable': self.area.pk,
            'nombre': 'Proyecto Montos Vacíos',
            'estado': Proyecto.Estado.PLANIFICADO,
            'fecha_programada': (date.today() + timedelta(days=15)).isoformat(),
            'monto_base': '',
            'monto_ejecutado_inicial': '',
            'monto_pagado_inicial': '',
            'monto_financiamiento_propio': '',
            'monto_financiamiento_mixto': '',
            'monto_financiamiento_provincial': '',
        })
        self.assertEqual(resp_post.status_code, 302)
        self.assertTrue(Proyecto.objects.filter(nombre='Proyecto Montos Vacíos').exists())

        # Crear proyecto con 3 financiamientos -> monto_base se calcula automático
        resp_fin = self.client.post(reverse('gestion:proyecto_create'), {
            'eje': self.eje.pk,
            'secretaria_responsable': self.area.pk,
            'nombre': 'Proyecto Suma Financiamiento',
            'estado': Proyecto.Estado.PLANIFICADO,
            'fecha_programada': (date.today() + timedelta(days=15)).isoformat(),
            'monto_base': '0.00',
            'monto_financiamiento_propio': '10000.00',
            'monto_financiamiento_mixto': '5000.00',
            'monto_financiamiento_provincial': '2000.00',
            'concepto_financiamiento': 'Programa Provincial Test',
        })
        self.assertEqual(resp_fin.status_code, 302)
        proy_sum = Proyecto.objects.get(nombre='Proyecto Suma Financiamiento')
        self.assertEqual(proy_sum.monto_base, Decimal('17000.00'))

        # Verificar que al editar el proyecto la fecha_programada se renderiza en formato ISO YYYY-MM-DD
        resp_edit = self.client.get(reverse('gestion:proyecto_update', kwargs={'pk': proy_sum.pk}))
        self.assertEqual(resp_edit.status_code, 200)
        self.assertIn(f'value="{proy_sum.fecha_programada.isoformat()}"', resp_edit.content.decode('utf-8'))

        resp_panel = self.client.get(reverse('panel_ejecutivo'))
        self.assertEqual(resp_panel.status_code, 200)
        self.assertIn('proyectos_por_estado', resp_panel.context)
        self.assertIn('tareas_por_estado', resp_panel.context)
