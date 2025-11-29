import json
import openpyxl
import logging
from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.urls import reverse_lazy, reverse
from django.views.generic import ListView, CreateView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.db.models import Sum, Count, Q, F
from django.db.models.functions import Coalesce
from django.db import transaction
from django.contrib import messages
from django.http import HttpResponse

# Importación de modelos (Asegúrate de que las rutas sean correctas según tu estructura)
from .models import Venta, SesionCaja, MovimientoCaja, Caja, VentaItem, SolicitudTrasladoCaja
from usuarios.models import PerfilUsuario
from inventario.models import Producto, ArticuloInventario, Categoria, KardexMovimiento
from crm.models import Cliente
from taller.models import OrdenServicio
from .forms import VentaForm

logger = logging.getLogger(__name__)

# ==========================================
# HELPERS (Cálculos Financieros)
# ==========================================

def _sesion_activa(user):
    """Retorna la sesión de caja abierta relevante.
    Admin: retorna la sesión abierta de Caja Principal, compartida.
    Otros: retorna la sesión propia abierta.
    """
    if not user.is_authenticated:
        return None
    try:
        perfil = PerfilUsuario.objects.get(usuario=user)
        if perfil.rol == PerfilUsuario.Rol.ADMIN:
            return _sesion_principal_activa()
    except PerfilUsuario.DoesNotExist:
        pass
    return SesionCaja.objects.filter(vendedor=user, fecha_cierre__isnull=True).order_by('-fecha_apertura').first()

def _caja_asignada(user):
    """Retorna la caja asignada al usuario."""
    if not user.is_authenticated:
        return None
    try:
        return Caja.objects.filter(asignada_a=user, activa=True).first()
    except Exception:
        return None

def _get_saldo_sesion(sesion):
    """Calcula el efectivo actual en la caja (Saldo Físico Esperado)."""
    if not sesion:
        return Decimal('0.00')
    
    # Sumar ingresos manuales + ventas en efectivo (Asumiendo que MovimientoCaja registra la venta como ingreso)
    # OJO: Si registras la venta en MovimientoCaja al momento de facturar, usa MovimientoCaja.
    # Si no, suma Ventas + Movimientos Ingreso - Movimientos Egreso.
    
    # Enfoque basado en Movimientos (Best Practice: Todo flujo de dinero debe ser un movimiento)
    ingresos = MovimientoCaja.objects.filter(sesion_caja=sesion, tipo='ingreso').aggregate(total=Coalesce(Sum('monto'), Decimal('0')))['total']
    egresos = MovimientoCaja.objects.filter(sesion_caja=sesion, tipo='egreso').aggregate(total=Coalesce(Sum('monto'), Decimal('0')))['total']
    
    return (sesion.monto_inicial + ingresos) - egresos

def _sesion_principal_activa():
    caja = Caja.objects.filter(es_principal=True, activa=True).first()
    if not caja:
        return None
    return SesionCaja.objects.filter(caja=caja, fecha_cierre__isnull=True).order_by('-fecha_apertura').first()

def _get_global_stats():
    """Calcula estadísticas globales para el administrador."""
    hoy = timezone.now().date()
    
    # Ventas del día
    ventas_hoy_qs = Venta.objects.filter(fecha__date=hoy)
    ventas_hoy_monto = ventas_hoy_qs.aggregate(total=Coalesce(Sum('total'), Decimal('0')))['total']
    ventas_hoy_count = ventas_hoy_qs.count()
    
    # Saldo Global persistente: suma de CajaSaldo
    try:
        from .models import CajaSaldo
        saldo_global = CajaSaldo.objects.aggregate(total=Coalesce(Sum('saldo_actual'), Decimal('0')))['total']
        cajas_activas_count = SesionCaja.objects.filter(fecha_cierre__isnull=True).count()
    except Exception:
        sesiones_activas = SesionCaja.objects.filter(fecha_cierre__isnull=True)
        saldo_global = Decimal('0')
        cajas_activas_count = sesiones_activas.count()
        for s in sesiones_activas:
            saldo_global += _get_saldo_sesion(s)
        
    # Traslados pendientes
    traslados_pendientes = SolicitudTrasladoCaja.objects.filter(estado='pendiente').count()
    
    return {
        'ventas_hoy_monto': ventas_hoy_monto,
        'ventas_hoy_count': ventas_hoy_count,
        'saldo_global_tienda': saldo_global,
        'cajas_activas_count': cajas_activas_count,
        'traslados_pendientes': traslados_pendientes,
    }

# ==========================================
# VISTAS PRINCIPALES
# ==========================================

@login_required
def home(request):
    """Dashboard Principal (Adaptado para home.html)."""
    user = request.user
    sesion = _sesion_activa(user)
    caja_asignada = _caja_asignada(user)
    if not caja_asignada:
        try:
            perfil = PerfilUsuario.objects.get(usuario=user)
            if perfil.rol == PerfilUsuario.Rol.ADMIN:
                from .models import Caja
                caja_asignada = Caja.objects.filter(es_principal=True, activa=True).first()
                if not caja_asignada:
                    caja_asignada = Caja.objects.create(nombre='Principal Admin', es_principal=True, activa=True)
        except PerfilUsuario.DoesNotExist:
            pass
    
    # 1. Datos del Operador (Mis Datos)
    mis_datos = {
        'sesion': sesion,
        'saldo_actual': Decimal('0.00'),
        'total_ventas': Decimal('0.00'),
        'monto_inicial': Decimal('0.00'),
        'ultimo_cierre_saldo': Decimal('0.00'),
        'movimientos': [],
        'ingresos_total': Decimal('0.00'),
        'egresos_total': Decimal('0.00')
    }
    
    if sesion:
        mis_datos['monto_inicial'] = sesion.monto_inicial
        mis_datos['total_ventas'] = Venta.objects.filter(sesion_caja=sesion).aggregate(t=Coalesce(Sum('total'), Decimal('0')))['t']
        mis_datos['ingresos_total'] = MovimientoCaja.objects.filter(sesion_caja=sesion, tipo='ingreso').aggregate(total=Coalesce(Sum('monto'), Decimal('0')))['total']
        mis_datos['egresos_total'] = MovimientoCaja.objects.filter(sesion_caja=sesion, tipo='egreso').aggregate(total=Coalesce(Sum('monto'), Decimal('0')))['total']
        mis_datos['movimientos'] = MovimientoCaja.objects.filter(sesion_caja=sesion).order_by('-fecha')[:10]
    else:
        if caja_asignada:
            ultima_cerrada = SesionCaja.objects.filter(caja=caja_asignada, vendedor=request.user, fecha_cierre__isnull=False).order_by('-fecha_cierre').first()
            if ultima_cerrada:
                mis_datos['ultimo_cierre_saldo'] = ultima_cerrada.monto_final

    # Saldo en mano mostrado: usa CajaSaldo persistente
    if caja_asignada:
        try:
            from .models import CajaSaldo
            cs = CajaSaldo.objects.filter(caja=caja_asignada).first()
            mis_datos['saldo_actual'] = getattr(cs, 'saldo_actual', Decimal('0'))
        except Exception:
            if sesion:
                mis_datos['saldo_actual'] = _get_saldo_sesion(sesion)

    # 2. Datos de Administrador (Si aplica)
    es_admin = False
    admin_data = {}
    
    try:
        perfil = PerfilUsuario.objects.get(usuario=user)
        if perfil.rol == PerfilUsuario.Rol.ADMIN:
            es_admin = True
            global_stats = _get_global_stats()
            
            # Monitoreo de cajas detallado
            monitoreo = []
            active_sessions = SesionCaja.objects.filter(fecha_cierre__isnull=True).select_related('vendedor', 'caja')
            for s in active_sessions:
                try:
                    from .models import CajaSaldo
                    cs = CajaSaldo.objects.filter(caja=s.caja).first()
                    saldo_persistente = getattr(cs, 'saldo_actual', Decimal('0'))
                except Exception:
                    saldo_persistente = _get_saldo_sesion(s)
                monitoreo.append({
                    'caja': s.caja.nombre,
                    'vendedor': s.vendedor.username,
                    'saldo': saldo_persistente,
                    'sesion': s
                })
            
            admin_data = {**global_stats, 'monitoreo_cajas': monitoreo}
            
    except PerfilUsuario.DoesNotExist:
        pass

    context = {
        'hoy': timezone.now(),
        'mis_datos': mis_datos,
        'admin_data': admin_data,
        'es_admin': es_admin,
        'caja_asignada': caja_asignada,
    }
    return render(request, 'pos/home.html', context)


