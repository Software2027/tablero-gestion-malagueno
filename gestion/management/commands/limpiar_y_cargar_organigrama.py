from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.db import transaction
from gestion.models import (
    Area, Direccion, PerfilUsuario, Eje, Proyecto,
    AmpliacionProyecto, ReconduccionTarea, EventoAgenda,
    Tarea, ComentarioActualizacion, ArchivoAdjunto, AuditLog
)
from gestion.management.commands.seed_datos_iniciales import cargar_organigrama_oficial


class Command(BaseCommand):
    help = (
        "Elimina todos los registros operativos, usuarios no-superusuario, áreas y direcciones "
        "anteriores, conserva el/los superusuario(s) y carga el organigrama oficial limpio."
    )

    @transaction.atomic
    def handle(self, *args, **options):
        self.stdout.write(self.style.WARNING("[INFO] Limpiando registros anteriores (conservando superusuarios)..."))

        AuditLog.objects.all().delete()
        ComentarioActualizacion.objects.all().delete()
        ArchivoAdjunto.objects.all().delete()
        ReconduccionTarea.objects.all().delete()
        AmpliacionProyecto.objects.all().delete()
        EventoAgenda.objects.all().delete()
        Tarea.objects.all().delete()
        Proyecto.objects.all().delete()
        Eje.objects.all().delete()

        PerfilUsuario.objects.filter(user__is_superuser=True).update(
            area=None, secretaria=None, direccion=None
        )
        PerfilUsuario.objects.exclude(user__is_superuser=True).delete()
        usuarios_borrados, _ = User.objects.filter(is_superuser=False).delete()

        Direccion.objects.all().delete()
        Area.objects.all().delete()

        areas_creadas, direcciones_creadas = cargar_organigrama_oficial()
        superusuarios = list(User.objects.filter(is_superuser=True).values_list("username", flat=True))

        self.stdout.write(
            self.style.SUCCESS(
                f"[OK] Limpieza completada. Usuarios no-superusuario eliminados: {usuarios_borrados}. "
                f"Superusuario(s) conservado(s): {', '.join(superusuarios) or 'Ninguno'}."
            )
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"[OK] Organigrama oficial cargado: {len(areas_creadas)} Secretarías y "
                f"{len(direcciones_creadas)} Direcciones/Subdirecciones."
            )
        )
