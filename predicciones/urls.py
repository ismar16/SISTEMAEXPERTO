from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='predicciones_home'),
    path('forecast/', views.forecast_view, name='predicciones_forecast'),
    path('riesgo/', views.riesgo_view, name='predicciones_riesgo'),
    path('compras/', views.compras_view, name='predicciones_compras'),
    path('proveedores/', views.proveedores, name='predicciones_proveedores'),
    path('entrenamiento/', views.entrenamiento_view, name='predicciones_entrenamiento'),
    path('entrenamiento/run/', views.entrenar_ahora, name='predicciones_entrenar_ahora'),
]
