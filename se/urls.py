from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard, name='se_dashboard'),
    path('ejecucion/', views.ejecucion, name='se_ejecucion'),
    path('ejecucion/taller/', views.ejecucion_taller, name='se_ejecucion_taller'),
    path('ejecucion/ventas/', views.ejecucion_ventas, name='se_ejecucion_ventas'),
    path('accion/crear-oc/', views.accion_crear_oc, name='accion_crear_oc'),
]