@login_required
def recalcular_saldos_cajas(request):
    try:
        perfil = PerfilUsuario.objects.get(usuario=request.user)
        if perfil.rol != PerfilUsuario.Rol.ADMIN:
            return redirect('pos_home')
    except PerfilUsuario.DoesNotExist:
        return redirect('pos_home')

    from .models import CajaSaldo
    cajas = Caja.objects.filter(activa=True).all()
    from django.db.models import Sum
    recalculadas = 0
    for caja in cajas:
        abiertas = list(SesionCaja.objects.filter(caja=caja, fecha_cierre__isnull=True))
        saldo = Decimal('0')
        if abiertas:
            for s in abiertas:
                ingresos = MovimientoCaja.objects.filter(sesion_caja=s, tipo='ingreso').aggregate(s=Coalesce(Sum('monto'), Decimal('0')))['s']
                egresos = MovimientoCaja.objects.filter(sesion_caja=s, tipo='egreso').aggregate(s=Coalesce(Sum('monto'), Decimal('0')))['s']
                saldo += (s.monto_inicial or Decimal('0')) + ingresos - egresos
        else:
            ultima = SesionCaja.objects.filter(caja=caja).order_by('-fecha_cierre', '-fecha_apertura').first()
            if ultima:
                saldo = Decimal(str(ultima.monto_final or 0))
        cs, _ = CajaSaldo.objects.get_or_create(caja=caja)
        cs.saldo_actual = saldo
        cs.ultima_actualizacion = timezone.now()
        cs.save(update_fields=['saldo_actual', 'ultima_actualizacion'])
        recalculadas += 1
    messages.success(request, f"Saldos recalculados para {recalculadas} cajas.")
    return redirect('pos_cajas_admin')


class VentaListView(LoginRequiredMixin, ListView):
    model = Venta
    template_name = 'pos/ventas_list.html'
    context_object_name = 'ventas'
    paginate_by = 20
    ordering = ['-fecha']

    def get_queryset(self):
        return Venta.objects.select_related('cliente', 'vendedor').order_by('-fecha')


