from django.shortcuts import redirect
from django.contrib import messages
from .models import PerfilUsuario


class ModuloAccessMiddleware:
    """Bloquea acceso a módulos según flags de PerfilUsuario.
    Debe ir después de AuthenticationMiddleware.
    """

    PATH_MAP = {
        '/inventario/': 'acceso_inventario',
        '/pos/': 'acceso_pos',
        '/taller/': 'acceso_taller',
        '/compras/': 'acceso_compras',
        '/crm/': 'acceso_crm',
        '/usuarios/': 'acceso_usuarios',
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path or ''
        for prefix, flag in self.PATH_MAP.items():
            if path.startswith(prefix):
                # Permitir siempre la página de login
                if prefix == '/usuarios/' and (path.startswith('/usuarios/login') or path.startswith('/usuarios/logout')):
                    break
                if not request.user.is_authenticated:
                    return redirect('usuarios_login')
                try:
                    perfil = PerfilUsuario.objects.get(usuario=request.user)
                    if not getattr(perfil, flag):
                        messages.error(request, 'No tienes acceso a este módulo.')
                        return redirect('dashboard')
                except PerfilUsuario.DoesNotExist:
                    messages.error(request, 'No tienes acceso a este módulo.')
                    return redirect('dashboard')
                break
        response = self.get_response(request)
        return response