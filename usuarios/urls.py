from django.urls import path
from . import views
from django.contrib.auth.views import LoginView

urlpatterns = [
    path('login/', LoginView.as_view(template_name='usuarios/login.html'), name='usuarios_login'),
    path('logout/', views.logout_view, name='usuarios_logout'),
    path('', views.UsuarioListView.as_view(), name='usuarios_list'),
    path('nuevo/', views.UsuarioCreateView.as_view(), name='usuarios_nuevo'),
    path('<int:pk>/editar/', views.UsuarioUpdateView.as_view(), name='usuarios_editar'),
    path('mi-perfil/', views.mi_perfil, name='usuarios_mi_perfil'),
]