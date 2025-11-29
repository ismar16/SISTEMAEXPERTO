import logging
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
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


@login_required
def home(request):
    """Página principal del módulo Inventario"""
    from .models import Categoria
    from predicciones.models import RiesgoStockout, RecomendacionCompra
    # Subqueries para proveedor principal y costo promedio actual
    principal_nombre_sq = Subquery(
        ProductoProveedor.objects
        .filter(producto_id=OuterRef('pk'))
        .order_by('-es_proveedor_principal', 'id')
        .values('proveedor__nombre')[:1]
    )
    principal_costo_sq = Subquery(
        ProductoProveedor.objects
        .filter(producto_id=OuterRef('pk'))
        .order_by('-es_proveedor_principal', 'id')
        .values('precio_compra')[:1]
    )
    ultimo_cpp_sq = Subquery(
        KardexMovimiento.objects
        .filter(producto_id=OuterRef('pk'))
        .order_by('-fecha', '-id')
        .values('costo_promedio_resultante')[:1]
    )

    productos_qs = (
        Producto.objects.select_related('categoria')
        .annotate(
            stock_disponible_count=Count('articulos', filter=Q(articulos__estado='disponible')),
            proveedor_principal_nombre=principal_nombre_sq,
            costo_compra_principal=principal_costo_sq,
            costo_promedio_actual=ultimo_cpp_sq,
        )
        .order_by('nombre')[:50]
    )

    context = {
        'productos_total': Producto.objects.count(),
        'stock_bajo': Producto.objects.annotate(stock_disponible=Count('articulos', filter=Q(articulos__estado='disponible'))).filter(stock_disponible__lte=5).count(),
        'movimientos_recientes': KardexMovimiento.objects.select_related('producto')[:10],
        'productos': productos_qs,
        'categorias': Categoria.objects.all(),
    }
    try:
        riesgos = (
            RiesgoStockout.objects
            .select_related('producto')
            .filter(horizonte_dias__in=[7, 30])
            .order_by('-prob_riesgo')[:10]
        )
        context['riesgo_stockout_top'] = [
            {
                'producto_id': r.producto_id,
                'nombre': getattr(r.producto, 'nombre', ''),
                'prob_riesgo': float(getattr(r, 'prob_riesgo', 0) or 0),
                'punto_reorden': int(getattr(r, 'punto_reorden', 0) or 0),
                'horizonte': int(getattr(r, 'horizonte_dias', 0) or 0),
            }
            for r in riesgos
        ]
    except Exception:
        context['riesgo_stockout_top'] = []
    try:
        recom = (
            RecomendacionCompra.objects
            .select_related('producto')
            .filter(horizonte__in=['semana', 'mes'])
            .order_by('-cantidad_sugerida')[:10]
        )
        context['reorden_sugerencias'] = [
            {
                'producto_id': rc.producto_id,
                'nombre': getattr(rc.producto, 'nombre', ''),
                'cantidad': int(getattr(rc, 'cantidad_sugerida', 0) or 0),
                'horizonte': getattr(rc, 'horizonte', ''),
            }
            for rc in recom
        ]
    except Exception:
        context['reorden_sugerencias'] = []
    return render(request, 'inventario/home.html', context)


class ProductoListView(ListView):
    model = Producto
    template_name = 'inventario/productos_list.html'
    context_object_name = 'productos'
    paginate_by = 25

    def get_paginate_by(self, queryset):
        try:
            size = int(self.request.GET.get('page_size', 25))
        except Exception:
            size = 25
        return size if size in (10, 25, 50) else 25

    def get_queryset(self):
        return _filtrar_productos(self.request.GET)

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
    template_name = 'inventario/producto_form.html'
    success_url = reverse_lazy('inventario_productos')

    @staticmethod
    def _generar_codigo():
        """Genera un código de 4 dígitos único, secuencial empezando en 0001."""
        try:
            existentes = Producto.objects.values_list('sku', flat=True)
        except Exception:
            existentes = []
        max_code = 0
        for s in existentes:
            sstr = str(s or '').strip()
            if len(sstr) == 4 and sstr.isdigit():
                try:
                    max_code = max(max_code, int(sstr))
                except Exception:
                    pass
        inicio = (max_code + 1) if max_code >= 0 else 1
        for n in range(inicio, 10000):
            candidate = f"{n:04d}"
            if not Producto.objects.filter(sku=candidate).exists():
                return candidate
        for n in range(1, 10000):
            candidate = f"{n:04d}"
            if not Producto.objects.filter(sku=candidate).exists():
                return candidate
        return f"{int(time.time()) % 10000:04d}"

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
                    ctx['form'].initial['sku'] = self._generar_codigo()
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
            form.instance.sku = self._generar_codigo()
            self.object = form.save()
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
    template_name = 'inventario/producto_form.html'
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
    template_name = 'common/confirm_delete.html'
    success_url = reverse_lazy('inventario_productos')


