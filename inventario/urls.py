from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='inventario_home'),
    path('productos/', views.ProductoListView.as_view(), name='inventario_productos'),
    path('productos/nuevo/', views.ProductoCreateView.as_view(), name='inventario_producto_nuevo'),
    path('productos/editar/<int:pk>/', views.ProductoUpdateView.as_view(), name='inventario_producto_editar'),
    path('productos/eliminar/<int:pk>/', views.ProductoDeleteView.as_view(), name='inventario_producto_eliminar'),
    path('productos/detalle/<int:pk>/', views.producto_detalle, name='inventario_producto_detalle'),
    path('productos/buscar/', views.buscar_productos, name='inventario_buscar_productos'),
    path('categorias/', views.CategoriaListView.as_view(), name='inventario_categorias'),
    path('categorias/nueva/', views.CategoriaCreateView.as_view(), name='inventario_categoria_nueva'),
    path('categorias/editar/<int:pk>/', views.CategoriaUpdateView.as_view(), name='inventario_categoria_editar'),
    path('categorias/eliminar/<int:pk>/', views.CategoriaDeleteView.as_view(), name='inventario_categoria_eliminar'),
    path('kardex/', views.kardex, name='inventario_kardex'),
    path('kardex/export/', views.kardex_export, name='inventario_kardex_export'),
    path('kardex/normalizar/', views.kardex_normalizar, name='inventario_kardex_normalizar'),
]
