from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.contrib.auth import logout as auth_logout
from django.contrib.auth import get_user_model
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse_lazy
from django.urls import reverse
from django.views.generic import ListView, CreateView, UpdateView

from .models import PerfilUsuario
from .forms import UsuarioCreateForm, UsuarioUpdateForm, PerfilPropioForm, SolicitudResetForm
from .models import SolicitudCambioPassword


User = get_user_model()


def _perfil(user):
    try:
        return PerfilUsuario.objects.get(usuario=user)
    except PerfilUsuario.DoesNotExist:
        return None


class AdminRequiredMixin:
    def dispatch(self, request, *args, **kwargs):
        perfil = _perfil(request.user)
        if not perfil or not getattr(perfil, 'acceso_usuarios', False):
            messages.error(request, 'Acceso restringido: no tienes permiso de Usuarios.')
            return redirect('dashboard') if request.user.is_authenticated else redirect('home')
        return super().dispatch(request, *args, **kwargs)


class UsuarioListView(LoginRequiredMixin, AdminRequiredMixin, ListView):
    model = User
    template_name = 'usuarios/list.html'
    context_object_name = 'usuarios'

    def get_queryset(self):
        q = (self.request.GET.get('q') or '').strip()
        qs = User.objects.all().select_related('perfilusuario')
        if q:
            qs = qs.filter(username__icontains=q)
        return qs.order_by('username')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['form'] = UsuarioCreateForm()
        return ctx


class UsuarioCreateView(LoginRequiredMixin, AdminRequiredMixin, CreateView):
    model = User
    form_class = UsuarioCreateForm
    template_name = 'usuarios/form.html'
    success_url = reverse_lazy('usuarios_list')


class UsuarioUpdateView(LoginRequiredMixin, AdminRequiredMixin, UpdateView):
    model = User
    form_class = UsuarioUpdateForm
    template_name = 'usuarios/form.html'
    success_url = reverse_lazy('usuarios_list')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        # Pasar instancia del usuario al formulario personalizado
        kwargs['instance'] = self.get_object()
        kwargs['request_user'] = self.request.user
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
    return render(request, 'usuarios/mi_perfil.html', context)


def logout_view(request):
    """Cierra sesión aceptando GET y POST y redirige al login en raíz."""
    if request.user.is_authenticated:
        auth_logout(request)
    # Ir explícitamente al login
    return redirect('usuarios_login')


@login_required
def editar_perfil_htmx(request):
    user = request.user
    if request.method == 'POST':
        form = PerfilPropioForm(request.POST, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Perfil actualizado correctamente.')
            resp = render(request, 'usuarios/perfil_modal_form.html', {'form': PerfilPropioForm(instance=user)})
            resp['HX-Redirect'] = reverse('usuarios_mi_perfil')
            return resp
        return render(request, 'usuarios/perfil_modal_form.html', {'form': form})
    form = PerfilPropioForm(instance=user)
    return render(request, 'usuarios/perfil_modal_form.html', {'form': form})


@login_required
def crear_usuario_htmx(request):
    perfil = _perfil(request.user)
    if not perfil or perfil.rol != PerfilUsuario.Rol.ADMIN:
        messages.error(request, 'Acceso restringido: requiere rol Administrador.')
        return render(request, 'usuarios/usuario_modal_form.html', {'form': UsuarioCreateForm()})
        
    if request.method == 'POST':
        form = UsuarioCreateForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Usuario creado correctamente.')
            # Retornamos formulario vacío o mensaje, pero lo importante son los triggers
            resp = render(request, 'usuarios/usuario_modal_form.html', {'form': UsuarioCreateForm()})
            
            # Ejecuta estos eventos en el navegador:
            resp['HX-Trigger'] = 'usuarios-refresh, show-success, close-modal'
            return resp
    else:
        form = UsuarioCreateForm()
        
    return render(request, 'usuarios/usuario_modal_form.html', {'form': form})


@login_required
def editar_usuario_htmx(request, pk: int):
    perfil = _perfil(request.user)
    if not perfil or not getattr(perfil, 'acceso_usuarios', False):
        messages.error(request, 'Acceso restringido: no tienes permiso de Usuarios.')
        from django.http import HttpResponseBadRequest
        return HttpResponseBadRequest('No autorizado')
        
        
    usuario = get_object_or_404(User, pk=pk)
    
    if request.method == 'POST':
        form = UsuarioUpdateForm(request.POST, instance=usuario, request_user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Usuario actualizado correctamente.')
            
            # Renderizamos de nuevo el form (aunque se cerrará el modal)
            resp = render(request, 'usuarios/usuario_modal_edit_form.html', {
                'form': UsuarioUpdateForm(instance=usuario, request_user=request.user), 
                'usuario': usuario
            })

            resp['HX-Trigger'] = 'usuarios-refresh, show-success, close-modal'
            return resp
    else:
        form = UsuarioUpdateForm(instance=usuario, request_user=request.user)
        
    return render(request, 'usuarios/usuario_modal_edit_form.html', {'form': form, 'usuario': usuario})

def solicitar_cambio_password(request):
    if request.method == 'POST':
        form = SolicitudResetForm(request.POST)
        if form.is_valid():
            sol = form.save(commit=False)
            if request.user.is_authenticated:
                sol.usuario = request.user
                if not sol.username:
                    sol.username = request.user.username
                if not sol.email:
                    sol.email = request.user.email
            sol.save()
            messages.success(request, 'Solicitud enviada. El administrador revisará tu petición.')
            return redirect('usuarios_login')
        return render(request, 'usuarios/forgot.html', {'form': form})
    form = SolicitudResetForm()
    return render(request, 'usuarios/forgot.html', {'form': form})


class SolicitudesPasswordListView(LoginRequiredMixin, AdminRequiredMixin, ListView):
    model = SolicitudCambioPassword
    template_name = 'usuarios/solicitudes_list.html'
    context_object_name = 'solicitudes'
    ordering = ['-fecha_solicitud']
