from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import OrdenCompraItem
from inventario.models import KardexMovimiento


@receiver(post_save, sender=OrdenCompraItem)
def actualizar_stock_y_kardex_compra(sender, instance: OrdenCompraItem, created, **kwargs):
    # La creación de artículos de inventario y kardex se gestiona
    # al marcar la orden como RECIBIDA en la vista de actualización.
    # Esta señal no realiza cambios para evitar duplicados e inconsistencias.
    return