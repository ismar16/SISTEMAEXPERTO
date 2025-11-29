from django.shortcuts import redirect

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

        return self.get_response(request)