from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='compras_home'),
    path('proveedores/', views.ProveedorListView.as_view(), name='compras_proveedores'),
    path('proveedores/nuevo/', views.ProveedorCreateView.as_view(), name='compras_proveedor_nuevo'),
    path('ordenes/', views.OrdenCompraListView.as_view(), name='compras_ordenes'),
    path('ordenes/nueva/', views.OrdenCompraCreateView.as_view(), name='compras_orden_nueva'),
    path('ordenes/editar/<int:pk>/', views.OrdenCompraUpdateView.as_view(), name='compras_orden_editar'),
    path('ordenes/capturar-imei/<int:pk>/', views.capturar_imei_compra, name='compras_orden_capturar_imei'),
    path('ordenes/modal-capturar-imei/<int:pk>/', views.capturar_imei_modal, name='compras_orden_modal_capturar_imei'),
    path('ordenes/facturar/<int:pk>/', views.facturar_compra, name='compras_orden_facturar'),
    path('autorizaciones/', views.autorizaciones_pendientes, name='compras_autorizaciones'),
    path('autorizaciones/aprobar/<int:pk>/', views.aprobar_autorizacion, name='compras_autorizacion_aprobar'),
    path('productos/buscar/', views.buscar_productos_compra, name='compras_buscar_productos'),
    path('ordenes/buscar/', views.buscar_ordenes, name='compras_ordenes_buscar'),
    path('ordenes/exportar/', views.exportar_ordenes_csv, name='compras_ordenes_exportar'),
    path('ordenes/ticket/<int:pk>/', views.ticket_compra, name='compras_ticket'),
    path('ordenes/<int:pk>/toolbar/', views.orden_compra_toolbar, name='compras_orden_toolbar'),
]