class VentaCreateView(LoginRequiredMixin, CreateView):
    model = Venta
    form_class = VentaForm
    template_name = 'pos/venta_form.html'
    
    def dispatch(self, request, *args, **kwargs):
        if not _sesion_activa(request.user):
            messages.warning(request, "Debe abrir caja antes de realizar una venta.")
            return redirect('pos_home')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['clientes'] = list(Cliente.objects.values('id', 'nombre', 'telefono'))
        ctx['categorias'] = list(Categoria.objects.values('id', 'nombre'))
        ctx['productos_init'] = (
            Producto.objects
            .annotate(disponibles=Count('articulos', filter=Q(articulos__estado=ArticuloInventario.Estado.DISPONIBLE)))
            .select_related('categoria')
            .order_by('nombre')[:50]
        )
        return ctx

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        sesion = _sesion_activa(request.user)
        if not sesion:
            return redirect('pos_home')

        items_json = request.POST.get('items_json', '[]')
        cliente_id = request.POST.get('cliente_id') or None
        pago_con_str = request.POST.get('pago_con', '0')
        notas = request.POST.get('notas', '')

        try:
            items = json.loads(items_json)
            pago_con = Decimal(pago_con_str) if pago_con_str else Decimal('0')
        except (json.JSONDecodeError, ValueError):
            messages.error(request, "Error en los datos de la venta.")
            return redirect('pos_venta_nueva')

        if not items and not request.session.get('pos_cart'):
            messages.error(request, "El carrito está vacío.")
            return redirect('pos_venta_nueva')

        subtotal = Decimal('0')
        
        # 1. PROCESAR PRODUCTOS (TIENDA)
        conteo_simple = {}
        articulos_serializados_ids = []
        precio_por_articulo = {}

        for item in items:
            pid = item.get('producto_id')
            aid = item.get('articulo_id')
            cant = int(item.get('cantidad', 0))
            precio = Decimal(str(item.get('precio', 0)))
            
            if aid: 
                articulos_serializados_ids.append(int(aid))
                precio_por_articulo[int(aid)] = precio
                subtotal += precio
            elif pid: 
                conteo_simple[pid] = conteo_simple.get(pid, 0) + cant
                subtotal += (precio * cant)

        # Validar Disponibilidad de Productos
        articulos_objs = []
        if articulos_serializados_ids:
            articulos_objs = list(ArticuloInventario.objects.select_for_update().filter(
                id__in=articulos_serializados_ids, 
                estado=ArticuloInventario.Estado.DISPONIBLE
            ))
            if len(articulos_objs) != len(articulos_serializados_ids):
                messages.error(request, "Uno o más artículos serializados ya no están disponibles.")
                return redirect('pos_venta_nueva')

        for pid, cantidad_req in conteo_simple.items():
            disponibles = ArticuloInventario.objects.filter(
                producto_id=pid, 
                estado=ArticuloInventario.Estado.DISPONIBLE
            ).count()
            if disponibles < cantidad_req:
                prod_nombre = Producto.objects.get(pk=pid).nombre
                messages.error(request, f"Stock insuficiente para {prod_nombre}. Disponible: {disponibles}")
                return redirect('pos_venta_nueva')

        # 2. PROCESAR SERVICIOS (TALLER) - CALCULAR TOTAL
        cart_servicios = request.session.get('pos_cart', [])
        total_servicios = Decimal('0')
        extra_total_servicios_detallado = Decimal('0')
        for svc in cart_servicios:
            total_servicios += Decimal(str(svc.get('total', 0)))
        
        # --- CLASIFICACIÓN DE LA VENTA ---
        tiene_productos = bool(conteo_simple or articulos_serializados_ids)
        tiene_servicios = bool(cart_servicios)
        
        tipo_venta_detectado = Venta.TipoVenta.VENTA 
        concepto_caja = MovimientoCaja.Concepto.VENTA 

        if tiene_servicios and not tiene_productos:
            tipo_venta_detectado = Venta.TipoVenta.SERVICIO
            concepto_caja = MovimientoCaja.Concepto.SERVICIO
        elif tiene_servicios and tiene_productos:
            tipo_venta_detectado = Venta.TipoVenta.MIXTO

        subtotal += total_servicios
        total_venta = subtotal
        
        # 3. CREAR VENTA
        venta = Venta.objects.create(
            cliente_id=cliente_id,
            vendedor=request.user,
            sesion_caja=sesion,
            tipo_venta=tipo_venta_detectado,
            subtotal=subtotal,
            impuestos=0,
            total=total_venta,
            notas=notas
        )

        # 4. REGISTRAR ITEMS Y DESCONTAR INVENTARIO (SOLO PRODUCTOS)
        
        # A) Serializados
        for art in articulos_objs:
            precio_u = precio_por_articulo.get(int(art.id), Decimal(str(getattr(art.producto, 'precio_venta_sugerido', 0) or 0)))
            vi = VentaItem.objects.create(
                venta=venta,
                tipo=VentaItem.Tipo.PRODUCTO,
                producto=art.producto,
                cantidad=1,
                precio_unitario=precio_u,
                total_precio=precio_u
            )
            art.estado = ArticuloInventario.Estado.VENDIDO
            art.venta = venta
            art.save()
            try:
                KardexMovimiento.objects.create(
                    producto=art.producto,
                    tipo=KardexMovimiento.Tipo.SALIDA_VENTA,
                    cantidad=1,
                    costo_unitario=art.costo_adquisicion,
                    costo_total=art.costo_adquisicion,
                    referencia_modelo='VentaItem',
                    referencia_id=vi.id,
                    notas=f"Venta #{venta.id} - Artículo {art.id}"
                )
            except Exception:
                pass

        # B) Productos Simples
        for pid, cantidad in conteo_simple.items():
            item_data = next((x for x in items if x.get('producto_id') == pid), {})
            precio_u = Decimal(str(item_data.get('precio', 0)))
            
            vi = VentaItem.objects.create(
                venta=venta,
                tipo=VentaItem.Tipo.PRODUCTO,
                producto_id=pid,
                cantidad=cantidad,
                precio_unitario=precio_u,
                total_precio=precio_u * cantidad
            )
            
            arts_to_update = ArticuloInventario.objects.filter(
                producto_id=pid, 
                estado=ArticuloInventario.Estado.DISPONIBLE
            ).order_by('id')[:cantidad]
            
            for a in arts_to_update:
                a.estado = ArticuloInventario.Estado.VENDIDO
                a.venta = venta
                a.save()
                try:
                    KardexMovimiento.objects.create(
                        producto_id=pid,
                        tipo=KardexMovimiento.Tipo.SALIDA_VENTA,
                        cantidad=1,
                        costo_unitario=a.costo_adquisicion,
                        costo_total=a.costo_adquisicion,
                        referencia_modelo='VentaItem',
                        referencia_id=vi.id,
                        notas=f"Venta #{venta.id} - Producto {pid}"
                    )
                except Exception:
                    pass

        # C) SERVICIOS ENVIADOS DESDE TALLER (Registrar ingresos y repuestos como ventas)
        for svc in cart_servicios:
            orden_id = svc.get('orden_id')
            extra_total = Decimal('0')
            try:
                orden = OrdenServicio.objects.select_related('cliente').get(pk=orden_id)
            except OrdenServicio.DoesNotExist:
                orden = None

            if orden:
                # Registrar productos usados en la OT como líneas de venta (solo para ingresos)
                for it in orden.items.select_related('producto').all():
                    try:
                        precio_u = Decimal(str(getattr(it.producto, 'precio_venta_sugerido', 0) or 0))
                    except Exception:
                        precio_u = Decimal('0')
                    if precio_u <= 0:
                        try:
                            precio_u = Decimal(str(it.costo_unitario or 0))
                        except Exception:
                            precio_u = Decimal('0')
                    total_linea = (precio_u * Decimal(int(it.cantidad or 0)))
                    if total_linea > 0:
                        VentaItem.objects.create(
                            venta=venta,
                            tipo=VentaItem.Tipo.PRODUCTO,
                            producto_id=it.producto_id,
                            cantidad=int(it.cantidad or 0),
                            precio_unitario=precio_u,
                            total_precio=total_linea,
                        )
                        extra_total += total_linea

                # Registrar servicios (mano de obra) como líneas de venta
                for sv in orden.servicios.select_related('servicio').all():
                    total_linea = Decimal(str(sv.total_precio or 0))
                    precio_u = Decimal(str(sv.precio_unitario or 0))
                    if total_linea > 0:
                        VentaItem.objects.create(
                            venta=venta,
                            tipo=VentaItem.Tipo.SERVICIO,
                            orden_servicio_id=orden.id,
                            cantidad=int(sv.cantidad or 1),
                            precio_unitario=precio_u,
                            total_precio=total_linea,
                        )
                        extra_total += total_linea

                # Actualizar clasificación y totales de la venta
                if extra_total > 0:
                    if venta.tipo_venta == Venta.TipoVenta.SERVICIO and any(True for _ in orden.items.all()):
                        venta.tipo_venta = Venta.TipoVenta.MIXTO
                    extra_total_servicios_detallado += extra_total
                    venta.save(update_fields=['tipo_venta'])

                # Cerrar la orden de taller para que no quede pendiente
                try:
                    orden.estado = OrdenServicio.Estado.ENTREGADO
                    if not orden.fecha_entrega:
                        orden.fecha_entrega = timezone.now()
                    orden.save(update_fields=['estado', 'fecha_entrega'])
                except Exception:
                    pass

            else:
                # Si no se pudo cargar la orden, registrar al menos el monto total enviado
                monto_svc = Decimal(str(svc.get('total', 0)))
                if monto_svc > 0:
                    VentaItem.objects.create(
                        venta=venta,
                        tipo=VentaItem.Tipo.SERVICIO,
                        orden_servicio_id=orden_id,
                        cantidad=1,
                        precio_unitario=monto_svc,
                        total_precio=monto_svc
                    )
                    extra_total_servicios_detallado += monto_svc
                    # totales se ajustarán abajo de forma centralizada

        # Ajustar totales: reemplazar el total agregado por 'cart_servicios' por el desglose detallado
        if total_servicios and extra_total_servicios_detallado:
            venta.subtotal = (venta.subtotal or Decimal('0')) - total_servicios + extra_total_servicios_detallado
            venta.total = (venta.total or Decimal('0')) - total_servicios + extra_total_servicios_detallado
            venta.save(update_fields=['subtotal', 'total'])

        # 5. MOVIMIENTO DE CAJA
        MovimientoCaja.objects.create(
            sesion_caja=sesion,
            usuario=request.user,
            tipo='ingreso',
            concepto=concepto_caja,
            monto=venta.total,
            referencia_modelo='Venta',
            referencia_id=venta.id,
            notas=f"{venta.get_tipo_venta_display()} #{venta.id}"
        )

        # Limpieza
        request.session['pos_cart'] = []
        request.session.modified = True

        cambio = pago_con - (venta.total or Decimal('0'))
        if pago_con > 0 and cambio < 0:
             messages.warning(request, "El monto pagado es menor al total.")

        accion = request.POST.get('accion')
        url_detalle = reverse('pos_venta_detalle', args=[venta.id])
        
        messages.success(request, "Transacción registrada correctamente.")
        
        if accion == 'facturar_imprimir':
            return redirect(f"{url_detalle}?print=1")
        return redirect(url_detalle)


