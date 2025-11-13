from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='pos_home'),
    path('ventas/', views.VentaListView.as_view(), name='pos_ventas'),
    path('ventas/nueva/', views.VentaCreateView.as_view(), name='pos_venta_nueva'),
    path('ventas/<int:pk>/detalle/', views.venta_detalle, name='pos_venta_detalle'),
    path('agregar-servicio-al-carrito/<int:orden_id>/', views.agregar_servicio_al_carrito, name='pos_agregar_servicio_carrito'),
    path('enviar-servicio-a-caja/<int:orden_id>/', views.enviar_servicio_a_caja, name='pos_enviar_servicio_a_caja'),
    path('remove-servicio-carrito/<int:orden_id>/', views.remove_servicio_carrito, name='pos_remove_servicio_carrito'),
    path('caja/abrir/', views.abrir_caja, name='pos_caja_abrir'),
    path('caja/cerrar/', views.cerrar_caja, name='pos_caja_cerrar'),
    path('caja/ingreso/', views.registrar_ingreso, name='pos_caja_ingreso'),
    path('caja/gasto/', views.registrar_gasto, name='pos_caja_gasto'),
    path('buscar-productos/', views.buscar_productos_pos, name='pos_buscar_productos'),
    path('buscar-articulos/<int:producto_id>/', views.buscar_articulos_disponibles, name='pos_buscar_articulos'),
    path('traslado/solicitar/', views.solicitar_traslado_caja, name='pos_solicitar_traslado'),
    path('traslados/', views.traslados_admin_list, name='pos_traslados_admin'),
    path('traslado/<int:pk>/aprobar/', views.traslado_aprobar, name='pos_traslado_aprobar'),
    path('traslado/<int:pk>/rechazar/', views.traslado_rechazar, name='pos_traslado_rechazar'),
    # Gestión de cajas (Administrador)
    path('cajas/', views.cajas_admin_list, name='pos_cajas_admin'),
    path('cajas/asignar/', views.caja_asignar, name='pos_caja_asignar'),
    path('cajas/nueva/', views.caja_nueva, name='pos_caja_nueva'),
]