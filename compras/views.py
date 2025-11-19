from django.shortcuts import render
import logging
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
import csv
from django.urls import reverse_lazy
from django.views.generic import ListView, CreateView, UpdateView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django.utils import timezone
from .models import OrdenCompra, Proveedor, OrdenCompraItem
from inventario.models import Producto, ProductoProveedor
from django.db.models import Q
from tienda_movil.utils import build_producto_query
import json
from .forms import ProveedorForm, OrdenCompraForm
from django.shortcuts import get_object_or_404, redirect
from django.db.models import Sum
from .models import AutorizacionCompra
from django.db.models import Q

COLORES_DEF = [
    'Negro', 'Azul', 'Rojo', 'Blanco', 'Gris', 'Verde', 'Morado', 'Dorado', 'Plateado'
]


def home(request):
    """Página principal del módulo Compras"""
    context = {
        'proveedores_total': Proveedor.objects.count(),
        'compras_pendientes': OrdenCompra.objects.filter(estado=OrdenCompra.Estado.BORRADOR).count(),
        'compras_ordenadas': OrdenCompra.objects.filter(estado=OrdenCompra.Estado.ORDENADA).count(),
    }
    return render(request, 'compras/home.html', context)


class ProveedorListView(LoginRequiredMixin, ListView):
    model = Proveedor
    template_name = 'compras/proveedores_list.html'
    context_object_name = 'proveedores'
    ordering = ['nombre']
    paginate_by = 25


class ProveedorCreateView(LoginRequiredMixin, CreateView):
    model = Proveedor
    form_class = ProveedorForm
    template_name = 'compras/proveedor_form.html'
    success_url = reverse_lazy('compras_proveedores')


class OrdenCompraListView(LoginRequiredMixin, ListView):
    model = OrdenCompra
    template_name = 'compras/ordenes_list.html'
    context_object_name = 'ordenes'
    ordering = ['-fecha_creacion']
    paginate_by = 25

    def get_queryset(self):
        return (
            super().get_queryset()
            .select_related('proveedor', 'creada_por')
        )


class OrdenCompraCreateView(LoginRequiredMixin, CreateView):
    model = OrdenCompra
    form_class = OrdenCompraForm
    template_name = 'compras/orden_form.html'
    success_url = reverse_lazy('compras_ordenes')

    def form_valid(self, form):
        form.instance.creada_por = self.request.user
        # Si se marca como recibida al crear, registrar fecha_recibida automáticamente
        from django.utils import timezone
        if form.cleaned_data.get('estado') == OrdenCompra.Estado.RECIBIDA and not form.instance.fecha_recibida:
            form.instance.fecha_recibida = timezone.now()
        response = super().form_valid(form)
        # Crear ítems desde JSON si llega en el POST
        items_json = self.request.POST.get('items_json')
        subtotal = 0
        if items_json:
            try:
                items = json.loads(items_json)
            except json.JSONDecodeError:
                items = []
            for it in items:
                try:
                    producto_id = int(it.get('producto_id'))
                    cantidad = int(it.get('cantidad', 1))
                    costo = float(it.get('costo', 0))
                except (TypeError, ValueError):
                    continue
                try:
                    producto = Producto.objects.get(pk=producto_id)
                except Producto.DoesNotExist:
                    continue
                total_costo = round(costo * cantidad, 2)
                OrdenCompraItem.objects.create(
                    orden=self.object,
                    producto=producto,
                    cantidad=cantidad,
                    costo_unitario=costo,
                    total_costo=total_costo,
                )
                subtotal += total_costo
        # Impuestos simples 18% IGV
        impuestos = round(subtotal * 0.18, 2)
        total = round(subtotal + impuestos, 2)
        OrdenCompra.objects.filter(pk=self.object.pk).update(
            subtotal=subtotal,
            impuestos=impuestos,
            total=total,
        )
        return response


