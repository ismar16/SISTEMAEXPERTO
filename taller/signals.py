from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import OrdenServicioItem
from inventario.models import KardexMovimiento


@receiver(post_save, sender=OrdenServicioItem)
def descontar_stock_y_kardex_reparacion(sender, instance: OrdenServicioItem, created, **kwargs):
    if not created:
        return

    # No se modifica un campo de stock inexistente en Producto.
    # Solo registrar movimiento de kardex por uso en reparación.
    KardexMovimiento.objects.create(
        producto=instance.producto,
        tipo=KardexMovimiento.Tipo.SALIDA_REPARACION,
        cantidad=instance.cantidad,
        costo_unitario=instance.costo_unitario,
        costo_total=instance.total_costo,
        referencia_modelo='OrdenServicioItem',
        referencia_id=instance.id,
        notas='Uso de repuesto en reparación',
    )