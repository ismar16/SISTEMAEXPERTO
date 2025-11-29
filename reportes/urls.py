from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='reportes_home'),
    path('ventas/', views.ventas, name='reportes_ventas'),
    path('ventas/exportar/', views.ventas_export, name='reportes_ventas_export'),
    path('reportes/ventas/', views.ventas, name='ventas'),

    path('compras/', views.compras, name='compras'),
    path('compras/export/', views.compras_export, name='reportes_compras_export'),
    path('inventario/', views.inventario, name='reportes_inventario'),
    path('inventario/export/', views.inventario_export, name='reportes_inventario_export'),
]
