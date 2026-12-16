/**
 * Renderiza los gráficos interactivos del Módulo Estadísticas usando Chart.js 4.x.
 * Consume /estadisticas/api/ preservando los query params de filtros activos.
 */
document.addEventListener('DOMContentLoaded', function () {
    const container = document.getElementById('estadisticasDashboard');
    if (!container || typeof Chart === 'undefined') return;

    const apiUrl = container.dataset.apiUrl;
    if (!apiUrl) return;

    fetch(apiUrl)
        .then(function (resp) {
            if (!resp.ok) throw new Error('Error cargando estadísticas');
            return resp.json();
        })
        .then(function (data) {
            // a. Avance por Eje (barras apiladas por estado)
            const ctxEje = document.getElementById('chartAvanceEje');
            if (ctxEje && data.avance_por_eje) {
                new Chart(ctxEje, {
                    type: 'bar',
                    data: {
                        labels: data.avance_por_eje.labels,
                        datasets: data.avance_por_eje.datasets
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        scales: {
                            x: { stacked: true },
                            y: { stacked: true, beginAtZero: true }
                        }
                    }
                });
            }

            // b. Avance por Proyecto (barras horizontales % avance_ponderado)
            const ctxProy = document.getElementById('chartAvanceProyecto');
            if (ctxProy && data.avance_por_proyecto) {
                new Chart(ctxProy, {
                    type: 'bar',
                    data: {
                        labels: data.avance_por_proyecto.labels,
                        datasets: [{
                            label: '% Avance Ponderado',
                            data: data.avance_por_proyecto.data,
                            backgroundColor: '#338c33',
                            borderRadius: 5
                        }]
                    },
                    options: {
                        indexAxis: 'y',
                        responsive: true,
                        maintainAspectRatio: false,
                        scales: {
                            x: { beginAtZero: true, max: 100 }
                        }
                    }
                });
            }

            // c. Evolución temporal (línea finalizadas vs programadas por mes)
            const ctxTemp = document.getElementById('chartEvolucionTemporal');
            if (ctxTemp && data.evolucion_temporal) {
                new Chart(ctxTemp, {
                    type: 'line',
                    data: {
                        labels: data.evolucion_temporal.labels,
                        datasets: [
                            {
                                label: 'Programadas',
                                data: data.evolucion_temporal.programadas,
                                borderColor: '#246da8',
                                backgroundColor: 'rgba(36, 109, 168, 0.12)',
                                tension: 0.25,
                                fill: true
                            },
                            {
                                label: 'Finalizadas',
                                data: data.evolucion_temporal.finalizadas,
                                borderColor: '#338c33',
                                backgroundColor: 'rgba(51, 140, 51, 0.15)',
                                tension: 0.25,
                                fill: true
                            }
                        ]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        scales: { y: { beginAtZero: true } }
                    }
                });
            }

            // d. Presupuesto por Secretaría (MCA, devengado, pagado)
            const ctxPres = document.getElementById('chartPresupuestoSecretaria');
            if (ctxPres && data.presupuesto_por_secretaria) {
                new Chart(ctxPres, {
                    type: 'bar',
                    data: {
                        labels: data.presupuesto_por_secretaria.labels,
                        datasets: [
                            { label: 'MCA', data: data.presupuesto_por_secretaria.mca, backgroundColor: '#102b4f' },
                            { label: 'Devengado', data: data.presupuesto_por_secretaria.devengado, backgroundColor: '#d97706' },
                            { label: 'Pagado', data: data.presupuesto_por_secretaria.pagado, backgroundColor: '#338c33' }
                        ]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        scales: { y: { beginAtZero: true } }
                    }
                });
            }

            // e. Cumplimiento de plazos (torta)
            const ctxPlazos = document.getElementById('chartCumplimientoPlazos');
            if (ctxPlazos && data.cumplimiento_plazos) {
                new Chart(ctxPlazos, {
                    type: 'doughnut',
                    data: {
                        labels: data.cumplimiento_plazos.labels,
                        datasets: [{
                            data: data.cumplimiento_plazos.data,
                            backgroundColor: ['#338c33', '#dc2626', '#d97706']
                        }]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false
                    }
                });
            }

            // f. Inversión y tareas por Barrio
            const ctxBarrio = document.getElementById('chartPorBarrio');
            if (ctxBarrio && data.por_barrio) {
                new Chart(ctxBarrio, {
                    type: 'bar',
                    data: {
                        labels: data.por_barrio.labels,
                        datasets: [{
                            label: 'MCA por Barrio ($)',
                            data: data.por_barrio.mca,
                            backgroundColor: '#246da8',
                            borderRadius: 5
                        }]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        scales: { y: { beginAtZero: true } }
                    }
                });
            }
        })
        .catch(function (err) {
            console.error('Error en Estadísticas:', err);
        });
});