def _filtrar_productos(params):
    q = Q()
    texto = (params.get('q') or '').strip()
    if texto:
        q &= (
            Q(sku__icontains=texto) |
            Q(nombre__icontains=texto) |
            Q(marca__icontains=texto) |
            Q(modelo__icontains=texto)
        )

    qs = Producto.objects.filter(q)

    principal_nombre_sq = Subquery(
        ProductoProveedor.objects
        .filter(producto_id=OuterRef('pk'))
        .order_by('-es_proveedor_principal', 'id')
        .values('proveedor__nombre')[:1]
    )
    principal_costo_sq = Subquery(
        ProductoProveedor.objects
        .filter(producto_id=OuterRef('pk'))
        .order_by('-es_proveedor_principal', 'id')
        .values('precio_compra')[:1]
    )
    ultimo_cpp_sq = Subquery(
        KardexMovimiento.objects
        .filter(producto_id=OuterRef('pk'))
        .order_by('-fecha', '-id')
        .values('costo_promedio_resultante')[:1]
    )

    qs = qs.annotate(
        stock_disponible_count=Count('articulos', filter=Q(articulos__estado='disponible')),
        proveedor_principal_nombre=principal_nombre_sq,
        costo_compra_principal=principal_costo_sq,
        costo_promedio_actual=ultimo_cpp_sq,
    )

    return qs.select_related('categoria').order_by('nombre')


def buscar_productos(request):
    """HTMX: filtra productos y devuelve el tbody de la tabla."""
    # Si no está autenticado, devolver tbody vacío para evitar errores en HTMX
    if not getattr(request, 'user', None) or not request.user.is_authenticated:
        readonly_flag = True
        if not (request.headers.get('HX-Request')):
            from django.shortcuts import redirect
            return redirect('inventario_productos')
        return render(request, 'inventario/productos_tbody.html', {
            'productos': [],
            'readonly': readonly_flag,
        })
    productos = _filtrar_productos(request.GET)
    readonly_flag = (request.GET.get('readonly') or '').lower() in ('1', 'true', 'yes', 'on')
    if not (request.headers.get('HX-Request')):
        from django.shortcuts import redirect
        return redirect('inventario_productos')
    return render(request, 'inventario/productos_tbody.html', {
        'productos': productos,
        'readonly': readonly_flag,
    })

@login_required
def producto_detalle(request, pk: int):
    producto = Producto.objects.select_related('categoria').filter(pk=pk).first()
    if not producto:
        from django.shortcuts import redirect
        messages.error(request, 'Producto no encontrado')
        return redirect('inventario_productos')
    articulos = ArticuloInventario.objects.filter(producto_id=pk).order_by('-estado', 'color', 'imei_1')[:500]
    # Resumen por color y estado
    resumen_color = (
        ArticuloInventario.objects
        .filter(producto_id=pk)
        .values('color')
        .annotate(total=Count('id'), disponibles=Count('id', filter=Q(estado=ArticuloInventario.Estado.DISPONIBLE)))
        .order_by('color')
    )
    return render(request, 'inventario/producto_detalle.html', {
        'producto': producto,
        'articulos': articulos,
        'resumen_color': resumen_color,
    })


class CategoriaListView(ListView):
    model = Categoria
    template_name = 'inventario/categorias_list.html'
    context_object_name = 'categorias'

    def get_paginate_by(self, queryset):
        try:
            size = int(self.request.GET.get('page_size', 25))
        except Exception:
            size = 25
        return size if size in (10, 25, 50) else 25


class CategoriaCreateView(CreateView):
    model = Categoria
    form_class = CategoriaForm
    template_name = 'inventario/categoria_form.html'
    success_url = reverse_lazy('inventario_categorias')


