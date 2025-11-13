from django.core.management.base import BaseCommand
from usuarios.models import PerfilUsuario


class Command(BaseCommand):
    help = "Normaliza flags de acceso por módulo según el rol en PerfilUsuario"

    def handle(self, *args, **options):
        total = PerfilUsuario.objects.count()
        actualizados = 0
        for perfil in PerfilUsuario.objects.select_related('usuario').all():
            rol = perfil.rol
            if rol == PerfilUsuario.Rol.ADMIN:
                perfil.acceso_inventario = True
                perfil.acceso_pos = True
                perfil.acceso_taller = True
                perfil.acceso_compras = True
                perfil.acceso_crm = True
                perfil.acceso_usuarios = True
            elif rol == PerfilUsuario.Rol.VENDEDOR:
                perfil.acceso_inventario = False
                perfil.acceso_pos = True
                perfil.acceso_taller = False
                perfil.acceso_compras = False
                perfil.acceso_crm = True
                perfil.acceso_usuarios = False
            elif rol == PerfilUsuario.Rol.TECNICO:
                perfil.acceso_inventario = True
                perfil.acceso_pos = False
                perfil.acceso_taller = True
                perfil.acceso_compras = False
                perfil.acceso_crm = False
                perfil.acceso_usuarios = False
            else:
                # Rol desconocido: valores conservadores
                perfil.acceso_inventario = False
                perfil.acceso_pos = False
                perfil.acceso_taller = False
                perfil.acceso_compras = False
                perfil.acceso_crm = False
                perfil.acceso_usuarios = False
            perfil.save(update_fields=[
                'acceso_inventario', 'acceso_pos', 'acceso_taller',
                'acceso_compras', 'acceso_crm', 'acceso_usuarios'
            ])
            actualizados += 1

        self.stdout.write(self.style.SUCCESS(
            f"Permisos normalizados: {actualizados}/{total} perfiles"
        ))