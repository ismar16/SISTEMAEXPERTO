from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='crm_home'),
    path('clientes/', views.ClienteListView.as_view(), name='crm_clientes'),
    path('clientes/nuevo/', views.ClienteCreateView.as_view(), name='crm_cliente_nuevo'),
    path('clientes/buscar/', views.buscar_clientes, name='crm_buscar_clientes'),
    path('clientes/<int:cliente_id>/historial/', views.cliente_historial, name='crm_cliente_historial'),
    path('clientes/crear/', views.ClienteCreateView.as_view(), name='crm_cliente_create'),
    path('clientes/<int:cliente_id>/editar/', views.editar_cliente_htmx, name='crm_cliente_editar_htmx'),
    path('clientes/<int:cliente_id>/eliminar/', views.eliminar_cliente_htmx, name='crm_cliente_eliminar_htmx'),
]