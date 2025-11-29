import logging
from .models import PerfilUsuario

logger = logging.getLogger(__name__)


def permisos(request):
    perfil = None
    accesos = { 
        'inventario': False,
        'pos': False,
        'taller': False,
        'compras': False,
        'crm': False,
        'usuarios': False,
        'dashboard': False,
        'experto': False,
    }
    if request.user.is_authenticated:
        try:
            perfil = PerfilUsuario.objects.get(usuario=request.user)
            accesos = {
                'inventario': getattr(perfil, 'acceso_inventario', False),
                'pos': getattr(perfil, 'acceso_pos', False),
                'taller': getattr(perfil, 'acceso_taller', False),
                'compras': getattr(perfil, 'acceso_compras', False),
                'crm': getattr(perfil, 'acceso_crm', False),
                'usuarios': getattr(perfil, 'acceso_usuarios', False),
                'dashboard': getattr(perfil, 'acceso_dashboard', False) or getattr(perfil, 'rol', '') == PerfilUsuario.Rol.ADMIN,
                'experto': getattr(perfil, 'acceso_experto', False) or getattr(perfil, 'rol', '') == PerfilUsuario.Rol.ADMIN,
                'reportes': getattr(perfil, 'acceso_reportes', True),
            }
        except PerfilUsuario.DoesNotExist:
            perfil = None
        except Exception as e:
            logger.exception("Error obteniendo perfil de usuario")
            perfil = None
    return {
        'perfil': perfil,
        'accesos': accesos,
    }
