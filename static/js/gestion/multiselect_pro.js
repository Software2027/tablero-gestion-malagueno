/**
 * Convierte cualquier <select multiple class="form-multiselect"> en un selector visual
 * con buscador en vivo, chips seleccionados y checkboxes clickeables (sin Ctrl).
 */
(function () {
    'use strict';

    function inicializarMultiselect(selectEl) {
        if (!selectEl || selectEl.dataset.msEnhanced === '1') {
            return;
        }
        selectEl.dataset.msEnhanced = '1';

        const wrapper = document.createElement('div');
        wrapper.className = 'ms-pro';

        // Barra superior: chips + contador
        const header = document.createElement('div');
        header.className = 'ms-pro-header';

        const chipsWrap = document.createElement('div');
        chipsWrap.className = 'ms-pro-chips';

        const countBadge = document.createElement('span');
        countBadge.className = 'ms-pro-count';

        header.appendChild(chipsWrap);
        header.appendChild(countBadge);

        // Buscador
        const searchBox = document.createElement('div');
        searchBox.className = 'ms-pro-search';
        searchBox.innerHTML = '<i class="fa-solid fa-magnifying-glass"></i>';
        const searchInput = document.createElement('input');
        searchInput.type = 'text';
        searchInput.placeholder = 'Filtrar opciones...';
        searchInput.autocomplete = 'off';
        searchBox.appendChild(searchInput);

        // Lista de opciones
        const list = document.createElement('div');
        list.className = 'ms-pro-list';

        const rows = [];
        Array.from(selectEl.options).forEach(function (opt) {
            const row = document.createElement('label');
            row.className = 'ms-pro-item';
            if (opt.selected) row.classList.add('is-selected');

            const cb = document.createElement('input');
            cb.type = 'checkbox';
            cb.checked = opt.selected;
            cb.value = opt.value;

            const textSpan = document.createElement('span');
            textSpan.className = 'ms-pro-label';
            textSpan.textContent = opt.textContent;

            cb.addEventListener('change', function () {
                opt.selected = cb.checked;
                row.classList.toggle('is-selected', cb.checked);
                actualizarChips();
                selectEl.dispatchEvent(new Event('change', { bubbles: true }));
            });

            row.appendChild(cb);
            row.appendChild(textSpan);
            list.appendChild(row);
            rows.push({ row: row, cb: cb, opt: opt, text: (opt.textContent || '').toLowerCase() });
        });

        function actualizarChips() {
            chipsWrap.innerHTML = '';
            let seleccionados = 0;
            rows.forEach(function (item) {
                if (item.opt.selected) {
                    seleccionados += 1;
                    const chip = document.createElement('span');
                    chip.className = 'ms-pro-chip';
                    chip.textContent = item.opt.textContent;

                    const removeBtn = document.createElement('button');
                    removeBtn.type = 'button';
                    removeBtn.className = 'ms-pro-chip-x';
                    removeBtn.innerHTML = '<i class="fa-solid fa-xmark"></i>';
                    removeBtn.title = 'Quitar';
                    removeBtn.addEventListener('click', function (e) {
                        e.preventDefault();
                        item.opt.selected = false;
                        item.cb.checked = false;
                        item.row.classList.remove('is-selected');
                        actualizarChips();
                        selectEl.dispatchEvent(new Event('change', { bubbles: true }));
                    });

                    chip.appendChild(removeBtn);
                    chipsWrap.appendChild(chip);
                }
            });

            if (seleccionados === 0) {
                const emptyHint = document.createElement('span');
                emptyHint.className = 'ms-pro-empty';
                emptyHint.textContent = 'Ninguna opción seleccionada';
                chipsWrap.appendChild(emptyHint);
            }
            countBadge.textContent = seleccionados + ' selec.';
        }

        searchInput.addEventListener('input', function () {
            const q = searchInput.value.trim().toLowerCase();
            rows.forEach(function (item) {
                item.row.style.display = (!q || item.text.indexOf(q) !== -1) ? 'flex' : 'none';
            });
        });

        wrapper.appendChild(header);
        wrapper.appendChild(searchBox);
        wrapper.appendChild(list);

        // Ocultar select original manteniendo compatibilidad con Django form submit
        selectEl.style.display = 'none';
        selectEl.parentNode.insertBefore(wrapper, selectEl.nextSibling);

        actualizarChips();
    }

    document.addEventListener('DOMContentLoaded', function () {
        document.querySelectorAll('select.form-multiselect[multiple]').forEach(inicializarMultiselect);
    });
})();
