from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum, Q
from django.db.models.functions import Coalesce
from decimal import Decimal
from django.utils import timezone
from datetime import timedelta
from inventario.models import Producto, ArticuloInventario, KardexMovimiento
from pos.models import Venta, VentaItem
from taller.models import OrdenServicio
from crm.models import Cliente



@login_required
def dashboard(request):
    hoy = timezone.now().date()
    hace_7_dias = hoy - timedelta(days=7)

    valor_inventario = ArticuloInventario.objects.filter(
        estado=ArticuloInventario.Estado.DISPONIBLE
    ).aggregate(total=Coalesce(Sum('costo_adquisicion'), Decimal('0')))['total']

    productos_total = Producto.objects.count()

    entradas_compra = KardexMovimiento.objects.filter(tipo=KardexMovimiento.Tipo.ENTRADA_COMPRA).aggregate(s=Coalesce(Sum('costo_total'), Decimal('0')))['s']
    entradas_devol = KardexMovimiento.objects.filter(tipo=KardexMovimiento.Tipo.ENTRADA_DEVOLUCION).aggregate(s=Coalesce(Sum('costo_total'), Decimal('0')))['s']
    salidas_venta = KardexMovimiento.objects.filter(tipo=KardexMovimiento.Tipo.SALIDA_VENTA).aggregate(s=Coalesce(Sum('costo_total'), Decimal('0')))['s']
    salidas_rep = KardexMovimiento.objects.filter(tipo=KardexMovimiento.Tipo.SALIDA_REPARACION).aggregate(s=Coalesce(Sum('costo_total'), Decimal('0')))['s']
    salidas_merma = KardexMovimiento.objects.filter(tipo=KardexMovimiento.Tipo.SALIDA_MERMA).aggregate(s=Coalesce(Sum('costo_total'), Decimal('0')))['s']
    fondo_kardex_actual = entradas_compra + entradas_devol - salidas_venta - salidas_rep - salidas_merma

    ventas_totales = Venta.objects.aggregate(s=Coalesce(Sum('total'), Decimal('0')))['s']
    ventas_hoy = Venta.objects.filter(fecha__date=hoy).aggregate(s=Coalesce(Sum('total'), Decimal('0')))['s']
    ventas_semana = Venta.objects.filter(fecha__date__gte=hace_7_dias).aggregate(s=Coalesce(Sum('total'), Decimal('0')))['s']

    ingresos_prod = VentaItem.objects.filter(tipo=VentaItem.Tipo.PRODUCTO).aggregate(s=Coalesce(Sum('total_precio'), Decimal('0')))['s']
    ingresos_serv = VentaItem.objects.filter(tipo=VentaItem.Tipo.SERVICIO).aggregate(s=Coalesce(Sum('total_precio'), Decimal('0')))['s']
    cogs_prod = KardexMovimiento.objects.filter(tipo=KardexMovimiento.Tipo.SALIDA_VENTA).aggregate(s=Coalesce(Sum('costo_total'), Decimal('0')))['s']

    utilidad_prod = ingresos_prod - cogs_prod
    ganancia_total = utilidad_prod + ingresos_serv

    utilidad_hoy_prod = (
        VentaItem.objects.filter(tipo=VentaItem.Tipo.PRODUCTO, venta__fecha__date=hoy)
        .aggregate(s=Coalesce(Sum('total_precio'), Decimal('0')))
        ['s']
        - KardexMovimiento.objects.filter(tipo=KardexMovimiento.Tipo.SALIDA_VENTA, fecha__date=hoy)
        .aggregate(s=Coalesce(Sum('costo_total'), Decimal('0')))
        ['s']
    )
    utilidad_hoy = utilidad_hoy_prod + (
        VentaItem.objects.filter(tipo=VentaItem.Tipo.SERVICIO, venta__fecha__date=hoy)
        .aggregate(s=Coalesce(Sum('total_precio'), Decimal('0')))
        ['s']
    )

    context = {
        'ventas_totales': ventas_totales,
        'ganancia_totales': ganancia_total,
        'ventas_hoy': ventas_hoy,
        'ganancia_hoy': utilidad_hoy,
        'ventas_semana': Venta.objects.filter(fecha__date__gte=hace_7_dias).count(),
        'monto_ventas_semana': ventas_semana,
        'valor_inventario': valor_inventario,
        'productos_total': productos_total,
        'fondo_kardex_actual': fondo_kardex_actual,
    }
    return render(request, 'dashboard.html', context)