class OrdenCompraUpdateView(LoginRequiredMixin, UpdateView):
    model = OrdenCompra
    form_class = OrdenCompraForm
    template_name = 'compras/orden_form.html'
    success_url = reverse_lazy('compras_ordenes')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        try:
            items_existentes = [
                {
                    'producto_id': it.producto_id,
                    'nombre': it.producto.nombre,
                    'cantidad': int(it.cantidad or 1),
                    'costo': float(it.costo_unitario or 0),
                }
                for it in self.object.items.select_related('producto').all()
            ]
        except Exception:
            items_existentes = []
        import json
        ctx['items_existentes_json'] = json.dumps(items_existentes)
        try:
            serial_count = sum(
                1 for it in self.object.items.select_related('producto').all()
                if getattr(it.producto, 'usa_serial', False)
            )
        except Exception:
            serial_count = 0
        ctx['serial_items_count'] = serial_count
        return ctx

    def form_valid(self, form):
        # Si se marca como recibida y aún no tenía fecha_recibida, registrarla
        from django.utils import timezone
        was_received = bool(self.object.fecha_recibida)
        new_estado = form.cleaned_data.get('estado')
        # Actualizar items si se envía items_json
        items_json = self.request.POST.get('items_json') or ''
        if items_json:
            try:
                items = json.loads(items_json)
            except json.JSONDecodeError:
                items = []
            try:
                self.object.items.all().delete()
            except Exception:
                pass
            subtotal = 0.0
            for it in items:
                try:
                    producto_id = int(it.get('producto_id'))
                    cantidad = int(it.get('cantidad', 1))
                    costo = float(it.get('costo', 0))
                except (TypeError, ValueError):
                    continue
                total_costo = round(costo * cantidad, 2)
                OrdenCompraItem.objects.create(
                    orden=self.object,
                    producto_id=producto_id,
                    cantidad=cantidad,
                    costo_unitario=costo,
                    total_costo=total_costo,
                )
                subtotal += total_costo
            impuestos = round(subtotal * 0.18, 2)
            total = round(subtotal + impuestos, 2)
            self.object.subtotal = subtotal
            self.object.impuestos = impuestos
            self.object.total = total
            self.object.save(update_fields=['subtotal', 'impuestos', 'total'])
        # No forzar redirección a captura por estado; se usa el modal manualmente
        if new_estado == OrdenCompra.Estado.RECIBIDA and not was_received:
            form.instance.fecha_recibida = timezone.now()
            response = super().form_valid(form)
            # Primera recepción: crear artículos de inventario y kardex por cada ítem (sin IMEI/Color)
            from inventario.models import KardexMovimiento, ArticuloInventario
            for it in self.object.items.all():
                for _ in range(it.cantidad):
                    ArticuloInventario.objects.create(
                        producto=it.producto,
                        costo_adquisicion=it.costo_unitario,
                        condicion=ArticuloInventario.Condicion.NUEVO,
                        orden_compra=self.object,
                    )
                KardexMovimiento.objects.create(
                    producto=it.producto,
                    tipo=KardexMovimiento.Tipo.ENTRADA_COMPRA,
                    cantidad=it.cantidad,
                    costo_unitario=it.costo_unitario,
                    costo_total=it.total_costo,
                    referencia_modelo='OrdenCompra',
                    referencia_id=self.object.id,
                    notas='Recepción de orden de compra',
                )
            return response
        # Otro caso: solo guardar cambios sin tocar kardex/stock
        return super().form_valid(form)


