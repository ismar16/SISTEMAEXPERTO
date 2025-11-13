from django.shortcuts import redirect


class LoginRequiredMiddleware:
    """
    Fuerza autenticación en todo el sitio excepto rutas públicas.
    Debe ir después de AuthenticationMiddleware.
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

        # Permitir estáticos/media sin login
        if path.startswith('/static/') or path.startswith('/media/'):
            return self.get_response(request)

        # Permitir rutas públicas
        if path in self.PUBLIC_PATHS:
            return self.get_response(request)

        # Requiere login para cualquier otra ruta
        if not request.user.is_authenticated:
            return redirect('usuarios_login')

        return self.get_response(request)
