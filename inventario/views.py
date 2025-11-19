import logging
from django.shortcuts import render
from django.utils import timezone
from django.urls import reverse_lazy
from django.views.generic import ListView, CreateView, UpdateView, DeleteView
from django.db.models import Q, Subquery, OuterRef
from django.db.models import Count, F
from .models import Producto, KardexMovimiento, Categoria, ProductoProveedor, ArticuloInventario
from .forms import ProductoForm, CategoriaForm
from django.forms import inlineformset_factory
from django.contrib import messages
from django.db import transaction
import random
import time
from decimal import Decimal

logger = logging.getLogger(__name__)


def home(request):
    """Página principal del módulo Inventario"""
    from .models import Categoria
    context = {
        'productos_total': Producto.objects.count(),
        'stock_bajo': Producto.objects.annotate(stock_disponible=Count('articulos', filter=Q(articulos__estado='disponible'))).filter(stock_disponible__lte=5).count(),
        'movimientos_recientes': KardexMovimiento.objects.select_related('producto')[:10],
        # Datos para la sección de productos en la misma página
        'productos': Producto.objects.select_related('categoria').order_by('nombre')[:50],
        'categorias': Categoria.objects.all(),
    }
    return render(request, 'modulos/inventario.html', context)


class ProductoListView(ListView):
    model = Producto
    template_name = 'modulos/inventario_productos_list.html'
    context_object_name = 'productos'
    paginate_by = 25

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        from .models import Categoria
        from compras.models import Proveedor
        ctx.update({
            'categorias': Categoria.objects.all(),
            'proveedores': Proveedor.objects.all(),
        })
        return ctx