@login_required
def capturar_imei_compra(request, pk):
    oc = get_object_or_404(OrdenCompra.objects.select_related('proveedor'), pk=pk)
    items = list(oc.items.select_related('producto').all())
    # Filtrar solo productos que requieren serial; los demás se reciben automáticamente
    serial_items = [it for it in items if getattr(it.producto, 'usa_serial', False)]
    if request.method == 'POST':
        from inventario.models import ArticuloInventario, KardexMovimiento
        import re
        errores = []
        total_movs = []
        seen_imeis = set()
        for it in serial_items:
            cantidad = int(it.cantidad or 0)
            unidades = []
            for idx in range(1, cantidad + 1):
                i1 = (request.POST.get(f'imei_1_{it.id}_{idx}') or '').strip()
                i2 = (request.POST.get(f'imei_2_{it.id}_{idx}') or '').strip()
                color = (request.POST.get(f'color_{it.id}_{idx}') or '').strip()
                if not i1:
                    errores.append(f"Falta IMEI 1 para {it.producto.nombre} unidad #{idx}")
                if i1 and not re.fullmatch(r"\d{14,16}", i1):
                    errores.append(f"IMEI 1 inválido para {it.producto.nombre} unidad #{idx}")
                if i2 and not re.fullmatch(r"\d{14,16}", i2):
                    errores.append(f"IMEI 2 inválido para {it.producto.nombre} unidad #{idx}")
                for val in [i1, i2]:
                    if val:
                        key = f"{val}"
                        if key in seen_imeis:
                            errores.append(f"IMEI duplicado en captura: {val}")
                        else:
                            seen_imeis.add(key)
                        try:
                            from inventario.models import ArticuloInventario
                            if ArticuloInventario.objects.filter(Q(imei_1=val) | Q(imei_2=val)).exists():
                                errores.append(f"IMEI ya registrado en inventario: {val}")
                        except Exception:
                            pass
                unidades.append({'imei_1': i1 or None, 'imei_2': i2 or None, 'color': color or ''})
            if errores:
                messages.error(request, '\n'.join(errores))
                # reconstruir contexto
                serial_items_ctx = [{'item': sit, 'rango': list(range(1, int(sit.cantidad or 0) + 1))} for sit in serial_items]
                return render(request, 'compras/capturar_imei.html', {'orden': oc, 'serial_items': serial_items_ctx, 'colores_def': COLORES_DEF})
            condicion_sel = (request.POST.get(f'condicion_{it.id}') or '').strip()
            condicion_val = condicion_sel if condicion_sel in ['nuevo', 'usado'] else ArticuloInventario.Condicion.NUEVO
            for unidad in unidades:
                ArticuloInventario.objects.create(
                    producto=it.producto,
                    imei_1=unidad['imei_1'],
                    imei_2=unidad['imei_2'],
                    color=unidad['color'],
                    costo_adquisicion=it.costo_unitario,
                    condicion=condicion_val,
                    orden_compra=oc,
                )
            total_movs.append({'producto': it.producto, 'cantidad': cantidad, 'costo_unitario': float(it.costo_unitario), 'total_costo': float(it.total_costo)})
        # Para ítems no serializados, crear artículos sin IMEI
        condicion_no_serial = (request.POST.get('condicion_no_serial') or '').strip()
        condicion_no_serial_val = condicion_no_serial if condicion_no_serial in ['nuevo', 'usado'] else ArticuloInventario.Condicion.NUEVO
        for it in items:
            if getattr(it.producto, 'usa_serial', False):
                continue
            for _ in range(int(it.cantidad or 0)):
                ArticuloInventario.objects.create(
                    producto=it.producto,
                    costo_adquisicion=it.costo_unitario,
                    condicion=condicion_no_serial_val,
                    orden_compra=oc,
                )
            total_movs.append({'producto': it.producto, 'cantidad': int(it.cantidad or 0), 'costo_unitario': float(it.costo_unitario), 'total_costo': float(it.total_costo)})

        # Registrar kardex por cada ítem
        for mov in total_movs:
            ultimo = KardexMovimiento.objects.filter(producto=mov['producto']).order_by('-fecha', '-id').first()
            prev_saldo = int(getattr(ultimo, 'saldo_cantidad_resultante', 0) or 0)
            prev_cpp = float(getattr(ultimo, 'costo_promedio_resultante', 0) or 0)
            nuevo_saldo = prev_saldo + int(mov['cantidad'])
            try:
                nuevo_cpp = ((prev_cpp * prev_saldo) + (float(mov['costo_unitario']) * int(mov['cantidad']))) / max(nuevo_saldo, 1)
            except Exception:
                nuevo_cpp = float(mov['costo_unitario'])
            KardexMovimiento.objects.create(
                producto=mov['producto'],
                tipo=KardexMovimiento.Tipo.ENTRADA_COMPRA,
                cantidad=mov['cantidad'],
                costo_unitario=mov['costo_unitario'],
                costo_total=mov['total_costo'],
                referencia_modelo='OrdenCompra',
                referencia_id=oc.id,
                notas='Recepción de orden de compra (captura IMEI)',
                saldo_cantidad_resultante=nuevo_saldo,
                costo_promedio_resultante=nuevo_cpp,
            )
        # Marcar recibida
        oc.estado = OrdenCompra.Estado.RECIBIDA
        oc.fecha_recibida = timezone.now()
        oc.save(update_fields=['estado', 'fecha_recibida'])
        messages.success(request, f"OC #{oc.id} recibida y artículos serializados registrados.")
        return redirect('compras_ordenes')
    serial_items_ctx = [{'item': it, 'rango': list(range(1, int(it.cantidad or 0) + 1))} for it in serial_items]
    non_serial_count = sum(int(it.cantidad or 0) for it in items if not getattr(it.producto, 'usa_serial', False))
    return render(request, 'compras/capturar_imei.html', {'orden': oc, 'serial_items': serial_items_ctx, 'colores_def': COLORES_DEF, 'non_serial_count': non_serial_count})