class CategoriaUpdateView(UpdateView):
    model = Categoria
    form_class = CategoriaForm
    template_name = 'inventario/categoria_form.html'
    success_url = reverse_lazy('inventario_categorias')


class CategoriaDeleteView(DeleteView):
    model = Categoria
    template_name = 'common/confirm_delete.html'
    success_url = reverse_lazy('inventario_categorias')


@login_required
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

    # Totales para resumen usando campos desnormalizados
    tot_entradas_cant = 0
    tot_entradas_valor = 0.0
    tot_salidas_cant = 0
    tot_salidas_valor = 0.0

    # Recorrer movimientos usando saldo/cpp almacenados
    saldo_cant = saldo_inicial_cant
    saldo_valor = saldo_inicial_valor
    movimientos = []
    prev_cpp = (saldo_valor / saldo_cant) if (saldo_cant or 0) > 0 else 0.0
    for m in movimientos_qs[:1000]:
        cantidad = int(m.cantidad or 0)
        costo_total = float(m.costo_total or 0)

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
            valor_mov = costo_total
            tot_entradas_cant += cantidad
            tot_entradas_valor += costo_total
        elif es_salida:
            valor_mov = -1.0 * round(prev_cpp * abs(cantidad), 2)
            tot_salidas_cant += abs(cantidad)
            tot_salidas_valor += abs(valor_mov)
        else:
            signo = 1 if cantidad >= 0 else -1
            valor_mov = signo * abs(costo_total)

        stored_saldo = int(getattr(m, 'saldo_cantidad_resultante', 0) or 0)
        stored_cpp = float(getattr(m, 'costo_promedio_resultante', 0) or 0)
        if (stored_saldo == 0 and stored_cpp == 0):
            if es_entrada:
                nuevo_saldo = saldo_cant + abs(cantidad)
                try:
                    nuevo_cpp = ((prev_cpp * saldo_cant) + costo_total) / max(nuevo_saldo, 1)
                except Exception:
                    nuevo_cpp = prev_cpp
                saldo_cant = nuevo_saldo
                cpp_actual = float(nuevo_cpp)
            elif es_salida:
                nuevo_saldo = max(saldo_cant - abs(cantidad), 0)
                saldo_cant = nuevo_saldo
                cpp_actual = float(prev_cpp)
            else:
                saldo_cant = stored_saldo
                cpp_actual = stored_cpp
        else:
            saldo_cant = stored_saldo
            cpp_actual = stored_cpp
        saldo_valor = round(saldo_cant * cpp_actual, 2)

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
            'cpp_aplicado': prev_cpp,
        })
        prev_cpp = cpp_actual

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
            'cpp_final': round(prev_cpp, 2),
        },
    }
    return render(request, 'inventario/kardex_list.html', context)


@login_required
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

    saldo_inicial_cant = 0
    saldo_inicial_valor = 0.0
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

    prev_cpp = (saldo_inicial_valor / saldo_inicial_cant) if (saldo_inicial_cant or 0) > 0 else 0.0
    saldo_cant = saldo_inicial_cant
    saldo_valor = saldo_inicial_valor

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
        if m.tipo in [KardexMovimiento.Tipo.ENTRADA_COMPRA, KardexMovimiento.Tipo.ENTRADA_DEVOLUCION]:
            valor_mov = costo_total
        elif m.tipo in [KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION, KardexMovimiento.Tipo.SALIDA_MERMA]:
            valor_mov = -1.0 * round(prev_cpp * abs(cantidad), 2)
        else:
            signo = 1 if cantidad >= 0 else -1
            valor_mov = signo * abs(costo_total)
        stored_saldo = int(getattr(m, 'saldo_cantidad_resultante', 0) or 0)
        stored_cpp = float(getattr(m, 'costo_promedio_resultante', 0) or 0)
        if (stored_saldo == 0 and stored_cpp == 0):
            if m.tipo in [KardexMovimiento.Tipo.ENTRADA_COMPRA, KardexMovimiento.Tipo.ENTRADA_DEVOLUCION] or (cantidad >= 0 and m.tipo == KardexMovimiento.Tipo.AJUSTE and costo_total >= 0):
                nuevo_saldo = saldo_cant + abs(cantidad)
                try:
                    nuevo_cpp = ((prev_cpp * saldo_cant) + costo_total) / max(nuevo_saldo, 1)
                except Exception:
                    nuevo_cpp = prev_cpp
                saldo_cant = nuevo_saldo
                cpp_actual = float(nuevo_cpp)
            elif m.tipo in [KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION, KardexMovimiento.Tipo.SALIDA_MERMA] or (cantidad < 0 or (m.tipo == KardexMovimiento.Tipo.AJUSTE and costo_total < 0)):
                nuevo_saldo = max(saldo_cant - abs(cantidad), 0)
                saldo_cant = nuevo_saldo
                cpp_actual = float(prev_cpp)
            else:
                saldo_cant = stored_saldo
                cpp_actual = stored_cpp
        else:
            saldo_cant = stored_saldo
            cpp_actual = stored_cpp
        saldo_valor = round(saldo_cant * cpp_actual, 2)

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
        prev_cpp = cpp_actual

    return response

