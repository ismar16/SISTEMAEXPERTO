import json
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
from inventario.models import Producto, ArticuloInventario, Categoria
from crm.models import Cliente
from taller.models import OrdenServicio
from .forms import VentaForm

logger = logging.getLogger(__name__)

# ==========================================
# HELPERS (Cálculos Financieros)
# ==========================================

def _sesion_activa(user):
    """Retorna la sesión de caja abierta del usuario o None."""
    if not user.is_authenticated:
        return None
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

def _get_global_stats():
    """Calcula estadísticas globales para el administrador."""
    hoy = timezone.now().date()
    
    # Ventas del día
    ventas_hoy_qs = Venta.objects.filter(fecha__date=hoy)
    ventas_hoy_monto = ventas_hoy_qs.aggregate(total=Coalesce(Sum('total'), Decimal('0')))['total']
    ventas_hoy_count = ventas_hoy_qs.count()
    
    # Saldo Global (Suma de efectivo en todas las cajas activas + caja fuerte si aplica)
    # Calculamos saldo de cada sesión activa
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
    
    # 1. Datos del Operador (Mis Datos)
    mis_datos = {
        'sesion': sesion,
        'saldo_actual': Decimal('0.00'),
        'total_ventas': Decimal('0.00'),
        'monto_inicial': Decimal('0.00'),
        'movimientos': []
    }
    
    if sesion:
        mis_datos['saldo_actual'] = _get_saldo_sesion(sesion)
        mis_datos['monto_inicial'] = sesion.monto_inicial
        mis_datos['total_ventas'] = Venta.objects.filter(sesion_caja=sesion).aggregate(t=Coalesce(Sum('total'), Decimal('0')))['t']
        mis_datos['movimientos'] = MovimientoCaja.objects.filter(sesion_caja=sesion).order_by('-fecha')[:10]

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
                monitoreo.append({
                    'caja': s.caja.nombre,
                    'vendedor': s.vendedor.username,
                    'saldo': _get_saldo_sesion(s),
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
        
        # Carga inicial optimizada
        ctx['clientes'] = list(Cliente.objects.values('id', 'nombre', 'telefono'))
        ctx['categorias'] = list(Categoria.objects.values('id', 'nombre'))
        
        # Productos iniciales (Top 50 por nombre)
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

        # Variables para totales
        subtotal = Decimal('0')
        
        # 1. Procesar Items y Validar Stock
        # Agrupamos items NO serializados para verificar cantidad total
        conteo_simple = {}
        articulos_serializados_ids = []

        for item in items:
            pid = item.get('producto_id')
            aid = item.get('articulo_id')
            cant = int(item.get('cantidad', 0))
            precio = Decimal(str(item.get('precio', 0)))
            
            if aid: # Es serializado
                articulos_serializados_ids.append(int(aid))
                subtotal += precio
            elif pid: # Es simple
                conteo_simple[pid] = conteo_simple.get(pid, 0) + cant
                subtotal += (precio * cant)

        # Validar Serializados (Locking row for update)
        articulos_objs = []
        if articulos_serializados_ids:
            articulos_objs = list(ArticuloInventario.objects.select_for_update().filter(
                id__in=articulos_serializados_ids, 
                estado=ArticuloInventario.Estado.DISPONIBLE
            ))
            if len(articulos_objs) != len(articulos_serializados_ids):
                messages.error(request, "Uno o más artículos serializados ya no están disponibles.")
                return redirect('pos_venta_nueva')

        # Validar Stock Simple
        for pid, cantidad_req in conteo_simple.items():
            disponibles = ArticuloInventario.objects.filter(
                producto_id=pid, 
                estado=ArticuloInventario.Estado.DISPONIBLE
            ).count()
            if disponibles < cantidad_req:
                prod_nombre = Producto.objects.get(pk=pid).nombre
                messages.error(request, f"Stock insuficiente para {prod_nombre}. Disponible: {disponibles}")
                return redirect('pos_venta_nueva')

        # 2. Procesar Servicios (Desde Sesión)
        cart_servicios = request.session.get('pos_cart', [])
        total_servicios = Decimal('0')
        for svc in cart_servicios:
            total_servicios += Decimal(str(svc.get('total', 0)))
        
        subtotal += total_servicios
        total_venta = subtotal # + impuestos si aplica
        
        # 3. Crear Venta
        venta = Venta.objects.create(
            cliente_id=cliente_id,
            vendedor=request.user,
            sesion_caja=sesion,
            subtotal=subtotal,
            impuestos=0,
            total=total_venta,
            notas=notas
        )

        # 4. Crear VentaItems y Descontar Inventario
        
        # A) Serializados
        for art in articulos_objs:
            VentaItem.objects.create(
                venta=venta,
                tipo=VentaItem.Tipo.PRODUCTO,
                producto=art.producto,
                cantidad=1,
                precio_unitario=art.producto.precio_venta_sugerido, # O precio real venta
                total_precio=art.producto.precio_venta_sugerido
            )
            art.estado = ArticuloInventario.Estado.VENDIDO
            art.venta = venta
            art.save()

        # B) Productos Simples (FIFO strategy simple)
        for pid, cantidad in conteo_simple.items():
            # Buscar precio del item en el JSON original para exactitud
            item_data = next((x for x in items if x.get('producto_id') == pid), {})
            precio_u = Decimal(str(item_data.get('precio', 0)))
            
            VentaItem.objects.create(
                venta=venta,
                tipo=VentaItem.Tipo.PRODUCTO,
                producto_id=pid,
                cantidad=cantidad,
                precio_unitario=precio_u,
                total_precio=precio_u * cantidad
            )
            
            # Marcar Artículos como vendidos
            arts_to_update = ArticuloInventario.objects.filter(
                producto_id=pid, 
                estado=ArticuloInventario.Estado.DISPONIBLE
            ).order_by('id')[:cantidad]
            
            for a in arts_to_update:
                a.estado = ArticuloInventario.Estado.VENDIDO
                a.venta = venta
                a.save()

        # C) Servicios
        for svc in cart_servicios:
            monto_svc = Decimal(str(svc.get('total', 0)))
            VentaItem.objects.create(
                venta=venta,
                tipo=VentaItem.Tipo.SERVICIO,
                orden_servicio_id=svc.get('orden_id'),
                cantidad=1,
                precio_unitario=monto_svc,
                total_precio=monto_svc
            )

        # 5. Registrar Movimiento de Dinero (Ingreso)
        MovimientoCaja.objects.create(
            sesion_caja=sesion,
            usuario=request.user,
            tipo='ingreso',
            concepto='venta',
            monto=total_venta,
            referencia_modelo='Venta',
            referencia_id=venta.id,
            notas=f"Venta POS #{venta.id}"
        )

        # Limpiar carrito de servicios
        request.session['pos_cart'] = []
        request.session.modified = True

        # Validación de pago
        cambio = pago_con - total_venta
        if pago_con > 0 and cambio < 0:
             messages.warning(request, "El monto pagado es menor al total. Se registró la venta pero revise el saldo.")

        accion = request.POST.get('accion')
        url_detalle = reverse('pos_venta_detalle', args=[venta.id])
        
        messages.success(request, "Venta realizada con éxito.")
        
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
        
        # Fallback para admin si no tiene asignación
        if not caja and request.user.perfilusuario.rol == PerfilUsuario.Rol.ADMIN:
             caja, _ = Caja.objects.get_or_create(es_principal=True, defaults={'nombre': 'Principal Admin'})
        
        if not caja:
            messages.error(request, "No tienes caja asignada. Contacta al administrador.")
            return redirect('pos_home')

        SesionCaja.objects.create(
            vendedor=request.user,
            caja=caja,
            fecha_apertura=timezone.now(),
            monto_inicial=monto
        )
        messages.success(request, f"Sesión iniciada en {caja.nombre} con C$ {monto}")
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
            'diferencia': diferencia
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
        monto = Decimal(request.POST.get('monto', '0'))
        notas = request.POST.get('notas', '')
        
        if monto > 0:
            SolicitudTrasladoCaja.objects.create(
                sesion_destino=sesion,
                solicitante=request.user,
                monto=monto,
                notas=notas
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
    # Aquí deberías validar si el admin es quien aprueba
    sol = get_object_or_404(SolicitudTrasladoCaja, pk=pk)
    if request.method == 'GET': # O POST idealmente, pero el link es GET en tu html
        # Simplemente cambiamos estado y creamos el ingreso en la caja destino
        # OJO: Idealmente debería salir dinero de una "Caja Principal" (bóveda) como Egreso.
        
        # 1. Egreso de Bóveda (Si implementas lógica de bóveda)
        # ...
        
        # 2. Ingreso en Caja Destino
        MovimientoCaja.objects.create(
            sesion_caja=sol.sesion_destino,
            usuario=request.user, # Admin que aprueba
            tipo='ingreso',
            concepto='ingreso_manual', # O 'traslado'
            monto=sol.monto,
            notas=f"Traslado Aprobado Ref: #{sol.id}"
        )
        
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
def caja_nueva(request):
    if request.method == 'POST':
        nombre = request.POST.get('nombre')
        principal = request.POST.get('es_principal') == 'on'
        Caja.objects.create(nombre=nombre, es_principal=principal)
        messages.success(request, "Caja creada.")
    return redirect('pos_cajas_admin')

@login_required
def caja_asignar(request):
    if request.method == 'POST':
        caja = get_object_or_404(Caja, id=request.POST.get('caja_id'))
        uid = request.POST.get('usuario_id')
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
    
    productos = Producto.objects.filter(activo=True)
    
    if query:
        productos = productos.filter(Q(nombre__icontains=query) | Q(sku__icontains=query))
    if cat:
        productos = productos.filter(categoria_id=cat)
        
    # Optimización: Contar stock disponible
    productos = productos.annotate(
        disponibles=Count('articulos', filter=Q(articulos__estado=ArticuloInventario.Estado.DISPONIBLE))
    ).order_by('nombre')[:50]
    
    return render(request, 'pos/productos_tbody.html', {'productos': productos})

@login_required
def buscar_articulos_disponibles(request, producto_id):
    """Endpoint HTMX para modal de selección de seriales."""
    articulos = ArticuloInventario.objects.filter(
        producto_id=producto_id, 
        estado=ArticuloInventario.Estado.DISPONIBLE
    ).only('id', 'imei_1', 'color')[:100]
    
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