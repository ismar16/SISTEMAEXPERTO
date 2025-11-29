from django.urls import path
from . import views
from django.contrib.auth.views import LoginView

urlpatterns = [
    path('login/', LoginView.as_view(template_name='usuarios/login.html'), name='usuarios_login'),
    path('logout/', views.logout_view, name='usuarios_logout'),
    path('', views.UsuarioListView.as_view(), name='usuarios_list'),
    # Eliminado: creación por página. Se usa modal en listado con HTMX
    path('nuevo/htmx/', views.crear_usuario_htmx, name='usuarios_nuevo_htmx'),
    path('<int:pk>/editar/', views.UsuarioUpdateView.as_view(), name='usuarios_editar'),
    path('editar/<int:pk>/htmx/', views.editar_usuario_htmx, name='usuarios_editar_htmx'),
    path('mi-perfil/', views.mi_perfil, name='usuarios_mi_perfil'),
    path('mi-perfil/actualizar/', views.editar_perfil_htmx, name='usuarios_mi_perfil_htmx'),
    path('forgot/', views.solicitar_cambio_password, name='usuarios_forgot'),
    path('solicitudes/', views.SolicitudesPasswordListView.as_view(), name='usuarios_solicitudes'),
]
