import logging
from django.shortcuts import render, redirect
from django.utils import timezone
from django.urls import reverse_lazy
from django.views.generic import ListView, CreateView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.db.models import Sum, Count
from .models import Venta, SesionCaja
from usuarios.models import PerfilUsuario
from inventario.models import Producto
from .forms import VentaForm
from django.db.models import Q
from django.contrib import messages
from decimal import Decimal

logger = logging.getLogger(__name__)


def _sesion_activa(user):
    if not user.is_authenticated:
        return None
    return SesionCaja.objects.filter(vendedor=user, fecha_cierre__isnull=True).order_by('-fecha_apertura').first()


def _caja_asignada(user):
    if not user.is_authenticated:
        return None
    try:
        from .models import Caja
        return Caja.objects.filter(asignada_a=user, activa=True).first()
    except Exception as e:
        logger.exception("Error obteniendo caja asignada")
        return None


def _saldo_sesion(sesion):
    """Calcula saldo disponible en efectivo para la sesión."""
    if not sesion:
        return 0
    try:
        from .models import MovimientoCaja
        ingresos = (
            MovimientoCaja.objects.filter(sesion_caja=sesion, tipo='ingreso')
            .aggregate(s=Sum('monto'))['s'] or 0
        )
        egresos = (
            MovimientoCaja.objects.filter(sesion_caja=sesion, tipo='egreso')
            .aggregate(s=Sum('monto'))['s'] or 0
        )
    except Exception as e:
        logger.exception("Error calculando saldo de sesión")
        ingresos = Decimal('0')
        egresos = Decimal('0')
    ingresos = Decimal(str(ingresos))
    egresos = Decimal(str(egresos))
    return float(Decimal(str(sesion.monto_inicial)) + ingresos - egresos)


def _saldo_global():
    """Saldo global: suma de TODOS los ingresos menos TODOS los egresos.
    Incluye ventas y cualquier ingreso manual; descuenta compras y egresos.
    """
    try:
        from .models import MovimientoCaja
        ingresos = MovimientoCaja.objects.filter(tipo='ingreso').aggregate(s=Sum('monto'))['s'] or 0
        egresos = MovimientoCaja.objects.filter(tipo='egreso').aggregate(s=Sum('monto'))['s'] or 0
        ingresos = Decimal(str(ingresos))
        egresos = Decimal(str(egresos))
        return float(ingresos - egresos)
    except Exception as e:
        logger.exception("Error calculando saldo global")
        return 0.0


def home(request):
    """Página principal del módulo Ventas / POS"""
    hoy = timezone.now().date()
    sesion = _sesion_activa(request.user)
    total_ventas = 0
    if sesion:
        total_ventas = (
            Venta.objects.filter(sesion_caja=sesion)
            .aggregate(s=Sum('total'))['s']
            or 0
        )
    ingresos = 0
    retiros = 0
    movimientos = []
    compras_total = 0
    if sesion:
        try:
            from .models import MovimientoCaja
            ingresos = (
                MovimientoCaja.objects.filter(sesion_caja=sesion, tipo='ingreso')
                .aggregate(s=Sum('monto'))['s'] or 0
            )
            retiros = (
                MovimientoCaja.objects.filter(sesion_caja=sesion, tipo='egreso')
                .aggregate(s=Sum('monto'))['s'] or 0
            )
            compras_total = (
                MovimientoCaja.objects.filter(sesion_caja=sesion, concepto='compra')
                .aggregate(s=Sum('monto'))['s'] or 0
            )
            movimientos = list(
                MovimientoCaja.objects.filter(sesion_caja=sesion)
                .order_by('-fecha')[:10]
            )
        except Exception:
            ingresos = 0
            retiros = 0
            movimientos = []
    monto_inicial = sesion.monto_inicial if sesion else 0
    saldo_disponible = _saldo_sesion(sesion)
    saldo_global = _saldo_global()
    caja_asignada = _caja_asignada(request.user)
    # Flag de administrador según PerfilUsuario
    es_admin = False
    try:
        perfil = PerfilUsuario.objects.get(usuario=request.user)
        es_admin = perfil.rol == PerfilUsuario.Rol.ADMIN
    except PerfilUsuario.DoesNotExist:
        es_admin = False
    context = {
        'ventas_hoy': Venta.objects.filter(fecha__date=hoy).count(),
        'ventas_semana': Venta.objects.filter(fecha__date__gte=hoy - timezone.timedelta(days=7)).count(),
        'cajas_abiertas': SesionCaja.objects.filter(fecha_cierre__isnull=True).count(),
        'sesion_activa': sesion,
        'monto_inicial': monto_inicial,
        'total_ventas': total_ventas,
        'ingresos': ingresos,
        'retiros': retiros,
        'compras_total': compras_total,
        'movimientos': movimientos,
        'saldo_disponible': saldo_disponible,
        'saldo_global': saldo_global,
        'es_admin': es_admin,
        'caja_asignada': caja_asignada,
    }
    return render(request, 'modulos/pos.html', context)


