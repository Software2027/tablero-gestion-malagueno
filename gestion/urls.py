from django.urls import path
from django.contrib.auth.views import LogoutView
from .views import (
    MunicipalLoginView, PanelEjecutivoView, TareasListView,
    TareaCreateView, TareaUpdateView, TareaArchivarView,
    SeguimientoView, TareaValidarView, TareaRechazarView, AreasListView, AreaDetalleView,
    ReportesView, ReporteImprimiblePDFView, ExportarCSVView,
    ExportarBarriosCSVView, ExportarJSONView, DatosRespaldoView,
    DependenciasCascadaApiView, NotificacionesListView
)
from .views_proyectos import (
    EjeListView, EjeDetailView, EjeCreateView, EjeUpdateView, EjeDeleteView,
    ProyectoListView, ProyectoDetailView, ProyectoCreateView, ProyectoUpdateView, ProyectoAccionView,
    AmpliacionProyectoCreateView, ReconduccionTareaCreateView,
    ProyectoChatMensajesView, ProyectoChatEnviarView,
    CentroComunicacionApiView, NotificacionMarcarLeidaApiView,
)
from .views_agenda import (
    AgendaCalendarView, AgendaListView, EventoAgendaCreateView,
    EventoAgendaUpdateView, EventoAgendaDeleteView, AgendaApiEventosView
)
from .views_estadisticas import (
    EstadisticasDashboardView, EstadisticasApiView,
    EstadisticasExportCSVView, EstadisticasExportPDFView
)
from .views_admin import (
    AdminTecnicoHomeView,
    AdminUsuariosListView, AdminUsuarioCreateView, AdminUsuarioUpdateView,
    AdminUsuarioPasswordView, AdminUsuarioToggleActivoView,
    AdminOrganigramaListView, AdminAreaCreateView, AdminAreaUpdateView, AdminAreaToggleActivoView,
    AdminDireccionCreateView, AdminDireccionUpdateView, AdminDireccionToggleActivoView,
    AdminBarriosListView, AdminBarrioCreateView, AdminBarrioUpdateView,
    AdminAuditoriaListView,
)

