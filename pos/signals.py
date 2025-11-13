from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import VentaItem
from inventario.models import KardexMovimiento


@receiver(post_save, sender=VentaItem)
def actualizar_stock_y_kardex_venta(sender, instance: VentaItem, created, **kwargs):
    if not created:
        return

    # La salida de inventario se gestiona marcando Artículos como VENDIDO en la vista de POS.
    # Aquí solo registramos movimiento de Kardex para la trazabilidad.
    if instance.tipo == VentaItem.Tipo.PRODUCTO and instance.producto:
        KardexMovimiento.objects.create(
            producto=instance.producto,
            tipo=KardexMovimiento.Tipo.SALIDA_VENTA,
            cantidad=instance.cantidad,
            costo_unitario=0,
            costo_total=0,
            referencia_modelo='VentaItem',
            referencia_id=instance.id,
            notas='Salida por venta en POS',
        )