class ProductoCreateView(CreateView):
    model = Producto
    form_class = ProductoForm
    template_name = 'modulos/inventario_producto_form.html'
    success_url = reverse_lazy('inventario_productos')

    @staticmethod
    def _generar_sku():
        """Genera un SKU único sin intervención del usuario."""
        base = time.strftime('%Y%m%d')
        for _ in range(5):
            suf = f"{random.randint(1000,9999)}"
            candidate = f"SKU-{base}-{suf}"
            if not Producto.objects.filter(sku=candidate).exists():
                return candidate
        # Fallback con timestamp
        candidate = f"SKU-{int(time.time())}-{random.randint(1000,9999)}"
        return candidate

    def get_formset_class(self):
        return inlineformset_factory(
            Producto,
            ProductoProveedor,
            fields=['proveedor', 'es_proveedor_principal', 'activo'],
            extra=1,
            can_delete=True
        )

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        from compras.models import Proveedor
        proveedores = list(Proveedor.objects.order_by('nombre').values('id', 'nombre'))
        ctx['proveedores'] = proveedores
        proveedor_id = (self.request.GET.get('proveedor') or '').strip()
        ctx['selected_proveedor_id'] = int(proveedor_id) if proveedor_id.isdigit() else None
        # Prefijar SKU autogenerado para evitar que el usuario lo escriba
        if 'form' in ctx and hasattr(ctx['form'], 'fields'):
            try:
                if not ctx['form'].initial.get('sku'):
                    ctx['form'].initial['sku'] = self._generar_sku()
                if not ctx['form'].initial.get('precio_venta_sugerido'):
                    pv = getattr(getattr(ctx.get('form'), 'instance', None), 'precio_venta_sugerido', 0) or 0
                    ctx['form'].initial['precio_venta_sugerido'] = pv
            except Exception as e:
                logger.exception("Error inicializando formulario de producto")
                pass
        # Choices para condición y valores iniciales de los campos adicionales
        ctx['condiciones_articulo'] = ArticuloInventario.Condicion.choices
        ctx['extra_defaults'] = {
            'precio_venta': getattr(getattr(ctx.get('form'), 'instance', None), 'precio_venta_sugerido', 0) or 0,
            'stock_inicial': 0,
            'condicion': ArticuloInventario.Condicion.NUEVO,
        }
        return ctx

    def get_success_url(self):
        # Permite volver a la pantalla previa, por ejemplo nueva orden de compra
        nxt = (self.request.GET.get('next') or '').strip()
        return nxt or super().get_success_url()

    def form_valid(self, form):
        with transaction.atomic():
            self.object = form.save()
            try:
                from .models import Producto as Pm
                if str(self.object.tipo) == str(Pm.Tipo.TELEFONO) and not self.object.usa_serial:
                    self.object.usa_serial = True
                    self.object.save(update_fields=['usa_serial'])
            except Exception as e:
                logger.exception("Error ajustando bandera usa_serial")
                pass
            proveedor_id = (self.request.POST.get('proveedor_principal') or '').strip()
            if not proveedor_id or not proveedor_id.isdigit():
                messages.error(self.request, 'Selecciona el proveedor principal del producto.')
                return self.render_to_response(self.get_context_data(form=form))
            from compras.models import Proveedor
            prov = Proveedor.objects.filter(pk=int(proveedor_id)).first()
            if not prov:
                messages.error(self.request, 'Proveedor inválido.')
                return self.render_to_response(self.get_context_data(form=form))
            ProductoProveedor.objects.create(
                producto=self.object,
                proveedor=prov,
                codigo_proveedor=self.object.sku,
                es_proveedor_principal=True,
                activo=True,
            )

            # Crear artículos iniciales según inputs extra del formulario (para replicar vista anterior)
            numero_serie = (self.request.POST.get('numero_serie') or '').strip()
            imei = (self.request.POST.get('imei') or '').strip()
            condicion = (self.request.POST.get('condicion') or ArticuloInventario.Condicion.NUEVO)
            try:
                costo_adq = Decimal((self.request.POST.get('costo_adquisicion') or '0').replace(',', '.'))
            except Exception:
                costo_adq = Decimal('0')
            try:
                precio_venta = Decimal((self.request.POST.get('precio_venta_sugerido') or '0').replace(',', '.'))
            except Exception:
                precio_venta = Decimal('0')
            try:
                stock_inicial = int((self.request.POST.get('stock_inicial') or '0'))
            except Exception:
                stock_inicial = 0

            # Actualizar precio sugerido si se indicó
            if precio_venta and precio_venta > 0 and self.object.precio_venta_sugerido != precio_venta:
                self.object.precio_venta_sugerido = precio_venta
                self.object.save(update_fields=['precio_venta_sugerido'])

            articulos = []
            if numero_serie or imei:
                if not self.object.usa_serial:
                    self.object.usa_serial = True
                    self.object.save(update_fields=['usa_serial'])
                articulos.append(ArticuloInventario(
                    producto=self.object,
                    imei_1=numero_serie or None,
                    imei_2=imei or None,
                    condicion=condicion or ArticuloInventario.Condicion.NUEVO,
                    costo_adquisicion=costo_adq or 0,
                ))
            elif stock_inicial and stock_inicial > 0:
                for _ in range(stock_inicial):
                    articulos.append(ArticuloInventario(
                        producto=self.object,
                        condicion=condicion or ArticuloInventario.Condicion.NUEVO,
                        costo_adquisicion=costo_adq or 0,
                    ))
            if articulos:
                ArticuloInventario.objects.bulk_create(articulos)
        return super().form_valid(form)


