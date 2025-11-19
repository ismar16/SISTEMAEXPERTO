from typing import Any
from django.shortcuts import render
from django.shortcuts import redirect, get_object_or_404
from django.contrib import messages
from django.utils import timezone
from django.urls import reverse_lazy
from django.views.generic import ListView, CreateView, UpdateView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from .models import OrdenServicio, EstadoReparacion, OrdenServicioItem, Servicio, OrdenServicioServicio
from usuarios.models import PerfilUsuario
from .forms import OrdenServicioForm, ServicioForm
from inventario.models import Producto, Categoria
from crm.models import Cliente
from tienda_movil.utils import build_producto_query
import json
from decimal import Decimal, InvalidOperation


def home(request):
    """Página principal del módulo Taller"""
    # Limitar métricas y listado a órdenes del técnico si aplica
    try:
        perfil = PerfilUsuario.objects.get(usuario=request.user)
        is_tecnico = (perfil.rol == PerfilUsuario.Rol.TECNICO)
    except PerfilUsuario.DoesNotExist:
        is_tecnico = False

    base_qs = OrdenServicio.objects.all()
    if is_tecnico:
        base_qs = base_qs.filter(tecnico=request.user)

    total = base_qs.count()
    activas = base_qs.exclude(estado=OrdenServicio.Estado.ENTREGADO).count()
    hoy = base_qs.filter(fecha_ingreso__date=timezone.now().date()).count()
    estados_definidos = EstadoReparacion.objects.count()

    # Conteos por estado
    status_counts = {}
    for key, _label in OrdenServicio.Estado.choices:
        status_counts[key] = base_qs.filter(estado=key).count()

    # Filtro por estado ("todas" por defecto)
    estado = (request.GET.get('estado') or 'todas').strip()
    valid_status = {k: v for k, v in OrdenServicio.Estado.choices}
    qs = base_qs
    if estado in valid_status:
        qs = qs.filter(estado=estado)

    ordenes = qs.select_related('cliente', 'tecnico').order_by('-fecha_ingreso')
    status_list = [
        {
            'key': k,
            'label': v,
            'count': status_counts.get(k, 0),
            'active': (estado == k),
        }
        for k, v in OrdenServicio.Estado.choices
    ]

    context = {
        'ordenes_total': total,
        'ordenes_activas': activas,
        'ordenes_hoy': hoy,
        'estados_definidos': estados_definidos,
        'status_counts': status_counts,
        'ordenes': ordenes,
        'estado_actual': estado,
        'status_list': status_list,
    }
    return render(request, 'taller/home.html', context)


class OrdenServicioListView(LoginRequiredMixin, ListView):
    model = OrdenServicio
    template_name = 'taller/ordenes_list.html'
    context_object_name = 'ordenes'
    ordering = ['-fecha_ingreso']
    paginate_by = 25

    def get_queryset(self):
        qs = super().get_queryset().select_related('cliente', 'tecnico')
        # Si el usuario es técnico, mostrar solo sus órdenes
        try:
            perfil = PerfilUsuario.objects.get(usuario=self.request.user)
            if perfil.rol == PerfilUsuario.Rol.TECNICO:
                qs = qs.filter(tecnico=self.request.user)
        except PerfilUsuario.DoesNotExist:
            pass
        return qs


