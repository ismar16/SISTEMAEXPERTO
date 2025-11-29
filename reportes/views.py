import openpyxl
from datetime import datetime, time, timedelta
from decimal import Decimal
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.shortcuts import render
from django.db.models import Sum, Q
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.utils import timezone
from pos.models import Venta, VentaItem
from compras.models import OrdenCompra, OrdenCompraItem, Proveedor

@login_required
def home(request):
    return render(request, 'reportes/home.html', {})

# --- 1. FUNCIÓN AUXILIAR (Lógica de filtros) ---
def _obtener_datos_ventas(request):
    """Procesa los filtros y devuelve los datos crudos."""
    desde = request.GET.get('desde')
    hasta = request.GET.get('hasta')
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
    desde = request.GET.get('desde')
    hasta = request.GET.get('hasta')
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