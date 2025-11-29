from typing import Optional, Tuple
from django.contrib.auth.models import User
from django.http import HttpRequest
from django.utils import timezone
from django.db.models import Sum
from .models import OrdenCompra, AutorizacionCompra
from pos.models import SesionCaja, MovimientoCaja, SolicitudTrasladoCaja
from usuarios.models import PerfilUsuario

def _sesion_activa(user: User) -> Optional[SesionCaja]:
    if not user.is_authenticated:
        return None
    return (
        SesionCaja.objects
        .filter(vendedor=user, fecha_cierre__isnull=True)
        .order_by('-fecha_apertura')
        .first()
    )

def _saldo_sesion(sesion: Optional[SesionCaja]) -> float:
    if not sesion:
        return 0.0
    ingresos = (
        MovimientoCaja.objects
        .filter(sesion_caja=sesion, tipo='ingreso')
        .aggregate(s=Sum('monto'))['s'] or 0
    )
    egresos = (
        MovimientoCaja.objects
        .filter(sesion_caja=sesion, tipo='egreso')
        .aggregate(s=Sum('monto'))['s'] or 0
    )
    try:
        from decimal import Decimal
        ingresos_d = Decimal(str(ingresos))
        egresos_d = Decimal(str(egresos))
        base = Decimal(str(sesion.monto_inicial))
        return float(base + ingresos_d - egresos_d)
    except Exception:
        return float((sesion.monto_inicial or 0) + (ingresos or 0) - (egresos or 0))

def facturar_compra_en_caja(request: HttpRequest, orden_id: int) -> Tuple[str, Optional[float]]:
    """Procesa la facturación en caja para una Orden de Compra.

    Retorna una tupla (estado, deficit_opcional) donde estado puede ser:
    'facturada', 'autorizacion_creada', 'sin_sesion' o 'invalida'.
    """
    oc = OrdenCompra.objects.filter(pk=orden_id).first()
    if not oc:
        return ('invalida', None)
    if oc.estado != OrdenCompra.Estado.RECIBIDA or oc.facturada_en_caja:
        return ('invalida', None)
    try:
        from inventario.models import ArticuloInventario
        items = list(oc.items.select_related('producto').all())
        for it in items:
            if getattr(it.producto, 'usa_serial', False):
                req = int(it.cantidad or 0)
                cur = ArticuloInventario.objects.filter(orden_compra=oc, producto=it.producto).count()
                if cur < req:
                    return ('falta_imei', None)
    except Exception:
        pass
    sesion = _sesion_activa(request.user)
    if not sesion:
        return ('sin_sesion', None)
    disponible = _saldo_sesion(sesion)
    total = float(oc.total or 0)
    if total <= float(disponible or 0):
        MovimientoCaja.objects.create(
            sesion_caja=sesion,
            usuario=request.user,
            tipo='egreso',
            concepto='compra',
            monto=oc.total,
            referencia_modelo='OrdenCompra',
            referencia_id=oc.id,
            notas='Egreso por facturación de compra',
        )
        oc.facturada_en_caja = True
        oc.fecha_facturada = timezone.now()
        oc.save(update_fields=['facturada_en_caja', 'fecha_facturada'])
        return ('facturada', None)
    AutorizacionCompra.objects.create(
        orden=oc,
        solicitada_por=request.user,
        notas='Autorización solicitada por fondos insuficientes en caja del vendedor.'
    )
    return ('autorizacion_creada', None)
