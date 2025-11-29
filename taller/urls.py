from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='taller_home'),
    path('ordenes/', views.OrdenServicioListView.as_view(), name='taller_ordenes'),
    path('ordenes/nueva/', views.OrdenServicioCreateView.as_view(), name='taller_orden_nueva'),
    path('ordenes/<int:pk>/editar/', views.OrdenServicioUpdateView.as_view(), name='taller_orden_editar'),
    path('ordenes/<int:pk>/detalle/', views.orden_servicio_detalle, name='taller_orden_detalle'),
    path('ordenes/<int:pk>/cambiar-estado/', views.cambiar_estado_orden, name='taller_cambiar_estado'),
    path('buscar-servicios-pendientes/', views.buscar_servicios_pendientes, name='taller_buscar_servicios_pendientes'),
    path('servicios/buscar/', views.buscar_servicios_catalogo, name='taller_buscar_servicios_catalogo'),
    # Gestión de servicios del Taller
    path('servicios/', views.ServicioListView.as_view(), name='taller_servicios'),
    path('servicios/nuevo/', views.ServicioCreateView.as_view(), name='taller_servicio_nuevo'),
    path('servicios/<int:pk>/editar/', views.ServicioUpdateView.as_view(), name='taller_servicio_editar'),
    # Catálogo de productos filtrado por categoría (HTMX)
    path('productos/buscar/', views.buscar_productos_taller, name='taller_buscar_productos'),
]
