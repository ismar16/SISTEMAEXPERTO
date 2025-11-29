from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.db.models import F
from django.utils import timezone
from decimal import Decimal
from .models import MovimientoCaja, CajaSaldo, Caja


@receiver(post_save, sender=Caja)
def crear_saldo_caja(sender, instance: Caja, created, **kwargs):
    if created:
        CajaSaldo.objects.get_or_create(caja=instance, defaults={
            'saldo_actual': Decimal('0'),
            'ultima_actualizacion': timezone.now(),
        })


def _ajustar_saldo_por_mov(mov: MovimientoCaja, signo: int):
    try:
        caja = mov.sesion_caja.caja
        if not caja:
            return
        CajaSaldo.objects.update_or_create(
            caja=caja,
            defaults={'ultima_actualizacion': timezone.now()},
        )
        delta = mov.monto if signo > 0 else -mov.monto
        CajaSaldo.objects.filter(caja=caja).update(
            saldo_actual=F('saldo_actual') + delta,
            ultima_actualizacion=timezone.now(),
        )
    except Exception:
        pass


@receiver(post_save, sender=MovimientoCaja)
def actualizar_saldo_por_movimiento(sender, instance: MovimientoCaja, created, **kwargs):
    if not created:
        return
    signo = 1 if instance.tipo == 'ingreso' else -1
    _ajustar_saldo_por_mov(instance, signo)


@receiver(post_delete, sender=MovimientoCaja)
def revertir_saldo_por_borrado(sender, instance: MovimientoCaja, **kwargs):
    signo = -1 if instance.tipo == 'ingreso' else 1
    _ajustar_saldo_por_mov(instance, signo)

