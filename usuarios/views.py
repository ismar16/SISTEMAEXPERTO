from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.contrib.auth import logout as auth_logout
from django.contrib.auth import get_user_model
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse_lazy
from django.views.generic import ListView, CreateView, UpdateView

from .models import PerfilUsuario
from .forms import UsuarioCreateForm, UsuarioUpdateForm, PerfilPropioForm


User = get_user_model()


def _perfil(user):
    try:
        return PerfilUsuario.objects.get(usuario=user)
    except PerfilUsuario.DoesNotExist:
        return None


class AdminRequiredMixin:
    def dispatch(self, request, *args, **kwargs):
        perfil = _perfil(request.user)
        if not perfil or perfil.rol != PerfilUsuario.Rol.ADMIN:
            messages.error(request, 'Acceso restringido: requiere rol Administrador.')
            return redirect('dashboard') if request.user.is_authenticated else redirect('home')
        return super().dispatch(request, *args, **kwargs)


class UsuarioListView(LoginRequiredMixin, AdminRequiredMixin, ListView):
    model = User
    template_name = 'modulos/usuarios_list.html'
    context_object_name = 'usuarios'

    def get_queryset(self):
        q = (self.request.GET.get('q') or '').strip()
        qs = User.objects.all().select_related('perfilusuario')
        if q:
            qs = qs.filter(username__icontains=q)
        return qs.order_by('username')


class UsuarioCreateView(LoginRequiredMixin, AdminRequiredMixin, CreateView):
    model = User
    form_class = UsuarioCreateForm
    template_name = 'modulos/usuario_form.html'
    success_url = reverse_lazy('usuarios_list')


class UsuarioUpdateView(LoginRequiredMixin, AdminRequiredMixin, UpdateView):
    model = User
    form_class = UsuarioUpdateForm
    template_name = 'modulos/usuario_form.html'
    success_url = reverse_lazy('usuarios_list')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        # Pasar instancia del usuario al formulario personalizado
        kwargs['instance'] = self.get_object()
        return kwargs


@login_required
def mi_perfil(request):
    user = request.user
    perfil = _perfil(user)
    if request.method == 'POST':
        form = PerfilPropioForm(request.POST, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Perfil actualizado correctamente.')
            return redirect('usuarios_mi_perfil')
    else:
        form = PerfilPropioForm(instance=user)
    context = {
        'form': form,
        'perfil': perfil,
    }
    return render(request, 'modulos/mi_perfil.html', context)


def logout_view(request):
    """Cierra sesión aceptando GET y POST y redirige al login en raíz."""
    if request.user.is_authenticated:
        auth_logout(request)
    # Ir al login (la raíz '/' sirve el LoginView)
    return redirect('home')
