"""Tests unitarios territoriales: presupuesto se cuenta una sola vez en barrio_principal."""

from decimal import Decimal
from django.test import TestCase
from gestion.models import Area, Eje, Proyecto, Tarea, Barrio
from gestion.utils import consolidar_impacto_barrial


class TerritorioBarriosTestCase(TestCase):
    def setUp(self):
        self.area = Area.objects.create(codigo='TER_OBR', nombre='Obras Ter', responsable_nombre='Ing')
        self.eje = Eje.objects.create(nombre='Eje Ter')
        self.proy = Proyecto.objects.create(eje=self.eje, nombre='Proy Ter', secretaria_responsable=self.area)
        self.barrio_p = Barrio.objects.create(nombre='Barrio Principal T', cantidad_viviendas=100)
        self.barrio_a = Barrio.objects.create(nombre='Barrio Adicional T', cantidad_viviendas=80)

    def test_presupuesto_no_se_duplica_en_barrios_adicionales(self):
        tarea = Tarea.objects.create(
            proyecto=self.proy,
            titulo='Red Agua Interbarrial',
            area_principal=self.area,
            barrio_principal=self.barrio_p,
            monto_adjudicado=Decimal('1000000.00'),
        )
        tarea.barrios_adicionales.add(self.barrio_a)

        impacto = {item['barrio'].pk: item for item in consolidar_impacto_barrial()}
        self.assertEqual(impacto[self.barrio_p.pk]['total_inversion'], Decimal('1000000.00'))
        self.assertEqual(impacto[self.barrio_a.pk]['total_inversion'], Decimal('0.00'))
        self.assertEqual(impacto[self.barrio_a.pk]['tareas_adicionales_count'], 1)
