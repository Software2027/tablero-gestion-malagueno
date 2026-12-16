# Tablero de Gestión Municipal - MALAGUEÑO
#tablero-gestion #malagueño #arquitectura #indice

Bienvenido a la base de conocimiento y documentación técnica del **Tablero de Gestión Municipal de Malagueño**. Esta documentación está organizada para ser consultada y navegada mediante [[Obsidian]].

---

## Visión General del Proyecto

El sistema es una plataforma web centralizada para el control, monitoreo y gestión pública de la Municipalidad de Malagueño bajo la jerarquía **Eje → Proyecto → Tarea**. Permite realizar seguimiento integral (operativo, físico y financiero consolidado), medir el impacto territorial en los 31 barrios, coordinar eventos en la **Agenda Institucional**, analizar indicadores en el módulo de **Estadísticas** y emitir informes ejecutivos oficiales en PDF/CSV/JSON.

> [!NOTE] Identidad Visual Clave
> - **Tipografía Institucional:** `Ubuntu`, sans-serif.
> - **Color Primario de Marca:** `#338c33` (Verde Institucional Malagueño).
> - **Variantes y Acentos:** Paleta complementaria para estados de semáforo (Verde, Amarillo, Rojo, Gris) y paneles contrastados.

---

## Mapa de Contenidos (MOC)

1. **[[01 - Arquitectura y Tecnologías]]**: Stack base (Django, MySQL/PyMySQL, Chart.js, FullCalendar), estructura de directorios y configuración.
2. **[[02 - Modelo de Datos y Entidades]]**: Entidades ORM (`Eje`, `Proyecto`, `AmpliacionProyecto`, `ReconduccionTarea`, `Tarea`, `EventoAgenda`, `Area`, `Direccion`, `PerfilUsuario`, `Barrio`, `ComentarioActualizacion`, `ArchivoAdjunto`, `AuditLog`).
3. **[[03 - Jerarquía Organizativa y Permisos]]**: Matriz RBAC de los 6 roles (`DEV`, `INTENDENCIA`, `ASESORIA`, `SECRETARIA`, `DIRECCION`, `PUBLICO`) y separación técnica vs. negocio.
4. **[[04 - Flujo de Trabajo y Ciclo de Vida de Tareas]]**: Flujo `Eje → Proyecto → Tarea`, prioridad automática, flag colaborativo `es_otra` y validación superior.
5. **[[05 - Reglas de Negocio y Fórmulas]]**: Consolidación financiera de Proyecto (`MCA`, `deuda_flotante`, `avance_ponderado`), regla contable blindada, impacto territorial y semáforos de Proyecto/Área.
6. **[[06 - Especificaciones de Interfaz y UX-UI]]**: Diseño visual, tipografía **Ubuntu**, paleta `#338c33`, sidebar responsive y menú hamburguesa móvil.
7. **[[07 - Plan de Implementación por Fases]]**: Plan de implementación por fases (Fases 0 a 8 completadas).
8. **[[09 - Registro de Pruebas y Modificaciones]]**: Historial completo de observaciones, pruebas y mejoras.
9. **[[10 - Guia de Matriz Economica y Montos]]**: Guía práctica de carga presupuestaria.
10. **[[11 - Manual Integral de Operacion y Roles del Sistema]]**: Manual paso a paso para cada rol operativo.

---

## Metadatos Técnicos

- **Framework Backend:** Django `>= 4.2.14, < 5.2`
- **Motor de Base de Datos:** MySQL `8.0+` (SQLite en memoria para suite de tests)
- **Visualización:** Chart.js 4.x (Estadísticas) y FullCalendar 6.x (Agenda)
- **Auditoría:** Trazabilidad inmutable multi-entidad (`AuditLog`: tarea, proyecto, ampliacion, reconduccion, evento)
