from django.shortcuts import redirect
from django.contrib import messages
from django.contrib.auth import logout as auth_logout
from .models import PerfilUsuario

class LoginRequiredMiddleware:
    """
    Fuerza autenticación en todo el sitio excepto rutas públicas.
    """

    PUBLIC_PATHS = (
        '/',
        '/usuarios/login/',
        '/usuarios/logout/',
        '/admin/login/',
        '/admin/logout/',
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path or ''

        # 1. Permitir archivos estáticos y media
        if path.startswith('/static/') or path.startswith('/media/'):
            return self.get_response(request)

        # 2. Permitir rutas públicas definidas arriba
        if path in self.PUBLIC_PATHS:
            return self.get_response(request)

        # 3. Si no es pública y no está logueado, mandar al login
        if not request.user.is_authenticated:
            return redirect('usuarios_login')

        # 4. Si está autenticado pero el perfil no está activo, bloquear acceso
        try:
            perfil = PerfilUsuario.objects.get(usuario=request.user)
            if not perfil.activo:
                messages.error(request, 'Tu perfil está inactivo. Contacta al administrador.')
                auth_logout(request)
                return redirect('usuarios_login')
        except PerfilUsuario.DoesNotExist:
            messages.error(request, 'Usuario sin perfil asignado. Contacta al administrador.')
            auth_logout(request)
            return redirect('usuarios_login')

        return self.get_response(request)
