/**
 * Filtrado en cascada para el Admin de Django (Usuario / PerfilUsuario):
 * Secretaría -> Dirección (nivel raíz) -> Subdirección (hija).
 */
(function () {
    'use strict';

    function initPerfilCascada() {
        const secSelects = document.querySelectorAll('select[id$="-secretaria"], select#id_secretaria');
        if (!secSelects.length) {
            return;
        }

        fetch('/api/dependencias-cascada/', { credentials: 'same-origin' })
            .then(function (resp) {
                if (!resp.ok) {
                    throw new Error('No se pudo cargar el catálogo de dependencias');
                }
                return resp.json();
            })
            .then(function (data) {
                const dependencias = data.dependencias || [];
                secSelects.forEach(function (secSelect) {
                    configurarGrupo(secSelect, dependencias);
                });
            })
            .catch(function (err) {
                console.warn('[perfil_cascada]', err);
            });
    }

    function configurarGrupo(secSelect, dependencias) {
        const prefix = secSelect.id.replace(/secretaria$/, '');
        const dirSelect = document.getElementById(prefix + 'direccion');
        const subSelect = document.getElementById(prefix + 'subdireccion');

        if (!dirSelect || !subSelect) {
            return;
        }

        function poblarSelect(selectEl, items, valorActual, textoVacio) {
            const valorStr = valorActual ? String(valorActual) : '';
            selectEl.innerHTML = '';

            const optVacio = document.createElement('option');
            optVacio.value = '';
            optVacio.textContent = textoVacio || '---------';
            selectEl.appendChild(optVacio);

            let encontrado = false;
            items.forEach(function (item) {
                const opt = document.createElement('option');
                opt.value = String(item.id);
                opt.textContent = item.nombre;
                if (opt.value === valorStr) {
                    opt.selected = true;
                    encontrado = true;
                }
                selectEl.appendChild(opt);
            });

            if (!encontrado) {
                selectEl.value = '';
            }
        }

        function actualizarDirecciones(mantenerSeleccion) {
            const secId = parseInt(secSelect.value, 10) || null;
            const prevDir = mantenerSeleccion ? dirSelect.value : '';

            if (!secId) {
                poblarSelect(dirSelect, [], '', '--------- (Seleccione Secretaría)');
                dirSelect.disabled = true;
                actualizarSubdirecciones(false);
                return;
            }

            const dirs = dependencias.filter(function (d) {
                return d.area_id === secId && d.padre_id === null;
            });

            dirSelect.disabled = dirs.length === 0;
            poblarSelect(
                dirSelect,
                dirs,
                prevDir,
                dirs.length ? '---------' : '--------- (Sin direcciones)'
            );
            actualizarSubdirecciones(mantenerSeleccion);
        }

        function actualizarSubdirecciones(mantenerSeleccion) {
            const dirId = parseInt(dirSelect.value, 10) || null;
            const prevSub = mantenerSeleccion ? subSelect.value : '';

            if (!dirId) {
                poblarSelect(subSelect, [], '', '--------- (Seleccione Dirección)');
                subSelect.disabled = true;
                return;
            }

            const subs = dependencias.filter(function (d) {
                return d.padre_id === dirId;
            });

            subSelect.disabled = subs.length === 0;
            poblarSelect(
                subSelect,
                subs,
                prevSub,
                subs.length ? '---------' : '--------- (Sin subdirecciones)'
            );
        }

        secSelect.addEventListener('change', function () {
            actualizarDirecciones(false);
        });

        dirSelect.addEventListener('change', function () {
            actualizarSubdirecciones(false);
        });

        // Inicialización respetando valores precargados (edición)
        actualizarDirecciones(true);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initPerfilCascada);
    } else {
        initPerfilCascada();
    }
})();