def _filtrar_ordenes(request):
    """Utilidad: aplicar filtros comunes por estado y búsqueda."""
    q = (request.GET.get('q') or '').strip()
    estado = (request.GET.get('estado') or '').strip()
    origen = (request.GET.get('origen') or '').strip()
    qs = OrdenCompra.objects.all()
    if estado and estado != 'todos':
        qs = qs.filter(estado=estado)
    if origen == 'taller':
        qs = qs.filter(notas__icontains='Generada por motor Taller')
    if q:
        if q.isdigit():
            qs = qs.filter(id=int(q))
        else:
            qs = qs.filter(proveedor__nombre__icontains=q)
    return qs.select_related('proveedor', 'creada_por').order_by('-fecha_creacion')


def buscar_ordenes(request):
    """HTMX: devuelve el tbody filtrado de órdenes de compra."""
    ordenes = _filtrar_ordenes(request)[:100]
    return render(request, 'compras/ordenes_tbody.html', {'ordenes': ordenes})


def exportar_ordenes_csv(request):
    """Exporta órdenes de compra a CSV usando los mismos filtros."""
    ordenes = _filtrar_ordenes(request)
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="ordenes_compra.csv"'
    writer = csv.writer(response)
    writer.writerow(['ID', 'Fecha', 'Proveedor', 'Estado', 'Subtotal', 'Impuestos', 'Total', 'Creada por'])
    for o in ordenes:
        writer.writerow([
            o.id,
            o.fecha_creacion.strftime('%Y-%m-%d %H:%M'),
            str(o.proveedor),
            o.get_estado_display(),
            o.subtotal,
            o.impuestos,
            o.total,
            getattr(o.creada_por, 'username', ''),
        ])
    return response


def buscar_productos_compra(request):
    """Catálogo para compras filtrado por proveedor y criterios flexibles."""
    nombre = (request.GET.get('nombre') or '').strip()
    sku = (request.GET.get('sku') or '').strip()
    marca = (request.GET.get('marca') or '').strip()
    proveedor_id = (request.GET.get('proveedor') or '').strip()
    from django.db.models import Q, Count
    q = Q()
    if nombre:
        q |= Q(nombre__icontains=nombre)
    if sku:
        q |= Q(sku__icontains=sku)
    if marca:
        q |= Q(marca__icontains=marca)
    productos_qs = Producto.objects.filter(q) if (nombre or sku or marca) else Producto.objects.all()
    productos_qs = productos_qs.annotate(stock_disponible_count=Count('articulos', filter=Q(articulos__estado='disponible')))

    costos_map = {}
    asociados = set()
    if proveedor_id:
        pp_qs = ProductoProveedor.objects.filter(proveedor_id=proveedor_id, activo=True)
        asociados = set(pp_qs.values_list('producto_id', flat=True))
        costos_map = {pp.producto_id: float(pp.precio_compra) for pp in pp_qs}
        productos_qs = productos_qs.filter(id__in=asociados)

    productos = [
        {
            'id': p.id,
            'sku': p.sku,
            'nombre': p.nombre,
            'stock': int(getattr(p, 'stock_disponible_count', getattr(p, 'stock_disponible', 0)) or 0),
            'costo': float(costos_map.get(p.id, getattr(p, 'costo_adquisicion', 0) or 0)),
            'serial': bool(getattr(p, 'usa_serial', False)),
            'asociado': (p.id in asociados) if proveedor_id else True,
        }
        for p in productos_qs.order_by('nombre')[:100]
    ]

    # Pasar proveedor_id para permitir mostrar acciones cuando no hay productos asociados
    ctx = {
        'productos': productos,
        'proveedor_id': proveedor_id,
    }
    try:
        logger.info("compras.buscar_productos: proveedor=%s total=%d filtros sku='%s' nombre='%s' marca='%s'", proveedor_id, len(productos), sku, nombre, marca)
    except Exception:
        pass
    return render(request, 'compras/productos_tbody.html', ctx)