class VentaListView(LoginRequiredMixin, ListView):
    model = Venta
    template_name = 'modulos/pos_ventas_list.html'
    context_object_name = 'ventas'
    ordering = ['-fecha']


class VentaCreateView(LoginRequiredMixin, CreateView):
    model = Venta
    form_class = VentaForm
    template_name = 'modulos/pos_venta_form.html'
    success_url = reverse_lazy('pos_ventas')

    def dispatch(self, request, *args, **kwargs):
        # Bloquear acceso si no hay sesión activa
        if not _sesion_activa(request.user):
            return redirect('pos_home')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        # Productos y clientes para el buscador minimalista (no usado directamente por la UI)
        productos = Producto.objects.all().values('id', 'nombre', 'sku', 'precio_venta_sugerido', 'categoria_id', 'usa_serial')
        try:
            from crm.models import Cliente
            clientes = Cliente.objects.all().values('id', 'nombre')
        except Exception:
            clientes = []
        try:
            from inventario.models import Categoria
            categorias = Categoria.objects.all().values('id', 'nombre')
        except Exception:
            categorias = []
        folio = timezone.now().strftime('%Y%m%d%H%M%S')
        ctx.update({
            'productos': list(productos),
            'clientes': list(clientes),
            'categorias': list(categorias),
            'folio': folio,
        })
        return ctx

    def post(self, request, *args, **kwargs):
        # Procesar venta con items enviados en items_json
        sesion = _sesion_activa(request.user)
        if not sesion:
            return redirect('pos_home')

        import json
        items_json = request.POST.get('items_json', '[]')
        cliente_id = request.POST.get('cliente_id') or None
        pago_con = request.POST.get('pago_con')
        notas = request.POST.get('notas', '')
        try:
            items = json.loads(items_json)
        except json.JSONDecodeError:
            items = []

        # Validar disponibilidad y calcular subtotal respetando artículos serializados
        from inventario.models import ArticuloInventario
        articulos_elegidos = []  # lista de IDs de ArticuloInventario seleccionados (IMEI)
        cantidades_por_producto = {}  # solo para items no serializados
        subtotal = 0
        for it in items:
            producto_id = it.get('producto_id')
            articulo_id = it.get('articulo_id')
            cantidad = int(float(it.get('cantidad', 0) or 0))
            precio = float(it.get('precio', 0) or 0)
            descuento = float(it.get('descuento', 0) or 0)
            if articulo_id:
                # Cada artículo serializado cuenta como 1 unidad
                articulos_elegidos.append(int(articulo_id))
                cantidad = 1
            elif producto_id:
                cantidades_por_producto[producto_id] = cantidades_por_producto.get(producto_id, 0) + max(0, cantidad)
            subtotal += max(0, cantidad * precio - descuento)

        # Validar que todos los artículos elegidos sigan disponibles
        if articulos_elegidos:
            disp_ids = set(
                ArticuloInventario.objects
                .filter(id__in=articulos_elegidos, estado=ArticuloInventario.Estado.DISPONIBLE)
                .values_list('id', flat=True)
            )
            if len(disp_ids) != len(articulos_elegidos):
                faltantes = [str(i) for i in articulos_elegidos if i not in disp_ids]
                messages.error(request, "Algunos artículos ya no están disponibles: " + ", ".join(faltantes))
                return redirect('pos_venta_nueva')

        # Comprobar stock disponible para items no serializados (por producto)
        insuficientes = []
        for pid, cant in cantidades_por_producto.items():
            disp = ArticuloInventario.objects.filter(producto_id=pid, estado=ArticuloInventario.Estado.DISPONIBLE).count()
            if disp < cant:
                insuficientes.append((pid, cant, disp))
        if insuficientes:
            mensajes = []
            from inventario.models import Producto as ProductoModel
            for pid, cant, disp in insuficientes:
                try:
                    nombre = ProductoModel.objects.get(id=pid).nombre
                except ProductoModel.DoesNotExist:
                    nombre = f"Producto #{pid}"
                mensajes.append(f"{nombre}: solicitado {cant}, disponible {disp}")
            messages.error(request, "Stock insuficiente para: " + "; ".join(mensajes))
            return redirect('pos_venta_nueva')
        # Agregar servicios desde el carrito de sesión
        cart = request.session.get('pos_cart', [])
        total_servicios = 0
        for svc in cart:
            total_servicios += float(svc.get('total', 0) or 0)
        subtotal += total_servicios
        impuestos = 0
        total = subtotal  # minimalista: sin impuestos

        venta = Venta.objects.create(
            cliente_id=cliente_id,
            vendedor=request.user,
            sesion_caja=sesion,
            subtotal=subtotal,
            impuestos=impuestos,
            total=total,
            notas=notas,
        )

        from .models import VentaItem
        articulos_por_producto = {}
        for it in items:
            producto_id = it.get('producto_id')
            articulo_id = it.get('articulo_id')
            cantidad = 1 if articulo_id else int(float(it.get('cantidad', 0) or 0))
            precio = float(it.get('precio', 0) or 0)
            descuento = float(it.get('descuento', 0) or 0)
            total_precio = max(0, cantidad * precio - descuento)
            VentaItem.objects.create(
                venta=venta,
                tipo=VentaItem.Tipo.PRODUCTO if producto_id else VentaItem.Tipo.SERVICIO,
                producto_id=producto_id,
                cantidad=cantidad,
                precio_unitario=precio,
                total_precio=total_precio,
            )
            # Acumular solo para no serializados; los serializados se actualizan por ID explícito
            if producto_id and not articulo_id and cantidad > 0:
                articulos_por_producto[producto_id] = articulos_por_producto.get(producto_id, 0) + cantidad

        # Crear items de servicio por cada entrada del carrito de sesión
        from taller.models import OrdenServicio
        for svc in cart:
            orden_id = svc.get('orden_id')
            total_precio = float(svc.get('total', 0) or 0)
            VentaItem.objects.create(
                venta=venta,
                tipo=VentaItem.Tipo.SERVICIO,
                orden_servicio_id=orden_id,
                cantidad=1,
                precio_unitario=total_precio,
                total_precio=total_precio,
            )

        # Marcar como vendidos los artículos serializados elegidos
        if articulos_elegidos:
            ArticuloInventario.objects.filter(id__in=articulos_elegidos).update(
                estado=ArticuloInventario.Estado.VENDIDO,
                venta=venta,
            )
        # Asignar artículos disponibles por producto para no serializados
        for pid, cant in articulos_por_producto.items():
            ids_asignar = list(
                ArticuloInventario.objects
                .filter(producto_id=pid, estado=ArticuloInventario.Estado.DISPONIBLE)
                .values_list('id', flat=True)[:cant]
            )
            if ids_asignar:
                ArticuloInventario.objects.filter(id__in=ids_asignar).update(
                    estado=ArticuloInventario.Estado.VENDIDO,
                    venta=venta,
                )

        # Limpiar carrito de servicios en sesión
        request.session['pos_cart'] = []

        # Opcional: calcular cambio si vino pago_con
        try:
            pago_con_val = float(pago_con or 0)
        except ValueError:
            pago_con_val = 0
        cambio = max(0, pago_con_val - total)

        # Verificar fondos suficientes para entregar cambio
        saldo = _saldo_sesion(sesion)
        if cambio > saldo:
            messages.error(request, f"Fondos insuficientes en caja para entregar cambio (necesita C$ {cambio:.2f}, disponible C$ {saldo:.2f}). Solicite un traslado desde la caja principal.")
            # Mantener carrito en sesión y redirigir al home de POS donde está el formulario de solicitud
            return redirect('pos_home')

        # Registrar movimiento de caja ingreso por venta
        try:
            from .models import MovimientoCaja
            MovimientoCaja.objects.create(
                sesion_caja=sesion,
                usuario=request.user,
                tipo='ingreso',
                concepto='venta',
                monto=venta.total,
                referencia_modelo='Venta',
                referencia_id=venta.id,
                notas='Ingreso por venta en POS',
            )
        except Exception:
            pass

        # Determinar acción de facturación y posible impresión
        accion = (request.POST.get('accion') or 'facturar').strip()
        from django.urls import reverse
        detalle_url = reverse('pos_venta_detalle', args=[venta.id])
        if accion == 'facturar_imprimir':
            return redirect(f"{detalle_url}?print=1")
        messages.success(request, 'Venta facturada correctamente.')
        return redirect(detalle_url)


