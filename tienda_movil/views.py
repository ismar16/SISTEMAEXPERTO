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
    }
    return render(request, 'dashboard.html', context)