class OrdenServicioCreateView(LoginRequiredMixin, CreateView):
    model = OrdenServicio
    form_class = OrdenServicioForm
    template_name = 'taller/orden_form.html'
    success_url = reverse_lazy('taller_ordenes')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        # Datos iniciales del catálogo: usar campos válidos y stock disponible
        from django.db.models import Count, Q as Qm
        productos_qs = (
            Producto.objects
            .annotate(stock_disp=Count('articulos', filter=Qm(articulos__estado='disponible')))
            .order_by('nombre')[:200]
        )
        productos = [
            {
                'id': p.id,
                'sku': p.sku,
                'nombre': p.nombre,
                'costo_adquisicion': float(getattr(p, 'costo_adquisicion', 0) or 0),
                'stock': getattr(p, 'stock_disp', 0),
            }
            for p in productos_qs
        ]
        from django.core.cache import cache
        clientes = cache.get_or_set('taller_clientes_catalogo', list[Any](Cliente.objects.values('id', 'nombre', 'telefono', 'email')), 300)
        servicios = cache.get_or_set('taller_servicios_catalogo', list(Servicio.objects.filter(activo=True).values('id', 'nombre', 'precio')), 300)
        categorias = cache.get_or_set('taller_categorias_catalogo', list(Categoria.objects.values('id', 'nombre')), 300)
        rep_cat = Categoria.objects.filter(nombre__iexact='Repuestos').first() or Categoria.objects.filter(nombre__icontains='repuesto').first()
        ctx.update({'productos': productos, 'clientes': clientes, 'servicios': servicios, 'categorias': categorias, 'rep_cat_id': getattr(rep_cat, 'id', None)})
        return ctx

    def form_valid(self, form):
        response = super().form_valid(form)
        items_json = self.request.POST.get('items_json') or '[]'
        servicios_json = self.request.POST.get('servicios_json') or '[]'
        try:
            items = json.loads(items_json)
        except json.JSONDecodeError:
            items = []
        try:
            servicios = json.loads(servicios_json)
        except json.JSONDecodeError:
            servicios = []
        for it in items:
            try:
                producto_id = int(it.get('producto_id'))
                cantidad = int(it.get('cantidad', 1))
                # Acepta claves alternativas y asegura Decimal
                costo_raw = it.get('costo', it.get('costo_unitario', it.get('precio', 0)))
                costo = Decimal(str(costo_raw or 0))
            except (TypeError, ValueError, InvalidOperation):
                continue
            total = (costo * Decimal(cantidad))
            OrdenServicioItem.objects.create(
                orden=self.object,
                producto_id=producto_id,
                cantidad=cantidad,
                costo_unitario=costo,
                total_costo=total,
            )
        for sv in servicios:
            try:
                servicio_id = int(sv.get('servicio_id'))
                cantidad = int(sv.get('cantidad', 1))
                # Acepta claves alternativas y asegura Decimal
                precio_raw = sv.get('precio', sv.get('precio_unitario', 0))
                precio = Decimal(str(precio_raw or 0))
            except (TypeError, ValueError, InvalidOperation):
                continue
            total = (precio * Decimal(cantidad))
            OrdenServicioServicio.objects.create(
                orden=self.object,
                servicio_id=servicio_id,
                cantidad=cantidad,
                precio_unitario=precio,
                total_precio=total,
            )
        return response