@login_required
def venta_detalle(request, pk):
    venta = get_object_or_404(Venta.objects.select_related('cliente', 'vendedor'), pk=pk)
    items = venta.items.all().select_related('producto', 'orden_servicio')
    return render(request, 'pos/venta_detalle.html', {
        'venta': venta, 
        'items': items,
        'auto_print': request.GET.get('print') == '1'
    })

# ==========================================
# GESTIÓN DE CAJA (Apertura, Cierre, Movimientos)
# ==========================================

@login_required
def abrir_caja(request):
    if request.method == 'POST':
        # Verificar si ya tiene caja abierta
        if _sesion_activa(request.user):
            messages.warning(request, "Ya tienes una sesión activa.")
            return redirect('pos_home')

        monto = Decimal(request.POST.get('monto_inicial', '0'))
        
        # Determinar caja
        caja = _caja_asignada(request.user)
        
        # Fallback para admin: usar/crear caja principal y AUTOASIGNARLA
        if not caja:
            try:
                perfil = PerfilUsuario.objects.get(usuario=request.user)
                if perfil.rol == PerfilUsuario.Rol.ADMIN:
                    caja = Caja.objects.filter(es_principal=True, activa=True).first()
                    if not caja:
                        caja = Caja.objects.create(nombre='Principal Admin', es_principal=True, activa=True)
                    # No asignamos permanentemente la principal a un admin; se usa como recurso compartido
            except PerfilUsuario.DoesNotExist:
                pass
        
        if not caja:
            messages.error(request, "No tienes caja asignada. Contacta al administrador.")
            return redirect('pos_home')

        # Bloqueo: solo una sesión abierta por caja a la vez
        existe_sesion_caja = SesionCaja.objects.filter(caja=caja, fecha_cierre__isnull=True).exists()
        if existe_sesion_caja:
            messages.error(request, f"La caja '{caja.nombre}' ya tiene una sesión abierta. Usa esa sesión o cierra antes de abrir otra.")
            return redirect('pos_home')

        # Administrador abriendo Caja Principal: no pedir monto; usar saldo previo
        try:
            perfil = PerfilUsuario.objects.get(usuario=request.user)
            if getattr(caja, 'es_principal', False) and perfil.rol == PerfilUsuario.Rol.ADMIN:
                ultima_cerrada = (
                    SesionCaja.objects
                    .filter(caja=caja, fecha_cierre__isnull=False)
                    .order_by('-fecha_cierre')
                    .first()
                )
                monto = getattr(ultima_cerrada, 'monto_final', Decimal('0')) or Decimal('0')
        except PerfilUsuario.DoesNotExist:
            pass
        
        # Vendedor en caja operativa: si hubo saldo final previo, exigir arrastre o traslado
        try:
            perfil = PerfilUsuario.objects.get(usuario=request.user)
            if not getattr(caja, 'es_principal', False):
                ultima_cerrada = (
                    SesionCaja.objects
                    .filter(caja=caja, vendedor=request.user, fecha_cierre__isnull=False)
                    .order_by('-fecha_cierre')
                    .first()
                )
                if ultima_cerrada and (ultima_cerrada.monto_final or 0) > 0:
                    hubo_traslado = MovimientoCaja.objects.filter(
                        referencia_modelo='CierreSesionCaja', referencia_id=ultima_cerrada.id
                    ).exists()
                    if not hubo_traslado:
                        abrir_cero = request.POST.get('abrir_cero') == '1'
                        if abrir_cero and monto == 0:
                            principal_sesion = _sesion_principal_activa()
                            if not principal_sesion:
                                messages.error(request, "Abra la Caja Principal para poder registrar el traslado y abrir en cero.")
                                return redirect('pos_home')
                            ya_registrado = MovimientoCaja.objects.filter(referencia_modelo='CierreSesionCaja', referencia_id=ultima_cerrada.id).exists()
                            if not ya_registrado:
                                MovimientoCaja.objects.create(
                                    sesion_caja=ultima_cerrada,
                                    usuario=request.user,
                                    tipo='egreso',
                                    concepto='gasto',
                                    monto=ultima_cerrada.monto_final,
                                    referencia_modelo='CierreSesionCaja',
                                    referencia_id=ultima_cerrada.id,
                                    notas=f"Entrega a Principal por cierre #{ultima_cerrada.id}"
                                )
                                MovimientoCaja.objects.create(
                                    sesion_caja=principal_sesion,
                                    usuario=request.user,
                                    tipo='ingreso',
                                    concepto='ingreso_manual',
                                    monto=ultima_cerrada.monto_final,
                                    referencia_modelo='CierreSesionCaja',
                                    referencia_id=ultima_cerrada.id,
                                    notas=f"Recepción desde {caja.nombre} cierre #{ultima_cerrada.id}"
                                )
                                messages.success(request, "Traslado registrado a Principal. Apertura en cero habilitada.")
                        else:
                            if monto == 0:
                                messages.error(request, "No puede abrir en CERO: registre traslado del saldo anterior o arrástrelo como fondo inicial.")
                                return redirect('pos_home')
                            if monto != ultima_cerrada.monto_final:
                                messages.error(request, "Fondo inicial distinto al saldo final previo. Registre traslado a Principal o use el mismo monto.")
                                return redirect('pos_home')
        except PerfilUsuario.DoesNotExist:
            pass
        # Si aún así se intenta abrir principal y hubo saldo previo>0 con monto 0, bloquear
        if getattr(caja, 'es_principal', False) and monto == 0:
            ultima_cerrada = (
                SesionCaja.objects
                .filter(caja=caja, fecha_cierre__isnull=False)
                .order_by('-fecha_cierre')
                .first()
            )
            if ultima_cerrada and (ultima_cerrada.monto_final or 0) > 0:
                messages.error(request, "La Caja Principal no puede abrir en cero si existe saldo previo.")
                return redirect('pos_home')

        # Ajustar monto inicial de la sesión para que coincida con CajaSaldo (no menor)
        try:
            from .models import CajaSaldo
            cs = CajaSaldo.objects.filter(caja=caja).first()
            if cs:
                saldo_persistente = Decimal(str(cs.saldo_actual or 0))
                if monto < saldo_persistente:
                    messages.warning(request, f"Monto inicial ajustado al saldo de caja (C$ {saldo_persistente}).")
                monto = saldo_persistente
        except Exception:
            pass

        sesion = SesionCaja.objects.create(
            vendedor=request.user,
            caja=caja,
            fecha_apertura=timezone.now(),
            monto_inicial=monto
        )
        messages.success(request, f"Sesión iniciada en {caja.nombre} con C$ {monto}")

        # Actualizar saldo persistente para la caja al abrir (refleja saldo en mano)
        from .models import CajaSaldo
        cs, _ = CajaSaldo.objects.get_or_create(caja=caja)
        cs.saldo_actual = monto
        cs.ultima_actualizacion = timezone.now()
        cs.save(update_fields=['saldo_actual', 'ultima_actualizacion'])

        # Advertencia: apertura en cero con cierre anterior con efectivo sin traslado
        if monto == 0:
            ultima_cerrada = (
                SesionCaja.objects
                .filter(vendedor=request.user, caja=caja, fecha_cierre__isnull=False)
                .order_by('-fecha_cierre')
                .first()
            )
            if ultima_cerrada and (ultima_cerrada.monto_final or 0) > 0:
                hubo_traslado = MovimientoCaja.objects.filter(
                    referencia_modelo='CierreSesionCaja', referencia_id=ultima_cerrada.id
                ).exists()
                if not hubo_traslado:
                    messages.warning(request, "Apertura en cero: no registraste traslado al cerrar la sesión anterior. Considera trasladar saldo a Principal.")
    return redirect('pos_home')