@login_required
def solicitar_traslado_caja(request):
    sesion = _sesion_activa(request.user)
    if not sesion:
        return redirect('pos_home')
    if request.method == 'POST':
        from .models import SolicitudTrasladoCaja
        monto = request.POST.get('monto')
        notas = request.POST.get('notas', '')
        try:
            monto = float(monto or 0)
        except ValueError:
            monto = 0
        if monto <= 0:
            messages.error(request, 'Ingrese un monto válido para solicitar traslado.')
            return redirect('pos_home')
        SolicitudTrasladoCaja.objects.create(
            sesion_destino=sesion,
            solicitante=request.user,
            monto=monto,
            notas=notas,
        )
        messages.success(request, 'Solicitud de traslado registrada. Un administrador puede aprobarla.')
    return redirect('pos_home')


@login_required
def traslados_admin_list(request):
    # Solo administradores
    try:
        perfil = PerfilUsuario.objects.get(usuario=request.user)
        if perfil.rol != PerfilUsuario.Rol.ADMIN:
            messages.error(request, 'Acceso restringido: requiere rol Administrador.')
            return redirect('pos_home')
    except PerfilUsuario.DoesNotExist:
        messages.error(request, 'Perfil no configurado. Acceso denegado.')
        return redirect('pos_home')

    from .models import SolicitudTrasladoCaja
    solicitudes = SolicitudTrasladoCaja.objects.select_related('sesion_destino', 'solicitante').order_by('-fecha_solicitud')
    return render(request, 'modulos/pos_traslados_list.html', {'solicitudes': solicitudes})


