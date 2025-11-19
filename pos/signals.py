from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import VentaItem
from inventario.models import KardexMovimiento
from inventario.models import Producto


@receiver(post_save, sender=VentaItem)
def actualizar_stock_y_kardex_venta(sender, instance: VentaItem, created, **kwargs):
    if not created:
        return

    # La salida de inventario se gestiona marcando Artículos como VENDIDO en la vista de POS.
    # Aquí solo registramos movimiento de Kardex para la trazabilidad.
    if instance.tipo == VentaItem.Tipo.PRODUCTO and instance.producto:
        ultimo = KardexMovimiento.objects.filter(producto=instance.producto).order_by('-fecha', '-id').first()
        prev_saldo = int(getattr(ultimo, 'saldo_cantidad_resultante', 0) or 0)
        prev_cpp = float(getattr(ultimo, 'costo_promedio_resultante', 0) or 0)
        nuevo_saldo = max(prev_saldo - int(instance.cantidad or 0), 0)
        KardexMovimiento.objects.create(
            producto=instance.producto,
            tipo=KardexMovimiento.Tipo.SALIDA_VENTA,
            cantidad=instance.cantidad,
            costo_unitario=0,
            costo_total=0,
            referencia_modelo='VentaItem',
            referencia_id=instance.id,
            notas='Salida por venta en POS',
            saldo_cantidad_resultante=nuevo_saldo,
            costo_promedio_resultante=prev_cpp,
        )