class ProductoUpdateView(UpdateView):
    model = Producto
    form_class = ProductoForm
    template_name = 'modulos/inventario_producto_form.html'
    success_url = reverse_lazy('inventario_productos')

    def get_formset_class(self):
        return inlineformset_factory(
            Producto,
            ProductoProveedor,
            fields=['proveedor', 'es_proveedor_principal', 'activo'],
            extra=1,
            can_delete=True
        )

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        from compras.models import Proveedor
        proveedores = list(Proveedor.objects.order_by('nombre').values('id', 'nombre'))
        ctx['proveedores'] = proveedores
        actual = ProductoProveedor.objects.filter(producto=self.object, es_proveedor_principal=True).first()
        ctx['selected_proveedor_id'] = getattr(actual, 'proveedor_id', None)
        return ctx

    def form_valid(self, form):
        with transaction.atomic():
            self.object = form.save()
            try:
                from .models import Producto as Pm
                if str(self.object.tipo) == str(Pm.Tipo.TELEFONO) and not self.object.usa_serial:
                    self.object.usa_serial = True
                    self.object.save(update_fields=['usa_serial'])
            except Exception:
                pass
            proveedor_id = (self.request.POST.get('proveedor_principal') or '').strip()
            from compras.models import Proveedor
            if proveedor_id and proveedor_id.isdigit():
                prov = Proveedor.objects.filter(pk=int(proveedor_id)).first()
                if prov:
                    asociaciones = list(ProductoProveedor.objects.filter(producto=self.object))
                    elegido = None
                    for pp in asociaciones:
                        if pp.proveedor_id == prov.id:
                            elegido = pp
                            break
                    if not elegido:
                        elegido = ProductoProveedor.objects.create(
                            producto=self.object,
                            proveedor=prov,
                            codigo_proveedor=self.object.sku,
                            activo=True,
                        )
                    for pp in ProductoProveedor.objects.filter(producto=self.object):
                        nuevo = (pp.pk == elegido.pk)
                        if pp.es_proveedor_principal != nuevo:
                            pp.es_proveedor_principal = nuevo
                            pp.save(update_fields=['es_proveedor_principal'])
        return super().form_valid(form)


class ProductoDeleteView(DeleteView):
    model = Producto
    template_name = 'modulos/confirm_delete.html'
    success_url = reverse_lazy('inventario_productos')


def _filtrar_productos(params):
    q = Q()
    if sku := params.get('sku'):
        q &= Q(sku__icontains=sku)
    if nombre := params.get('nombre'):
        q &= Q(nombre__icontains=nombre)
    if marca := params.get('marca'):
        q &= Q(marca__icontains=marca)
    if modelo := params.get('modelo'):
        q &= Q(modelo__icontains=modelo)
    # Revertido: sin búsqueda por IMEI/serie ni condición desde productos
    if categoria := params.get('categoria'):
        q &= Q(categoria_id=categoria)
    # Filtro por proveedor principal o asociado
    prov = (params.get('proveedor') or '').strip()
    if prov and str(prov).isdigit():
        q &= Q(productoproveedor__proveedor_id=int(prov))
    # Rango de precio sugerido
    try:
        precio_min = params.get('precio_min')
        if precio_min:
            q &= Q(precio_venta_sugerido__gte=float(precio_min))
    except ValueError:
        pass
    try:
        precio_max = params.get('precio_max')
        if precio_max:
            q &= Q(precio_venta_sugerido__lte=float(precio_max))
    except ValueError:
        pass
    qs = Producto.objects.filter(q)
    # Anotar stock disponible con alias original
    principal_nombre_sq = Subquery(
        ProductoProveedor.objects
        .filter(producto_id=OuterRef('pk'))
        .order_by('-es_proveedor_principal', 'id')
        .values('proveedor__nombre')[:1]
    )
    qs = qs.annotate(
        stock_disponible=Count('articulos', filter=Q(articulos__estado='disponible')),
        proveedor_principal_nombre=principal_nombre_sq,
    )
    # Sin filtros por IMEI/serie ni condición en esta vista
    # Filtros por stock mínimo/máximo (opcionales)
    try:
        stock_min = params.get('stock_min')
        if stock_min:
            qs = qs.filter(stock_disponible__gte=int(stock_min))
    except ValueError:
        pass
    try:
        stock_max = params.get('stock_max')
        if stock_max:
            qs = qs.filter(stock_disponible__lte=int(stock_max))
    except ValueError:
        pass
    return qs.select_related('categoria').order_by('nombre')