@login_required
def traslado_aprobar(request, pk):
    # Solo administradores
    try:
        perfil = PerfilUsuario.objects.get(usuario=request.user)
        if perfil.rol != PerfilUsuario.Rol.ADMIN:
            messages.error(request, 'Acceso restringido: requiere rol Administrador.')
            return redirect('pos_home')
    except PerfilUsuario.DoesNotExist:
        messages.error(request, 'Perfil no configurado. Acceso denegado.')
        return redirect('pos_home')
    from .models import SolicitudTrasladoCaja, MovimientoCaja
    from django.shortcuts import get_object_or_404
    sol = get_object_or_404(SolicitudTrasladoCaja, pk=pk)
    if request.method == 'POST' and sol.estado == 'pendiente':
        comentario = request.POST.get('comentario', '')
        sol.estado = 'aprobado'
        sol.aprobador = request.user
        sol.fecha_aprobacion = timezone.now()
        sol.comentario_admin = comentario
        sol.save()
        # Registrar ingreso en la caja destino
        MovimientoCaja.objects.create(
            sesion_caja=sol.sesion_destino,
            usuario=request.user,
            tipo='ingreso',
            concepto='ingreso_manual',
            monto=sol.monto,
            notas=f"Traslado autorizado por admin. {comentario}"[:255],
        )
        messages.success(request, f'Traslado de C$ {sol.monto:.2f} aprobado y registrado en caja #{sol.sesion_destino_id}.')
    return redirect('pos_traslados_admin')


