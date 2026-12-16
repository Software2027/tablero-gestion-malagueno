# 05 - Reglas de Negocio y Fórmulas
#reglas-negocio #formulas #finanzas #semaforo #territorio

Fórmulas matemáticas de consolidación financiera por Proyecto y Tarea, regla contable blindada, imputación territorial barrial y semáforos de salud.

Vínculos: [[00 - Tablero General (Home)]] | [[02 - Modelo de Datos y Entidades]] | [[04 - Flujo de Trabajo y Ciclo de Vida de Tareas]]

---

## 1. Consolidación Financiera a Nivel Proyecto

Cada `Proyecto` expone propiedades cacheadas (`@cached_property`):

- **Total Ampliaciones:** $\text{total\_ampliaciones} = \sum \text{AmpliacionProyecto.monto}$ (debe ser $> 0$).
- **Total Reconducciones:** $\text{total\_reconducciones} = \sum \text{ReconduccionTarea.monto\_ajuste}$ (puede ser negativo o positivo).
- **MCA Calculado del Proyecto:**
  $$MCA_{\text{proyecto}} = \text{monto\_base} + \text{total\_ampliaciones} + \text{total\_reconducciones} \quad (\ge 0)$$
- **Total Devengado:** $\sum \text{tarea.monto\_devengado}$ (tareas no archivadas).
- **Total Pagado:** $\sum \text{tarea.monto\_pagado}$ (tareas no archivadas).
- **Deuda Flotante:** $\text{total\_devengado} - \text{total\_pagado}$.
- **Avance Ponderado (`avance_ponderado`):**
  - Excluye tareas archivadas y `CANCELADAS`.
  - Si $\sum \text{MCA}_{\text{tarea}} > 0$: $\dfrac{\sum (\text{porcentaje\_general}_i \times MCA_i)}{\sum MCA_i}$.
  - Si todas las tareas tienen monto $0$: promedio simple de `porcentaje_general`.

---

## 2. Regla Contable Blindada (Tarea y Proyecto)

Implementada en `validar_regla_contable()` (`gestion/utils.py`) y ejecutada en `Tarea.clean()` y `Proyecto.clean()`:
$$0 \le \text{Monto Pagado} \le \text{Monto Devengado} \le MCA$$
Cualquier intento de guardar datos que violen esta desigualdad lanza `ValidationError` y bloquea el guardado.

---

## 3. Impacto Territorial y Beneficiarios

- **Barrio Principal:** Absorbe el **100%** del monto de la tarea para evitar duplicación presupuestaria.
- **Barrios Adicionales:** Registran cobertura territorial sin sumar montos.
- **Beneficiarios:** Por viviendas ($\text{viviendas} \times 3.5$), por personas directas/indirectas o sin dato ($0$).

---

## 4. Semáforos de Salud (`gestion/utils.py`)

### Semáforo por Área (`calcular_semaforo_area`)
- **ROJO:** Al menos 1 tarea vencida (`fecha_limite < hoy` y no finalizada).
- **AMARILLO:** Sin vencidas, con tareas `BLOQUEADA` o próximas a vencer ($\le 7$ días).
- **VERDE:** Al día.
- **GRIS:** Sin tareas asignadas.

### Semáforo por Proyecto (`calcular_semaforo_proyecto`)
- **ROJO:** Tiene tareas vencidas **o** $\text{deuda\_flotante} > 30\%$ del `total_devengado`.
- **AMARILLO:** Sin alertas rojas, con tareas bloqueadas o próximas a vencer ($\le 7$ días).
- **VERDE:** Ejecución y finanzas al día.
