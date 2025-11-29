from django.urls import path
from . import views

urlpatterns = [
    # Dashboard y Ventas
    path('', views.home, name='pos_home'),
    path('ventas/', views.VentaListView.as_view(), name='pos_ventas'),
    path('nueva/', views.VentaCreateView.as_view(), name='pos_venta_nueva'),
    path('detalle/<int:pk>/', views.venta_detalle, name='pos_venta_detalle'),
    path('reportes/ventas/', views.reporte_ventas, name='pos_reporte_ventas'),
    path('reportes/ventas/exportar/', views.reporte_ventas_export, name='pos_reporte_ventas_export'),

    # Acciones de Caja (Home Modals)
    path('caja/abrir/', views.abrir_caja, name='pos_caja_abrir'),
    path('caja/cerrar/', views.cerrar_caja, name='pos_caja_cerrar'),
    path('caja/cierre/<int:sesion_id>/trasladar/', views.caja_cierre_trasladar_principal, name='pos_caja_cierre_trasladar'),
    path('caja/ingreso/', views.registrar_ingreso, name='pos_caja_ingreso'),
    path('caja/gasto/', views.registrar_gasto, name='pos_caja_gasto'),
    
    # Traslados
    path('traslado/solicitar/', views.solicitar_traslado_caja, name='pos_solicitar_traslado'),
    path('traslados/admin/', views.traslados_admin_list, name='pos_traslados_admin'),
    path('traslado/<int:pk>/aprobar/', views.traslado_aprobar, name='pos_traslado_aprobar'),
    path('traslado/<int:pk>/rechazar/', views.traslado_rechazar, name='pos_traslado_rechazar'),

    # Admin Cajas
    path('admin/cajas/', views.cajas_admin_list, name='pos_cajas_admin'),
    path('admin/cajas/recalcular/', views.recalcular_saldos_cajas, name='pos_cajas_recalcular'),
    path('admin/cajas/nueva/', views.caja_nueva, name='pos_caja_nueva'),
    path('admin/cajas/asignar/', views.caja_asignar, name='pos_caja_asignar'),
    path('admin/cajas/<int:caja_id>/movimientos/', views.caja_movimientos_admin, name='pos_caja_movimientos'),
    path('admin/cajas/<int:caja_id>/movimientos/exportar/', views.caja_movimientos_export, name='pos_caja_movimientos_export'),

    # HTMX / AJAX
    path('buscar-productos/', views.buscar_productos_pos, name='pos_buscar_productos'),
    path('buscar-articulos/<int:producto_id>/', views.buscar_articulos_disponibles, name='pos_buscar_articulos'),
    
    # Integración Taller (Si aplica)
    path('taller/enviar/<int:orden_id>/', views.enviar_servicio_a_caja, name='pos_enviar_servicio_a_caja'),
]
