import openpyxl
from datetime import datetime, time, timedelta
from decimal import Decimal
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.shortcuts import render
from django.db.models import Sum, Q, Count, F, ExpressionWrapper, IntegerField, OuterRef, Subquery, Value, DecimalField
from django.db.models.functions import Cast
from django.conf import settings
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.utils import timezone
from pos.models import Venta, VentaItem
from compras.models import OrdenCompra, OrdenCompraItem, Proveedor
from inventario.models import Producto, ArticuloInventario, Categoria, KardexMovimiento

@login_required
def home(request):
    return render(request, 'reportes/home.html', {})

@login_required
def inventario(request):
    q = (request.GET.get('q') or '').strip()
    categoria_id = (request.GET.get('categoria') or '').strip()
    desde = (request.GET.get('desde') or '').strip()
    hasta = (request.GET.get('hasta') or '').strip()

    def _parse_date(val):
        if not val: return None
        try:
            return datetime.strptime(val.strip(), '%Y-%m-%d').date()
        except Exception:
            return None

    d_desde = _parse_date(desde)
    d_hasta = _parse_date(hasta)
    start = timezone.make_aware(datetime.combine(d_desde, time.min)) if d_desde else None
    end = timezone.make_aware(datetime.combine(d_hasta, time.max)) if d_hasta else None
    rango_q = Q()
    if start:
        rango_q &= Q(kardexmovimiento__fecha__gte=start)
    if end:
        rango_q &= Q(kardexmovimiento__fecha__lte=end)
    ventas_q = Q(ventaitem__tipo=VentaItem.Tipo.PRODUCTO)
    if start:
        ventas_q &= Q(ventaitem__venta__fecha__gte=start)
    if end:
        ventas_q &= Q(ventaitem__venta__fecha__lte=end)
    productos_qs = Producto.objects.all()
    if q:
        productos_qs = productos_qs.filter(Q(nombre__icontains=q) | Q(sku__icontains=q))
    if categoria_id and categoria_id.isdigit():
        productos_qs = productos_qs.filter(categoria_id=int(categoria_id))
    stock_ini_sq = Subquery(
        KardexMovimiento.objects.filter(producto_id=OuterRef('pk'), fecha__lt=start)
        .order_by('-fecha', '-id').values('saldo_cantidad_resultante')[:1]
    ) if start else None
    stock_fin_sq = Subquery(
        KardexMovimiento.objects.filter(producto_id=OuterRef('pk'), fecha__lte=end)
        .order_by('-fecha', '-id').values('saldo_cantidad_resultante')[:1]
    ) if end else None

    try:
        productos_qs = productos_qs.annotate(
            stock_disp=Count('articulos', filter=Q(articulos__estado=ArticuloInventario.Estado.DISPONIBLE)),
            entradas=Coalesce(Sum('kardexmovimiento__cantidad', filter=Q(kardexmovimiento__tipo__in=[KardexMovimiento.Tipo.ENTRADA_COMPRA, KardexMovimiento.Tipo.ENTRADA_DEVOLUCION]) & rango_q), 0),
            salidas=Coalesce(Sum('kardexmovimiento__cantidad', filter=Q(kardexmovimiento__tipo__in=[KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION, KardexMovimiento.Tipo.SALIDA_MERMA]) & rango_q), 0),
            entradas_costo=Coalesce(Sum('kardexmovimiento__costo_total', filter=Q(kardexmovimiento__tipo__in=[KardexMovimiento.Tipo.ENTRADA_COMPRA, KardexMovimiento.Tipo.ENTRADA_DEVOLUCION]) & rango_q), Decimal('0')),
            salidas_costo=Coalesce(Sum('kardexmovimiento__costo_total', filter=Q(kardexmovimiento__tipo__in=[KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION, KardexMovimiento.Tipo.SALIDA_MERMA]) & rango_q), Decimal('0')),
            entradas_compra=Coalesce(Sum('kardexmovimiento__cantidad', filter=Q(kardexmovimiento__tipo=KardexMovimiento.Tipo.ENTRADA_COMPRA) & rango_q), 0),
            entradas_devolucion=Coalesce(Sum('kardexmovimiento__cantidad', filter=Q(kardexmovimiento__tipo=KardexMovimiento.Tipo.ENTRADA_DEVOLUCION) & rango_q), 0),
            salidas_venta=Coalesce(Sum('kardexmovimiento__cantidad', filter=Q(kardexmovimiento__tipo=KardexMovimiento.Tipo.SALIDA_VENTA) & rango_q), 0),
            salidas_reparacion=Coalesce(Sum('kardexmovimiento__cantidad', filter=Q(kardexmovimiento__tipo=KardexMovimiento.Tipo.SALIDA_REPARACION) & rango_q), 0),
            salidas_merma=Coalesce(Sum('kardexmovimiento__cantidad', filter=Q(kardexmovimiento__tipo=KardexMovimiento.Tipo.SALIDA_MERMA) & rango_q), 0),
            neto=ExpressionWrapper(Coalesce(F('entradas'), 0) - Coalesce(F('salidas'), 0), output_field=IntegerField()),
            ventas_monto=Coalesce(Sum('ventaitem__total_precio', filter=ventas_q), Decimal('0')),
            utilidad_bruta=ExpressionWrapper(Coalesce(F('ventas_monto'), Decimal('0')) - Coalesce(F('salidas_costo'), Decimal('0')), output_field=DecimalField(max_digits=12, decimal_places=2)),
            stock_ini=(Cast(stock_ini_sq, IntegerField()) if stock_ini_sq is not None else Value(None, output_field=IntegerField())),
            stock_fin=(Cast(stock_fin_sq, IntegerField()) if stock_fin_sq is not None else Value(None, output_field=IntegerField())),
        ).order_by('nombre')
    except Exception:
        productos_qs = productos_qs.annotate(
            stock_disp=Count('articulos', filter=Q(articulos__estado=ArticuloInventario.Estado.DISPONIBLE))
        ).order_by('nombre')

    categorias = list(Categoria.objects.values('id', 'nombre').order_by('nombre'))

    context = {
        'productos': productos_qs,
        'categorias': categorias,
        'f_q': q,
        'f_categoria': categoria_id,
        'f_desde': desde,
        'f_hasta': hasta,
    }
    return render(request, 'reportes/inventario.html', context)

