from django.shortcuts import render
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
import json
from .forms import ProveedorForm, OrdenCompraForm
from django.shortcuts import get_object_or_404, redirect
from django.db.models import Sum
from .models import AutorizacionCompra


def home(request):
    """Página principal del módulo Compras"""
    context = {
        'proveedores_total': Proveedor.objects.count(),
        'compras_pendientes': OrdenCompra.objects.filter(estado=OrdenCompra.Estado.BORRADOR).count(),
        'compras_ordenadas': OrdenCompra.objects.filter(estado=OrdenCompra.Estado.ORDENADA).count(),
    }
    return render(request, 'modulos/compras.html', context)


class ProveedorListView(LoginRequiredMixin, ListView):
    model = Proveedor
    template_name = 'modulos/compras_proveedores_list.html'
    context_object_name = 'proveedores'
    ordering = ['nombre']


class ProveedorCreateView(LoginRequiredMixin, CreateView):
    model = Proveedor
    form_class = ProveedorForm
    template_name = 'modulos/compras_proveedor_form.html'
    success_url = reverse_lazy('compras_proveedores')


class OrdenCompraListView(LoginRequiredMixin, ListView):
    model = OrdenCompra
    template_name = 'modulos/compras_ordenes_list.html'
    context_object_name = 'ordenes'
    ordering = ['-fecha_creacion']


class OrdenCompraCreateView(LoginRequiredMixin, CreateView):
    model = OrdenCompra
    form_class = OrdenCompraForm
    template_name = 'modulos/compras_orden_form.html'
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
    template_name = 'modulos/compras_orden_form.html'
    success_url = reverse_lazy('compras_ordenes')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        # Vista original sin captura por unidad (IMEI/Color)
        return ctx

    def form_valid(self, form):
        # Si se marca como recibida y aún no tenía fecha_recibida, registrarla
        from django.utils import timezone
        was_received = bool(self.object.fecha_recibida)
        new_estado = form.cleaned_data.get('estado')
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
    return render(request, 'modulos/compras_ordenes_tbody.html', {'ordenes': ordenes})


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
    """HTMX: Catálogo para compras filtrado por proveedor (si se indica)."""
    nombre = (request.GET.get('nombre') or '').strip()
    sku = (request.GET.get('sku') or '').strip()
    marca = (request.GET.get('marca') or '').strip()
    proveedor_id = (request.GET.get('proveedor') or '').strip()

    q = Q()
    if nombre:
        q |= Q(nombre__icontains=nombre)
    if sku:
        q |= Q(sku__icontains=sku)
    if marca:
        q |= Q(marca__icontains=marca)

    productos_qs = Producto.objects.filter(q) if (nombre or sku or marca) else Producto.objects.all()

    costos_map = {}
    if proveedor_id:
        pp_qs = ProductoProveedor.objects.filter(proveedor_id=proveedor_id, activo=True)
        prod_ids = list(pp_qs.values_list('producto_id', flat=True))
        productos_qs = productos_qs.filter(id__in=prod_ids)
        costos_map = {pp.producto_id: float(pp.precio_compra) for pp in pp_qs}

    productos = [
        {
            'id': p.id,
            'sku': p.sku,
            'nombre': p.nombre,
            # Mostrar stock disponible por artículos relacionados
            'stock': getattr(p, 'stock_disponible', 0),
            'costo': float(costos_map.get(p.id, getattr(p, 'costo_adquisicion', 0) or 0)),
        }
        for p in productos_qs.order_by('nombre')[:100]
    ]

    # Pasar proveedor_id para permitir mostrar acciones cuando no hay productos asociados
    ctx = {
        'productos': productos,
        'proveedor_id': proveedor_id,
    }
    return render(request, 'modulos/compras_productos_tbody.html', ctx)


@login_required
def facturar_compra(request, pk):
    """Registra el egreso en caja para una compra recibida, solo si hoy hay ingresos suficientes.
    No afecta caja durante la creación ni recepción: se difiere al momento de facturar.
    """
    oc = get_object_or_404(OrdenCompra, pk=pk)
    # Debe estar recibida y no facturada aún
    if oc.estado != OrdenCompra.Estado.RECIBIDA or oc.facturada_en_caja:
        return redirect('compras_ordenes')

    # Requiere sesión de caja activa
    try:
        from pos.views import _sesion_activa, _saldo_sesion
        from pos.models import MovimientoCaja, SolicitudTrasladoCaja
        from usuarios.models import PerfilUsuario
    except Exception:
        return redirect('compras_ordenes')

    sesion = _sesion_activa(request.user)
    if not sesion:
        return redirect('compras_ordenes')

    # Validación basada en saldo de la sesión/caja actual: monto inicial + ingresos - egresos
    disponible_sesion = _saldo_sesion(sesion)

    total_compra = float(oc.total or 0)
    disponible = float(disponible_sesion or 0)

    if total_compra <= disponible:
        # Registrar egreso y marcar facturada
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
        messages.success(request, f"Compra OC #{oc.id} facturada en caja.")
        return redirect('compras_ordenes')

    # Fondos insuficientes en la sesión: si el usuario es ADMIN, permitir y crear solicitud de capital automática
    try:
        perfil = PerfilUsuario.objects.get(usuario=request.user)
    except PerfilUsuario.DoesNotExist:
        perfil = None

    if perfil and perfil.rol == PerfilUsuario.Rol.ADMIN:
        # Registrar el egreso aunque no alcance el saldo de la sesión
        MovimientoCaja.objects.create(
            sesion_caja=sesion,
            usuario=request.user,
            tipo='egreso',
            concepto='compra',
            monto=oc.total,
            referencia_modelo='OrdenCompra',
            referencia_id=oc.id,
            notas='Egreso por compra facturada por administrador con déficit en caja.',
        )
        oc.facturada_en_caja = True
        oc.fecha_facturada = timezone.now()
        oc.save(update_fields=['facturada_en_caja', 'fecha_facturada'])

        deficit = round(total_compra - disponible, 2)
        if deficit > 0:
            SolicitudTrasladoCaja.objects.create(
                sesion_destino=sesion,
                solicitante=request.user,
                monto=deficit,
                notas=f"Auto-solicitud de capital por déficit al facturar OC #{oc.id}",
                estado='pendiente',
            )
            messages.info(request, f"Se generó automáticamente una solicitud de capital por C$ {deficit} para cubrir el déficit.")

        messages.success(request, f"Compra OC #{oc.id} facturada en caja del administrador.")
        return redirect('compras_ordenes')

    # Caso general (no admin): crear autorización
    AutorizacionCompra.objects.create(
        orden=oc,
        solicitada_por=request.user,
        notas='Autorización solicitada por fondos insuficientes en caja del vendedor.'
    )
    messages.warning(request, f"Fondos insuficientes en su caja. Se solicitó autorización para la OC #{oc.id}.")
    return redirect('compras_ordenes')


@login_required
def autorizaciones_pendientes(request):
    """Listado simple de autorizaciones de compra pendientes para aprobación del admin."""
    auths = AutorizacionCompra.objects.filter(estado=AutorizacionCompra.Estado.PENDIENTE).select_related('orden', 'solicitada_por').order_by('-fecha_solicitud')
    return render(request, 'modulos/compras_autorizaciones_list.html', {'autorizaciones': auths})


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