@login_required
def traslado_rechazar(request, pk):
    # Solo administradores
    try:
        perfil = PerfilUsuario.objects.get(usuario=request.user)
        if perfil.rol != PerfilUsuario.Rol.ADMIN:
            messages.error(request, 'Acceso restringido: requiere rol Administrador.')
            return redirect('pos_home')
    except PerfilUsuario.DoesNotExist:
        messages.error(request, 'Perfil no configurado. Acceso denegado.')
        return redirect('pos_home')
    from .models import SolicitudTrasladoCaja
    from django.shortcuts import get_object_or_404
    sol = get_object_or_404(SolicitudTrasladoCaja, pk=pk)
    if request.method == 'POST' and sol.estado == 'pendiente':
        comentario = request.POST.get('comentario', '')
        sol.estado = 'rechazado'
        sol.aprobador = request.user
        sol.fecha_aprobacion = timezone.now()
        sol.comentario_admin = comentario
        sol.save()
        messages.warning(request, f'Solicitud de traslado rechazada. {comentario}')
    return redirect('pos_traslados_admin')


# =====================
# Administración de Cajas
# =====================
@login_required
def cajas_admin_list(request):
    # Restringir a Administrador
    try:
        perfil = PerfilUsuario.objects.get(usuario=request.user)
        if perfil.rol != PerfilUsuario.Rol.ADMIN:
            messages.error(request, 'Acceso restringido: requiere rol Administrador.')
            return redirect('pos_home')
    except PerfilUsuario.DoesNotExist:
        messages.error(request, 'Perfil no configurado. Acceso denegado.')
        return redirect('pos_home')

    from .models import Caja
    cajas = Caja.objects.select_related('asignada_a').order_by('es_principal', 'nombre')
    vendedores = (
        PerfilUsuario.objects
        .filter(rol=PerfilUsuario.Rol.VENDEDOR, activo=True)
        .select_related('usuario')
        .order_by('usuario__username')
    )
    cajas_activas_map = {c.asignada_a_id: c for c in Caja.objects.filter(activa=True).select_related('asignada_a')}
    sesiones_abiertas_qs = (
        SesionCaja.objects
        .filter(fecha_cierre__isnull=True)
        .order_by('-fecha_apertura')
        .select_related('vendedor')
    )
    sesion_por_vendedor = {}
    for s in sesiones_abiertas_qs:
        vid = getattr(s.vendedor, 'id', None)
        if vid is not None and vid not in sesion_por_vendedor:
            sesion_por_vendedor[vid] = s
    estado_vendedores = []
    for v in vendedores:
        user = v.usuario
        caja_asignada = cajas_activas_map.get(user.id)
        sesion = sesion_por_vendedor.get(user.id)
        saldo = _saldo_sesion(sesion)
        estado_vendedores.append({
            'usuario': user,
            'perfil': v,
            'caja': caja_asignada,
            'sesion': sesion,
            'saldo': saldo,
        })
    return render(request, 'modulos/pos_cajas_admin.html', {
        'cajas': cajas,
        'vendedores': vendedores,
        'estado_vendedores': estado_vendedores,
    })