@login_required
def inventario_export(request):
    q = (request.GET.get('q') or '').strip()
    categoria_id = (request.GET.get('categoria') or '').strip()
    desde = (request.GET.get('desde') or '').strip()
    hasta = (request.GET.get('hasta') or '').strip()

    def _parse_date(val):
        if not val: return None
        try:
            return datetime.strptime(val.strip(), '%Y-%m-%d').date()
        except Exception:
            return None

    d_desde = _parse_date(desde)
    d_hasta = _parse_date(hasta)
    start = timezone.make_aware(datetime.combine(d_desde, time.min)) if d_desde else None
    end = timezone.make_aware(datetime.combine(d_hasta, time.max)) if d_hasta else None
    rango_q = Q()
    if start:
        rango_q &= Q(kardexmovimiento__fecha__gte=start)
    if end:
        rango_q &= Q(kardexmovimiento__fecha__lte=end)
    ventas_q = Q(ventaitem__tipo=VentaItem.Tipo.PRODUCTO)
    if start:
        ventas_q &= Q(ventaitem__venta__fecha__gte=start)
    if end:
        ventas_q &= Q(ventaitem__venta__fecha__lte=end)

    productos_qs = Producto.objects.all()
    if q:
        productos_qs = productos_qs.filter(Q(nombre__icontains=q) | Q(sku__icontains=q))
    if categoria_id and categoria_id.isdigit():
        productos_qs = productos_qs.filter(categoria_id=int(categoria_id))
    stock_ini_sq = Subquery(
        KardexMovimiento.objects.filter(producto_id=OuterRef('pk'), fecha__lt=start)
        .order_by('-fecha', '-id').values('saldo_cantidad_resultante')[:1]
    ) if start else None
    stock_fin_sq = Subquery(
        KardexMovimiento.objects.filter(producto_id=OuterRef('pk'), fecha__lte=end)
        .order_by('-fecha', '-id').values('saldo_cantidad_resultante')[:1]
    ) if end else None

    productos_qs = productos_qs.annotate(
        stock_disp=Count('articulos', filter=Q(articulos__estado=ArticuloInventario.Estado.DISPONIBLE)),
        entradas=Coalesce(Sum('kardexmovimiento__cantidad', filter=Q(kardexmovimiento__tipo__in=[KardexMovimiento.Tipo.ENTRADA_COMPRA, KardexMovimiento.Tipo.ENTRADA_DEVOLUCION]) & rango_q), 0),
        salidas=Coalesce(Sum('kardexmovimiento__cantidad', filter=Q(kardexmovimiento__tipo__in=[KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION, KardexMovimiento.Tipo.SALIDA_MERMA]) & rango_q), 0),
        entradas_costo=Coalesce(Sum('kardexmovimiento__costo_total', filter=Q(kardexmovimiento__tipo__in=[KardexMovimiento.Tipo.ENTRADA_COMPRA, KardexMovimiento.Tipo.ENTRADA_DEVOLUCION]) & rango_q), Decimal('0')),
        salidas_costo=Coalesce(Sum('kardexmovimiento__costo_total', filter=Q(kardexmovimiento__tipo__in=[KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION, KardexMovimiento.Tipo.SALIDA_MERMA]) & rango_q), Decimal('0')),
        entradas_compra=Coalesce(Sum('kardexmovimiento__cantidad', filter=Q(kardexmovimiento__tipo=KardexMovimiento.Tipo.ENTRADA_COMPRA) & rango_q), 0),
        entradas_devolucion=Coalesce(Sum('kardexmovimiento__cantidad', filter=Q(kardexmovimiento__tipo=KardexMovimiento.Tipo.ENTRADA_DEVOLUCION) & rango_q), 0),
        salidas_venta=Coalesce(Sum('kardexmovimiento__cantidad', filter=Q(kardexmovimiento__tipo=KardexMovimiento.Tipo.SALIDA_VENTA) & rango_q), 0),
        salidas_reparacion=Coalesce(Sum('kardexmovimiento__cantidad', filter=Q(kardexmovimiento__tipo=KardexMovimiento.Tipo.SALIDA_REPARACION) & rango_q), 0),
        salidas_merma=Coalesce(Sum('kardexmovimiento__cantidad', filter=Q(kardexmovimiento__tipo=KardexMovimiento.Tipo.SALIDA_MERMA) & rango_q), 0),
        ventas_monto=Coalesce(Sum('ventaitem__total_precio', filter=ventas_q), Decimal('0')),
        utilidad_bruta=ExpressionWrapper(Coalesce(F('ventas_monto'), Decimal('0')) - Coalesce(F('salidas_costo'), Decimal('0')), output_field=DecimalField(max_digits=12, decimal_places=2)),
        stock_ini=(Cast(stock_ini_sq, IntegerField()) if stock_ini_sq is not None else Value(None, output_field=IntegerField())),
        stock_fin=(Cast(stock_fin_sq, IntegerField()) if stock_fin_sq is not None else Value(None, output_field=IntegerField())),
    ).order_by('nombre')

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    filename = f"Inventario_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Inventario"

    tienda_nombre = getattr(settings, 'STORE_NAME', 'Mi Tienda')
    generado = timezone.localtime().strftime('%Y-%m-%d %H:%M')
    periodo_txt = (f"Desde {desde} hasta {hasta}" if (desde or hasta) else "Corte al día")
    filtro_txt = []
    if q:
        filtro_txt.append(f"Búsqueda: {q}")
    if categoria_id:
        try:
            cat_nombre = Categoria.objects.filter(id=int(categoria_id)).values_list('nombre', flat=True).first() or ''
        except Exception:
            cat_nombre = ''
        filtro_txt.append(f"Categoría: {cat_nombre or categoria_id}")
    filtros_str = ", ".join(filtro_txt) if filtro_txt else "Sin filtros"

    ws.append([tienda_nombre])
    ws.append(["Reporte de Inventario"])
    ws.append([f"Periodo: {periodo_txt}"])
    ws.append([f"Generado: {generado}"])
    ws.append([f"Filtros: {filtros_str}"])
    for i in range(1, 6):
        ws[f"A{i}"].font = openpyxl.styles.Font(bold=True) if i <= 2 else openpyxl.styles.Font(bold=False)

    ws.append([])
    headers = ['Producto', 'SKU', 'Entradas', 'Salidas', 'Neto', 'Ventas (C$)', 'Utilidad Bruta (C$)', 'Stock Inicial', 'Stock Disponible', 'Costo Entradas', 'Costo Salidas', 'Entradas Compra', 'Entradas Devolución', 'Salidas Venta', 'Salidas Reparación', 'Salidas Merma']
    ws.append(headers)
    for cell in ws[ws.max_row]:
        cell.font = openpyxl.styles.Font(bold=True)

    for p in productos_qs:
        entradas = int(getattr(p, 'entradas', 0) or 0)
        salidas = int(getattr(p, 'salidas', 0) or 0)
        neto = entradas - salidas
        ws.append([
            p.nombre,
            p.sku,
            entradas,
            salidas,
            neto,
            float(getattr(p, 'ventas_monto', 0) or 0),
            float(getattr(p, 'utilidad_bruta', 0) or 0),
            (getattr(p, 'stock_ini', None) if start else None),
            int(getattr(p, 'stock_disp', getattr(p, 'stock_disponible', 0)) or 0),
            float(getattr(p, 'entradas_costo', 0) or 0),
            float(getattr(p, 'salidas_costo', 0) or 0),
            int(getattr(p, 'entradas_compra', 0) or 0),
            int(getattr(p, 'entradas_devolucion', 0) or 0),
            int(getattr(p, 'salidas_venta', 0) or 0),
            int(getattr(p, 'salidas_reparacion', 0) or 0),
            int(getattr(p, 'salidas_merma', 0) or 0),
        ])

    wb.save(response)
    return response