@login_required
def cerrar_caja(request):
    sesion = _sesion_activa(request.user)
    if not sesion:
        return redirect('pos_home')
        
    if request.method == 'POST':
        monto_real = Decimal(request.POST.get('monto_final_real', '0'))
        notas = request.POST.get('notas', '')
        
        saldo_sistema = _get_saldo_sesion(sesion)
        diferencia = monto_real - saldo_sistema
        
        sesion.monto_final = monto_real
        sesion.diferencia = diferencia
        sesion.fecha_cierre = timezone.now()
        sesion.save()

        # Persistir saldo final en CajaSaldo para reflejar cierre
        try:
            from .models import CajaSaldo
            cs, _ = CajaSaldo.objects.get_or_create(caja=sesion.caja)
            cs.saldo_actual = monto_real
            cs.ultima_actualizacion = timezone.now()
            cs.save(update_fields=['saldo_actual', 'ultima_actualizacion'])
        except Exception:
            pass
        
        # Generar contexto para el ticket de cierre
        ingresos = MovimientoCaja.objects.filter(sesion_caja=sesion, tipo='ingreso').aggregate(s=Sum('monto'))['s'] or 0
        egresos = MovimientoCaja.objects.filter(sesion_caja=sesion, tipo='egreso').aggregate(s=Sum('monto'))['s'] or 0
        
        ctx = {
            'caja': sesion.caja,
            'usuario': request.user,
            'fecha': sesion.fecha_cierre,
            'ingresos': ingresos,
            'retiros': egresos,
            'saldo_inicial': sesion.monto_inicial,
            'saldo_final': monto_real,
            'diferencia': diferencia,
            'sesion_id': sesion.id,
            'es_principal': bool(getattr(sesion.caja, 'es_principal', False)),
        }
        return render(request, 'pos/caja_cierre_ticket.html', ctx)
    
    return redirect('pos_home')

@login_required
def registrar_ingreso(request):
    sesion = _sesion_activa(request.user)
    if request.method == 'POST' and sesion:
        try:
            monto = Decimal(request.POST.get('monto', '0'))
            notas = request.POST.get('notas', '')
            if monto > 0:
                MovimientoCaja.objects.create(
                    sesion_caja=sesion,
                    usuario=request.user,
                    tipo='ingreso',
                    concepto='ingreso_manual',
                    monto=monto,
                    notas=notas
                )
                messages.success(request, "Ingreso registrado correctamente.")
        except Exception:
            messages.error(request, "Error al registrar movimiento.")
    return redirect('pos_home')

@login_required
def registrar_gasto(request):
    sesion = _sesion_activa(request.user)
    if request.method == 'POST' and sesion:
        try:
            monto = Decimal(request.POST.get('monto', '0'))
            notas = request.POST.get('notas', '')
            saldo_actual = _get_saldo_sesion(sesion)
            
            if monto > saldo_actual:
                messages.error(request, "Fondos insuficientes para este gasto/retiro.")
            elif monto > 0:
                MovimientoCaja.objects.create(
                    sesion_caja=sesion,
                    usuario=request.user,
                    tipo='egreso',
                    concepto='gasto',
                    monto=monto,
                    notas=notas
                )
                messages.success(request, "Gasto/Retiro registrado correctamente.")
        except Exception:
            messages.error(request, "Error al registrar movimiento.")
    return redirect('pos_home')

# ==========================================
# SOLICITUDES DE TRASLADO
# ==========================================

@login_required
def solicitar_traslado_caja(request):
    sesion = _sesion_activa(request.user)
    if request.method == 'POST' and sesion:
        try:
            if request.user.perfilusuario.rol == PerfilUsuario.Rol.ADMIN:
                messages.info(request, "El administrador no solicita fondos. Usa el panel de Traslados.")
                return redirect('pos_home')
        except Exception:
            pass
        if SolicitudTrasladoCaja.objects.filter(sesion_destino=sesion, estado='pendiente').exists():
            messages.warning(request, "Ya tienes una solicitud de traslado pendiente.")
            return redirect('pos_home')
        monto = Decimal(request.POST.get('monto', '0'))
        notas = request.POST.get('notas', '')
        tipo = (request.POST.get('tipo') or 'ingreso').strip()
        if tipo not in ('ingreso', 'egreso'):
            tipo = 'ingreso'
        
        if monto > 0:
            SolicitudTrasladoCaja.objects.create(
                sesion_destino=sesion,
                solicitante=request.user,
                monto=monto,
                notas=notas,
                tipo=tipo
            )
            messages.success(request, "Solicitud enviada al administrador.")
        else:
            messages.error(request, "Monto inválido.")
            
    return redirect('pos_home')

@login_required
def traslados_admin_list(request):
    if request.user.perfilusuario.rol != PerfilUsuario.Rol.ADMIN:
        return redirect('pos_home')
        
    solicitudes = SolicitudTrasladoCaja.objects.select_related('sesion_destino__caja', 'solicitante').order_by('-fecha_solicitud')
    return render(request, 'pos/traslados_list.html', {'solicitudes': solicitudes})

