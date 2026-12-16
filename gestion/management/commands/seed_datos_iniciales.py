from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import date, timedelta
from decimal import Decimal
from gestion.models import (
    Area, Direccion, PerfilUsuario, Barrio, Eje, Proyecto,
    Tarea, ComentarioActualizacion, EventoAgenda
)

TipoDependencia = Direccion.TipoDependencia


ORGANIGRAMA_OFICIAL = [
    {
        "codigo": "COORDINACION",
        "nombre": "Secretaría General de Coordinación",
        "responsable": "Secretario General de Coordinación",
        "color": "#eab308",
        "dependencias": [
            {"nombre": "Dirección de Modernización, Innovación y TIC's", "tipo": TipoDependencia.DIRECCION, "hijas": []},
            {"nombre": "Dirección de Comunicación y Protocolo", "tipo": TipoDependencia.DIRECCION, "hijas": []},
        ],
    },
    {
        "codigo": "GOB_SEG_AUD",
        "nombre": "Secretaría de Gobierno, Seguridad Ciudadana y Auditoría Interna",
        "responsable": "Secretario de Gobierno",
        "color": "#6d28d9",
        "dependencias": [
            {
                "nombre": "Dirección de Prevención y Seguridad Ciudadana",
                "tipo": TipoDependencia.DIRECCION,
                "hijas": [
                    {"nombre": "Subdirección de Inspectoría y Control Comunitario", "tipo": TipoDependencia.SUBDIRECCION},
                ],
            },
        ],
    },
    {
        "codigo": "DES_ECON_FIN",
        "nombre": "Secretaría de Desarrollo Económico y Análisis Financiero",
        "responsable": "Cra. Laura Bustos",
        "color": "#ea580c",
        "dependencias": [
            {
                "nombre": "Dirección de Presupuestos y Estadísticas",
                "tipo": TipoDependencia.DIRECCION,
                "hijas": [
                    {"nombre": "Subdirección de Compras", "tipo": TipoDependencia.SUBDIRECCION},
                ],
            },
            {"nombre": "Dirección de Recursos Tributarios", "tipo": TipoDependencia.DIRECCION, "hijas": []},
        ],
    },
    {
        "codigo": "SALUD_COM",
        "nombre": "Secretaría de Prevención y Atención de Salud Comunitaria",
        "responsable": "Dra. Sofía Almada",
        "color": "#16a34a",
        "dependencias": [
            {
                "nombre": "Dirección de Guardias y Servicios de Emergencias Sanitarias",
                "tipo": TipoDependencia.DIRECCION,
                "hijas": [
                    {"nombre": "Subdirección Hospital Nuestra Señora de Nievas", "tipo": TipoDependencia.SUBDIRECCION},
                ],
            },
            {
                "nombre": "Dirección General de Centros de Salud",
                "tipo": TipoDependencia.DIRECCION_GENERAL,
                "hijas": [
                    {"nombre": "Subdirección CAPS", "tipo": TipoDependencia.SUBDIRECCION},
                ],
            },
        ],
    },
    {
        "codigo": "OBRAS_SERV",
        "nombre": "Secretaría de Desarrollo Urbano, Obras y Servicios Públicos",
        "responsable": "Ing. Martín Rossi",
        "color": "#65a30d",
        "dependencias": [
            {
                "nombre": "Dirección General de Servicios Públicos",
                "tipo": TipoDependencia.DIRECCION_GENERAL,
                "hijas": [
                    {"nombre": "Subdirección de Tránsito y Transporte", "tipo": TipoDependencia.SUBDIRECCION},
                ],
            },
            {
                "nombre": "Dirección de Obras",
                "tipo": TipoDependencia.DIRECCION,
                "hijas": [
                    {"nombre": "Subdirección de Obras", "tipo": TipoDependencia.SUBDIRECCION},
                ],
            },
        ],
    },
    {
        "codigo": "DES_HUM_EMP",
        "nombre": "Secretaría de Desarrollo Humano y Formación para el Empleo",
        "responsable": "Secretario de Desarrollo Humano",
        "color": "#9333ea",
        "dependencias": [
            {"nombre": "Dirección de Deportes", "tipo": TipoDependencia.DIRECCION, "hijas": []},
            {
                "nombre": "Dirección de Cultura, Educación y Form. para el Empleo",
                "tipo": TipoDependencia.DIRECCION,
                "hijas": [
                    {"nombre": "Subdirección de Cultura", "tipo": TipoDependencia.SUBDIRECCION},
                ],
            },
            {"nombre": "Dirección de la UPM Universidad Popular Malagueño", "tipo": TipoDependencia.DIRECCION, "hijas": []},
        ],
    },
]