# --- 1. FUNCIÓN AUXILIAR (Lógica de filtros) ---
def _obtener_datos_ventas(request):
    """Procesa los filtros y devuelve los datos crudos."""
    desde = (request.GET.get('desde') or '').strip()
    hasta = (request.GET.get('hasta') or '').strip()
    dia = (request.GET.get('dia') or '').strip()
    q = (request.GET.get('q') or '').strip()
    vendedor_id = request.GET.get('vendedor')

    def _parse_date(val):
        if not val: return None
        txt = val.strip().lower()
        if txt in ('hoy', 'today'): return timezone.localdate()
        if txt in ('ayer', 'yesterday'): return (timezone.localdate() - timedelta(days=1))
        for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
            try: return datetime.strptime(val, fmt).date()
            except: continue
        return None

    d_dia = _parse_date(dia)
    d_desde = _parse_date(desde)
    d_hasta = _parse_date(hasta)

    items = VentaItem.objects.select_related('producto', 'venta', 'venta__vendedor').filter(tipo=VentaItem.Tipo.PRODUCTO).order_by('-venta__fecha')

    if d_dia:
        start = timezone.make_aware(datetime.combine(d_dia, time.min)) if timezone.is_aware(timezone.now()) else datetime.combine(d_dia, time.min)
        end = timezone.make_aware(datetime.combine(d_dia, time.max)) if timezone.is_aware(timezone.now()) else datetime.combine(d_dia, time.max)
        items = items.filter(venta__fecha__range=(start, end))
    else:
        if d_desde:
            start = timezone.make_aware(datetime.combine(d_desde, time.min)) if timezone.is_aware(timezone.now()) else datetime.combine(d_desde, time.min)
            items = items.filter(venta__fecha__gte=start)
        if d_hasta:
            end = timezone.make_aware(datetime.combine(d_hasta, time.max)) if timezone.is_aware(timezone.now()) else datetime.combine(d_hasta, time.max)
            items = items.filter(venta__fecha__lte=end)

    if vendedor_id and vendedor_id.isdigit():
        items = items.filter(venta__vendedor_id=int(vendedor_id))
    
    if q:
        items = items.filter(Q(producto__nombre__icontains=q) | Q(producto__sku__icontains=q))

    rows = [
        {
            # AGREGAMOS ESTO: ID de la venta para la columna 1
            'id_venta': it.venta.id, 
            
            'sku': getattr(it.producto, 'sku', ''),
            'producto': getattr(it.producto, 'nombre', ''),
            'cantidad': int(it.cantidad or 0),
            'vendedor': getattr(it.venta.vendedor, 'username', ''),
            'monto': it.total_precio,
            'fecha': it.venta.fecha,
        }
        for it in items[:2000]
    ]

    total_ventas = items.aggregate(s=Coalesce(Sum('total_precio'), Decimal('0')))['s']
    
    return {
        'rows': rows,
        'total_ventas': total_ventas,
        'total_trans': len(rows),
        'filtros': {'desde': desde, 'hasta': hasta, 'dia': dia, 'q': q, 'vendedor': vendedor_id}
    }