def buscar_productos(request):
    """HTMX: filtra productos y devuelve el tbody de la tabla."""
    productos = _filtrar_productos(request.GET)
    readonly_flag = (request.GET.get('readonly') or '').lower() in ('1', 'true', 'yes', 'on')
    if not (request.headers.get('HX-Request')):
        from django.shortcuts import redirect
        return redirect('inventario_productos')
    return render(request, 'modulos/inventario_productos_tbody.html', {
        'productos': productos,
        'readonly': readonly_flag,
    })


class CategoriaListView(ListView):
    model = Categoria
    template_name = 'modulos/inventario_categorias_list.html'
    context_object_name = 'categorias'


class CategoriaCreateView(CreateView):
    model = Categoria
    form_class = CategoriaForm
    template_name = 'modulos/inventario_categoria_form.html'
    success_url = reverse_lazy('inventario_categorias')


class CategoriaUpdateView(UpdateView):
    model = Categoria
    form_class = CategoriaForm
    template_name = 'modulos/inventario_categoria_form.html'
    success_url = reverse_lazy('inventario_categorias')


class CategoriaDeleteView(DeleteView):
    model = Categoria
    template_name = 'modulos/confirm_delete.html'
    success_url = reverse_lazy('inventario_categorias')


def kardex(request):
    """Listado de movimientos con filtros y cálculo de costo promedio ponderado (CPP).

    Agrega por fila: valor del movimiento (aplica CPP en salidas) y saldo
    con costo promedio actualizado. También construye un resumen de totales.
    """
    movimientos_qs = KardexMovimiento.objects.select_related('producto')
    producto_id = request.GET.get('producto')
    tipo = request.GET.get('tipo')
    fecha_desde = request.GET.get('desde')
    fecha_hasta = request.GET.get('hasta')

    if producto_id:
        movimientos_qs = movimientos_qs.filter(producto_id=producto_id)
    if tipo:
        movimientos_qs = movimientos_qs.filter(tipo=tipo)
    from django.utils.dateparse import parse_date
    if fecha_desde:
        fd = parse_date(fecha_desde)
        if fd:
            movimientos_qs = movimientos_qs.filter(fecha__date__gte=fd)
    if fecha_hasta:
        fh = parse_date(fecha_hasta)
        if fh:
            movimientos_qs = movimientos_qs.filter(fecha__date__lte=fh)
    movimientos_qs = movimientos_qs.order_by('fecha')

    # Saldo inicial (solo si se filtra por fecha 'desde') para CPP correcto
    saldo_inicial_cant = 0
    saldo_inicial_valor = 0.0
    from django.utils.dateparse import parse_date
    fd_inicial = parse_date(fecha_desde) if fecha_desde else None
    if producto_id and fd_inicial:
        base_qs = (
            KardexMovimiento.objects
            .filter(producto_id=producto_id, fecha__date__lt=fd_inicial)
            .order_by('fecha')
            .only('tipo', 'cantidad', 'costo_total')
        )
        for m in base_qs:
            if m.tipo in [KardexMovimiento.Tipo.ENTRADA_COMPRA, KardexMovimiento.Tipo.ENTRADA_DEVOLUCION]:
                signo = 1
            elif m.tipo in [KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION, KardexMovimiento.Tipo.SALIDA_MERMA]:
                signo = -1
            else:
                signo = 1 if (m.cantidad or 0) >= 0 else -1
            saldo_inicial_cant += signo * (m.cantidad or 0)
            saldo_inicial_valor += signo * float(m.costo_total or 0)

    # Totales para resumen
    tot_entradas_cant = 0
    tot_entradas_valor = 0.0
    tot_salidas_cant = 0
    tot_salidas_valor = 0.0

    # Recorrer movimientos calculando CPP y valores
    saldo_cant = saldo_inicial_cant
    saldo_valor = saldo_inicial_valor
    movimientos = []
    for m in movimientos_qs[:1000]:
        cantidad = int(m.cantidad or 0)
        costo_total = float(m.costo_total or 0)
        cpp_anterior = (saldo_valor / saldo_cant) if (saldo_cant or 0) > 0 else 0.0

        es_entrada = m.tipo in [
            KardexMovimiento.Tipo.ENTRADA_COMPRA,
            KardexMovimiento.Tipo.ENTRADA_DEVOLUCION,
        ] or (cantidad >= 0 and m.tipo == KardexMovimiento.Tipo.AJUSTE and costo_total >= 0)

        es_salida = m.tipo in [
            KardexMovimiento.Tipo.SALIDA_VENTA,
            KardexMovimiento.Tipo.SALIDA_REPARACION,
            KardexMovimiento.Tipo.SALIDA_MERMA,
        ] or (cantidad < 0 or (m.tipo == KardexMovimiento.Tipo.AJUSTE and costo_total < 0))

        valor_mov = 0.0
        row_class = ''
        if es_entrada:
            # Entradas suman cantidad y valor tal cual, CPP se recalcula
            saldo_cant = (saldo_cant or 0) + cantidad
            saldo_valor = (saldo_valor or 0.0) + costo_total
            valor_mov = costo_total
        elif es_salida:
            # Salidas valoradas al CPP anterior
            valor_mov = -1.0 * round(cpp_anterior * abs(cantidad), 2)
            saldo_cant = (saldo_cant or 0) - abs(cantidad)
            saldo_valor = (saldo_valor or 0.0) + valor_mov  # suma negativo
        else:
            # Caso fallback: aplica signo por cantidad
            signo = 1 if cantidad >= 0 else -1
            saldo_cant += cantidad
            saldo_valor += signo * abs(costo_total)
            valor_mov = signo * abs(costo_total)

        cpp_actual = (saldo_valor / saldo_cant) if (saldo_cant or 0) > 0 else 0.0

        # Datos de referencia: documento y responsable (proveedor o usuario)
        doc_ref = ''
        actor = ''
        try:
            if m.referencia_modelo == 'OrdenCompraItem' and m.referencia_id:
                from compras.models import OrdenCompraItem
                it = OrdenCompraItem.objects.select_related('orden', 'orden__proveedor', 'orden__creada_por').filter(pk=m.referencia_id).first()
                if it and it.orden:
                    doc_ref = f"OC #{it.orden_id}"
                    actor = str(getattr(it.orden, 'proveedor', '') or '')
            elif m.referencia_modelo == 'OrdenCompra' and m.referencia_id:
                from compras.models import OrdenCompra
                oc = OrdenCompra.objects.select_related('proveedor', 'creada_por').filter(pk=m.referencia_id).first()
                if oc:
                    doc_ref = f"OC #{oc.id}"
                    actor = str(getattr(oc, 'proveedor', '') or '')
            elif m.referencia_modelo == 'VentaItem' and m.referencia_id:
                from pos.models import VentaItem
                vi = VentaItem.objects.select_related('venta', 'venta__vendedor').filter(pk=m.referencia_id).first()
                if vi and vi.venta:
                    doc_ref = f"Venta #{vi.venta_id}"
                    vendedor = getattr(vi.venta, 'vendedor', None)
                    actor = getattr(vendedor, 'username', str(vendedor)) if vendedor else ''
            elif m.referencia_modelo == 'OrdenServicioItem' and m.referencia_id:
                from taller.models import OrdenServicioItem
                osi = OrdenServicioItem.objects.select_related('orden', 'orden__tecnico').filter(pk=m.referencia_id).first()
                if osi and osi.orden:
                    # usa folio si está disponible
                    folio = getattr(osi.orden, 'folio', None)
                    doc_ref = folio if folio else f"OT #{osi.orden_id}"
                    tecnico = getattr(osi.orden, 'tecnico', None)
                    actor = getattr(tecnico, 'username', str(tecnico)) if tecnico else ''
        except Exception:
            # Si falla la resolución de referencias, dejar vacío sin romper la vista
            pass

        # Acumular totales
        if es_entrada:
            tot_entradas_cant += cantidad
            tot_entradas_valor += costo_total
        elif es_salida:
            tot_salidas_cant += abs(cantidad)
            tot_salidas_valor += abs(valor_mov)

        movimientos.append({
            'mov': m,
            'valor_movimiento': valor_mov,
            'costo_promedio': cpp_actual,
            'saldo_cantidad': saldo_cant,
            'saldo_valor': saldo_valor,
            'row_class': row_class,
            'doc_ref': doc_ref,
            'actor': actor,
            'es_entrada': es_entrada,
            'es_salida': es_salida,
            'cpp_aplicado': cpp_anterior,
        })

    productos = Producto.objects.only('id', 'nombre').order_by('nombre')
    tipos = KardexMovimiento.Tipo.choices
    context = {
        'movimientos': movimientos,
        'productos': productos,
        'tipos': tipos,
        'saldo_inicial_cantidad': saldo_inicial_cant,
        'saldo_inicial_valor': saldo_inicial_valor,
        'cpp_inicial': round((saldo_inicial_valor / saldo_inicial_cant) if (saldo_inicial_cant or 0) > 0 else 0.0, 2),
        'resumen': {
            'entradas_cantidad': tot_entradas_cant,
            'entradas_valor': round(tot_entradas_valor, 2),
            'salidas_cantidad': tot_salidas_cant,
            'salidas_valor': round(tot_salidas_valor, 2),
            'saldo_final_cantidad': saldo_cant,
            'saldo_final_valor': round(saldo_valor, 2),
            'cpp_final': round((saldo_valor / saldo_cant) if (saldo_cant or 0) > 0 else 0.0, 2),
        },
    }
    return render(request, 'modulos/inventario_kardex_list.html', context)