def cargar_organigrama_oficial():
    """Carga o actualiza de forma idempotente las 6 Secretarías, Direcciones y Subdirecciones oficiales."""
    areas_creadas = {}
    direcciones_creadas = {}

    for a_info in ORGANIGRAMA_OFICIAL:
        area, _ = Area.objects.update_or_create(
            codigo=a_info["codigo"],
            defaults={
                "nombre": a_info["nombre"],
                "responsable_nombre": a_info["responsable"],
                "color_identificador": a_info["color"],
                "activo": True,
            }
        )
        areas_creadas[area.codigo] = area

        for orden_idx, dep_info in enumerate(a_info["dependencias"], start=1):
            dir_padre, _ = Direccion.objects.update_or_create(
                area=area,
                nombre=dep_info["nombre"],
                defaults={
                    "tipo": dep_info["tipo"],
                    "padre": None,
                    "orden": orden_idx,
                    "responsable_nombre": f"Encargado {dep_info['nombre']}",
                    "activo": True,
                }
            )
            direcciones_creadas[f"{area.codigo}_{dep_info['nombre']}"] = dir_padre

            for sub_idx, sub_info in enumerate(dep_info.get("hijas", []), start=1):
                sub_obj, _ = Direccion.objects.update_or_create(
                    area=area,
                    nombre=sub_info["nombre"],
                    defaults={
                        "tipo": sub_info["tipo"],
                        "padre": dir_padre,
                        "orden": sub_idx,
                        "responsable_nombre": f"Encargado {sub_info['nombre']}",
                        "activo": True,
                    }
                )
                direcciones_creadas[f"{area.codigo}_{sub_info['nombre']}"] = sub_obj

    return areas_creadas, direcciones_creadas


