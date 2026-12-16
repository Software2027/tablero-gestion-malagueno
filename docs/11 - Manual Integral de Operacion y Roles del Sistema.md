# Manual Integral de Operación y Roles del Sistema
**Plataforma de Control de Gestión Municipal · MALAGUEÑO**  
*Gestión 2023 - 2027 · Intendente Marcos Fey*

---

## 1. Objetivo y Alcance del Sistema

Centralizar, monitorear y auditar en tiempo real la planificación, ejecución operativa, impacto territorial e inversión económica bajo la jerarquía **Eje → Proyecto → Tarea**, abarcando:
- **14 Secretarías Municipales** y sus Direcciones dependientes.
- **31 Barrios del Ejido Catastral** de Malagueño.
- **Agenda Institucional** (FullCalendar + Fechas programadas de proyectos).
- **Estadísticas Interactivas** (Chart.js 4.x con caché y exportación CSV/PDF).
- **Informes Oficiales de 5 Secciones** y **Respaldo Atómico JSON**.

---

## 2. Matriz Definitiva de los 6 Roles

| Característica / Acción | DEV (Superuser) | INTENDENCIA | ASESORÍA TÉCNICA | SECRETARÍA | DIRECCIÓN | PÚBLICO |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Admin de Django (`/admin/`)** | **Sí (Exclusivo)** | No (403) | No (403) | No (403) | No (403) | No (403) |
| **Configurar Catálogos (Ejes, etc.)** | **Sí (Exclusivo)** | No (403) | No (403) | No (403) | No (403) | No (403) |
| **Ver Ejes, Proyectos y Tareas** | Global | Global | Global | Su Secretaría + `es_otra` | Su Dirección + `es_otra` | Solo `FINALIZADO` |
| **Crear / Editar Proyectos y Tareas** | Sí (Soporte) | Sí (Global) | Sí (Global) | Su Secretaría | Solo Tareas suyas | No |
| **Validar / Rechazar Prioritarios** | **No (403)** | **Sí** | **Sí** | No (`PARA_VALIDAR`) | No (`PARA_VALIDAR`) | No |
| **Gestionar Agenda (CRUD)** | Sí (Soporte) | No (Solo ver) | **Sí (Exclusivo)** | No | No | No |
| **Ver Agenda** | Sí | Sí | Sí | Sus eventos/proy. | Sus eventos/proy. | No (403) |
| **Estadísticas y Reportes** | Global | Global | Global | Filtrado | Filtrado | Solo `FINALIZADO` |
| **Datos y Respaldo JSON** | Sí | Sí | Sí | No (403) | No (403) | No (403) |

---

## 3. Funcionamiento Paso a Paso por Rol

1. **DEV (`dev`, único superusuario):**
   - Administra catálogos (`Ejes`, `Barrios`, `Áreas`, `Direcciones`), usuarios y `/admin/`. Da soporte técnico en Proyectos, Tareas y Agenda, pero **no** aprueba ni rechaza validaciones de negocio.
2. **INTENDENCIA (`intendencia`):**
   - Monitorea el Panel Ejecutivo, Estadísticas y Reportes; crea/edita proyectos y tareas; marca prioridad estratégica (`★`); **aprueba o rechaza** proyectos y tareas enviadas a `PARA_VALIDAR`; consulta la Agenda en modo lectura y gestiona respaldos JSON.
3. **ASESORÍA TÉCNICA (`asesoria`):**
   - Mismos permisos de negocio que Intendencia (incluida validación de prioritarios) y **administración exclusiva de la Agenda** (crea/edita/elimina eventos y define participantes requeridos).
4. **SECRETARÍA (`secretaria.obras`, etc.):**
   - Gestiona proyectos y tareas de su dependencia y actualiza seguimiento en tareas colaborativas `es_otra`. Si un proyecto/tarea es prioritario para Intendencia, al finalizar debe enviarlo a `PARA_VALIDAR`.
5. **DIRECCIÓN (`direccion.obras`, etc.):**
   - Gestiona y actualiza el seguimiento de sus tareas asignadas y de las tareas `es_otra` donde fue invitada.
6. **PÚBLICO (`publico`):**
   - Auditoría externa en modo solo lectura sobre proyectos y tareas `FINALIZADOS`. Sin acceso a Agenda ni Respaldo.
