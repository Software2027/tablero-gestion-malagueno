"""Tests unitarios de reglas contables: pagado <= devengado <= MCA (Tarea y Proyecto)."""

from datetime import date, timedelta
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.test import TestCase
from gestion.models import Area, Eje, Proyecto, Tarea


class ReglasContablesTestCase(TestCase):
    def setUp(self):
        self.area = Area.objects.create(codigo='RC_OBR', nombre='Obras RC', responsable_nombre='Ing')
        self.eje = Eje.objects.create(nombre='Eje RC')
        self.proyecto = Proyecto.objects.create(
            eje=self.eje, nombre='Proy RC', secretaria_responsable=self.area,
            monto_base=Decimal('500000.00'), fecha_programada=date.today() + timedelta(days=10)
        )

    def test_tarea_rechaza_pagado_mayor_a_devengado(self):
        with self.assertRaises(ValidationError):
            Tarea.objects.create(
                proyecto=self.proyecto, titulo='Inválida 1', area_principal=self.area,
                monto_adjudicado=Decimal('300000.00'),
                monto_devengado=Decimal('100000.00'),
                monto_pagado=Decimal('150000.00'),
            )

    def test_tarea_rechaza_devengado_mayor_a_mca(self):
        with self.assertRaises(ValidationError):
            Tarea.objects.create(
                proyecto=self.proyecto, titulo='Inválida 2', area_principal=self.area,
                monto_adjudicado=Decimal('100000.00'),
                monto_devengado=Decimal('150000.00'),
                monto_pagado=Decimal('50000.00'),
            )

    def test_proyecto_rechaza_devengado_total_mayor_a_mca(self):
        Tarea.objects.create(
            proyecto=self.proyecto, titulo='Tarea Excede Proyecto', area_principal=self.area,
            monto_adjudicado=Decimal('700000.00'),
            monto_devengado=Decimal('600000.00'),
            monto_pagado=Decimal('400000.00'),
        )
        with self.assertRaises(ValidationError):
            self.proyecto.clean()