# --- 2. VISTA REPORTE WEB ---
@login_required
def ventas(request):
    data = _obtener_datos_ventas(request)
    usuarios = list(User.objects.values('id', 'username'))
    
    context = {
        'rows': data['rows'],
        'total_ventas': data['total_ventas'],
        'total_trans': data['total_trans'],
        'vendedores': usuarios,
        'f_desde': data['filtros']['desde'],
        'f_hasta': data['filtros']['hasta'],
        'f_dia': data['filtros']['dia'],
        'f_q': data['filtros']['q'],
        'f_vendedor': data['filtros']['vendedor'],
    }
    return render(request, 'reportes/ventas.html', context)


# --- 3. VISTA EXPORTAR EXCEL ---
@login_required
def ventas_export(request):
    data = _obtener_datos_ventas(request)
    rows = data['rows']

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    filename = f"Ventas_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Reporte de Ventas"

    headers = ['SKU', 'Producto', 'Cantidad', 'Vendedor', 'Monto', 'Fecha']
    ws.append(headers)

    for cell in ws[1]:
        cell.font = openpyxl.styles.Font(bold=True)

    for row in rows:
        fecha_str = row['fecha'].strftime("%d/%m/%Y %H:%M") if row['fecha'] else ""
        ws.append([
            row['sku'],
            row['producto'],
            row['cantidad'],
            row['vendedor'],
            row['monto'],
            fecha_str
        ])

    ws.append([])
    ws.append(['', '', '', 'TOTALES:', data['total_ventas'], f"{data['total_trans']} items"])

    wb.save(response)
    return response

