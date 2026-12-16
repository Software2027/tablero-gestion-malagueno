"""
Comando de management para asociar todas las tareas huérfanas (sin proyecto)
a un 'Proyecto legado' creado por Secretaría bajo un Eje por defecto.
"""

from datetime import date
from django.core.management.base import BaseCommand
from django.db import transaction
from gestion.models import Eje, Proyecto, Tarea


class Command(BaseCommand):
    help = "Asocia tareas existentes sin proyecto a un Proyecto legado por Secretaría."

    def handle(self, *args, **options):
        tareas_sin_proyecto = Tarea.objects.filter(proyecto__isnull=True).select_related('area_principal')
        total = tareas_sin_proyecto.count()

        if total == 0:
            self.stdout.write(self.style.SUCCESS("No existen tareas sin proyecto. Todo está migrado."))
            return

        with transaction.atomic():
            eje_legado, _ = Eje.objects.get_or_create(
                nombre="Eje Legado / General",
                defaults={
                    'descripcion': "Eje creado automáticamente para agrupar proyectos legados de tareas previas.",
                    'activo': True,
                }
            )

            proyectos_cache = {}
            migradas = 0
            for tarea in tareas_sin_proyecto:
                area = tarea.area_principal
                if area.pk not in proyectos_cache:
                    nombre_proy = f"Proyecto legado - {area.nombre}"
                    proy, _ = Proyecto.objects.get_or_create(
                        eje=eje_legado,
                        nombre=nombre_proy,
                        secretaria_responsable=area,
                        defaults={
                            'descripcion': f"Proyecto legado generado automáticamente para {area.nombre}.",
                            'estado': Proyecto.Estado.EN_EJECUCION,
                            'fecha_programada': tarea.fecha_limite or date.today(),
                        }
                    )
                    proyectos_cache[area.pk] = proy

                tarea.proyecto = proyectos_cache[area.pk]
                tarea.save()
                migradas += 1

        self.stdout.write(
            self.style.SUCCESS(f"Se migraron {migradas} tarea(s) a {len(proyectos_cache)} Proyecto(s) legado(s).")
        )