@login_required
def caja_nueva(request):
    # Solo admin
    try:
        perfil = PerfilUsuario.objects.get(usuario=request.user)
        if perfil.rol != PerfilUsuario.Rol.ADMIN:
            messages.error(request, 'Acceso restringido: requiere rol Administrador.')
            return redirect('pos_home')
    except PerfilUsuario.DoesNotExist:
        messages.error(request, 'Perfil no configurado. Acceso denegado.')
        return redirect('pos_home')

    if request.method == 'POST':
        from .models import Caja
        nombre = request.POST.get('nombre', '').strip()
        es_principal = bool(request.POST.get('es_principal'))
        if not nombre:
            messages.error(request, 'Debe indicar un nombre para la caja.')
            return redirect('pos_cajas_admin')
        Caja.objects.create(nombre=nombre, es_principal=es_principal)
        messages.success(request, f'Caja "{nombre}" creada correctamente.')
    return redirect('pos_cajas_admin')


@login_required
def caja_asignar(request):
    # Solo admin
    try:
        perfil = PerfilUsuario.objects.get(usuario=request.user)
        if perfil.rol != PerfilUsuario.Rol.ADMIN:
            messages.error(request, 'Acceso restringido: requiere rol Administrador.')
            return redirect('pos_home')
    except PerfilUsuario.DoesNotExist:
        messages.error(request, 'Perfil no configurado. Acceso denegado.')
        return redirect('pos_home')

    if request.method == 'POST':
        from .models import Caja
        from django.contrib.auth import get_user_model
        User = get_user_model()
        caja_id = request.POST.get('caja_id')
        usuario_id = request.POST.get('usuario_id')
        try:
            caja = Caja.objects.get(id=caja_id)
        except Caja.DoesNotExist:
            messages.error(request, 'Caja no encontrada.')
            return redirect('pos_cajas_admin')
        usuario = None
        if usuario_id:
            try:
                usuario = User.objects.get(id=usuario_id)
            except User.DoesNotExist:
                messages.error(request, 'Usuario no encontrado.')
                return redirect('pos_cajas_admin')
        # Asignar (o desasignar si None)
        caja.asignada_a = usuario
        caja.save()
        if usuario:
            messages.success(request, f'Caja "{caja.nombre}" asignada a {usuario.username}.')
        else:
            messages.success(request, f'Caja "{caja.nombre}" desasignada.')
    return redirect('pos_cajas_admin')


@login_required
def agregar_servicio_al_carrito(request, orden_id):
    """HTMX: Agrega una OrdenServicio al carrito en sesión y devuelve tbody actualizado"""
    from taller.models import OrdenServicio
    try:
        orden = OrdenServicio.objects.select_related('cliente').get(id=orden_id)
    except OrdenServicio.DoesNotExist:
        # Devuelve un tbody vacío si no existe
        return render(request, 'modulos/pos_carrito_servicios.html', {'items': [], 'total_servicios': 0})

    cart = request.session.get('pos_cart', [])
    # Evitar duplicados: si ya está, no agregar otro
    if not any(x.get('orden_id') == orden.id for x in cart):
        cart.append({
            'tipo': 'servicio',
            'orden_id': orden.id,
            'cliente': orden.cliente.nombre,
            'descripcion': f"OT #{orden.id} - {orden.equipo_tipo}",
            'total': float(orden.total or 0),
        })
        request.session['pos_cart'] = cart
        request.session.modified = True

    total_servicios = sum(float(x.get('total', 0) or 0) for x in cart)
    return render(request, 'modulos/pos_carrito_servicios.html', {
        'items': cart,
        'total_servicios': total_servicios,
    })


