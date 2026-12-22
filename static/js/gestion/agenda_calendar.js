/**
 * Inicializa FullCalendar para la Agenda de Gestión Municipal.
 * Consume /agenda/api/eventos/ y abre un modal de detalle al hacer clic.
 */
document.addEventListener('DOMContentLoaded', function () {
    const calendarEl = document.getElementById('agendaCalendar');
    if (!calendarEl || typeof FullCalendar === 'undefined') return;

    const apiUrl = calendarEl.dataset.apiUrl || '/agenda/api/eventos/';
    const modal = document.getElementById('eventoDetalleModal');
    const modalClose = document.getElementById('eventoModalClose');

    function closeModal() {
        if (modal) modal.style.display = 'none';
    }
    if (modalClose) modalClose.addEventListener('click', closeModal);
    if (modal) {
        modal.addEventListener('click', function (e) {
            if (e.target === modal) closeModal();
        });
    }

    const calendar = new FullCalendar.Calendar(calendarEl, {
        initialView: 'dayGridMonth',
        locale: 'es',
        height: 'auto',
        eventDisplay: 'block',
        displayEventTime: false,
        headerToolbar: {
            left: 'prev,next today',
            center: 'title',
            right: 'dayGridMonth,timeGridWeek,listWeek'
        },
        buttonText: {
            today: 'Hoy',
            month: 'Mes',
            week: 'Semana',
            list: 'Lista'
        },
        eventClassNames: function (arg) {
            const tipo = (arg.event.extendedProps && arg.event.extendedProps.tipo) || '';
            if (tipo === 'evento_agenda') return ['fc-ev-oficial'];
            if (tipo === 'proyecto_programado') return ['fc-ev-proyecto-ref'];
            if (tipo === 'tarea_programada') return ['fc-ev-tarea-ref'];
            return [];
        },
        eventContent: function (arg) {
            const props = arg.event.extendedProps || {};
            const wrap = document.createElement('div');
            wrap.className = 'fc-ev-inner';

            const icon = document.createElement('i');
            if (props.tipo === 'evento_agenda') {
                icon.className = 'fa-solid fa-star fc-ev-icon-oficial';
            } else if (props.tipo === 'proyecto_programado') {
                icon.className = 'fa-solid fa-diagram-project';
            } else {
                icon.className = 'fa-solid fa-list-check';
            }
            wrap.appendChild(icon);

            if (!arg.event.allDay && arg.event.start) {
                const hora = document.createElement('span');
                hora.className = 'fc-ev-time';
                const hh = String(arg.event.start.getHours()).padStart(2, '0');
                const mm = String(arg.event.start.getMinutes()).padStart(2, '0');
                hora.textContent = hh + ':' + mm;
                wrap.appendChild(hora);
            }

            const titulo = document.createElement('span');
            titulo.className = 'fc-ev-title';
            titulo.textContent = arg.event.title;
            wrap.appendChild(titulo);

            return { domNodes: [wrap] };
        },
        events: {
            url: apiUrl,
            extraParams: function () {
                const params = {};
                const campos = {
                    tipo: 'agFiltroTipo',
                    alcance_ev: 'agFiltroAlcance',
                    estado: 'agFiltroEstado',
                    eje: 'agFiltroEje',
                    proyecto: 'agFiltroProyecto',
                    secretaria: 'agFiltroSecretaria',
                    direccion: 'agFiltroDireccion',
                    fecha_desde: 'agFiltroDesde',
                    fecha_hasta: 'agFiltroHasta',
                };
                Object.keys(campos).forEach(function (key) {
                    const el = document.getElementById(campos[key]);
                    if (el && el.value) params[key] = el.value;
                });
                return params;
            }
        },
        eventClick: function (info) {
            info.jsEvent.preventDefault();
            const ev = info.event;
            const props = ev.extendedProps || {};

            document.getElementById('evModalTitle').textContent = ev.title;
            document.getElementById('evModalEstado').textContent = props.estado || '—';
            document.getElementById('evModalProyecto').textContent = props.proyecto_nombre || '—';
            document.getElementById('evModalUbicacion').textContent = props.ubicacion || (props.secretaria || 'Solo lectura');
            document.getElementById('evModalDescripcion').textContent = props.descripcion || 'Sin descripción.';

            const fechaInicioStr = ev.start
                ? (ev.allDay ? ev.start.toLocaleDateString('es-AR') : ev.start.toLocaleString('es-AR'))
                : '—';
            const fechaFinStr = ev.end && !ev.allDay ? ev.end.toLocaleString('es-AR') : '';
            document.getElementById('evModalHorario').textContent = fechaFinStr ? `${fechaInicioStr} al ${fechaFinStr}` : fechaInicioStr;

            const partList = document.getElementById('evModalParticipantes');
            partList.innerHTML = '';
            const participantes = props.participantes || [];
            if (participantes.length === 0) {
                partList.innerHTML = '<li class="muted">Sin participantes específicos asignados</li>';
            } else {
                participantes.forEach(function (p) {
                    const li = document.createElement('li');
                    li.textContent = `${p.nombre} (${p.tipo})`;
                    partList.appendChild(li);
                });
            }

            const linkProy = document.getElementById('evModalLinkProyecto');
            const linkLabel = document.getElementById('evModalLinkLabel');
            if (linkProy) {
                if (props.proyecto_url) {
                    linkProy.href = props.proyecto_url;
                    linkProy.style.display = 'inline-flex';
                } else {
                    linkProy.style.display = 'none';
                }
            }
            if (linkLabel) {
                linkLabel.textContent = props.link_label || 'Ver proyecto';
            }

            const btnPlanificar = document.getElementById('evModalBtnPlanificar');
            if (btnPlanificar) {
                if (props.crear_evento_url) {
                    btnPlanificar.href = props.crear_evento_url;
                    btnPlanificar.style.display = 'inline-flex';
                } else {
                    btnPlanificar.style.display = 'none';
                }
            }

            const btnEdit = document.getElementById('evModalBtnEditar');
            const formDel = document.getElementById('evModalFormEliminar');
            if (props.editable && props.edit_url) {
                if (btnEdit) {
                    btnEdit.href = props.edit_url;
                    btnEdit.style.display = 'inline-flex';
                }
                if (formDel) {
                    formDel.action = props.delete_url;
                    formDel.style.display = 'inline';
                }
            } else {
                if (btnEdit) btnEdit.style.display = 'none';
                if (formDel) formDel.style.display = 'none';
            }

            if (modal) modal.style.display = 'flex';
        }
    });

    calendar.render();

    // Filtros dinámicos del calendario + cascadas
    function conectarCascada(parentId, childId, dataAttr) {
        const parentEl = document.getElementById(parentId);
        const childEl = document.getElementById(childId);
        if (!parentEl || !childEl) return;
        function filtrar() {
            const val = parentEl.value;
            Array.from(childEl.options).forEach(function (opt) {
                if (!opt.value) return;
                const optVal = opt.getAttribute(dataAttr);
                const visible = !val || optVal === val;
                opt.hidden = !visible;
                if (!visible && opt.selected) childEl.value = '';
            });
        }
        parentEl.addEventListener('change', filtrar);
        filtrar();
    }
    conectarCascada('agFiltroSecretaria', 'agFiltroDireccion', 'data-area');
    conectarCascada('agFiltroEje', 'agFiltroProyecto', 'data-eje');

    // Select de Proyecto con buscador integrado
    const proySelectEl = document.getElementById('agFiltroProyecto');
    const ejeSelectEl = document.getElementById('agFiltroEje');
    const proyTrigger = document.getElementById('agProyectoTrigger');
    const proyDropdown = document.getElementById('agProyectoDropdown');
    const proySearchInput = document.getElementById('agProyectoSearchInput');
    const proySearchList = document.getElementById('agProyectoSearchList');
    const proyWrap = document.getElementById('agProyectoSearchWrap');

    function renderProyectoOpciones() {
        if (!proySelectEl || !proySearchList) return;
        const term = (proySearchInput ? proySearchInput.value : '').trim().toLowerCase();
        const ejeVal = ejeSelectEl ? ejeSelectEl.value : '';
        proySearchList.innerHTML = '';

        Array.from(proySelectEl.options).forEach(function (opt) {
            const optEje = opt.getAttribute('data-eje') || '';
            if (opt.value && ejeVal && optEje !== ejeVal) return;
            if (opt.value && term && !opt.textContent.toLowerCase().includes(term)) return;

            const item = document.createElement('div');
            item.className = 'select-search-item' + (opt.value === proySelectEl.value ? ' selected' : '');
            item.textContent = opt.textContent;
            item.addEventListener('click', function () {
                proySelectEl.value = opt.value;
                if (proyTrigger) proyTrigger.textContent = opt.textContent;
                if (proyDropdown) proyDropdown.classList.remove('open');
                renderProyectoOpciones();
            });
            proySearchList.appendChild(item);
        });

        const selectedOpt = proySelectEl.options[proySelectEl.selectedIndex];
        if (proyTrigger && selectedOpt) {
            proyTrigger.textContent = selectedOpt.textContent;
        }
    }

    if (proyTrigger && proyDropdown) {
        proyTrigger.addEventListener('click', function (e) {
            e.stopPropagation();
            const isOpen = proyDropdown.classList.toggle('open');
            if (isOpen) {
                renderProyectoOpciones();
                if (proySearchInput) {
                    proySearchInput.value = '';
                    renderProyectoOpciones();
                    proySearchInput.focus();
                }
            }
        });
        proyDropdown.addEventListener('click', function (e) { e.stopPropagation(); });
        document.addEventListener('click', function (e) {
            if (proyWrap && !proyWrap.contains(e.target)) {
                proyDropdown.classList.remove('open');
            }
        });
    }
    if (proySearchInput) {
        proySearchInput.addEventListener('input', renderProyectoOpciones);
    }
    if (ejeSelectEl) {
        ejeSelectEl.addEventListener('change', function () {
            if (proySelectEl) proySelectEl.value = '';
            renderProyectoOpciones();
        });
    }
    renderProyectoOpciones();

    const filtroForm = document.getElementById('agendaFiltroForm');
    const filtroAlcanceEl = document.getElementById('agFiltroAlcance');
    if (filtroAlcanceEl) {
        filtroAlcanceEl.addEventListener('change', function () {
            calendar.refetchEvents();
        });
    }
    if (filtroForm) {
        filtroForm.addEventListener('submit', function (e) {
            e.preventDefault();
            const fDesde = document.getElementById('agFiltroDesde');
            if (fDesde && fDesde.value) {
                calendar.gotoDate(fDesde.value);
            }
            calendar.refetchEvents();
        });
    }
    const btnLimpiar = document.getElementById('agFiltroLimpiar');
    if (btnLimpiar && filtroForm) {
        btnLimpiar.addEventListener('click', function () {
            filtroForm.reset();
            const secEl = document.getElementById('agFiltroSecretaria');
            const ejeEl = document.getElementById('agFiltroEje');
            if (secEl) secEl.dispatchEvent(new Event('change'));
            if (ejeEl) ejeEl.dispatchEvent(new Event('change'));
            if (proySearchInput) proySearchInput.value = '';
            renderProyectoOpciones();
            calendar.refetchEvents();
        });
    }

    // Pestañas del bloque lateral de Fechas de Planificación (Proyectos / Tareas)
    const tabBtns = document.querySelectorAll('.plan-tab-btn');
    const tabProyectos = document.getElementById('planTabProyectos');
    const tabTareas = document.getElementById('planTabTareas');
    tabBtns.forEach(function (btn) {
        btn.addEventListener('click', function () {
            tabBtns.forEach(function (b) { b.classList.remove('active'); });
            btn.classList.add('active');
            const target = btn.getAttribute('data-plan-tab');
            if (tabProyectos) tabProyectos.style.display = target === 'proyectos' ? 'flex' : 'none';
            if (tabTareas) tabTareas.style.display = target === 'tareas' ? 'flex' : 'none';
        });
    });
});
