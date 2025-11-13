from django.db import models
from django.contrib.auth import get_user_model


User = get_user_model()


class PerfilUsuario(models.Model):
    class Rol(models.TextChoices):
        ADMIN = 'admin', 'Administrador'
        VENDEDOR = 'vendedor', 'Vendedor'
        TECNICO = 'tecnico', 'Técnico de Reparación'

    usuario = models.OneToOneField(User, on_delete=models.CASCADE)
    rol = models.CharField(max_length=20, choices=Rol.choices)
    activo = models.BooleanField(default=True)
    # Permisos por módulo (visibilidad y acceso)
    acceso_inventario = models.BooleanField(default=True)
    acceso_pos = models.BooleanField(default=True)
    acceso_taller = models.BooleanField(default=True)
    acceso_compras = models.BooleanField(default=True)
    acceso_crm = models.BooleanField(default=True)
    acceso_usuarios = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.usuario.get_username()} ({self.rol})"