urlpatterns = [
    # Autenticación
    path('login/', MunicipalLoginView.as_view(), name='login'),
    path('logout/', LogoutView.as_view(next_page='login'), name='logout'),

    # Panel Ejecutivo (Dashboard)
    path('', PanelEjecutivoView.as_view(), name='panel_ejecutivo'),

    # Gestión de Tareas
    path('tareas/', TareasListView.as_view(), name='tareas_lista'),
    path('tareas/nueva/', TareaCreateView.as_view(), name='tarea_crear'),
    path('tareas/<int:pk>/editar/', TareaUpdateView.as_view(), name='tarea_editar'),
    path('tareas/<int:pk>/archivar/', TareaArchivarView.as_view(), name='tarea_archivar'),
    path('tareas/<int:pk>/seguimiento/', SeguimientoView.as_view(), name='tarea_seguimiento'),
    path('tareas/<int:pk>/validar/', TareaValidarView.as_view(), name='tarea_validar'),
    path('tareas/<int:pk>/rechazar/', TareaRechazarView.as_view(), name='tarea_rechazar'),

    # Áreas Municipales
    path('areas/', AreasListView.as_view(), name='areas_lista'),
    path('areas/<int:pk>/', AreaDetalleView.as_view(), name='area_detalle'),

    # Reportes e Informes
    path('reportes/', ReportesView.as_view(), name='reportes'),
    path('reportes/imprimible/', ReporteImprimiblePDFView.as_view(), name='reportes_imprimible'),
    path('reportes/exportar/csv/', ExportarCSVView.as_view(), name='reportes_exportar_csv'),
    path('reportes/exportar/barrios/csv/', ExportarBarriosCSVView.as_view(), name='reportes_exportar_barrios_csv'),
    path('reportes/exportar/json/', ExportarJSONView.as_view(), name='reportes_exportar_json'),

    # Ejes Estratégicos (FASE 2)
    path('ejes/', EjeListView.as_view(), name='eje_list'),
    path('ejes/nuevo/', EjeCreateView.as_view(), name='eje_create'),
    path('ejes/<int:pk>/', EjeDetailView.as_view(), name='eje_detail'),
    path('ejes/<int:pk>/editar/', EjeUpdateView.as_view(), name='eje_update'),
    path('ejes/<int:pk>/eliminar/', EjeDeleteView.as_view(), name='eje_delete'),

    # Proyectos, Ampliaciones y Reconducciones (FASE 2)
    path('proyectos/', ProyectoListView.as_view(), name='proyecto_list'),
    path('proyectos/nuevo/', ProyectoCreateView.as_view(), name='proyecto_create'),
    path('proyectos/<int:pk>/', ProyectoDetailView.as_view(), name='proyecto_detail'),
    path('proyectos/<int:pk>/editar/', ProyectoUpdateView.as_view(), name='proyecto_update'),
    path('proyectos/<int:pk>/accion/', ProyectoAccionView.as_view(), name='proyecto_accion'),
    path('proyectos/<int:proyecto_pk>/ampliaciones/nueva/', AmpliacionProyectoCreateView.as_view(), name='ampliacion_create'),
    path('proyectos/<int:pk>/chat/mensajes/', ProyectoChatMensajesView.as_view(), name='proyecto_chat_mensajes'),
    path('proyectos/<int:pk>/chat/enviar/', ProyectoChatEnviarView.as_view(), name='proyecto_chat_enviar'),
    path('tareas/<int:tarea_pk>/reconducciones/nueva/', ReconduccionTareaCreateView.as_view(), name='reconduccion_create'),

    # Módulo Agenda (FASE 5)
    path('agenda/', AgendaCalendarView.as_view(), name='agenda_calendar'),
    path('agenda/lista/', AgendaListView.as_view(), name='agenda_list'),
    path('agenda/eventos/nuevo/', EventoAgendaCreateView.as_view(), name='evento_create'),
    path('agenda/eventos/<int:pk>/editar/', EventoAgendaUpdateView.as_view(), name='evento_update'),
    path('agenda/eventos/<int:pk>/eliminar/', EventoAgendaDeleteView.as_view(), name='evento_delete'),
    path('agenda/api/eventos/', AgendaApiEventosView.as_view(), name='agenda_api_eventos'),

    # Módulo Estadísticas (FASE 6)
    path('estadisticas/', EstadisticasDashboardView.as_view(), name='estadisticas_dashboard'),
    path('estadisticas/api/', EstadisticasApiView.as_view(), name='estadisticas_api'),
    path('estadisticas/exportar/csv/', EstadisticasExportCSVView.as_view(), name='estadisticas_export_csv'),
    path('estadisticas/exportar/pdf/', EstadisticasExportPDFView.as_view(), name='estadisticas_export_pdf'),

    # Datos y Respaldo (Intendencia / Asesoría)
    path('respaldo/', DatosRespaldoView.as_view(), name='datos_respaldo'),

    # API auxiliar para selects en cascada (Admin / Formularios)
    path('api/dependencias-cascada/', DependenciasCascadaApiView.as_view(), name='api_dependencias_cascada'),

    # Bandeja de Notificaciones y Centro de Comunicación Unificado
    path('notificaciones/', NotificacionesListView.as_view(), name='notificaciones_lista'),
    path('api/comunicacion/resumen/', CentroComunicacionApiView.as_view(), name='api_comunicacion_resumen'),
    path('api/comunicacion/notificaciones/<int:pk>/leida/', NotificacionMarcarLeidaApiView.as_view(), name='api_notificacion_leida'),

    # Módulo de Administración Técnica (Exclusivo DEV)
    path('admin-tecnico/', AdminTecnicoHomeView.as_view(), name='admin_tecnico_home'),
    path('admin-tecnico/usuarios/', AdminUsuariosListView.as_view(), name='admin_tecnico_usuarios'),
    path('admin-tecnico/usuarios/nuevo/', AdminUsuarioCreateView.as_view(), name='admin_tecnico_usuario_create'),
    path('admin-tecnico/usuarios/<int:pk>/editar/', AdminUsuarioUpdateView.as_view(), name='admin_tecnico_usuario_update'),
    path('admin-tecnico/usuarios/<int:pk>/password/', AdminUsuarioPasswordView.as_view(), name='admin_tecnico_usuario_password'),
    path('admin-tecnico/usuarios/<int:pk>/toggle/', AdminUsuarioToggleActivoView.as_view(), name='admin_tecnico_usuario_toggle'),

    path('admin-tecnico/organigrama/', AdminOrganigramaListView.as_view(), name='admin_tecnico_organigrama'),
    path('admin-tecnico/organigrama/secretaria/nueva/', AdminAreaCreateView.as_view(), name='admin_tecnico_area_create'),
    path('admin-tecnico/organigrama/secretaria/<int:pk>/editar/', AdminAreaUpdateView.as_view(), name='admin_tecnico_area_update'),
    path('admin-tecnico/organigrama/secretaria/<int:pk>/toggle/', AdminAreaToggleActivoView.as_view(), name='admin_tecnico_area_toggle'),
    path('admin-tecnico/organigrama/dependencia/nueva/', AdminDireccionCreateView.as_view(), name='admin_tecnico_dir_create'),
    path('admin-tecnico/organigrama/dependencia/<int:pk>/editar/', AdminDireccionUpdateView.as_view(), name='admin_tecnico_dir_update'),
    path('admin-tecnico/organigrama/dependencia/<int:pk>/toggle/', AdminDireccionToggleActivoView.as_view(), name='admin_tecnico_dir_toggle'),

    path('admin-tecnico/barrios/', AdminBarriosListView.as_view(), name='admin_tecnico_barrios'),
    path('admin-tecnico/barrios/nuevo/', AdminBarrioCreateView.as_view(), name='admin_tecnico_barrio_create'),
    path('admin-tecnico/barrios/<int:pk>/editar/', AdminBarrioUpdateView.as_view(), name='admin_tecnico_barrio_update'),

    path('admin-tecnico/auditoria/', AdminAuditoriaListView.as_view(), name='admin_tecnico_auditoria'),
]