class Command(BaseCommand):
    help = "Puebla la base de datos con barrios, áreas, direcciones y usuarios iniciales de Malagueño"

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("[INFO] Iniciando sembrado de datos iniciales para Malagueño 4.0..."))

        # 1. BARRIOS OFICIALES DE MALAGUEÑO (Catastro y Censo Municipal)
        barrios_data = [
            {"nombre": "17° de Octubre", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 153},
            {"nombre": "Padre Carlos Marella", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 364},
            {"nombre": "Camino Blanco", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 120},
            {"nombre": "Malagueño Centro", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 1458},
            {"nombre": "Eva Perón", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 132},
            {"nombre": "Santa Barbara", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 153},
            {"nombre": "La Perla", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 117},
            {"nombre": "Ampliación La Perla", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 112},
            {"nombre": "Yocsina", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 395},
            {"nombre": "Polo Industrial", "tipo": Barrio.TIPO_CERRADO, "viviendas": 2},
            {"nombre": "Polígono", "tipo": Barrio.TIPO_CERRADO, "viviendas": 2},
            {"nombre": "Camino de la Sierras", "tipo": Barrio.TIPO_CERRADO, "viviendas": 1},
            {"nombre": "Corblock", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 1},
            {"nombre": "Sector Pymes", "tipo": Barrio.TIPO_CERRADO, "viviendas": 1},
            {"nombre": "1° de Mayo", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 300},
            {"nombre": "Sierras de Oro", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 286},
            {"nombre": "Martiano Moreno", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 279},
            {"nombre": "Punta de Agua", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 259},
            {"nombre": "San Nicolas", "tipo": Barrio.TIPO_ABIERTO, "viviendas": 1839},
            {"nombre": "Tierra Alta", "tipo": Barrio.TIPO_CERRADO, "viviendas": 243},
            {"nombre": "La Arbolada", "tipo": Barrio.TIPO_CERRADO, "viviendas": 112},
            {"nombre": "Tejas IV", "tipo": Barrio.TIPO_CERRADO, "viviendas": 211},
            {"nombre": "Las Cañitas", "tipo": Barrio.TIPO_CERRADO, "viviendas": 534},
            {"nombre": "Valle del Golf", "tipo": Barrio.TIPO_CERRADO, "viviendas": 347},
            {"nombre": "Estacion del Carmen", "tipo": Barrio.TIPO_CERRADO, "viviendas": 158},
            {"nombre": "Tejas III", "tipo": Barrio.TIPO_CERRADO, "viviendas": 380},
            {"nombre": "Aquavista", "tipo": Barrio.TIPO_CERRADO, "viviendas": 35},
            {"nombre": "Siete Soles", "tipo": Barrio.TIPO_CERRADO, "viviendas": 683},
            {"nombre": "Docta", "tipo": Barrio.TIPO_CERRADO, "viviendas": 426},
            {"nombre": "Causana", "tipo": Barrio.TIPO_CERRADO, "viviendas": 201},
            {"nombre": "Nuevo Malagueño", "tipo": Barrio.TIPO_CERRADO, "viviendas": 0},
        ]

        barrios_creados = {}
        for b_info in barrios_data:
            viviendas = b_info["viviendas"]
            poblacion = int(round(viviendas * 3.5))
            barrio, _ = Barrio.objects.update_or_create(
                nombre=b_info["nombre"],
                defaults={
                    "tipo_urbanizacion": b_info["tipo"],
                    "cantidad_viviendas": viviendas,
                    "poblacion_estimada": poblacion
                }
            )
            barrios_creados[barrio.nombre] = barrio

        self.stdout.write(self.style.SUCCESS(f"[OK] {len(barrios_creados)} Barrios oficiales catalogados."))

        # 2. SECRETARÍAS, DIRECCIONES Y SUBDIRECCIONES (Organigrama Oficial)
        areas_creadas, direcciones_creadas = cargar_organigrama_oficial()

        self.stdout.write(self.style.SUCCESS(f"[OK] {len(areas_creadas)} Secretarías y {len(direcciones_creadas)} Direcciones/Subdirecciones registradas."))

        # 3. USUARIOS Y PERFILES PARA LOS 7 ROLES (Contraseña de prueba: 'Malagueno2026!')
        dir_obras = direcciones_creadas.get("OBRAS_SERV_Dirección de Obras")
        subdir_obras = direcciones_creadas.get("OBRAS_SERV_Subdirección de Obras")
        usuarios_data = [
            {
                "username": "dev",
                "email": "dev@malagueno.gob.ar",
                "first_name": "Admin",
                "last_name": "DEV",
                "rol": PerfilUsuario.Rol.DEV,
                "area": None,
                "direccion": None,
                "is_superuser": True,
            },
            {
                "username": "intendencia",
                "email": "intendencia@malagueno.gob.ar",
                "first_name": "Marcos",
                "last_name": "Fey",
                "rol": PerfilUsuario.Rol.INTENDENCIA,
                "area": None,
                "direccion": None,
                "is_superuser": False,
            },
            {
                "username": "asesoria",
                "email": "asesoria@malagueno.gob.ar",
                "first_name": "Carlos",
                "last_name": "Valenzuela",
                "rol": PerfilUsuario.Rol.ASESORIA,
                "area": None,
                "direccion": None,
                "is_superuser": False,
            },
            {
                "username": "secretaria.obras",
                "email": "obras@malagueno.gob.ar",
                "first_name": "Martín",
                "last_name": "Rossi",
                "rol": PerfilUsuario.Rol.SECRETARIA,
                "area": areas_creadas["OBRAS_SERV"],
                "direccion": None,
                "is_superuser": False,
            },
            {
                "username": "direccion.obras",
                "email": "dir.obras@malagueno.gob.ar",
                "first_name": "Gonzalo",
                "last_name": "Peralta",
                "rol": PerfilUsuario.Rol.DIRECCION,
                "area": areas_creadas["OBRAS_SERV"],
                "direccion": dir_obras,
                "is_superuser": False,
            },
            {
                "username": "subdireccion.obras",
                "email": "subdir.obras@malagueno.gob.ar",
                "first_name": "Lucía",
                "last_name": "Méndez",
                "rol": PerfilUsuario.Rol.SUBDIRECCION,
                "area": areas_creadas["OBRAS_SERV"],
                "direccion": subdir_obras,
                "is_superuser": False,
            },
            {
                "username": "publico",
                "email": "auditoria@malagueno.gob.ar",
                "first_name": "Auditor",
                "last_name": "Público",
                "rol": PerfilUsuario.Rol.PUBLICO,
                "area": None,
                "direccion": None,
                "is_superuser": False,
            },
        ]

        usuarios_creados = {}
        for u_info in usuarios_data:
            user, created = User.objects.get_or_create(
                username=u_info["username"],
                defaults={
                    "email": u_info["email"],
                    "first_name": u_info["first_name"],
                    "last_name": u_info["last_name"],
                    "is_staff": u_info["is_superuser"],
                    "is_superuser": u_info["is_superuser"],
                }
            )
            if created:
                user.set_password("Malagueno2026!")
                user.save()

            if not u_info["is_superuser"]:
                perfil, _ = PerfilUsuario.objects.get_or_create(
                    user=user,
                    defaults={
                        "rol": u_info["rol"],
                        "area": u_info["area"],
                        "secretaria": u_info["area"],
                        "direccion": u_info["direccion"],
                        "activo": True,
                    }
                )
                perfil.rol = u_info["rol"]
                perfil.area = u_info["area"]
                perfil.secretaria = u_info["area"]
                perfil.direccion = u_info["direccion"]
                perfil.activo = True
                perfil.save()

            usuarios_creados[u_info["username"]] = user

        self.stdout.write(self.style.SUCCESS("[OK] Usuarios de los 7 roles creados (Clave: Malagueno2026!)."))

        # 4. EJES ESTRATÉGICOS (4 Ejes) Y 2 PROYECTOS POR EJE CON TAREAS
        hoy = date.today()
        user_obras = usuarios_creados["secretaria.obras"]
        user_asesoria = usuarios_creados["asesoria"]

        ejes_specs = [
            ("Infraestructura y Obra Pública", "Pavimentación, desagües, luminaria y equipamiento urbano.", "OBRAS_SERV"),
            ("Salud Comunitaria y Prevención", "Fortalecimiento de dispensarios y campañas sanitarias.", "SALUD_COM"),
            ("Modernización y Gobierno Digital", "Digitalización administrativa y transparencia de gestión.", "COORDINACION"),
            ("Desarrollo Humano y Empleo", "Capacitaciones laborales, deporte e inclusión barrial.", "DES_HUM_EMP"),
        ]

        proyectos_creados = []
        tareas_creadas = []

        for idx_eje, (eje_nom, eje_desc, sec_cod) in enumerate(ejes_specs, start=1):
            eje_obj, _ = Eje.objects.get_or_create(
                nombre=eje_nom,
                defaults={"descripcion": eje_desc, "activo": True}
            )
            sec_obj = areas_creadas[sec_cod]
            dir_obj = Direccion.objects.filter(area=sec_obj, activo=True).first()

            for num_proy in (1, 2):
                es_prio = (num_proy == 1)
                estado_proy = Proyecto.Estado.FINALIZADO if (idx_eje == 4 and num_proy == 2) else Proyecto.Estado.EN_EJECUCION
                proy, _ = Proyecto.objects.get_or_create(
                    eje=eje_obj,
                    nombre=f"{eje_nom.split()[0]} - Proyecto {num_proy}",
                    secretaria_responsable=sec_obj,
                    defaults={
                        "descripcion": f"Proyecto estratégico {num_proy} del eje {eje_nom}.",
                        "fecha_programada": hoy + timedelta(days=20 * num_proy),
                        "estado": estado_proy,
                        "es_prioritario_intendencia": es_prio,
                        "monto_base": Decimal("15000000.00") if num_proy == 1 else Decimal("8000000.00"),
                        "creado_por": user_asesoria,
                    }
                )
                if dir_obj:
                    proy.direcciones_intervinientes.add(dir_obj)
                proyectos_creados.append(proy)

                t_estado = Tarea.ESTADO_FINALIZADA if estado_proy == Proyecto.Estado.FINALIZADO else Tarea.ESTADO_EN_EJECUCION
                tarea, _ = Tarea.objects.get_or_create(
                    proyecto=proy,
                    titulo=f"Ejecución etapa principal - {proy.nombre}",
                    defaults={
                        "area_principal": sec_obj,
                        "direccion": dir_obj,
                        "responsable_operativo": sec_obj.responsable_nombre,
                        "prioridad": Tarea.PRIORIDAD_ALTA if es_prio else Tarea.PRIORIDAD_MEDIA,
                        "prioritario_intendencia": es_prio,
                        "estado": t_estado,
                        "fecha_limite": hoy + timedelta(days=15 * num_proy),
                        "porcentaje_general": Decimal("100.00") if t_estado == Tarea.ESTADO_FINALIZADA else Decimal("55.00"),
                        "porcentaje_fisico": Decimal("100.00") if t_estado == Tarea.ESTADO_FINALIZADA else Decimal("60.00"),
                        "presupuesto_oficial": Decimal("10000000.00"),
                        "monto_adjudicado": Decimal("9000000.00"),
                        "monto_devengado": Decimal("5000000.00"),
                        "monto_pagado": Decimal("4000000.00"),
                        "barrio_principal": barrios_creados.get("Yocsina" if num_proy == 1 else "Malagueño Centro"),
                        "modalidad_beneficiarios": Tarea.MODALIDAD_VIVIENDAS,
                        "viviendas_directas": 120,
                    }
                )
                tareas_creadas.append(tarea)

        if tareas_creadas:
            ComentarioActualizacion.objects.get_or_create(
                tarea=tareas_creadas[0],
                autor=user_obras,
                mensaje="Inicio de trabajos en territorio conforme al cronograma aprobado.",
                defaults={"requiere_respuesta": False, "resuelto": False}
            )

        # 5. EVENTOS DE AGENDA (2 eventos de ejemplo)
        ahora = timezone.now().replace(minute=0, second=0, microsecond=0)
        if len(proyectos_creados) >= 2:
            ev1, _ = EventoAgenda.objects.get_or_create(
                proyecto=proyectos_creados[0],
                titulo="Reunión de Seguimiento Obra Prioritaria",
                defaults={
                    "descripcion": "Revisión de avance físico y certificados de obra.",
                    "fecha_inicio": ahora + timedelta(days=2, hours=9),
                    "fecha_fin": ahora + timedelta(days=2, hours=11),
                    "ubicacion": "Palacio Municipal - Sala de Intendencia",
                    "estado": EventoAgenda.Estado.PROGRAMADO,
                    "requiere_intendente": True,
                    "creado_por": user_asesoria,
                }
            )
            ev1.requiere_secretarios.add(user_obras)

            ev2, _ = EventoAgenda.objects.get_or_create(
                proyecto=proyectos_creados[1],
                titulo="Inspección Técnica en Territorio",
                defaults={
                    "descripcion": "Recorrido conjunto con Dirección Vial.",
                    "fecha_inicio": ahora + timedelta(days=5, hours=10),
                    "fecha_fin": ahora + timedelta(days=5, hours=12),
                    "ubicacion": "Sector Obra Yocsina",
                    "estado": EventoAgenda.Estado.PROGRAMADO,
                    "requiere_intendente": False,
                    "creado_por": user_asesoria,
                }
            )
            ev2.requiere_directores.add(usuarios_creados["direccion.obras"])

        self.stdout.write(self.style.SUCCESS(
            f"[OK] {len(ejes_specs)} Ejes, {len(proyectos_creados)} Proyectos, {len(tareas_creadas)} Tareas y 2 Eventos de Agenda creados."
        ))
        self.stdout.write(self.style.SUCCESS("[EXITO] Sembrado de datos iniciales finalizado con éxito."))
