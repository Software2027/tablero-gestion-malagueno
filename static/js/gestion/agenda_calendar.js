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
        events: apiUrl,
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
                linkProy.href = props.proyecto_url || '#';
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
