# 03 - Jerarquía Organizativa y Permisos
#roles #permisos #rbac #seguridad #dev #intendencia #asesoria #secretarias #direccion #publico

Especificación del modelo de control de acceso basado en roles (RBAC) en `gestion/utils.py` (`get_rol`, `es_dev`, `puede`, `queryset_proyectos_visibles`, `queryset_tareas_visibles`, `queryset_eventos_visibles`, `PermisoRequeridoMixin`, `@solo_dev`, `@no_dev_en_validacion`).

Vínculos: [[00 - Tablero General (Home)]] | [[02 - Modelo de Datos y Entidades]] | [[04 - Flujo de Trabajo y Ciclo de Vida de Tareas]]

---

## Estructura de Perfiles (6 Roles)

1. **`DEV` (Superusuario Técnico único, `is_superuser=True`)**:
   - No requiere `PerfilUsuario`; se detecta automáticamente por `es_dev(user)`.
   - Único autorizado a ingresar al Admin de Django (`/admin/`) y configurar catálogos (`Eje`, `Barrio`, `Area`, `Direccion`, etc.).
   - Puede crear/editar proyectos, tareas y dar soporte en Agenda.
   - **No participa del circuito de validación de negocio** (`validar_proyecto`, `validar_tarea`, cierre de prioritarios): recibe `403` (*"El superusuario no participa del circuito de validación de negocio."*).
2. **`INTENDENCIA`**:
   - Visibilidad y gestión global de negocio: ejes (solo lectura), proyectos, tareas, marcar prioritario, aprobar/rechazar validaciones, reportes y respaldo JSON.
   - Ve la Agenda en solo lectura (`gestionar_agenda = False`).
   - **No** accede al Admin de Django (`403`) ni configura catálogos (`403`).
3. **`ASESORIA` (Asesoría Técnica)**:
   - Mismos permisos de negocio que `INTENDENCIA` (incluida validación de proyectos/tareas prioritarios).
   - Administrador funcional exclusivo de la **Agenda** (`gestionar_agenda = True`).
   - **No** accede al Admin de Django ni configura catálogos (`403`).
4. **`SECRETARIA`**:
   - Acceso a proyectos/tareas de su Secretaría + tareas colaborativas `es_otra=True` donde su Secretaría/Dirección esté invitada.
   - No puede editar tareas `es_otra` ajenas (solo actualizar seguimiento).
   - No puede finalizar proyectos/tareas prioritarios (debe enviarlos a `PARA_VALIDAR`).
5. **`DIRECCION`**:
   - Acceso a proyectos donde interviene y tareas de su Dirección + tareas `es_otra=True` donde esté invitada.
   - Solo modifica/completa seguimiento de sus tareas asignadas.
6. **`PUBLICO`**:
   - Usuario autenticado de auditoría en modo solo lectura sobre proyectos y tareas en estado `FINALIZADO`.
   - Sin acceso a `/respaldo/` (`403`), `/agenda/` (`403`) ni configuración.

---

## Matriz de Permisos (`puede(user, accion, objeto=None)`)

| Acción | DEV | INTENDENCIA | ASESORIA | SECRETARIA | DIRECCION | PUBLICO |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`acceder_admin_django`** | Sí | No (403) | No (403) | No (403) | No (403) | No (403) |
| **`configurar_catalogos` (Ejes, etc.)** | Sí | No (403) | No (403) | No (403) | No (403) | No (403) |
| **`ver_todo`** | Sí | Sí | Sí | No | No | No |
| **`ver_proyecto` / `ver_tarea`** | Sí | Sí | Sí | Su ámbito + `es_otra` | Su ámbito + `es_otra` | Solo `FINALIZADO` |
| **`crear_proyecto` / `editar_proyecto`** | Sí | Sí | Sí | Solo su Secretaría | No | No |
| **`validar_proyecto` / `validar_tarea`** | **No (403)** | Sí (`PARA_VALIDAR`) | Sí (`PARA_VALIDAR`) | No | No | No |
| **`finalizar_proyecto` / `finalizar_tarea` (prioritario)** | **No (403)** | Sí | Sí | No (`PARA_VALIDAR`) | No (`PARA_VALIDAR`) | No |
| **`editar_tarea`** | Sí | Sí | Sí | Solo dueña | Solo dueña | No |
| **`actualizar_seguimiento_tarea`** | Sí | Sí | Sí | Dueña o `es_otra` invitada | Asignada o `es_otra` invitada | No |
| **`ver_datos_respaldo`** | Sí | Sí | Sí | No (403) | No (403) | No (403) |
| **`exportar_reportes` / Estadísticas** | Sí (Global) | Sí (Global) | Sí (Global) | Filtrado | Filtrado | Solo `FINALIZADO` |
| **`ver_agenda`** | Sí | Sí (Solo lectura) | Sí | Sus eventos/proy. | Sus eventos/proy. | No (403) |
| **`gestionar_agenda`** | Sí (Soporte) | No (403) | Sí (Exclusivo) | No (403) | No (403) | No (403) |
