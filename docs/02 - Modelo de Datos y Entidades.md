# 02 - Modelo de Datos y Entidades
#base-de-datos #modelos #orm #django #diagrama

Detalle de la estructura relacional actual (`Eje → Proyecto → Tarea`, Agenda, Territorio y Auditoría Multi-Entidad).

Vínculos: [[01 - Arquitectura y Tecnologías]] | [[03 - Jerarquía Organizativa y Permisos]] | [[05 - Reglas de Negocio y Fórmulas]]

---

## Diagrama Entidad - Relación (ERD)

```mermaid
erDiagram
    EJE ||--o{ PROYECTO : "agrupa"
    AREA ||--o{ PROYECTO : "secretaria_responsable"
    DIRECCION }o--o{ PROYECTO : "direcciones_intervinientes"
    PROYECTO ||--o{ AMPLIACION_PROYECTO : "ampliaciones"
    PROYECTO ||--o{ EVENTO_AGENDA : "eventos"
    PROYECTO ||--o{ TAREA : "tareas"
    TAREA ||--o{ RECONDUCCION_TAREA : "reconducciones"
    TAREA ||--o{ COMENTARIO_ACTUALIZACION : "comentarios"
    TAREA ||--o{ ARCHIVO_ADJUNTO : "archivos"
    BARRIO ||--o{ TAREA : "barrio_principal"
    DIRECCION }o--o{ TAREA : "direcciones_invitadas"
    USER ||--|| PERFIL_USUARIO : "perfil"
    USER ||--o{ AUDIT_LOG : "usuario"
```

---

## Catálogo de Modelos (`gestion/models.py`)

1. **`Eje`**: `nombre` (único), `descripcion`, `activo`, `creado_en`, `actualizado_en`.
2. **`Proyecto`**: `eje` (FK PROTECT), `nombre`, `descripcion`, `secretaria_responsable` (FK a `Area`), `direcciones_intervinientes` (M2M a `Direccion`), `fecha_programada`, `fecha_inicio_real`, `fecha_fin_real`, `estado` (`PLANIFICADO`, `EN_EJECUCION`, `BLOQUEADO`, `PARA_VALIDAR`, `FINALIZADO`, `CANCELADO`), `es_prioritario_intendencia`, `monto_base`, `observaciones`, `creado_por`. Propiedades `@cached_property`: `total_ampliaciones`, `total_reconducciones`, `mca_calculado`, `total_devengado`, `total_pagado`, `deuda_flotante`, `avance_ponderado`.
3. **`AmpliacionProyecto`**: `proyecto` (FK CASCADE), `descripcion`, `monto` (> 0), `fecha`, `creado_por`, `creado_en`.
4. **`ReconduccionTarea`**: `tarea` (FK CASCADE), `motivo`, `monto_ajuste` (positivo o negativo), `fecha`, `creado_por`, `creado_en`.
5. **`Tarea`**: `proyecto` (FK PROTECT obligatorio), `titulo`, `descripcion`, `area_principal`, `direccion`, `es_otra`, `direcciones_invitadas` (M2M), `areas_intervinientes` (M2M), `estado`, `prioridad`, `prioritario_intendencia`, `fecha_limite`, porcentajes (`general`, `fisico`, `financiero`), campos presupuestarios (`presupuesto_oficial`, `monto_adjudicado`, `redeterminaciones`, `ampliaciones`, `monto_devengado`, `monto_pagado`, `pagos_en_tramite`), `barrio_principal`, `barrios_adicionales`, modalidad y cantidades de beneficiarios, `archivado`.
6. **`EventoAgenda`**: `proyecto` (FK CASCADE), `titulo`, `descripcion`, `fecha_inicio`, `fecha_fin` (> `fecha_inicio`), `ubicacion`, `estado` (`PROGRAMADO`, `REALIZADO`, `CANCELADO`, `REPROGRAMADO`), `requiere_intendente`, `requiere_secretarios` (M2M `User`), `requiere_directores` (M2M `User`), `creado_por`.
7. **`PerfilUsuario`**: `user` (OneToOne `User`), `rol` (`TextChoices`: `DEV`, `INTENDENCIA`, `ASESORIA`, `SECRETARIA`, `DIRECCION`, `PUBLICO`), `secretaria` (FK opcional `Area`), `area` (legacy), `direccion` (FK opcional `Direccion`), `telefono`, `activo`. (`DEV` se detecta por `user.is_superuser=True`).
8. **`Area`, `Direccion`, `Barrio`, `ComentarioActualizacion`, `ArchivoAdjunto`**: Catálogos organizativos/territoriales y evidencias multimedia (límite 40 MB).
9. **`AuditLog`**: `entidad` (`tarea` | `proyecto` | `ampliacion` | `reconduccion` | `evento`), `entidad_id`, `tarea` (nullable), `usuario`, `accion`, `campo_modificado`, `valor_anterior`, `valor_nuevo`, `timestamp`.