@login_required
def traslado_aprobar(request, pk):
    sol = get_object_or_404(SolicitudTrasladoCaja, pk=pk)
    try:
        if request.user.perfilusuario.rol != PerfilUsuario.Rol.ADMIN:
            return redirect('pos_home')
    except Exception:
        return redirect('pos_home')
    if request.method == 'GET':
        if sol.estado != 'pendiente':
            messages.info(request, "La solicitud ya fue procesada.")
            return redirect('pos_traslados_admin')
        principal_sesion = _sesion_principal_activa()
        principal_caja = Caja.objects.filter(es_principal=True, activa=True).first()
        if not principal_caja:
            messages.error(request, "No existe Caja Principal activa.")
            return redirect('pos_traslados_admin')

        # Verificar y completar movimientos faltantes de manera atómica
        # Evita estados a medias cuando un movimiento existe y el otro no
        qs = MovimientoCaja.objects.filter(referencia_modelo='SolicitudTrasladoCaja', referencia_id=sol.id)
        existe_principal = principal_sesion and qs.filter(sesion_caja=principal_sesion).exists()
        existe_destino = qs.filter(sesion_caja=sol.sesion_destino).exists()

        # Protección: evitar egreso/ingreso en la misma sesión (cuando destino es principal)
        if principal_sesion and sol.sesion_destino and principal_sesion.id == sol.sesion_destino.id:
            messages.error(request, "El destino del traslado no puede ser la misma sesión de Caja Principal.")
            return redirect('pos_traslados_admin')

        from django.db import transaction
        with transaction.atomic():
            if sol.tipo == 'ingreso':
                # Mueve fondos desde principal hacia la caja destino
                if principal_sesion:
                    saldo_principal = _get_saldo_sesion(principal_sesion)
                    if saldo_principal < sol.monto:
                        messages.error(request, "Fondos insuficientes en la Caja Principal para realizar el traslado.")
                        return redirect('pos_traslados_admin')
                    if not existe_principal:
                        MovimientoCaja.objects.create(
                            sesion_caja=principal_sesion,
                            usuario=request.user,
                            tipo='egreso',
                            concepto='gasto',
                            monto=sol.monto,
                            referencia_modelo='SolicitudTrasladoCaja',
                            referencia_id=sol.id,
                            notas=f"Traslado a caja {sol.sesion_destino.caja.nombre} Ref: #{sol.id}"
                        )
                else:
                    try:
                        from .models import CajaSaldo
                        CajaSaldo.objects.update_or_create(
                            caja=principal_caja,
                            defaults={'ultima_actualizacion': timezone.now()},
                        )
                        CajaSaldo.objects.filter(caja=principal_caja).update(
                            saldo_actual=F('saldo_actual') - sol.monto,
                            ultima_actualizacion=timezone.now(),
                        )
                    except Exception:
                        messages.error(request, "No se pudo ajustar el saldo de Caja Principal.")
                        return redirect('pos_traslados_admin')
                if not existe_destino:
                    MovimientoCaja.objects.create(
                        sesion_caja=sol.sesion_destino,
                        usuario=request.user,
                        tipo='ingreso',
                        concepto='ingreso_manual',
                        monto=sol.monto,
                        referencia_modelo='SolicitudTrasladoCaja',
                        referencia_id=sol.id,
                        notas=f"Traslado Aprobado Ref: #{sol.id}"
                    )
            else:  # egreso solicitado desde caja destino (envía fondos a principal)
                saldo_destino = _get_saldo_sesion(sol.sesion_destino)
                if saldo_destino < sol.monto:
                    messages.error(request, "Fondos insuficientes en la caja para realizar el traslado.")
                    return redirect('pos_traslados_admin')
                if not existe_destino:
                    MovimientoCaja.objects.create(
                        sesion_caja=sol.sesion_destino,
                        usuario=request.user,
                        tipo='egreso',
                        concepto='gasto',
                        monto=sol.monto,
                        referencia_modelo='SolicitudTrasladoCaja',
                        referencia_id=sol.id,
                        notas=f"Traslado hacia Caja Principal Ref: #{sol.id}"
                    )
                if principal_sesion:
                    if not existe_principal:
                        MovimientoCaja.objects.create(
                            sesion_caja=principal_sesion,
                            usuario=request.user,
                            tipo='ingreso',
                            concepto='ingreso_manual',
                            monto=sol.monto,
                            referencia_modelo='SolicitudTrasladoCaja',
                            referencia_id=sol.id,
                            notas=f"Traslado desde caja {sol.sesion_destino.caja.nombre} Ref: #{sol.id}"
                        )
                else:
                    try:
                        from .models import CajaSaldo
                        CajaSaldo.objects.update_or_create(
                            caja=principal_caja,
                            defaults={'ultima_actualizacion': timezone.now()},
                        )
                        CajaSaldo.objects.filter(caja=principal_caja).update(
                            saldo_actual=F('saldo_actual') + sol.monto,
                            ultima_actualizacion=timezone.now(),
                        )
                    except Exception:
                        messages.error(request, "No se pudo ajustar el saldo de Caja Principal.")
                        return redirect('pos_traslados_admin')
        
        sol.estado = 'aprobado'
        sol.aprobador = request.user
        sol.fecha_aprobacion = timezone.now()
        sol.save()
        
        messages.success(request, "Traslado aprobado y fondos añadidos a la caja destino.")
    return redirect('pos_traslados_admin')

@login_required
def traslado_rechazar(request, pk):
    sol = get_object_or_404(SolicitudTrasladoCaja, pk=pk)
    sol.estado = 'rechazado'
    sol.aprobador = request.user
    sol.fecha_aprobacion = timezone.now()
    sol.save()
    messages.info(request, "Solicitud rechazada.")
    return redirect('pos_traslados_admin')

# ==========================================
# ADMINISTRACIÓN DE CAJAS
# ==========================================

@login_required
def cajas_admin_list(request):
    if request.user.perfilusuario.rol != PerfilUsuario.Rol.ADMIN:
        return redirect('pos_home')

    cajas = Caja.objects.select_related('asignada_a').all()
    vendedores = PerfilUsuario.objects.filter(rol=PerfilUsuario.Rol.VENDEDOR, activo=True).select_related('usuario')
    
    # Construir estado de vendedores para el dashboard
    estado_vendedores = []
    for v in vendedores:
        sesion = _sesion_activa(v.usuario)
        caja = _caja_asignada(v.usuario)
        estado_vendedores.append({
            'usuario': v.usuario,
            'perfil': v,
            'caja': caja,
            'sesion': sesion,
            'saldo': _get_saldo_sesion(sesion)
        })
        
    return render(request, 'pos/cajas_admin.html', {
        'cajas': cajas,
        'vendedores': vendedores,
        'estado_vendedores': estado_vendedores
    })

@login_required
def caja_movimientos_admin(request, caja_id: int):
    try:
        perfil = PerfilUsuario.objects.get(usuario=request.user)
        if perfil.rol != PerfilUsuario.Rol.ADMIN:
            return redirect('pos_home')
    except PerfilUsuario.DoesNotExist:
        return redirect('pos_home')

    caja = get_object_or_404(Caja, id=caja_id)
    desde = request.GET.get('desde')
    hasta = request.GET.get('hasta')
    tipo = (request.GET.get('tipo') or '').strip()
    concepto = (request.GET.get('concepto') or '').strip()

    sesion_ids = list(SesionCaja.objects.filter(caja_id=caja.id).values_list('id', flat=True))
    base_qs = MovimientoCaja.objects.select_related('usuario', 'sesion_caja').filter(sesion_caja_id__in=sesion_ids)

    from datetime import datetime
    if desde:
        try:
            d = datetime.strptime(desde, '%Y-%m-%d').date()
            base_qs = base_qs.filter(fecha__date__gte=d)
        except Exception:
            pass
    if hasta:
        try:
            h = datetime.strptime(hasta, '%Y-%m-%d').date()
            base_qs = base_qs.filter(fecha__date__lte=h)
        except Exception:
            pass
    if tipo in ('ingreso', 'egreso'):
        base_qs = base_qs.filter(tipo=tipo)
    if concepto in [c[0] for c in MovimientoCaja.Concepto.choices]:
        base_qs = base_qs.filter(concepto=concepto)
    # Totales deben calcularse sobre el queryset filtrado completo
    ingresos_total = base_qs.filter(tipo='ingreso').aggregate(s=Coalesce(Sum('monto'), Decimal('0')))['s']
    egresos_total = base_qs.filter(tipo='egreso').aggregate(s=Coalesce(Sum('monto'), Decimal('0')))['s']

    # Lista para la tabla (paginación simple por slice)
    movimientos = base_qs.order_by('-fecha')[:500]

    # Saldo actual de la caja (si hay sesión abierta usa esa, si no usa última cerrada)
    try:
        from .models import CajaSaldo
        cs = CajaSaldo.objects.filter(caja=caja).first()
        saldo_actual = getattr(cs, 'saldo_actual', Decimal('0'))
    except Exception:
        abiertas = list(SesionCaja.objects.filter(caja=caja, fecha_cierre__isnull=True))
        if abiertas:
            saldo_actual = sum((_get_saldo_sesion(s) for s in abiertas), Decimal('0'))
        else:
            ultima = SesionCaja.objects.filter(caja=caja).order_by('-fecha_cierre', '-fecha_apertura').first()
            saldo_actual = ultima.monto_final if ultima else Decimal('0')

    return render(request, 'pos/caja_movimientos.html', {
        'caja': caja,
        'movimientos': movimientos,
        'ingresos_total': ingresos_total,
        'egresos_total': egresos_total,
        'saldo_actual': saldo_actual,
        'concepto_choices': MovimientoCaja.Concepto.choices,
        'f_desde': desde,
        'f_hasta': hasta,
        'f_tipo': tipo,
        'f_concepto': concepto,
    })

