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
    ultimo = KardexMovimiento.objects.filter(producto=instance.producto).order_by('-fecha', '-id').first()
    prev_saldo = int(getattr(ultimo, 'saldo_cantidad_resultante', 0) or 0)
    prev_cpp = float(getattr(ultimo, 'costo_promedio_resultante', 0) or 0)
    nuevo_saldo = max(prev_saldo - int(instance.cantidad or 0), 0)
    KardexMovimiento.objects.create(
        producto=instance.producto,
        tipo=KardexMovimiento.Tipo.SALIDA_REPARACION,
        cantidad=instance.cantidad,
        costo_unitario=instance.costo_unitario,
        costo_total=instance.total_costo,
        referencia_modelo='OrdenServicioItem',
        referencia_id=instance.id,
        notas='Uso de repuesto en reparación',
        saldo_cantidad_resultante=nuevo_saldo,
        costo_promedio_resultante=prev_cpp,
    )