# --- 4. LÓGICA AUXILIAR PARA COMPRAS (ADAPTADA A TUS MODELOS) ---
def _obtener_datos_compras(request):
    """Procesa los filtros y devuelve los datos crudos de COMPRAS."""
    desde = (request.GET.get('desde') or '').strip()
    hasta = (request.GET.get('hasta') or '').strip()
    dia = (request.GET.get('dia') or '').strip()
    q = (request.GET.get('q') or '').strip()
    proveedor_id = request.GET.get('proveedor')
    
    # Nuevo filtro opcional: Estado (borrador, ordenada, recibida...)
    estado = request.GET.get('estado') 

    def _parse_date(val):
        if not val: return None
        txt = val.strip().lower()
        if txt in ('hoy', 'today'): return timezone.localdate()
        if txt in ('ayer', 'yesterday'): return (timezone.localdate() - timedelta(days=1))
        for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
            try: return datetime.strptime(val, fmt).date()
            except: continue
        return None

    d_dia = _parse_date(dia)
    d_desde = _parse_date(desde)
    d_hasta = _parse_date(hasta)

    # QUERYSET BASE
    # Usamos 'orden' porque así se llama el ForeignKey en OrdenCompraItem
    items = (
        OrdenCompraItem.objects
        .select_related('producto', 'orden', 'orden__proveedor', 'orden__creada_por')
        .all()
        .order_by('-orden__fecha_creacion')
    )

    # Filtros de Fecha (usando fecha_creacion de la orden)
    if d_dia:
        start = timezone.make_aware(datetime.combine(d_dia, time.min)) if timezone.is_aware(timezone.now()) else datetime.combine(d_dia, time.min)
        end = timezone.make_aware(datetime.combine(d_dia, time.max)) if timezone.is_aware(timezone.now()) else datetime.combine(d_dia, time.max)
        items = items.filter(orden__fecha_creacion__range=(start, end))
    else:
        if d_desde:
            start = timezone.make_aware(datetime.combine(d_desde, time.min)) if timezone.is_aware(timezone.now()) else datetime.combine(d_desde, time.min)
            items = items.filter(orden__fecha_creacion__gte=start)
        if d_hasta:
            end = timezone.make_aware(datetime.combine(d_hasta, time.max)) if timezone.is_aware(timezone.now()) else datetime.combine(d_hasta, time.max)
            items = items.filter(orden__fecha_creacion__lte=end)

    # Filtro de Proveedor
    if proveedor_id and proveedor_id.isdigit():
        items = items.filter(orden__proveedor_id=int(proveedor_id))
    
    # Filtro de Estado (opcional, por si quieres filtrar solo las 'recibida')
    if estado:
        items = items.filter(orden__estado=estado)

    # Buscador (Producto o SKU)
    if q:
        items = items.filter(Q(producto__nombre__icontains=q) | Q(producto__sku__icontains=q))

    rows = [
        {
            'sku': getattr(it.producto, 'sku', ''),
            'producto': getattr(it.producto, 'nombre', ''),
            'cantidad': int(it.cantidad or 0),
            'proveedor': getattr(it.orden.proveedor, 'nombre', 'General'), 
            'usuario': getattr(it.orden.creada_por, 'username', 'Sistema'),
            'monto': it.total_costo, # Tu modelo usa total_costo
            'fecha': it.orden.fecha_creacion,
            'estado': it.orden.get_estado_display(), # Para mostrar "Recibida" bonito
            'id_orden': it.orden.id
        }
        for it in items[:2000]
    ]

    total_compras = items.aggregate(s=Coalesce(Sum('total_costo'), Decimal('0')))['s']
    
    return {
        'rows': rows,
        'total_compras': total_compras,
        'total_trans': len(rows),
        'filtros': {'desde': desde, 'hasta': hasta, 'dia': dia, 'q': q, 'proveedor': proveedor_id, 'estado': estado}
    }

