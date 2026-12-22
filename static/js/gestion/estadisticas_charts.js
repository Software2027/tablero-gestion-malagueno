/**
 * Renderiza los gráficos interactivos del Módulo Estadísticas usando Chart.js 4.x
 * con estética moderna (degradados, tooltips oscuros, grillas sutiles y texto central en dona).
 */
document.addEventListener('DOMContentLoaded', function () {
    const container = document.getElementById('estadisticasDashboard');
    if (!container || typeof Chart === 'undefined') return;

    const apiUrl = container.dataset.apiUrl;
    if (!apiUrl) return;

    Chart.defaults.font.family = "'Ubuntu', system-ui, -apple-system, sans-serif";
    Chart.defaults.color = '#64748b';
    Chart.defaults.plugins.tooltip.backgroundColor = 'rgba(15, 23, 42, 0.94)';
    Chart.defaults.plugins.tooltip.titleColor = '#ffffff';
    Chart.defaults.plugins.tooltip.bodyColor = '#e2e8f0';
    Chart.defaults.plugins.tooltip.padding = 12;
    Chart.defaults.plugins.tooltip.cornerRadius = 10;
    Chart.defaults.plugins.tooltip.displayColors = true;
    Chart.defaults.plugins.tooltip.boxPadding = 5;

    const gridSutil = {
        color: 'rgba(148, 163, 184, 0.18)',
        borderDash: [4, 4],
    };

    const leyendaModerna = {
        position: 'bottom',
        labels: {
            usePointStyle: true,
            pointStyle: 'circle',
            boxWidth: 8,
            padding: 16,
            font: { size: 12, weight: '600' },
        },
    };

    function fmtARS(valor) {
        const num = Number(valor || 0);
        return '$ ' + num.toLocaleString('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }

    function fmtARSCorto(valor) {
        const num = Number(valor || 0);
        if (num >= 1000000) return '$ ' + (num / 1000000).toFixed(1) + 'M';
        if (num >= 1000) return '$ ' + (num / 1000).toFixed(0) + 'k';
        return '$ ' + num.toLocaleString('es-AR');
    }

    function crearDegradado(canvas, colorTop, colorBottom) {
        const ctx = canvas.getContext('2d');
        const grad = ctx.createLinearGradient(0, 0, 0, 280);
        grad.addColorStop(0, colorTop);
        grad.addColorStop(1, colorBottom);
        return grad;
    }

    function mostrarEstadoVacio(canvas, texto) {
        if (!canvas || !canvas.parentElement) return;
        const wrap = canvas.parentElement;
        wrap.innerHTML =
            '<div style="height:100%; min-height:240px; display:flex; flex-direction:column; align-items:center; justify-content:center; color:#94a3b8; text-align:center; padding:16px; background:#f8fafc; border-radius:12px; border:1px dashed #e2e8f0;">' +
            '<i class="fa-regular fa-chart-bar" style="font-size:28px; margin-bottom:8px; color:#cbd5e1;"></i>' +
            '<span style="font-size:12.5px; font-weight:600;">' + (texto || 'Sin datos para los filtros seleccionados') + '</span>' +
            '</div>';
    }

    fetch(apiUrl)
        .then(function (resp) {
            if (!resp.ok) throw new Error('Error cargando estadísticas');
            return resp.json();
        })
        .then(function (data) {
            // a. Avance por Eje (barras apiladas por estado)
            const ctxEje = document.getElementById('chartAvanceEje');
            if (ctxEje && data.avance_por_eje) {
                if (!data.avance_por_eje.labels || data.avance_por_eje.labels.length === 0) {
                    mostrarEstadoVacio(ctxEje, 'No hay tareas para mostrar por Eje.');
                } else {
                    new Chart(ctxEje, {
                        type: 'bar',
                        data: {
                            labels: data.avance_por_eje.labels,
                            datasets: data.avance_por_eje.datasets.map(function (ds) {
                                return Object.assign({}, ds, { borderRadius: 5, borderSkipped: false });
                            })
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            plugins: { legend: leyendaModerna },
                            scales: {
                                x: { stacked: true, grid: { display: false }, border: { display: false } },
                                y: { stacked: true, beginAtZero: true, grid: gridSutil, border: { display: false }, ticks: { precision: 0 } }
                            }
                        }
                    });
                }
            }

            // b. Avance por Proyecto (barras horizontales con colores semánticos)
            const ctxProy = document.getElementById('chartAvanceProyecto');
            if (ctxProy && data.avance_por_proyecto) {
                if (!data.avance_por_proyecto.labels || data.avance_por_proyecto.labels.length === 0) {
                    mostrarEstadoVacio(ctxProy, 'No hay proyectos visibles con los filtros actuales.');
                } else {
                    new Chart(ctxProy, {
                        type: 'bar',
                        data: {
                            labels: data.avance_por_proyecto.labels,
                            datasets: [{
                                label: '% Avance Ponderado',
                                data: data.avance_por_proyecto.data,
                                backgroundColor: data.avance_por_proyecto.colors || '#338c33',
                                borderRadius: 8,
                                borderSkipped: false,
                                barThickness: 18
                            }]
                        },
                        options: {
                            indexAxis: 'y',
                            responsive: true,
                            maintainAspectRatio: false,
                            plugins: {
                                legend: { display: false },
                                tooltip: {
                                    callbacks: {
                                        label: function (ctx) {
                                            return ' Avance: ' + Number(ctx.raw || 0).toFixed(1) + '%';
                                        }
                                    }
                                }
                            },
                            scales: {
                                x: {
                                    beginAtZero: true,
                                    max: 100,
                                    grid: gridSutil,
                                    border: { display: false },
                                    ticks: { callback: function (v) { return v + '%'; } }
                                },
                                y: { grid: { display: false }, border: { display: false } }
                            }
                        }
                    });
                }
            }

            // c. Evolución temporal (línea suave con degradado)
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
                                backgroundColor: crearDegradado(ctxTemp, 'rgba(36, 109, 168, 0.25)', 'rgba(36, 109, 168, 0.0)'),
                                borderWidth: 2.5,
                                tension: 0.35,
                                fill: true,
                                pointRadius: 4,
                                pointBackgroundColor: '#246da8',
                                pointBorderColor: '#ffffff',
                                pointBorderWidth: 2,
                                pointHoverRadius: 6
                            },
                            {
                                label: 'Finalizadas',
                                data: data.evolucion_temporal.finalizadas,
                                borderColor: '#338c33',
                                backgroundColor: crearDegradado(ctxTemp, 'rgba(51, 140, 51, 0.25)', 'rgba(51, 140, 51, 0.0)'),
                                borderWidth: 2.5,
                                tension: 0.35,
                                fill: true,
                                pointRadius: 4,
                                pointBackgroundColor: '#338c33',
                                pointBorderColor: '#ffffff',
                                pointBorderWidth: 2,
                                pointHoverRadius: 6
                            }
                        ]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: { legend: leyendaModerna },
                        scales: {
                            x: { grid: { display: false }, border: { display: false } },
                            y: { beginAtZero: true, grid: gridSutil, border: { display: false }, ticks: { precision: 0 } }
                        }
                    }
                });
            }

            // d. Presupuesto (adaptado a Secretaría / Dirección / Área)
            const ctxPres = document.getElementById('chartPresupuestoSecretaria');
            if (ctxPres && data.presupuesto_por_secretaria) {
                if (!data.presupuesto_por_secretaria.labels || data.presupuesto_por_secretaria.labels.length === 0) {
                    mostrarEstadoVacio(ctxPres, 'Sin montos registrados en el alcance actual.');
                } else {
                    new Chart(ctxPres, {
                        type: 'bar',
                        data: {
                            labels: data.presupuesto_por_secretaria.labels,
                            datasets: [
                                { label: 'MCA', data: data.presupuesto_por_secretaria.mca, backgroundColor: '#102b4f', borderRadius: 6, barPercentage: 0.72, categoryPercentage: 0.7 },
                                { label: 'Devengado', data: data.presupuesto_por_secretaria.devengado, backgroundColor: '#f59e0b', borderRadius: 6, barPercentage: 0.72, categoryPercentage: 0.7 },
                                { label: 'Pagado', data: data.presupuesto_por_secretaria.pagado, backgroundColor: '#338c33', borderRadius: 6, barPercentage: 0.72, categoryPercentage: 0.7 }
                            ]
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            plugins: {
                                legend: leyendaModerna,
                                tooltip: {
                                    callbacks: {
                                        label: function (ctx) {
                                            return ' ' + ctx.dataset.label + ': ' + fmtARS(ctx.raw);
                                        }
                                    }
                                }
                            },
                            scales: {
                                x: { grid: { display: false }, border: { display: false } },
                                y: { beginAtZero: true, grid: gridSutil, border: { display: false }, ticks: { callback: function (v) { return fmtARSCorto(v); } } }
                            }
                        }
                    });
                }
            }

            // e. Cumplimiento de plazos (dona moderna con total en el centro)
            const ctxPlazos = document.getElementById('chartCumplimientoPlazos');
            if (ctxPlazos && data.cumplimiento_plazos) {
                const totalPlazos = (data.cumplimiento_plazos.data || []).reduce(function (a, b) { return a + b; }, 0);
                if (totalPlazos === 0) {
                    mostrarEstadoVacio(ctxPlazos, 'Sin tareas para evaluar cumplimiento de plazos.');
                } else {
                    const centerTextPlugin = {
                        id: 'centerTextPlazos',
                        afterDraw: function (chart) {
                            const meta = chart.getDatasetMeta(0);
                            if (!meta || !meta.data || !meta.data.length) return;
                            const x = meta.data[0].x;
                            const y = meta.data[0].y;
                            const c = chart.ctx;
                            c.save();
                            c.textAlign = 'center';
                            c.textBaseline = 'middle';
                            c.fillStyle = '#0f172a';
                            c.font = "800 22px 'Ubuntu', sans-serif";
                            c.fillText(String(totalPlazos), x, y - 8);
                            c.fillStyle = '#64748b';
                            c.font = "600 11.5px 'Ubuntu', sans-serif";
                            c.fillText('Tareas', x, y + 12);
                            c.restore();
                        }
                    };
                    new Chart(ctxPlazos, {
                        type: 'doughnut',
                        data: {
                            labels: data.cumplimiento_plazos.labels,
                            datasets: [{
                                data: data.cumplimiento_plazos.data,
                                backgroundColor: ['#338c33', '#ef4444', '#f59e0b'],
                                borderWidth: 3,
                                borderColor: '#ffffff',
                                borderRadius: 6,
                                hoverOffset: 8
                            }]
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            cutout: '70%',
                            plugins: {
                                legend: leyendaModerna,
                                tooltip: {
                                    callbacks: {
                                        label: function (ctx) {
                                            const val = Number(ctx.raw || 0);
                                            const pct = totalPlazos > 0 ? ((val / totalPlazos) * 100).toFixed(1) : '0.0';
                                            return ' ' + ctx.label + ': ' + val + ' (' + pct + '%)';
                                        }
                                    }
                                }
                            }
                        },
                        plugins: [centerTextPlugin]
                    });
                }
            }

            // f. Inversión y tareas por Barrio (con degradado)
            const ctxBarrio = document.getElementById('chartPorBarrio');
            if (ctxBarrio && data.por_barrio) {
                if (!data.por_barrio.labels || data.por_barrio.labels.length === 0) {
                    mostrarEstadoVacio(ctxBarrio, 'Sin datos territoriales por barrio en tu alcance.');
                } else {
                    new Chart(ctxBarrio, {
                        type: 'bar',
                        data: {
                            labels: data.por_barrio.labels,
                            datasets: [{
                                label: 'MCA por Barrio ($)',
                                data: data.por_barrio.mca,
                                backgroundColor: crearDegradado(ctxBarrio, '#246da8', '#60a5fa'),
                                borderRadius: 8,
                                borderSkipped: false
                            }]
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            plugins: {
                                legend: { display: false },
                                tooltip: {
                                    callbacks: {
                                        label: function (ctx) {
                                            const cant = (data.por_barrio.cantidades && data.por_barrio.cantidades[ctx.dataIndex]) || 0;
                                            return ' MCA: ' + fmtARS(ctx.raw) + ' (' + cant + ' tarea/s)';
                                        }
                                    }
                                }
                            },
                            scales: {
                                x: { grid: { display: false }, border: { display: false } },
                                y: { beginAtZero: true, grid: gridSutil, border: { display: false }, ticks: { callback: function (v) { return fmtARSCorto(v); } } }
                            }
                        }
                    });
                }
            }

            // g. Mapa Interactivo de Proyectos con Leaflet
            const mapaEl = document.getElementById('estadisticasMapaLeaflet');
            const modoColorEl = document.getElementById('mapaModoColor');
            const filtroEstEl = document.getElementById('mapaFiltroEstado');
            const leyendaEl = document.getElementById('mapaLeyenda');
            const contadorEl = document.getElementById('mapaContadorPins');
            const proyectosMapa = data.mapa_proyectos || [];

            if (mapaEl && typeof L !== 'undefined') {
                const mapLeaflet = L.map(mapaEl).setView([-31.4667, -64.3550], 13);
                const capaUrbana = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', {
                    maxZoom: 19,
                    attribution: 'Tiles &copy; Esri'
                });
                const capaSatelite = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
                    maxZoom: 19,
                    attribution: 'Tiles &copy; Esri'
                });
                capaSatelite.addTo(mapLeaflet);
                L.control.layers({ 'Vista Satelital': capaSatelite, 'Mapa Urbano': capaUrbana }).addTo(mapLeaflet);

                const capaMarcadores = L.layerGroup().addTo(mapLeaflet);

                function renderizarMapa() {
                    capaMarcadores.clearLayers();
                    const modo = modoColorEl ? modoColorEl.value : 'secretaria';
                    const estFiltro = filtroEstEl ? filtroEstEl.value : '';

                    const filtrados = proyectosMapa.filter(function (p) {
                        return !estFiltro || p.estado === estFiltro;
                    });

                    if (contadorEl) {
                        contadorEl.textContent = '(' + filtrados.length + ' proyecto/s en mapa)';
                    }

                    const leyendaMap = {};
                    const bounds = [];

                    filtrados.forEach(function (p) {
                        const colorPin = modo === 'estado' ? p.estado_color : p.secretaria_color;
                        const etiquetaLeyenda = modo === 'estado' ? p.estado_display : (p.secretaria_codigo || p.secretaria);
                        if (etiquetaLeyenda && !leyendaMap[etiquetaLeyenda]) {
                            leyendaMap[etiquetaLeyenda] = colorPin;
                        }

                        const pinIcon = L.divIcon({
                            className: 'custom-leaflet-pin',
                            html:
                                '<div style="width:32px;height:32px;border-radius:50% 50% 50% 0;transform:rotate(-45deg);background:' + colorPin + ';border:2.5px solid #ffffff;box-shadow:0 3px 10px rgba(15,23,42,0.35);display:flex;align-items:center;justify-content:center;">' +
                                '<i class="fa-solid fa-diagram-project" style="transform:rotate(45deg);color:#ffffff;font-size:12px;"></i>' +
                                '</div>',
                            iconSize: [32, 32],
                            iconAnchor: [16, 32],
                            popupAnchor: [0, -30]
                        });

                        const marker = L.marker([p.lat, p.lng], { icon: pinIcon });

                        const enlaceHtml = p.url
                            ? '<div style="margin-top:8px;"><a href="' + p.url + '" style="color:#1d4ed8;font-weight:700;text-decoration:none;">Ver detalle del proyecto &rarr;</a></div>'
                            : '';
                        const ubicHtml = p.ubicacion
                            ? '<div style="color:#475569;font-size:11.5px;margin-top:2px;"><i class="fa-solid fa-location-dot"></i> ' + p.ubicacion.replace(/</g, '&lt;') + '</div>'
                            : '';

                        marker.bindPopup(
                            '<div style="min-width:220px;font-family:Ubuntu,sans-serif;font-size:12.5px;line-height:1.45;">' +
                            '<strong style="font-size:13.5px;color:#0f172a;display:block;">' + p.nombre.replace(/</g, '&lt;') + '</strong>' +
                            ubicHtml +
                            '<div style="margin-top:6px;">' +
                            '<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;color:#fff;background:' + p.secretaria_color + ';margin-right:4px;">' + (p.secretaria_codigo || '') + '</span>' +
                            '<span style="display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;color:#fff;background:' + p.estado_color + ';">' + p.estado_display + '</span>' +
                            '</div>' +
                            '<div style="margin-top:6px;color:#334155;">' +
                            '<b>Avance:</b> ' + p.avance.toFixed(1) + '%<br>' +
                            '<b>MCA:</b> ' + fmtARS(p.mca) + ' · <b>Pagado:</b> ' + fmtARS(p.pagado) +
                            '</div>' +
                            enlaceHtml +
                            '</div>'
                        );
                        marker.addTo(capaMarcadores);
                        bounds.push([p.lat, p.lng]);
                    });

                    if (leyendaEl) {
                        leyendaEl.innerHTML = '';
                        Object.keys(leyendaMap).forEach(function (k) {
                            const chip = document.createElement('span');
                            chip.style.cssText = 'display:inline-flex;align-items:center;gap:6px;padding:3px 10px;border-radius:999px;font-size:11.5px;font-weight:700;background:#f8fafc;border:1px solid #e2e8f0;color:#334155;';
                            chip.innerHTML = '<span style="width:10px;height:10px;border-radius:50%;background:' + leyendaMap[k] + ';display:inline-block;"></span>' + k;
                            leyendaEl.appendChild(chip);
                        });
                        if (filtrados.length === 0) {
                            leyendaEl.innerHTML = '<span class="muted" style="font-size:12px;">No hay proyectos con ubicación marcada en el mapa para estos filtros.</span>';
                        }
                    }

                    if (bounds.length > 0) {
                        mapLeaflet.fitBounds(bounds, { padding: [36, 36], maxZoom: 15 });
                    }
                }

                if (modoColorEl) modoColorEl.addEventListener('change', renderizarMapa);
                if (filtroEstEl) filtroEstEl.addEventListener('change', renderizarMapa);

                document.querySelectorAll('.stats-tab-btn').forEach(function (btn) {
                    btn.addEventListener('click', function () {
                        if (btn.getAttribute('data-tab') === 'tab-mapa') {
                            setTimeout(function () {
                                mapLeaflet.invalidateSize();
                                renderizarMapa();
                            }, 70);
                        }
                    });
                });

                renderizarMapa();
            }
        })
        .catch(function (err) {
            console.error('Error en Estadísticas:', err);
        });
});