@login_required
def enviar_servicio_a_caja(request, orden_id):
    """Agrega una orden de servicio al carrito del POS y redirige a crear venta."""
    sesion = _sesion_activa(request.user)
    if not sesion:
        messages.error(request, "Abra su caja para enviar servicios al POS.")
        return redirect('pos_home')
    # Reutiliza la lógica de agregar al carrito
    from taller.models import OrdenServicio
    try:
        orden = OrdenServicio.objects.select_related('cliente').get(id=orden_id)
    except OrdenServicio.DoesNotExist:
        messages.error(request, "Orden de servicio no encontrada.")
        return redirect('taller_ordenes')

    cart = request.session.get('pos_cart', [])
    if not any(x.get('orden_id') == orden.id for x in cart):
        cart.append({
            'tipo': 'servicio',
            'orden_id': orden.id,
            'cliente': orden.cliente.nombre,
            'descripcion': f"OT #{orden.id} - {orden.equipo_tipo}",
            'total': float(orden.total or 0),
        })
        request.session['pos_cart'] = cart
        request.session.modified = True
    messages.success(request, f"Orden OT #{orden.id} agregada al POS.")
    return redirect('pos_venta_nueva')


@login_required
def remove_servicio_carrito(request, orden_id):
    """HTMX: Elimina una OrdenServicio del carrito en sesión y devuelve el tbody actualizado"""
    cart = request.session.get('pos_cart', [])
    new_cart = [x for x in cart if x.get('orden_id') != orden_id]
    request.session['pos_cart'] = new_cart
    request.session.modified = True
    total_servicios = sum(float(x.get('total', 0) or 0) for x in new_cart)
    return render(request, 'modulos/pos_carrito_servicios.html', {
        'items': new_cart,
        'total_servicios': total_servicios,
    })


@login_required
def abrir_caja(request):
    if request.method == 'POST':
        monto = request.POST.get('monto_inicial')
        try:
            monto = float(monto or 0)
        except ValueError:
            monto = 0
        # Determinar caja a usar
        from usuarios.models import PerfilUsuario
        from .models import Caja
        caja = None
        try:
            perfil = PerfilUsuario.objects.get(usuario=request.user)
            if perfil.rol == PerfilUsuario.Rol.ADMIN:
                # Admin abre en caja principal; crear si no existe
                caja, _ = Caja.objects.get_or_create(es_principal=True, defaults={'nombre': 'Principal'})
            else:
                caja = _caja_asignada(request.user)
        except PerfilUsuario.DoesNotExist:
            caja = _caja_asignada(request.user)

        if not caja:
            messages.error(request, 'No tiene una caja asignada. Solicite al administrador la asignación de una caja.')
            return redirect('pos_home')
        # Cerrar cualquier otra abierta del usuario por seguridad (opcional)
        # SesionCaja.objects.filter(vendedor=request.user, fecha_cierre__isnull=True).update(fecha_cierre=timezone.now())
        SesionCaja.objects.create(
            vendedor=request.user,
            caja=caja,
            fecha_apertura=timezone.now(),
            monto_inicial=monto,
        )
        return redirect('pos_home')
    return redirect('pos_home')


@login_required
def cerrar_caja(request):
    sesion = _sesion_activa(request.user)
    if not sesion:
        return redirect('pos_home')
    if request.method == 'POST':
        contado_raw = request.POST.get('monto_final_real')
        try:
            contado = Decimal(str(contado_raw or 0))
        except Exception:
            contado = Decimal('0')
        total_ventas = (
            Venta.objects.filter(sesion_caja=sesion)
            .aggregate(s=Sum('total'))['s']
            or 0
        )
        try:
            from .models import MovimientoCaja
            ingresos = (
                MovimientoCaja.objects.filter(sesion_caja=sesion, tipo='ingreso')
                .aggregate(s=Sum('monto'))['s'] or 0
            )
            retiros = (
                MovimientoCaja.objects.filter(sesion_caja=sesion, tipo='egreso')
                .aggregate(s=Sum('monto'))['s'] or 0
            )
        except Exception:
            ingresos = Decimal('0')
            retiros = Decimal('0')
        total_ventas = Decimal(str(total_ventas))
        ingresos = Decimal(str(ingresos))
        retiros = Decimal(str(retiros))
        total_sistema = Decimal(str(sesion.monto_inicial)) + total_ventas + ingresos - retiros
        sesion.monto_final = contado
        sesion.diferencia = contado - total_sistema
        sesion.fecha_cierre = timezone.now()
        sesion.save(update_fields=['monto_final', 'diferencia', 'fecha_cierre'])
        # Render ticket de cierre con los totales
        context = {
            'sesion': sesion,
            'monto_inicial': sesion.monto_inicial,
            'ventas_efectivo': total_ventas,
            'ingresos_efectivo': ingresos,
            'retiros_efectivo': retiros,
            'total_calculado': float(total_sistema),
            'total_contado': float(contado),
            'diferencia': float(sesion.diferencia),
        }
    return render(request, 'modulos/pos_caja_cierre_ticket.html', context)
    return redirect('pos_home')