def kardex_export(request):
    """Exporta el Kardex a CSV aplicando los mismos filtros y cálculo de CPP."""
    import csv
    from django.http import HttpResponse
    movimientos_qs = KardexMovimiento.objects.select_related('producto')
    producto_id = request.GET.get('producto')
    tipo = request.GET.get('tipo')
    fecha_desde = request.GET.get('desde')
    fecha_hasta = request.GET.get('hasta')

    from django.utils.dateparse import parse_date
    if producto_id:
        movimientos_qs = movimientos_qs.filter(producto_id=producto_id)
    if tipo:
        movimientos_qs = movimientos_qs.filter(tipo=tipo)
    if fecha_desde:
        fd = parse_date(fecha_desde)
        if fd:
            movimientos_qs = movimientos_qs.filter(fecha__date__gte=fd)
    if fecha_hasta:
        fh = parse_date(fecha_hasta)
        if fh:
            movimientos_qs = movimientos_qs.filter(fecha__date__lte=fh)
    movimientos_qs = movimientos_qs.order_by('fecha')

    # Calcular saldo inicial para CPP correcto
    saldo_cant = 0
    saldo_valor = 0.0
    if producto_id:
        base_qs = KardexMovimiento.objects.filter(producto_id=producto_id)
        fd = parse_date(fecha_desde) if fecha_desde else None
        if fd:
            base_qs = base_qs.filter(fecha__date__lt=fd)
        for m in base_qs.order_by('fecha').only('tipo', 'cantidad', 'costo_total'):
            if m.tipo in [KardexMovimiento.Tipo.ENTRADA_COMPRA, KardexMovimiento.Tipo.ENTRADA_DEVOLUCION]:
                saldo_cant += (m.cantidad or 0)
                saldo_valor += float(m.costo_total or 0)
            elif m.tipo in [KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION, KardexMovimiento.Tipo.SALIDA_MERMA]:
                saldo_cant -= (m.cantidad or 0)
                saldo_valor -= float(m.costo_total or 0)

    response = HttpResponse(content_type='text/csv')
    filename = 'kardex.csv' if not producto_id else f'kardex_producto_{producto_id}.csv'
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    writer = csv.writer(response)
    writer.writerow([
        'Fecha', 'Producto', 'Tipo', 'Documento', 'Responsable', 'Cantidad', 'Costo unitario', 'Costo total',
        'Valor movimiento', 'Costo promedio', 'Saldo cantidad', 'Saldo valor', 'Notas'
    ])

    for m in movimientos_qs[:5000]:
        cantidad = int(m.cantidad or 0)
        costo_total = float(m.costo_total or 0)
        cpp_anterior = (saldo_valor / saldo_cant) if (saldo_cant or 0) > 0 else 0.0
        if m.tipo in [KardexMovimiento.Tipo.ENTRADA_COMPRA, KardexMovimiento.Tipo.ENTRADA_DEVOLUCION]:
            saldo_cant += cantidad
            saldo_valor += costo_total
            valor_mov = costo_total
        elif m.tipo in [KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION, KardexMovimiento.Tipo.SALIDA_MERMA]:
            valor_mov = -1.0 * round(cpp_anterior * abs(cantidad), 2)
            saldo_cant -= abs(cantidad)
            saldo_valor += valor_mov
        else:
            signo = 1 if cantidad >= 0 else -1
            saldo_cant += cantidad
            saldo_valor += signo * abs(costo_total)
            valor_mov = signo * abs(costo_total)
        cpp_actual = (saldo_valor / saldo_cant) if (saldo_cant or 0) > 0 else 0.0

        # Resolver documento y responsable para exportación
        doc_ref = ''
        actor = ''
        try:
            if m.referencia_modelo == 'OrdenCompraItem' and m.referencia_id:
                from compras.models import OrdenCompraItem
                it = OrdenCompraItem.objects.select_related('orden', 'orden__proveedor').filter(pk=m.referencia_id).first()
                if it and it.orden:
                    doc_ref = f"OC #{it.orden_id}"
                    actor = str(getattr(it.orden, 'proveedor', '') or '')
            elif m.referencia_modelo == 'OrdenCompra' and m.referencia_id:
                from compras.models import OrdenCompra
                oc = OrdenCompra.objects.select_related('proveedor').filter(pk=m.referencia_id).first()
                if oc:
                    doc_ref = f"OC #{oc.id}"
                    actor = str(getattr(oc, 'proveedor', '') or '')
            elif m.referencia_modelo == 'VentaItem' and m.referencia_id:
                from pos.models import VentaItem
                vi = VentaItem.objects.select_related('venta', 'venta__vendedor').filter(pk=m.referencia_id).first()
                if vi and vi.venta:
                    doc_ref = f"Venta #{vi.venta_id}"
                    vendedor = getattr(vi.venta, 'vendedor', None)
                    actor = getattr(vendedor, 'username', str(vendedor)) if vendedor else ''
            elif m.referencia_modelo == 'OrdenServicioItem' and m.referencia_id:
                from taller.models import OrdenServicioItem
                osi = OrdenServicioItem.objects.select_related('orden', 'orden__tecnico').filter(pk=m.referencia_id).first()
                if osi and osi.orden:
                    folio = getattr(osi.orden, 'folio', None)
                    doc_ref = folio if folio else f"OT #{osi.orden_id}"
                    tecnico = getattr(osi.orden, 'tecnico', None)
                    actor = getattr(tecnico, 'username', str(tecnico)) if tecnico else ''
        except Exception:
            pass

        writer.writerow([
            m.fecha.strftime('%Y-%m-%d %H:%M'),
            m.producto.nombre,
            m.get_tipo_display(),
            doc_ref,
            actor,
            cantidad,
            float(m.costo_unitario or 0),
            costo_total,
            round(valor_mov, 2),
            round(cpp_actual, 2),
            saldo_cant,
            round(saldo_valor, 2),
            m.notas,
        ])

    return response
