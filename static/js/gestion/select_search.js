/**
 * Componente reutilizable de <select> con buscador integrado (.select-searchable).
 * Respeta opciones ocultas dinámicamente por cascadas (opt.hidden) y reseteos de formulario.
 */
(function () {
    function inyectarEstilos() {
        if (document.getElementById('selectSearchGlobalStyles')) return;
        const style = document.createElement('style');
        style.id = 'selectSearchGlobalStyles';
        style.textContent = `
            .select-search-wrap { position: relative; width: 100%; }
            .select-search-trigger {
                width: 100%;
                text-align: left;
                background: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 8px;
                padding: 8px 30px 8px 10px;
                font-size: 13px;
                color: #0f172a;
                cursor: pointer;
                white-space: nowrap;
                overflow: hidden;
                text-overflow: ellipsis;
                position: relative;
                min-height: 36px;
                box-sizing: border-box;
            }
            .select-search-trigger::after {
                content: "\\f078";
                font-family: "Font Awesome 6 Free";
                font-weight: 900;
                font-size: 11px;
                color: #64748b;
                position: absolute;
                right: 10px;
                top: 50%;
                transform: translateY(-50%);
            }
            .select-search-dropdown {
                display: none;
                position: absolute;
                top: calc(100% + 4px);
                left: 0;
                right: 0;
                min-width: 240px;
                background: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 10px;
                box-shadow: 0 12px 28px rgba(15, 23, 42, 0.14);
                z-index: 1400;
                padding: 8px;
            }
            .select-search-dropdown.open { display: block; }
            .select-search-input {
                width: 100%;
                box-sizing: border-box;
                padding: 6px 10px;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                font-size: 12.5px;
                margin-bottom: 6px;
            }
            .select-search-list {
                max-height: 220px;
                overflow-y: auto;
                display: flex;
                flex-direction: column;
                gap: 2px;
            }
            .select-search-item {
                padding: 6px 9px;
                border-radius: 6px;
                font-size: 12.5px;
                color: #334155;
                cursor: pointer;
            }
            .select-search-item:hover,
            .select-search-item.selected {
                background: #f0fdf4;
                color: #15803d;
                font-weight: 700;
            }
        `;
        document.head.appendChild(style);
    }

    function inicializarSelect(selectEl) {
        if (!selectEl || selectEl.dataset.selectSearchInit === '1') return;
        selectEl.dataset.selectSearchInit = '1';

        const wrap = document.createElement('div');
        wrap.className = 'select-search-wrap';
        selectEl.parentNode.insertBefore(wrap, selectEl);
        wrap.appendChild(selectEl);
        selectEl.style.display = 'none';

        const trigger = document.createElement('button');
        trigger.type = 'button';
        trigger.className = 'select-search-trigger';

        const dropdown = document.createElement('div');
        dropdown.className = 'select-search-dropdown';

        const searchInput = document.createElement('input');
        searchInput.type = 'text';
        searchInput.className = 'select-search-input';
        searchInput.placeholder = selectEl.dataset.searchPlaceholder || 'Buscar...';

        const list = document.createElement('div');
        list.className = 'select-search-list';

        dropdown.appendChild(searchInput);
        dropdown.appendChild(list);
        wrap.appendChild(trigger);
        wrap.appendChild(dropdown);

        function actualizarTrigger() {
            const selOpt = selectEl.options[selectEl.selectedIndex];
            trigger.textContent = selOpt ? selOpt.textContent : 'Seleccionar...';
        }

        function renderOpciones() {
            const term = searchInput.value.trim().toLowerCase();
            list.innerHTML = '';
            Array.from(selectEl.options).forEach(function (opt) {
                if (opt.value && opt.hidden) return;
                if (opt.value && term && !opt.textContent.toLowerCase().includes(term)) return;

                const item = document.createElement('div');
                item.className = 'select-search-item' + (opt.value === selectEl.value ? ' selected' : '');
                item.textContent = opt.textContent;
                item.addEventListener('click', function () {
                    selectEl.value = opt.value;
                    selectEl.dispatchEvent(new Event('change', { bubbles: true }));
                    actualizarTrigger();
                    dropdown.classList.remove('open');
                });
                list.appendChild(item);
            });
            actualizarTrigger();
        }

        trigger.addEventListener('click', function (e) {
            e.stopPropagation();
            const estabaAbierto = dropdown.classList.contains('open');
            document.querySelectorAll('.select-search-dropdown.open').forEach(function (d) {
                d.classList.remove('open');
            });
            if (!estabaAbierto) {
                dropdown.classList.add('open');
                searchInput.value = '';
                renderOpciones();
                searchInput.focus();
            }
        });

        dropdown.addEventListener('click', function (e) { e.stopPropagation(); });
        searchInput.addEventListener('input', renderOpciones);
        selectEl.addEventListener('change', actualizarTrigger);

        if (selectEl.form) {
            selectEl.form.addEventListener('reset', function () {
                setTimeout(function () {
                    searchInput.value = '';
                    renderOpciones();
                }, 0);
            });
        }

        document.addEventListener('click', function (e) {
            if (!wrap.contains(e.target)) dropdown.classList.remove('open');
        });

        actualizarTrigger();
    }

    document.addEventListener('DOMContentLoaded', function () {
        const selects = document.querySelectorAll('select.select-searchable');
        if (!selects.length) return;
        inyectarEstilos();
        selects.forEach(inicializarSelect);
    });
})();
