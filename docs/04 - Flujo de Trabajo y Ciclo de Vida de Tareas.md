# 04 - Flujo de Trabajo y Ciclo de Vida (Eje → Proyecto → Tarea)
#workflow #estados #ciclo-de-vida #validaciones #proyectos #tareas

Definición de la jerarquía `Eje → Proyecto → Tarea`, estados operativos, prioridad automática por vencimiento, flag colaborativo `es_otra` y circuito de validación jerárquica.

Vínculos: [[00 - Tablero General (Home)]] | [[02 - Modelo de Datos y Entidades]] | [[03 - Jerarquía Organizativa y Permisos]]

---

## Jerarquía de Negocio

```
Eje Estratégico (Global)
 └── Proyecto (Pertenece a 1 Eje; 1 Secretaría responsable; N Direcciones intervinientes M2M)
      ├── AmpliacionProyecto (Incrementa el MCA del Proyecto)
      ├── EventoAgenda (Reuniones/hitos vinculados al Proyecto)
      └── Tarea (Pertenece obligatoriamente a 1 Proyecto)
           └── ReconduccionTarea (Ajustes positivos/negativos que impactan el MCA del Proyecto)
```

---

## Estados y Transiciones

- **Proyecto (`Proyecto.Estado`):** `PLANIFICADO`, `EN_EJECUCION`, `BLOQUEADO`, `PARA_VALIDAR`, `FINALIZADO`, `CANCELADO`.
- **Tarea (`Tarea.ESTADOS_CHOICES`):** `PENDIENTE`, `EN_EJECUCION`, `BLOQUEADA`, `PARA_VALIDAR`, `FINALIZADA`.

```mermaid
stateDiagram-v2
    [*] --> En_Ejecucion : Creación / Inicio
    En_Ejecucion --> Bloqueada : Impedimento (Observación obligatoria)
    Bloqueada --> En_Ejecucion : Desbloqueo
    En_Ejecucion --> Finalizada : Ordinaria cerrada por Secretaría/Dirección
    En_Ejecucion --> Para_Validar : Prioritaria enviada a revisión
    Para_Validar --> Finalizada : Aprobada por Intendencia o Asesoría (con firma en AuditLog)
    Para_Validar --> En_Ejecucion : Rechazada con motivo obligatorio
```

---

## Reglas Clave del Ciclo de Vida

1. **Prioridad Manual (`es_prioritario_intendencia`):**
   - Si un Proyecto (o Tarea) tiene prioridad de Intendencia, `SECRETARIA` y `DIRECCION` tienen bloqueada la opción `Finalizada` y deben enviarlo a `PARA_VALIDAR`.
   - Solo `INTENDENCIA` o `ASESORIA` pueden aprobar o rechazar la validación (`DEV` está excluido del circuito de validación de negocio).
   - Al rechazar, el motivo es obligatorio, se registra en `observaciones`, `ComentarioActualizacion` y `AuditLog (ACCION_RECHAZO)`, y vuelve a `EN_EJECUCION`.
2. **Prioridad Automática (`prioridad_orden`):**
   - `0`: Vencida (`fecha_limite` / `fecha_programada < hoy`) y no finalizada. Aparece primero en listados.
   - `1`: Prioritaria manual (`es_prioritario_intendencia` / `prioritario_intendencia`).
   - `2`: Resto de registros.
3. **Tareas Colaborativas (`es_otra`):**
   - Permite a una Secretaría o Dirección colaborar en un proyecto ajeno mediante `direcciones_invitadas`.
   - Quien es invitado puede visualizarla y actualizar su seguimiento, pero no editar la configuración principal ni archivarla si pertenece a otra secretaría.
4. **Agenda (`EventoAgenda`):**
   - Presenta dos capas en FullCalendar: (a) Fechas programadas de proyectos (solo lectura) y (b) Eventos validados y administrados por Asesoría Técnica.