@login_required
def caja_movimientos_export(request, caja_id: int):
    try:
        perfil = PerfilUsuario.objects.get(usuario=request.user)
        if perfil.rol != PerfilUsuario.Rol.ADMIN:
            return redirect('pos_home')
    except PerfilUsuario.DoesNotExist:
        return redirect('pos_home')

    caja = get_object_or_404(Caja, id=caja_id)
    desde = request.GET.get('desde')
    hasta = request.GET.get('hasta')
    tipo = (request.GET.get('tipo') or '').strip()
    concepto = (request.GET.get('concepto') or '').strip()

    sesion_ids = list(SesionCaja.objects.filter(caja_id=caja.id).values_list('id', flat=True))
    qs = MovimientoCaja.objects.select_related('usuario', 'sesion_caja').filter(sesion_caja_id__in=sesion_ids)

    from datetime import datetime
    if desde:
        try:
            d = datetime.strptime(desde, '%Y-%m-%d').date()
            qs = qs.filter(fecha__date__gte=d)
        except Exception:
            pass
    if hasta:
        try:
            h = datetime.strptime(hasta, '%Y-%m-%d').date()
            qs = qs.filter(fecha__date__lte=h)
        except Exception:
            pass
    if tipo in ('ingreso', 'egreso'):
        qs = qs.filter(tipo=tipo)
    if concepto in [c[0] for c in MovimientoCaja.Concepto.choices]:
        qs = qs.filter(concepto=concepto)

    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    filename = f"Movimientos_{caja.nombre}_{timezone.now().strftime('%Y%m%d_%H%M')}.xlsx"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Movimientos"
    ws.append(['Caja', caja.nombre])
    ws.append(['Generado', timezone.localtime().strftime('%d/%m/%Y %H:%M')])
    ws.append([])
    headers = ['Fecha', 'Tipo', 'Concepto', 'Usuario', 'Monto', 'Notas', 'Ref Modelo', 'Ref ID']
    ws.append(headers)
    for cell in ws[4]:
        cell.font = openpyxl.styles.Font(bold=True)
    for m in qs.order_by('fecha'):
        ws.append([
            timezone.localtime(m.fecha).strftime('%d/%m/%Y %H:%M'),
            m.get_tipo_display(),
            m.get_concepto_display(),
            m.usuario.username,
            m.monto,
            m.notas,
            m.referencia_modelo,
            m.referencia_id,
        ])
    wb.save(response)
    return response

@login_required
def caja_nueva(request):
    if request.method == 'POST':
        nombre = request.POST.get('nombre')
        principal = request.POST.get('es_principal') == 'on'
        caja = Caja.objects.create(nombre=nombre, es_principal=principal)
        # Si es principal, asignarla siempre al administrador
        if principal:
            admin_user = None
            try:
                if request.user.perfilusuario.rol == PerfilUsuario.Rol.ADMIN:
                    admin_user = request.user
                else:
                    pu = PerfilUsuario.objects.filter(rol=PerfilUsuario.Rol.ADMIN, activo=True).select_related('usuario').first()
                    admin_user = pu.usuario if pu else None
            except Exception:
                admin_user = None
            if admin_user:
                caja.asignada_a = admin_user
                caja.save(update_fields=['asignada_a'])
        messages.success(request, "Caja creada.")
    return redirect('pos_cajas_admin')

@login_required
def caja_asignar(request):
    if request.method == 'POST':
        caja = get_object_or_404(Caja, id=request.POST.get('caja_id'))
        uid = request.POST.get('usuario_id')
        if caja.es_principal:
            # Forzar asignación al administrador siempre
            admin_user = None
            try:
                if request.user.perfilusuario.rol == PerfilUsuario.Rol.ADMIN:
                    admin_user = request.user
                else:
                    pu = PerfilUsuario.objects.filter(rol=PerfilUsuario.Rol.ADMIN, activo=True).select_related('usuario').first()
                    admin_user = pu.usuario if pu else None
            except Exception:
                admin_user = None
            caja.asignada_a = admin_user
            messages.info(request, "La caja principal siempre pertenece al administrador.")
        else:
            if uid:
                from django.contrib.auth import get_user_model
                User = get_user_model()
                u = User.objects.get(pk=uid)
                caja.asignada_a = u
                messages.success(request, f"Asignado a {u.username}")
            else:
                caja.asignada_a = None
                messages.info(request, "Caja liberada")
        caja.save()
    return redirect('pos_cajas_admin')

# ==========================================
# HTMX & UTILIDADES POS
# ==========================================

@login_required
def buscar_productos_pos(request):
    """Endpoint HTMX para filtrar tabla de productos."""
    query = request.GET.get('nombre', '').strip()
    cat = request.GET.get('categoria', '')
    
    productos = Producto.objects.all()
    
    if query:
        productos = productos.filter(Q(nombre__icontains=query) | Q(sku__icontains=query))
    if cat:
        productos = productos.filter(categoria_id=cat)
        
    # Optimización: Contar stock disponible
    productos = productos.annotate(
        disponibles=Count('articulos', filter=Q(articulos__estado=ArticuloInventario.Estado.DISPONIBLE)),
        serial_disponible=Count('articulos', filter=Q(articulos__estado=ArticuloInventario.Estado.DISPONIBLE, articulos__imei_1__isnull=False))
    ).order_by('nombre')[:50]
    
    return render(request, 'pos/productos_tbody.html', {'productos': productos})

@login_required
def buscar_articulos_disponibles(request, producto_id):
    """Endpoint HTMX para modal de selección de seriales."""
    articulos = ArticuloInventario.objects.filter(
        producto_id=producto_id,
        estado=ArticuloInventario.Estado.DISPONIBLE
    ).only('id', 'imei_1', 'imei_2', 'color').order_by('color', 'imei_1')[:100]
    
    return render(request, 'pos/articulos_tbody.html', {
        'articulos': articulos, 
        'producto_id': producto_id,
        # Necesitamos pasar info del producto para el JS
        'producto_nombre': Producto.objects.get(pk=producto_id).nombre,
        'producto_precio': Producto.objects.get(pk=producto_id).precio_venta_sugerido
    })