# --- 5. VISTA REPORTE COMPRAS (WEB) ---
@login_required
def compras(request):
    data = _obtener_datos_compras(request)
    proveedores = list(Proveedor.objects.values('id', 'nombre').order_by('nombre'))
    
    # Pasamos las opciones de estado para un posible filtro futuro
    estados = OrdenCompra.Estado.choices

    context = {
        'rows': data['rows'],
        'total_compras': data['total_compras'],
        'total_trans': data['total_trans'],
        'proveedores': proveedores, 
        'estados': estados,
        'f_desde': data['filtros']['desde'],
        'f_hasta': data['filtros']['hasta'],
        'f_dia': data['filtros']['dia'],
        'f_q': data['filtros']['q'],
        'f_proveedor': data['filtros']['proveedor'],
        'f_estado': data['filtros']['estado'],
    }
    return render(request, 'reportes/compras.html', context)

# --- 6. VISTA EXPORTAR COMPRAS (EXCEL) ---
@login_required
def compras_export(request):
    data = _obtener_datos_compras(request)
    rows = data['rows']

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    filename = f"Compras_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Reporte de Compras"

    # Encabezados (Agregamos ID Orden y Estado)
    headers = ['ID Orden', 'Estado', 'SKU', 'Producto', 'Cantidad', 'Proveedor', 'Creada Por', 'Costo Total', 'Fecha']
    ws.append(headers)

    for cell in ws[1]:
        cell.font = openpyxl.styles.Font(bold=True)

    for row in rows:
        fecha_str = row['fecha'].strftime("%d/%m/%Y %H:%M") if row['fecha'] else ""
        ws.append([
            f"#{row['id_orden']}",
            row['estado'],
            row['sku'],
            row['producto'],
            row['cantidad'],
            row['proveedor'],
            row['usuario'],
            row['monto'],
            fecha_str
        ])

    ws.append([])
    ws.append(['', '', '', '', '', '', 'TOTAL COSTO:', data['total_compras'], f"{data['total_trans']} items"])

    wb.save(response)
    return response