@login_required
def kardex_normalizar(request):
    producto_id = request.GET.get('producto')
    fecha_desde = request.GET.get('desde')
    fecha_hasta = request.GET.get('hasta')
    from django.utils.dateparse import parse_date
    movimientos_qs = KardexMovimiento.objects.select_related('producto')
    if producto_id:
        movimientos_qs = movimientos_qs.filter(producto_id=producto_id)
    if fecha_desde:
        fd = parse_date(fecha_desde)
        if fd:
            movimientos_qs = movimientos_qs.filter(fecha__date__gte=fd)
    if fecha_hasta:
        fh = parse_date(fecha_hasta)
        if fh:
            movimientos_qs = movimientos_qs.filter(fecha__date__lte=fh)
    movimientos_qs = movimientos_qs.order_by('producto_id', 'fecha', 'id')

    cambios = []
    saldo_por_producto = {}
    cpp_por_producto = {}
    with transaction.atomic():
        for m in movimientos_qs.iterator():
            pid = m.producto_id
            saldo_cant = int(saldo_por_producto.get(pid, 0) or 0)
            prev_cpp = float(cpp_por_producto.get(pid, 0.0) or 0.0)
            cantidad = int(m.cantidad or 0)
            costo_total = float(m.costo_total or 0)

            es_entrada = m.tipo in [
                KardexMovimiento.Tipo.ENTRADA_COMPRA,
                KardexMovimiento.Tipo.ENTRADA_DEVOLUCION,
            ] or (cantidad >= 0 and m.tipo == KardexMovimiento.Tipo.AJUSTE and costo_total >= 0)

            es_salida = m.tipo in [
                KardexMovimiento.Tipo.SALIDA_VENTA,
                KardexMovimiento.Tipo.SALIDA_REPARACION,
                KardexMovimiento.Tipo.SALIDA_MERMA,
            ] or (cantidad < 0 or (m.tipo == KardexMovimiento.Tipo.AJUSTE and costo_total < 0))

            if es_entrada:
                nuevo_saldo = saldo_cant + abs(cantidad)
                try:
                    nuevo_cpp = ((prev_cpp * saldo_cant) + costo_total) / max(nuevo_saldo, 1)
                except Exception:
                    nuevo_cpp = prev_cpp
                saldo_cant = nuevo_saldo
                cpp_actual = float(nuevo_cpp)
            elif es_salida:
                nuevo_saldo = max(saldo_cant - abs(cantidad), 0)
                saldo_cant = nuevo_saldo
                cpp_actual = float(prev_cpp)
            else:
                signo = 1 if cantidad >= 0 else -1
                nuevo_saldo = max(saldo_cant + signo * abs(cantidad), 0)
                saldo_cant = nuevo_saldo
                cpp_actual = float(prev_cpp)

            if (int(getattr(m, 'saldo_cantidad_resultante', 0) or 0) != saldo_cant) or (float(getattr(m, 'costo_promedio_resultante', 0) or 0) != cpp_actual):
                m.saldo_cantidad_resultante = saldo_cant
                m.costo_promedio_resultante = cpp_actual
                cambios.append(m)

            saldo_por_producto[pid] = saldo_cant
            cpp_por_producto[pid] = cpp_actual

        if cambios:
            KardexMovimiento.objects.bulk_update(cambios, ['saldo_cantidad_resultante', 'costo_promedio_resultante'], batch_size=1000)

    messages.success(request, f"Normalización aplicada a {len(cambios)} movimientos")
    return redirect('inventario_kardex')
