from django.shortcuts import redirect
from django.contrib import messages
from .models import PerfilUsuario

class ModuloAccessMiddleware:
    """
    Bloquea acceso a módulos específicos según flags de PerfilUsuario.
    """

    # Diccionario: Ruta -> Campo del modelo (string)
    PATH_MAP = {
        '/inventario/': 'acceso_inventario',
        '/pos/': 'acceso_pos',
        '/taller/': 'acceso_taller',
        '/compras/': 'acceso_compras',
        '/crm/': 'acceso_crm',
        '/usuarios/': 'acceso_usuarios',
        '/reportes/': 'acceso_reportes',
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path or ''
        
        for prefix, flag in self.PATH_MAP.items():
            if path.startswith(prefix):
                
                # Excepción: Login/Logout siempre permitidos dentro de /usuarios/
                if prefix == '/usuarios/' and (path.startswith('/usuarios/login') or path.startswith('/usuarios/logout') or path.startswith('/usuarios/mi-perfil')):
                    break
                
                if not request.user.is_authenticated:
                    return redirect('usuarios_login')

                # --- PASE VIP: SUPERUSUARIO ---
                if request.user.is_superuser:
                    break 
                # ------------------------------

                try:
                    perfil = PerfilUsuario.objects.get(usuario=request.user)
                    # getattr usa el string 'acceso_xxx' para buscar el valor True/False
                    if not getattr(perfil, flag):
                        messages.error(request, 'No tienes acceso a este módulo.')
                        return redirect('dashboard')
                except PerfilUsuario.DoesNotExist:
                    messages.error(request, 'Usuario sin perfil asignado.')
                    return redirect('dashboard')
                
                break

        return self.get_response(request)