class OrdenServicioUpdateView(LoginRequiredMixin, UpdateView):
    model = OrdenServicio
    form_class = OrdenServicioForm
    template_name = 'taller/orden_form.html'
    success_url = reverse_lazy('taller_ordenes')

    def _is_editor(self, user):
        try:
            from usuarios.models import PerfilUsuario
            perfil = PerfilUsuario.objects.get(usuario=user)
            return perfil.activo and perfil.rol in (PerfilUsuario.Rol.TECNICO, PerfilUsuario.Rol.ADMIN)
        except Exception:
            return False

    def _is_locked(self, obj):
        return obj.estado in (OrdenServicio.Estado.LISTO_PAGO, OrdenServicio.Estado.ENTREGADO)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        from django.db.models import Count, Q as Qm
        productos_qs = (
            Producto.objects
            .annotate(stock_disp=Count('articulos', filter=Qm(articulos__estado='disponible')))
            .order_by('nombre')[:200]
        )
        productos = [
            {
                'id': p.id,
                'sku': p.sku,
                'nombre': p.nombre,
                'costo_adquisicion': 0,
                'stock': getattr(p, 'stock_disp', 0),
            }
            for p in productos_qs
        ]
        from django.core.cache import cache
        clientes = cache.get_or_set('taller_clientes_catalogo', list(Cliente.objects.values('id', 'nombre', 'telefono', 'email')), 300)
        servicios = cache.get_or_set('taller_servicios_catalogo', list(Servicio.objects.filter(activo=True).values('id', 'nombre', 'precio')), 300)
        categorias = cache.get_or_set('taller_categorias_catalogo', list(Categoria.objects.values('id', 'nombre')), 300)
        rep_cat = Categoria.objects.filter(nombre__iexact='Repuestos').first() or Categoria.objects.filter(nombre__icontains='repuesto').first()
        # Pre-cargar líneas existentes para inicializar los carritos en la edición
        try:
            items_existentes = [
                {
                    'producto_id': it.producto_id,
                    'nombre': it.producto.nombre,
                    'cantidad': it.cantidad,
                    'costo': float(it.costo_unitario or 0),
                }
                for it in self.object.items.select_related('producto').all()
            ]
        except Exception:
            items_existentes = []
        try:
            servicios_existentes = [
                {
                    'servicio_id': sv.servicio_id,
                    'nombre': sv.servicio.nombre,
                    'cantidad': sv.cantidad,
                    'precio': float(sv.precio_unitario or 0),
                }
                for sv in self.object.servicios.select_related('servicio').all()
            ]
        except Exception:
            servicios_existentes = []

        import json
        ctx.update({
            'productos': productos,
            'clientes': clientes,
            'servicios': servicios,
            'categorias': categorias,
            'rep_cat_id': getattr(rep_cat, 'id', None),
            'read_only': (self._is_locked(self.object) or not self._is_editor(self.request.user)),
            'items_existentes_json': json.dumps(items_existentes),
            'servicios_existentes_json': json.dumps(servicios_existentes),
        })
        return ctx

    def get_form(self):
        form = super().get_form()
        # Bloqueo total si no es técnico o si está bloqueada por estado
        if (not self._is_editor(self.request.user)) or self._is_locked(self.object):
            for name, field in form.fields.items():
                field.widget.attrs['disabled'] = True
        else:
            # Bloquear campos generales para edición del técnico
            general_fields = [
                'cliente', 'equipo_tipo', 'marca', 'modelo', 'imei_serie', 'prioridad', 'tecnico', 'fecha_prometida', 'passcode', 'patron'
            ]
            for f in general_fields:
                if f in form.fields:
                    form.fields[f].widget.attrs['disabled'] = True
        return form

    def get_form_kwargs(self):
        """Forzar valores seguros en POST para evitar invalidaciones por queryset (p.ej. técnico)."""
        kwargs = super().get_form_kwargs()
        if self.request.method in ('POST', 'PUT'):
            try:
                original = self.object if hasattr(self, 'object') and self.object else self.get_object()
            except Exception:
                original = None
            data = kwargs.get('data')
            if data is not None and hasattr(data, 'copy'):
                mutable = data.copy()
                # Si técnico no está en el queryset del formulario, mantener el original
                if original is not None and 'tecnico' in mutable:
                    mutable['tecnico'] = original.tecnico_id or ''
                kwargs['data'] = mutable
        return kwargs

    def form_valid(self, form):
        # Si no es técnico, bloquear cualquier edición
        if not self._is_editor(self.request.user):
            messages.error(self.request, 'Edición reservada a Técnicos.')
            return redirect('taller_orden_detalle', pk=self.object.pk)

        # Asegurar que los campos generales no se modifiquen
        original = OrdenServicio.objects.get(pk=self.object.pk)
        for attr in ['cliente_id', 'equipo_tipo', 'marca', 'modelo', 'imei_serie', 'prioridad', 'tecnico_id', 'fecha_prometida', 'passcode', 'patron']:
            setattr(form.instance, attr, getattr(original, attr))

        # Si se marca como entregado, registrar fecha_entrega
        new_estado = form.cleaned_data.get('estado')
        if new_estado == OrdenServicio.Estado.ENTREGADO and not original.fecha_entrega:
            form.instance.fecha_entrega = timezone.now()

        # Si la orden está bloqueada, no permitir agregar repuestos/servicios
        if self._is_locked(self.object):
            # Guardar y salir
            response = super().form_valid(form)
            messages.info(self.request, 'La orden está lista/entregada: edición bloqueada.')
            return response

        # Permitir agregar nuevas líneas desde JSON si no está bloqueada
        # Detectar presencia de los campos hidden para decidir reemplazo de líneas
        has_items_key = ('items_json' in self.request.POST)
        has_servicios_key = ('servicios_json' in self.request.POST)
        items_json = self.request.POST.get('items_json') or '[]'
        servicios_json = self.request.POST.get('servicios_json') or '[]'
        try:
            items = json.loads(items_json)
        except json.JSONDecodeError:
            items = []
        try:
            servicios = json.loads(servicios_json)
        except json.JSONDecodeError:
            servicios = []
        # Si el formulario incluye los campos JSON, reemplazar líneas existentes (aunque estén vacías)
        if has_items_key or has_servicios_key:
            try:
                self.object.items.all().delete()
                self.object.servicios.all().delete()
            except Exception:
                pass
        for it in items:
            try:
                producto_id = int(it.get('producto_id'))
                cantidad = int(it.get('cantidad', 1))
                costo = float(it.get('costo', 0))
            except (TypeError, ValueError):
                continue
            total = cantidad * costo
            OrdenServicioItem.objects.create(
                orden=self.object,
                producto_id=producto_id,
                cantidad=cantidad,
                costo_unitario=costo,
                total_costo=total,
            )
        for sv in servicios:
            try:
                servicio_id = int(sv.get('servicio_id'))
                cantidad = int(sv.get('cantidad', 1))
                precio = float(sv.get('precio', 0))
            except (TypeError, ValueError):
                continue
            total = cantidad * precio
            OrdenServicioServicio.objects.create(
                orden=self.object,
                servicio_id=servicio_id,
                cantidad=cantidad,
                precio_unitario=precio,
                total_precio=total,
            )
        # Guardar cambios del formulario (incluye costo de mano de obra y estado)
        response = super().form_valid(form)
        return response


