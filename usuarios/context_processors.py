from .models import PerfilUsuario


def permisos(request):
    perfil = None
    accesos = {
        'inventario': False,
        'pos': False,
        'taller': False,
        'compras': False,
        'crm': False,
        'usuarios': False,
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
            }
        except PerfilUsuario.DoesNotExist:
            pass
        except Exception:
            # Si la BD no está lista o hay columnas faltantes, mantener accesos en False
            perfil = None
    return {
        'perfil': perfil,
        'accesos': accesos,
    }