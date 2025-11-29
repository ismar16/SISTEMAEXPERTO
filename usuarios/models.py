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
    acceso_dashboard = models.BooleanField(default=True)
    acceso_experto = models.BooleanField(default=False)
    acceso_reportes = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.usuario.get_username()} ({self.rol})"


class SolicitudCambioPassword(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente'
        ATENDIDO = 'atendido', 'Atendido'
        RECHAZADO = 'rechazado', 'Rechazado'

    usuario = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    username = models.CharField(max_length=150, blank=True)
    email = models.EmailField(blank=True)
    mensaje = models.CharField(max_length=255, blank=True)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.PENDIENTE)
    fecha_solicitud = models.DateTimeField(auto_now_add=True)
    atendido_por = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='solicitudes_password_atendidas')
    fecha_respuesta = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Reset de {self.username or (self.usuario and self.usuario.username) or 'desconocido'} - {self.estado}"
