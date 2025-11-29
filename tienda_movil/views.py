from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum, Q # <--- IMPORTANTE: Sum
from django.utils import timezone
from datetime import timedelta
from inventario.models import Producto, ArticuloInventario # <--- IMPORTANTE: ArticuloInventario
from pos.models import Venta
from taller.models import OrdenServicio
from crm.models import Cliente



@login_required
def dashboard(request):
    hoy = timezone.now().date()
    hace_7_dias = hoy - timedelta(days=7)
    
    # 1. Calcular COSTO TOTAL DEL INVENTARIO (Suma costo de artículos disponibles)
    valor_inventario = ArticuloInventario.objects.filter(
        estado=ArticuloInventario.Estado.DISPONIBLE
    ).aggregate(total=Sum('costo_adquisicion'))['total'] or 0

    # 2. Calcular MONTO TOTAL DE VENTAS (Suma dinero de últimos 7 días)
    monto_ventas = Venta.objects.filter(
        fecha__date__gte=hace_7_dias
    ).aggregate(suma=Sum('total'))['suma'] or 0

    context = {
        'productos_total': Producto.objects.count(),
        
        # --- NUEVO: Valor en dinero del inventario ---
        'valor_inventario': valor_inventario, 
        
        'productos_bajo_stock': Producto.objects.annotate(
            stock_disponible=Count('articulos', filter=Q(articulos__estado='disponible'))
        ).filter(stock_disponible__lte=5).count(),
        
        'ordenes_servicio_activas': OrdenServicio.objects.exclude(estado='entregado').count(),
        
        'ventas_semana': Venta.objects.filter(fecha__date__gte=hace_7_dias).count(),
        
        # --- NUEVO: Monto en dinero de ventas ---
        'monto_ventas_semana': monto_ventas, 
        
        'clientes_total': Cliente.objects.count(),
        'taller_recibido': OrdenServicio.objects.filter(estado=OrdenServicio.Estado.RECIBIDO).count(),
        'taller_diagnostico': OrdenServicio.objects.filter(estado=OrdenServicio.Estado.DIAGNOSTICO).count(),
        'taller_proceso': OrdenServicio.objects.filter(estado=OrdenServicio.Estado.EN_PROCESO).count(),
        'taller_listo': OrdenServicio.objects.filter(estado=OrdenServicio.Estado.LISTO_PAGO).count(),
        'taller_entregado': OrdenServicio.objects.filter(estado=OrdenServicio.Estado.ENTREGADO).count(),
    }
    return render(request, 'dashboard.html', context)