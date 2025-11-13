from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='crm_home'),
    path('clientes/', views.ClienteListView.as_view(), name='crm_clientes'),
    path('clientes/nuevo/', views.ClienteCreateView.as_view(), name='crm_cliente_nuevo'),
    path('clientes/buscar/', views.buscar_clientes, name='crm_buscar_clientes'),
    path('clientes/crear-htmx/', views.crear_cliente_htmx, name='crm_cliente_crear_htmx'),
    path('clientes/<int:cliente_id>/historial/', views.cliente_historial, name='crm_cliente_historial'),
]