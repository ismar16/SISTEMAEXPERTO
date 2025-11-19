from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum, Q
from django.utils import timezone
from inventario.models import Producto, KardexMovimiento
from pos.models import Venta
from taller.models import OrdenServicio
from compras.models import OrdenCompra


def home(request):
    """Vista principal del sistema"""
    # Portada privada: si no hay sesión, ir a login
    if not request.user.is_authenticated:
        return redirect('usuarios_login')
    try:
        hoy = timezone.now().date()
        context = {
            'total_productos': Producto.objects.count(),
            # Contar productos con stock disponible <= 5
            'productos_bajo_stock': Producto.objects.annotate(
                stock_disponible=Count('articulos', filter=Q(articulos__estado='disponible'))
            ).filter(stock_disponible__lte=5).count(),
            'ordenes_servicio_pendientes': OrdenServicio.objects.exclude(estado='entregado').count(),
            'ventas_hoy': Venta.objects.filter(fecha__date=hoy).count(),
        }
    except Exception as e:
        # En caso de error con la base de datos, mostrar valores por defecto
        context = {
            'total_productos': 0,
            'productos_bajo_stock': 0,
            'ordenes_servicio_pendientes': 0,
            'ventas_hoy': 0,
        }
    return render(request, 'home.html', context)


@login_required
def dashboard(request):
    """Dashboard principal con estadísticas"""
    from django.utils import timezone
    from datetime import timedelta
    
    hoy = timezone.now().date()
    hace_7_dias = hoy - timedelta(days=7)
    
    # Estado de cajas para supervisión
    from pos.models import Caja, SesionCaja
    cajas = Caja.objects.select_related('asignada_a').order_by('es_principal', 'nombre')
    sesiones_abiertas = (
        SesionCaja.objects
        .filter(fecha_cierre__isnull=True)
        .select_related('vendedor', 'caja')
        .order_by('-fecha_apertura')
    )
    sesion_por_caja = {s.caja_id: s for s in sesiones_abiertas if s.caja_id}
    def _saldo_sesion_local(sesion):
        from django.db.models import Sum
        from pos.models import MovimientoCaja, Venta
        if not sesion:
            return 0
        ventas = Venta.objects.filter(sesion_caja=sesion).aggregate(s=Sum('total'))['s'] or 0
        ingresos = MovimientoCaja.objects.filter(sesion_caja=sesion, tipo='ingreso').aggregate(s=Sum('monto'))['s'] or 0
        retiros = MovimientoCaja.objects.filter(sesion_caja=sesion, tipo='egreso').aggregate(s=Sum('monto'))['s'] or 0
        return float(sesion.monto_inicial or 0) + float(ventas) + float(ingresos) - float(retiros)

    estado_cajas = []
    for c in cajas:
        s = sesion_por_caja.get(c.id)
        estado_cajas.append({
            'caja': c,
            'vendedor': getattr(c.asignada_a, 'username', None),
            'estado': 'Abierta' if s else 'Cerrada',
            'sesion': s,
            'saldo': _saldo_sesion_local(s) if s else 0.0,
        })

    context = {
        'productos_total': Producto.objects.count(),
        # Stock disponible mediante artículos relacionados en estado 'disponible'
        'productos_bajo_stock': Producto.objects.annotate(
            stock_disponible=Count('articulos', filter=Q(articulos__estado='disponible'))
        ).filter(stock_disponible__lte=5).count(),
        'ordenes_servicio_activas': OrdenServicio.objects.exclude(estado='entregado').count(),
        'ventas_semana': Venta.objects.filter(fecha__date__gte=hace_7_dias).count(),
        # Pendientes = todas las órdenes no recibidas ni canceladas
        'compras_pendientes': OrdenCompra.objects.exclude(estado__in=[
            OrdenCompra.Estado.RECIBIDA,
            OrdenCompra.Estado.CANCELADA,
        ]).count(),
        'movimientos_recientes': KardexMovimiento.objects.select_related('producto')[:10],
        'estado_cajas': estado_cajas,
    }
    return render(request, 'dashboard.html', context)