@login_required
def registrar_ingreso(request):
    sesion = _sesion_activa(request.user)
    if not sesion:
        return redirect('pos_home')
    if request.method == 'POST':
        monto = request.POST.get('monto')
        concepto = request.POST.get('concepto') or 'ingreso_manual'
        notas = request.POST.get('notas', '')
        try:
            monto = float(monto or 0)
        except ValueError:
            monto = 0
        try:
            from .models import MovimientoCaja
            MovimientoCaja.objects.create(
                sesion_caja=sesion,
                usuario=request.user,
                tipo='ingreso',
                concepto=concepto,
                monto=monto,
                notas=notas,
            )
        except Exception:
            pass
    return redirect('pos_home')


@login_required
def registrar_gasto(request):
    sesion = _sesion_activa(request.user)
    if not sesion:
        return redirect('pos_home')
    if request.method == 'POST':
        monto = request.POST.get('monto')
        concepto = request.POST.get('concepto') or 'gasto'
        notas = request.POST.get('notas', '')
        try:
            monto = float(monto or 0)
        except ValueError:
            monto = 0
        try:
            from .models import MovimientoCaja
            MovimientoCaja.objects.create(
                sesion_caja=sesion,
                usuario=request.user,
                tipo='egreso',
                concepto=concepto,
                monto=monto,
                notas=notas,
            )
        except Exception:
            pass
    return redirect('pos_home')


@login_required
def buscar_productos_pos(request):
    """HTMX: filtra productos para el catálogo del POS y devuelve tbody con botón Agregar."""
    q = Q()
    nombre = (request.GET.get('nombre') or '').strip()
    sku = (request.GET.get('sku') or '').strip()
    categoria = (request.GET.get('categoria') or '').strip()
    if nombre:
        q &= Q(nombre__icontains=nombre)
    if sku:
        q &= Q(sku__icontains=sku)
    if categoria:
        q &= Q(categoria_id=categoria)
    productos = (
        Producto.objects
        .filter(q)
        .annotate(disponibles=Count('articulos', filter=Q(articulos__estado='disponible')))
        .filter(disponibles__gt=0)
        .order_by('nombre')[:100]
    )
    return render(request, 'modulos/pos_productos_tbody.html', {'productos': productos})


@login_required
def buscar_articulos_disponibles(request, producto_id: int):
    """HTMX: lista artículos disponibles por producto para selección (IMEI/serial)."""
    from inventario.models import ArticuloInventario
    articulos = (
        ArticuloInventario.objects
        .filter(producto_id=producto_id, estado=ArticuloInventario.Estado.DISPONIBLE)
        .order_by('id')[:200]
    )
    return render(request, 'modulos/pos_articulos_tbody.html', {'articulos': articulos})


@login_required
def venta_detalle(request, pk):
    """Detalle de venta en modo solo lectura para CRM."""
    try:
        venta = Venta.objects.select_related('cliente', 'vendedor').get(pk=pk)
    except Venta.DoesNotExist:
        messages.error(request, 'Venta no encontrada.')
        return render(request, 'modulos/pos_venta_detalle.html', {'venta': None})
    items = list(venta.items.select_related('producto', 'orden_servicio').all())
    context = {
        'venta': venta,
        'items': items,
        'auto_print': request.GET.get('print') == '1',
    }
    return render(request, 'modulos/pos_venta_detalle.html', context)
