from django.db.models.signals import post_save
from django.dispatch import receiver
from django.contrib.auth import get_user_model
from .models import PerfilUsuario


User = get_user_model()


@receiver(post_save, sender=User)
def crear_perfil_usuario(sender, instance: User, created, **kwargs):
    if not created:
        return
    PerfilUsuario.objects.get_or_create(
        usuario=instance,
        defaults={
            'rol': PerfilUsuario.Rol.VENDEDOR,
            'activo': True,
        }
    )