# ==========================================
# CARRITO SERVICIOS TALLER
# ==========================================

@login_required
def enviar_servicio_a_caja(request, orden_id):
    orden = get_object_or_404(OrdenServicio, pk=orden_id)
    
    cart = request.session.get('pos_cart', [])
    # Verificar duplicados
    if not any(item['orden_id'] == orden.id for item in cart):
        cart.append({
            'orden_id': orden.id,
            'descripcion': f"Reparación {orden.equipo_tipo}",
            'total': float(orden.total or 0) # JSON serializable
        })
        request.session['pos_cart'] = cart
        messages.success(request, f"OT #{orden.id} enviada a Caja.")
    
    return redirect('pos_venta_nueva')

# (Las funciones de remove_servicio_carrito y agregar_servicio_al_carrito 
# pueden mantenerse similares si las usas vía HTMX, asegurando actualizar request.session)
@login_required
def reporte_ventas(request):
    tipo = (request.GET.get('tipo') or 'producto').strip()
    desde = (request.GET.get('desde') or '').strip()
    hasta = (request.GET.get('hasta') or '').strip()
    q = (request.GET.get('q') or '').strip()
    vendedor_id = request.GET.get('vendedor')

    base_qs = Venta.objects.select_related('vendedor').all()
    if desde:
        try:
            from datetime import datetime
            d = datetime.strptime(desde, '%Y-%m-%d')
            base_qs = base_qs.filter(fecha__date__gte=d.date())
        except Exception:
            pass
    if hasta:
        try:
            from datetime import datetime
            h = datetime.strptime(hasta, '%Y-%m-%d')
            base_qs = base_qs.filter(fecha__date__lte=h.date())
        except Exception:
            pass
    if vendedor_id and vendedor_id.isdigit():
        base_qs = base_qs.filter(vendedor_id=int(vendedor_id))

    total_ventas = base_qs.aggregate(s=Coalesce(Sum('total'), Decimal('0')))['s']
    total_trans = base_qs.count()

    rows = []
    if tipo == 'producto':
        items = VentaItem.objects.select_related('producto', 'venta').filter(venta__in=base_qs, tipo=VentaItem.Tipo.PRODUCTO)
        if q:
            items = items.filter(Q(producto__nombre__icontains=q) | Q(producto__sku__icontains=q))
        agg = items.values('producto_id', 'producto__nombre', 'producto__sku').annotate(unidades=Sum('cantidad'), monto=Sum('total_precio')).order_by('-monto')[:200]
        rows = list(agg)
    elif tipo == 'vendedor':
        agg = base_qs.values('vendedor_id', 'vendedor__username').annotate(transacciones=Count('id'), monto=Sum('total')).order_by('-monto')[:200]
        rows = list(agg)
    else:
        from django.db.models.functions import TruncDate
        agg = base_qs.annotate(dia=TruncDate('fecha')).values('dia').annotate(transacciones=Count('id'), monto=Sum('total')).order_by('-dia')[:200]
        rows = list(agg)

    usuarios = list(User.objects.values('id', 'username'))
    return render(request, 'pos/reporte_ventas.html', {
        'rows': rows,
        'tipo': tipo,
        'total_ventas': total_ventas,
        'total_trans': total_trans,
        'f_desde': desde,
        'f_hasta': hasta,
        'f_q': q,
        'vendedores': usuarios,
        'f_vendedor': vendedor_id,
    })


@login_required
def reporte_ventas_export(request):
    tipo = (request.GET.get('tipo') or 'producto').strip()
    resp = reporte_ventas(request)
    ctx = resp.context_data if hasattr(resp, 'context_data') else resp.context
    import csv
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="reporte_ventas.csv"'
    writer = csv.writer(response)
    if tipo == 'producto':
        writer.writerow(['Producto', 'SKU', 'Unidades', 'Monto'])
        for r in ctx['rows']:
            writer.writerow([r.get('producto__nombre'), r.get('producto__sku'), r.get('unidades'), r.get('monto')])
    elif tipo == 'vendedor':
        writer.writerow(['Vendedor', 'Transacciones', 'Monto'])
        for r in ctx['rows']:
            writer.writerow([r.get('vendedor__username'), r.get('transacciones'), r.get('monto')])
    else:
        writer.writerow(['Día', 'Transacciones', 'Monto'])
        for r in ctx['rows']:
            writer.writerow([r.get('dia'), r.get('transacciones'), r.get('monto')])
    return response
@login_required
def caja_cierre_trasladar_principal(request, sesion_id: int):
    sesion = get_object_or_404(SesionCaja, pk=sesion_id)
    if sesion.fecha_cierre is None:
        messages.error(request, "La sesión aún no está cerrada.")
        return redirect('pos_home')
    if getattr(sesion.caja, 'es_principal', False):
        messages.info(request, "La Caja Principal no requiere traslado al cierre.")
        return redirect('pos_home')
    monto = sesion.monto_final or Decimal('0')
    if monto <= 0:
        messages.error(request, "No hay saldo para trasladar.")
        return redirect('pos_home')

    # Idempotencia: evitar duplicar traslado
    ya_registrado = MovimientoCaja.objects.filter(referencia_modelo='CierreSesionCaja', referencia_id=sesion.id).exists()
    if ya_registrado:
        messages.info(request, "El traslado de cierre ya fue registrado.")
        return redirect('pos_home')

    principal_sesion = _sesion_principal_activa()
    if not principal_sesion:
        # Crear solicitud pendiente si principal no está abierta
        SolicitudTrasladoCaja.objects.create(
            sesion_destino=sesion, # destino usa el campo existente; marcaremos tipo egreso
            solicitante=request.user,
            monto=monto,
            notas=f"Traslado por cierre de sesión #{sesion.id}",
            tipo=SolicitudTrasladoCaja.Tipo.EGRESO,
            estado=SolicitudTrasladoCaja.Estado.PENDIENTE,
        )
        messages.warning(request, "Principal no está abierta. Se creó una solicitud de traslado pendiente.")
        return redirect('pos_home')

    # Registrar egreso en sesión cerrada y ingreso en principal con referencia
    MovimientoCaja.objects.create(
        sesion_caja=sesion,
        usuario=request.user,
        tipo='egreso',
        concepto='gasto',
        monto=monto,
        referencia_modelo='CierreSesionCaja',
        referencia_id=sesion.id,
        notas=f"Entrega a Principal por cierre #{sesion.id}"
    )
    MovimientoCaja.objects.create(
        sesion_caja=principal_sesion,
        usuario=request.user,
        tipo='ingreso',
        concepto='ingreso_manual',
        monto=monto,
        referencia_modelo='CierreSesionCaja',
        referencia_id=sesion.id,
        notas=f"Recepción desde {sesion.caja.nombre} cierre #{sesion.id}"
    )
    messages.success(request, "Traslado registrado en Principal.")
    return redirect('pos_home')