@login_required
def facturar_compra(request, pk):
    from .services import facturar_compra_en_caja
    estado, deficit = facturar_compra_en_caja(request, int(pk))
    if estado == 'facturada':
        if deficit and deficit > 0:
            messages.info(request, f"Se generó automáticamente una solicitud de capital por C$ {deficit} para cubrir el déficit.")
        messages.success(request, f"Compra OC #{pk} facturada en caja.")
    elif estado == 'autorizacion_creada':
        messages.warning(request, f"Fondos insuficientes en su caja. Se solicitó autorización para la OC #{pk}.")
    return redirect('compras_ordenes')


@login_required
def autorizaciones_pendientes(request):
    """Listado simple de autorizaciones de compra pendientes para aprobación del admin."""
    auths = AutorizacionCompra.objects.filter(estado=AutorizacionCompra.Estado.PENDIENTE).select_related('orden', 'solicitada_por').order_by('-fecha_solicitud')
    return render(request, 'compras/autorizaciones_list.html', {'autorizaciones': auths})


@login_required
def aprobar_autorizacion(request, pk):
    """Aprueba una autorización: egresa desde la caja del aprobador y marca la OC como facturada."""
    aut = get_object_or_404(AutorizacionCompra, pk=pk)
    if aut.estado != AutorizacionCompra.Estado.PENDIENTE:
        messages.info(request, "La autorización ya fue procesada.")
        return redirect('compras_autorizaciones')

    # Requiere sesión de caja del aprobador (admin)
    try:
        from pos.views import _sesion_activa
        from pos.models import MovimientoCaja
    except Exception:
        messages.error(request, "POS no disponible para registrar egreso.")
        return redirect('compras_autorizaciones')

    sesion = _sesion_activa(request.user)
    if not sesion:
        messages.error(request, "Abra su caja para aprobar y pagar la compra.")
        return redirect('compras_autorizaciones')

    oc = aut.orden
    # Registrar egreso en caja del aprobador
    MovimientoCaja.objects.create(
        sesion_caja=sesion,
        usuario=request.user,
        tipo='egreso',
        concepto='compra_autorizada',
        monto=oc.total,
        referencia_modelo='OrdenCompra',
        referencia_id=oc.id,
        notas='Egreso desde fondos generales por autorización.'
    )
    oc.facturada_en_caja = True
    oc.fecha_facturada = timezone.now()
    oc.save(update_fields=['facturada_en_caja', 'fecha_facturada'])

    aut.estado = AutorizacionCompra.Estado.APROBADA
    aut.aprobada_por = request.user
    aut.fecha_aprobacion = timezone.now()
    aut.sesion_caja_aprobada = sesion
    aut.save(update_fields=['estado', 'aprobada_por', 'fecha_aprobacion', 'sesion_caja_aprobada'])

    messages.success(request, f"Autorización #{aut.id} aprobada y OC #{oc.id} pagada desde fondos generales.")
    return redirect('compras_autorizaciones')
@login_required
def capturar_imei_modal(request, pk):
    oc = get_object_or_404(OrdenCompra.objects.select_related('proveedor'), pk=pk)
    items = list(oc.items.select_related('producto').all())
    serial_items = [it for it in items if getattr(it.producto, 'usa_serial', False)]
    serial_items_ctx = [{'item': it, 'rango': list(range(1, int(it.cantidad or 0) + 1))} for it in serial_items]
    non_serial_count = sum(int(it.cantidad or 0) for it in items if not getattr(it.producto, 'usa_serial', False))
    return render(request, 'compras/capturar_imei_modal.html', {'orden': oc, 'serial_items': serial_items_ctx, 'colores_def': COLORES_DEF, 'non_serial_count': non_serial_count})
logger = logging.getLogger(__name__)
