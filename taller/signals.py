from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import OrdenServicioItem
from inventario.models import KardexMovimiento


@receiver(post_save, sender=OrdenServicioItem)
def descontar_stock_y_kardex_reparacion(sender, instance: OrdenServicioItem, created, **kwargs):
    return