def orden_servicio_detalle(request, pk):
    """Detalle en modo solo lectura de una Orden de Servicio."""
    try:
        orden = OrdenServicio.objects.select_related('cliente', 'tecnico').get(pk=pk)
    except OrdenServicio.DoesNotExist:
        messages.error(request, 'Orden de servicio no encontrada.')
        return render(request, 'taller/orden_detalle.html', {'orden': None})
    items = list(orden.items.select_related('producto').all())
    servicios = list(orden.servicios.select_related('servicio').all())
    context = {
        'orden': orden,
        'items': items,
        'servicios': servicios,
    }
    return render(request, 'taller/orden_detalle.html', context)


def buscar_servicios_pendientes(request):
    """HTMX: Buscar órdenes 'Listo para Pago y Retiro' por cliente o N° de orden"""
    q = (request.GET.get('q') or '').strip()
    # Filtrar por estado listo para pago en el propio modelo
    qs = OrdenServicio.objects.filter(estado=OrdenServicio.Estado.LISTO_PAGO)
    if q:
        if q.isdigit():
            qs = qs.filter(id=int(q))
        else:
            qs = qs.filter(cliente__nombre__icontains=q)
    qs = qs.select_related('cliente').order_by('-fecha_actualizacion')[:20]
    return render(request, 'taller/servicios_pendientes.html', {'ordenes': qs})


def buscar_servicios_catalogo(request):
    """HTMX: devuelve filas del catálogo de servicios del Taller"""
    q = (request.GET.get('q') or '').strip()
    servicios = Servicio.objects.filter(activo=True)
    if q:
        servicios = servicios.filter(nombre__icontains=q)
    if not (request.headers.get('HX-Request')):
        return redirect('taller_servicios')
    template = 'taller/servicios_catalogo_tbody.html'
    if request.GET.get('modal') == '1':
        template = 'taller/servicios_catalogo_modal_tbody.html'
    return render(request, template, {'servicios': servicios})


class ServicioListView(LoginRequiredMixin, ListView):
    model = Servicio
    template_name = 'taller/servicios_list.html'
    context_object_name = 'servicios'
    ordering = ['nombre']

    def get_queryset(self):
        qs = super().get_queryset()
        q = (self.request.GET.get('q') or '').strip()
        if q:
            qs = qs.filter(nombre__icontains=q)
        return qs


class ServicioCreateView(LoginRequiredMixin, CreateView):
    model = Servicio
    form_class = ServicioForm
    template_name = 'taller/servicio_form.html'
    success_url = reverse_lazy('taller_servicios')


class ServicioUpdateView(LoginRequiredMixin, UpdateView):
    model = Servicio
    form_class = ServicioForm
    template_name = 'taller/servicio_form.html'
    success_url = reverse_lazy('taller_servicios')


def buscar_productos_taller(request):
    """HTMX: filtra productos del inventario por categoría y nombre para el Taller."""
    nombre = (request.GET.get('nombre') or request.GET.get('q') or '').strip()
    sku = (request.GET.get('sku') or '').strip()
    categoria_id = (request.GET.get('categoria') or '').strip()
    q = build_producto_query(nombre=nombre, sku=sku, categoria_id=int(categoria_id) if categoria_id.isdigit() else None)
    if not categoria_id:
        rep_cat = Categoria.objects.filter(nombre__iexact='Repuestos').first() or Categoria.objects.filter(nombre__icontains='repuesto').first()
        if rep_cat:
            q &= Q(categoria_id=rep_cat.id)
    from django.db.models import Count, Q as Qm
    productos_qs = (
        Producto.objects
        .filter(q)
        .annotate(stock_disp=Count('articulos', filter=Qm(articulos__estado='disponible')))
        .order_by('nombre')[:100]
    )
    productos = [
        {
            'id': p.id,
            'sku': p.sku,
            'nombre': p.nombre,
            'costo_adquisicion': float(getattr(p, 'costo_adquisicion', 0) or 0),
            'stock': getattr(p, 'stock_disp', 0),
        }
        for p in productos_qs
    ]
    if not (request.headers.get('HX-Request')):
        return redirect('taller_ordenes')
    template = 'taller/productos_tbody.html'
    if request.GET.get('modal') == '1':
        template = 'taller/productos_modal_tbody.html'
    return render(request, template, {'productos': productos})


def cambiar_estado_orden(request, pk):
    """Permite cambiar el estado de la orden desde el listado mediante POST.

    - Valida el estado solicitado contra las opciones del modelo.
    - Si se marca como ENTREGADO, registra `fecha_entrega`.
    - Muestra mensajes de éxito o error y redirige al listado.
    """
    if request.method != 'POST':
        return redirect('taller_ordenes')

    orden = get_object_or_404(OrdenServicio, pk=pk)
    estado = (request.POST.get('estado') or '').strip()
    valid_states = {k for k, _ in OrdenServicio.Estado.choices}
    if estado not in valid_states:
        messages.error(request, 'Estado inválido.')
        return redirect('taller_ordenes')

    # Actualizar estado y fecha de entrega si aplica
    orden.estado = estado
    if estado == OrdenServicio.Estado.ENTREGADO:
        if not orden.fecha_entrega:
            orden.fecha_entrega = timezone.now()
    else:
        # Si cambia desde ENTREGADO a otro por error, limpiar fecha_entrega
        if orden.fecha_entrega and estado != OrdenServicio.Estado.ENTREGADO:
            orden.fecha_entrega = None
    orden.save(update_fields=['estado', 'fecha_entrega', 'fecha_actualizacion'])

    messages.success(request, f"Estado de OT #{orden.id} actualizado a '{orden.get_estado_display()}'.")
    return redirect('taller_ordenes')
