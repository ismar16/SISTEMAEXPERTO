from typing import Any
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.utils import timezone
from django.urls import reverse_lazy
from django.views.generic import ListView, CreateView, UpdateView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q, Count, Q as Qm
from decimal import Decimal, InvalidOperation
import json

from .models import OrdenServicio, OrdenServicioItem, Servicio, OrdenServicioServicio
from usuarios.models import PerfilUsuario
from .forms import OrdenServicioForm, ServicioForm
from inventario.models import Producto, Categoria, KardexMovimiento, ProductoProveedor
from crm.models import Cliente
from tienda_movil.utils import build_producto_query

def home(request):
    """Página principal del módulo Taller"""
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
    # Ya no usamos EstadoReparacion model, usamos TextChoices
    estados_count = len(OrdenServicio.Estado.choices)

    status_counts = {}
    for key, _label in OrdenServicio.Estado.choices:
        status_counts[key] = base_qs.filter(estado=key).count()

    estado = (request.GET.get('estado') or 'todas').strip()
    valid_status = {k: v for k, v in OrdenServicio.Estado.choices}
    qs = base_qs
    if estado in valid_status:
        qs = qs.filter(estado=estado)

    ordenes = qs.select_related('cliente', 'tecnico').order_by('-fecha_ingreso')
    
    # Construir lista para la UI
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
        'estados_definidos': estados_count,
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
        
        # Carga inicial de productos (Top 200) para agilidad
        productos_qs = (
            Producto.objects
            .annotate(stock_disp=Count('articulos', filter=Qm(articulos__estado='disponible')))
            .order_by('nombre')[:200]
        )
        
        # CORRECCIÓN 1: Enviamos el PRECIO DE VENTA al frontend, no el costo.
        productos = [
            {
                'id': p.id,
                'sku': p.sku,
                'nombre': p.nombre,
                # Usamos precio_venta_sugerido para que el ticket salga con el precio al público
                'costo_adquisicion': float(getattr(p, 'precio_venta_sugerido', 0) or 0), 
                'stock': getattr(p, 'stock_disp', 0),
            }
            for p in productos_qs
        ]
        
        from django.core.cache import cache
        clientes = cache.get_or_set('taller_clientes_catalogo', list(Cliente.objects.values('id', 'nombre', 'telefono', 'email')), 300)
        servicios = cache.get_or_set('taller_servicios_catalogo', list(Servicio.objects.filter(activo=True).values('id', 'nombre')), 300)
        categorias = cache.get_or_set('taller_categorias_catalogo', list(Categoria.objects.values('id', 'nombre')), 300)
        rep_cat = Categoria.objects.filter(nombre__iexact='Repuestos').first() or Categoria.objects.filter(nombre__icontains='repuesto').first()
        
        ctx.update({
            'productos': productos, 
            'clientes': clientes, 
            'servicios': servicios, 
            'categorias': categorias, 
            'rep_cat_id': getattr(rep_cat, 'id', None)
        })
        return ctx

    def _consumir_inventario(self, producto_id, cantidad, orden):
        """
        Consume stock automáticamente usando método FIFO (First In, First Out).
        No requiere selección manual de artículos para repuestos.
        """
        from inventario.models import ArticuloInventario, KardexMovimiento
        
        # 1. Buscar los artículos más antiguos disponibles (FIFO)
        articulos = ArticuloInventario.objects.filter(
            producto_id=producto_id, 
            estado=ArticuloInventario.Estado.DISPONIBLE
        ).order_by('fecha_ingreso')[:cantidad]

        costo_total_salida = Decimal(0)
        cantidad_real = 0

        # 2. Marcar artículos como VENDIDOS y sumar sus costos reales
        for art in articulos:
            art.estado = ArticuloInventario.Estado.VENDIDO
            # art.orden_servicio = orden # Descomenta si agregaste el campo a ArticuloInventario
            art.save()
            costo_total_salida += art.costo_adquisicion
            cantidad_real += 1
        
        # 3. Manejo de faltantes (Si el sistema dice que hay stock pero no hay filas)
        if cantidad_real < cantidad:
             faltante = cantidad - cantidad_real
             # Buscamos el último costo promedio conocido para rellenar el valor del faltante
             ultimo_mov = KardexMovimiento.objects.filter(producto_id=producto_id).order_by('-fecha', '-id').first()
             costo_estimado = getattr(ultimo_mov, 'costo_promedio_resultante', 0) or 0
             if costo_estimado == 0:
                 costo_estimado = getattr(ultimo_mov, 'costo_unitario', 0) or 0
             
             costo_total_salida += (Decimal(str(costo_estimado)) * Decimal(faltante))

        # 4. Registrar en KARDEX (Salida interna)
        # Importante: Aquí se registra el COSTO REAL, no el precio de venta que se cobró al cliente.
        ultimo = KardexMovimiento.objects.filter(producto_id=producto_id).order_by('-fecha', '-id').first()
        prev_saldo = int(getattr(ultimo, 'saldo_cantidad_resultante', 0) or 0)
        prev_cpp = getattr(ultimo, 'costo_promedio_resultante', 0)
        
        nuevo_saldo = max(prev_saldo - cantidad, 0)
        costo_unitario_registro = costo_total_salida / Decimal(cantidad) if cantidad > 0 else 0

        KardexMovimiento.objects.create(
            producto_id=producto_id,
            tipo=KardexMovimiento.Tipo.SALIDA_REPARACION,
            cantidad=cantidad,
            costo_unitario=costo_unitario_registro,
            costo_total=costo_total_salida,
            referencia_modelo='OrdenServicio',
            referencia_id=orden.id,
            notas=f'Repuesto Taller · Responsable: {orden.tecnico.username if orden.tecnico else "N/A"} · OT: #{orden.id}',
            saldo_cantidad_resultante=nuevo_saldo,
            costo_promedio_resultante=prev_cpp, 
        )

    def form_valid(self, form):
        response = super().form_valid(form)
        
        items_json = self.request.POST.get('items_json') or '[]'
        servicios_json = self.request.POST.get('servicios_json') or '[]'
        
        items = []
        try: items = json.loads(items_json)
        except: pass
            
        servicios = []
        try: servicios = json.loads(servicios_json)
        except: pass

        # Procesar Repuestos
        for it in items:
            try:
                producto_id = int(it.get('producto_id'))
                cantidad = int(it.get('cantidad', 1))
                
                # CORRECCIÓN 2: Leemos el precio que viene del formulario (Precio Venta)
                # Este 'costo' en el JSON ahora trae el precio_venta_sugerido
                precio_cobrado = Decimal(str(it.get('costo', 0) or 0))
                
                if cantidad > 0:
                    # A. Guardar en la Orden (Lo que ve el cliente y paga)
                    OrdenServicioItem.objects.create(
                        orden=self.object,
                        producto_id=producto_id,
                        cantidad=cantidad,
                        costo_unitario=precio_cobrado, 
                        total_costo=precio_cobrado * Decimal(cantidad),
                    )

                    # B. Descargar del Inventario (Lo que sucede internamente)
                    self._consumir_inventario(producto_id, cantidad, self.object)

            except Exception as e:
                print(f"Error procesando repuesto: {e}")

        # Procesar Servicios
        for sv in servicios:
            try:
                servicio_id = int(sv.get('servicio_id'))
                cantidad = int(sv.get('cantidad', 1))
                precio = Decimal(str(sv.get('precio', 0) or 0)) # Precio unitario
                
                if cantidad > 0:
                    OrdenServicioServicio.objects.create(
                        orden=self.object,
                        servicio_id=servicio_id,
                        cantidad=cantidad,
                        precio_unitario=precio,
                        total_precio=precio * Decimal(cantidad),
                    )
            except Exception as e:
                print(f"Error procesando servicio: {e}")

        self.object.calcular_y_guardar_total()
        return response


# --- FUNCIÓN DE BÚSQUEDA CORREGIDA (PARA EL MODAL) ---

def buscar_productos_taller(request):
    """
    HTMX: Busca productos para agregar a la orden.
    Muestra el STOCK TOTAL disponible y el PRECIO DE VENTA.
    """
    q_str = (request.GET.get('nombre') or request.GET.get('q') or '').strip()
    
    # Construcción simple de query
    q = Q(nombre__icontains=q_str) | Q(sku__icontains=q_str) | Q(marca__icontains=q_str)
    
    # Filtro opcional por categoría si viene en la URL
    cat_id = request.GET.get('categoria')
    if cat_id and cat_id.isdigit():
        q &= Q(categoria_id=int(cat_id))

    productos_qs = (
        Producto.objects
        .filter(q)
        .annotate(stock_disp=Count('articulos', filter=Qm(articulos__estado='disponible')))
        .order_by('nombre')[:50]
    )
    
    resultados = []
    for p in productos_qs:
        # CORRECCIÓN DE PRECIO: Usamos precio_venta_sugerido
        precio_venta = float(getattr(p, 'precio_venta_sugerido', 0) or 0)
        
        # Agregamos a la lista solo si hay stock (opcional)
        resultados.append({
            'id': p.id,
            'sku': p.sku,
            'nombre': p.nombre,
            'detalle': f"{p.marca} {p.modelo}".strip(),
            'precio': precio_venta, # Enviamos precio venta al template
            'stock': getattr(p, 'stock_disp', 0),
        })
        
    template = 'taller/productos_tbody.html'
    if request.GET.get('modal') == '1':
        template = 'taller/productos_modal_tbody.html'
        
    return render(request, template, {'productos': resultados})

    def _consumir_inventario(self, producto_id, cantidad, orden):
        """
        Lógica avanzada de inventario:
        1. Busca artículos 'disponibles' (FIFO).
        2. Cambia su estado a 'VENDIDO'.
        3. Calcula el COSTO REAL de esos artículos específicos.
        4. Registra la salida en el Kardex usando ese costo real (no el precio de venta).
        """
        # Importamos aquí para evitar referencias circulares
        from inventario.models import ArticuloInventario, KardexMovimiento 
        
        # A. Buscar artículos reales disponibles (FIFO: los más viejos primero)
        articulos = ArticuloInventario.objects.filter(
            producto_id=producto_id, 
            estado=ArticuloInventario.Estado.DISPONIBLE
        ).order_by('fecha_ingreso')[:cantidad]

        costo_total_salida = Decimal(0)
        cantidad_real = 0

        # B. Actualizar Artículos (Consumirlos físicamente)
        for art in articulos:
            art.estado = ArticuloInventario.Estado.VENDIDO
            # Opcional: si agregas un campo 'orden_servicio' en ArticuloInventario, descomenta esto:
            # art.orden_servicio = orden 
            art.save()
            
            # Sumamos el costo real que nos costó adquirir este artículo específico
            costo_total_salida += art.costo_adquisicion
            cantidad_real += 1
        
        # C. Manejo de Stock Lógico vs Físico (Fallback)
        # Si el sistema dice que hay stock pero no hay artículos (o faltan), 
        # usamos el Costo Promedio Ponderado (CPP) para el faltante.
        if cantidad_real < cantidad:
             faltante = cantidad - cantidad_real
             # Obtenemos el último costo registrado en Kardex
             ultimo_mov = KardexMovimiento.objects.filter(producto_id=producto_id).order_by('-fecha', '-id').first()
             costo_estimado = getattr(ultimo_mov, 'costo_promedio_resultante', 0) or 0
             if costo_estimado == 0:
                 # Último recurso: costo unitario del último movimiento
                 costo_estimado = getattr(ultimo_mov, 'costo_unitario', 0) or 0
             
             costo_total_salida += (Decimal(str(costo_estimado)) * Decimal(faltante))

        # D. Registrar en Kardex (SALIDA AL COSTO REAL)
        # Obtenemos saldos anteriores para calcular el nuevo saldo
        ultimo = KardexMovimiento.objects.filter(producto_id=producto_id).order_by('-fecha', '-id').first()
        prev_saldo = int(getattr(ultimo, 'saldo_cantidad_resultante', 0) or 0)
        prev_cpp = getattr(ultimo, 'costo_promedio_resultante', 0)
        
        nuevo_saldo = max(prev_saldo - cantidad, 0)
        
        # El costo unitario para el registro de Kardex es el promedio de esta salida específica
        costo_unitario_registro = costo_total_salida / Decimal(cantidad) if cantidad > 0 else 0

        KardexMovimiento.objects.create(
            producto_id=producto_id,
            tipo=KardexMovimiento.Tipo.SALIDA_REPARACION,
            cantidad=cantidad,
            costo_unitario=costo_unitario_registro, # Costo interno real
            costo_total=costo_total_salida,        # Costo total real
            referencia_modelo='OrdenServicio',
            referencia_id=orden.id,
            notas=f'Repuesto Taller · Responsable: {orden.tecnico.username if orden.tecnico else "N/A"} · OT: #{orden.id}',
            saldo_cantidad_resultante=nuevo_saldo,
            costo_promedio_resultante=prev_cpp, # El CPP no suele cambiar en salidas, se mantiene el anterior
        )

    def form_valid(self, form):
        response = super().form_valid(form)
        
        items_json = self.request.POST.get('items_json') or '[]'
        servicios_json = self.request.POST.get('servicios_json') or '[]'
        
        items = []
        try: items = json.loads(items_json)
        except: pass
            
        servicios = []
        try: servicios = json.loads(servicios_json)
        except: pass

        # 1. PROCESAR REPUESTOS (Productos)
        for it in items:
            try:
                producto_id = int(it.get('producto_id'))
                cantidad = int(it.get('cantidad', 1))
                
                # PRECIO DE VENTA (Viene del frontend 'costo', que ahora trae el precio sugerido)
                precio_venta_raw = it.get('costo', it.get('costo_unitario', 0))
                precio_venta = Decimal(str(precio_venta_raw or 0))
                
                if cantidad > 0:
                    # A. Crear Item en la Orden (Cobro al Cliente)
                    OrdenServicioItem.objects.create(
                        orden=self.object,
                        producto_id=producto_id,
                        cantidad=cantidad,
                        costo_unitario=precio_venta, # Guardamos el precio de venta
                        total_costo=precio_venta * Decimal(cantidad),
                    )
                    
                    # B. Consumir Inventario (Contabilidad Interna)
                    self._consumir_inventario(producto_id, cantidad, self.object)
                    
            except Exception as e:
                print(f"Error procesando repuesto en OT: {e}")
                continue

        # 2. PROCESAR SERVICIOS (Mano de obra)
        for sv in servicios:
            try:
                servicio_id = int(sv.get('servicio_id'))
                cantidad = int(sv.get('cantidad', 1))
                precio_raw = sv.get('precio', sv.get('precio_unitario', 0))
                precio = Decimal(str(precio_raw or 0))
                
                if cantidad > 0:
                    total = precio * Decimal(cantidad)
                    OrdenServicioServicio.objects.create(
                        orden=self.object,
                        servicio_id=servicio_id,
                        cantidad=cantidad,
                        precio_unitario=precio,
                        total_precio=total,
                    )
            except Exception as e:
                print(f"Error procesando servicio en OT: {e}")
                continue

        self.object.calcular_y_guardar_total()
        return response

    def _crear_kardex_salida(self, producto_id, cantidad, costo_unitario, orden_id):
        """Registra la salida de repuestos en el Kardex al crear la orden."""
        try:
            ultimo = KardexMovimiento.objects.filter(producto_id=producto_id).order_by('-fecha', '-id').first()
            prev_saldo = int(getattr(ultimo, 'saldo_cantidad_resultante', 0) or 0)
            prev_cpp = float(getattr(ultimo, 'costo_promedio_resultante', 0) or 0)
            
            nuevo_saldo = max(prev_saldo - cantidad, 0)
            # Usar CPP si existe, sino el costo unitario actual
            costo_registro = Decimal(str(prev_cpp)) if prev_cpp > 0 else costo_unitario

            KardexMovimiento.objects.create(
                producto_id=producto_id,
                tipo=KardexMovimiento.Tipo.SALIDA_REPARACION,
                cantidad=cantidad,
                costo_unitario=costo_registro,
                costo_total=costo_registro * Decimal(cantidad),
                referencia_modelo='OrdenServicio',
                referencia_id=orden_id,
                notas='Repuesto usado en Nueva Orden Taller',
                saldo_cantidad_resultante=nuevo_saldo,
                costo_promedio_resultante=prev_cpp, # CPP se mantiene en salida
            )
        except Exception as e:
            print(f"Error creando kardex salida: {e}")

    def form_valid(self, form):
        response = super().form_valid(form)
        
        items_json = self.request.POST.get('items_json') or '[]'
        servicios_json = self.request.POST.get('servicios_json') or '[]'
        
        items = []
        try: items = json.loads(items_json)
        except: pass
            
        servicios = []
        try: servicios = json.loads(servicios_json)
        except: pass

        # Procesar Repuestos
        for it in items:
            try:
                producto_id = int(it.get('producto_id'))
                cantidad = int(it.get('cantidad', 1))
                costo_raw = it.get('costo', it.get('costo_unitario', 0))
                costo = Decimal(str(costo_raw or 0))
                
                if cantidad > 0:
                    total = costo * Decimal(cantidad)
                    OrdenServicioItem.objects.create(
                        orden=self.object,
                        producto_id=producto_id,
                        cantidad=cantidad,
                        costo_unitario=costo,
                        total_costo=total,
                    )
                    # Descontar inventario INMEDIATAMENTE al crear la orden
                    self._consumir_inventario(producto_id, cantidad, self.object)
            except Exception:
                continue

        # Procesar Servicios
        for sv in servicios:
            try:
                servicio_id = int(sv.get('servicio_id'))
                cantidad = int(sv.get('cantidad', 1))
                precio_raw = sv.get('precio', sv.get('precio_unitario', 0))
                precio = Decimal(str(precio_raw or 0))
                
                if cantidad > 0:
                    total = precio * Decimal(cantidad)
                    OrdenServicioServicio.objects.create(
                        orden=self.object,
                        servicio_id=servicio_id,
                        cantidad=cantidad,
                        precio_unitario=precio,
                        total_precio=total,
                    )
            except Exception:
                continue

        self.object.calcular_y_guardar_total()
        return response


class OrdenServicioUpdateView(LoginRequiredMixin, UpdateView):
    model = OrdenServicio
    form_class = OrdenServicioForm
    template_name = 'taller/orden_form.html'
    success_url = reverse_lazy('taller_ordenes')

    def _is_editor(self, user):
        try:
            perfil = PerfilUsuario.objects.get(usuario=user)
            return perfil.activo and perfil.rol in (PerfilUsuario.Rol.TECNICO, PerfilUsuario.Rol.ADMIN)
        except:
            return False

    def _is_locked(self, obj):
        # Bloqueamos edición si ya está entregada o lista para pago
        return obj.estado in (OrdenServicio.Estado.LISTO_PAGO, OrdenServicio.Estado.ENTREGADO)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        
        # 1. Cargar Catálogo de Productos (Con Precio Venta)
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
                'costo_adquisicion': float(getattr(p, 'precio_venta_sugerido', 0) or 0), # CORRECCIÓN: Precio Venta
                'stock': getattr(p, 'stock_disp', 0),
            }
            for p in productos_qs
        ]
        
        # 2. Cargar Catálogos Auxiliares
        from django.core.cache import cache
        clientes = cache.get_or_set('taller_clientes_catalogo', list(Cliente.objects.values('id', 'nombre', 'telefono', 'email')), 300)
        servicios = cache.get_or_set('taller_servicios_catalogo', list(Servicio.objects.filter(activo=True).values('id', 'nombre')), 300)
        categorias = cache.get_or_set('taller_categorias_catalogo', list(Categoria.objects.values('id', 'nombre')), 300)
        rep_cat = Categoria.objects.filter(nombre__iexact='Repuestos').first() or Categoria.objects.filter(nombre__icontains='repuesto').first()

        # 3. Cargar Items Existentes
        items_existentes = [
            {
                'producto_id': it.producto_id,
                'nombre': it.producto.nombre,
                'cantidad': it.cantidad,
                'costo': float(it.costo_unitario or 0),
            }
            for it in self.object.items.select_related('producto').all()
        ]
        servicios_existentes = [
            {
                'servicio_id': sv.servicio_id,
                'nombre': sv.servicio.nombre,
                'cantidad': sv.cantidad,
                'precio': float(sv.precio_unitario or 0),
            }
            for sv in self.object.servicios.select_related('servicio').all()
        ]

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
        # CORRECCIÓN CRÍTICA: Usar field.disabled = True
        # Esto permite que Django valide el formulario correctamente ignorando el input del usuario
        # y usando el valor original de la base de datos.
        
        should_disable_all = (not self._is_editor(self.request.user)) or self._is_locked(self.object)
        
        if should_disable_all:
            for name, field in form.fields.items():
                field.disabled = True
        else:
            # Campos solo lectura durante la edición para técnicos
            general_fields = ['cliente', 'equipo_tipo', 'marca', 'modelo', 'imei_serie', 'passcode', 'patron']
            for f in general_fields:
                if f in form.fields:
                    form.fields[f].disabled = True
        return form
    
    def _gestionar_inventario_edicion(self, producto_id, diferencia, orden):
        """
        Maneja el Kardex y Artículos ante cambios de cantidad.
        diferencia > 0: Consumo (Salida)
        diferencia < 0: Devolución (Entrada)
        """
        if diferencia == 0: return
        
        from inventario.models import ArticuloInventario, KardexMovimiento
        
        producto = Producto.objects.get(pk=producto_id)
        cant_abs = abs(diferencia)
        
        # --- CASO 1: CONSUMO (Se agregaron más repuestos) ---
        if diferencia > 0:
            # Buscar artículos disponibles (FIFO)
            articulos = ArticuloInventario.objects.filter(
                producto_id=producto_id, 
                estado=ArticuloInventario.Estado.DISPONIBLE
            ).order_by('fecha_ingreso')[:cant_abs]
            
            costo_total = Decimal(0)
            real_count = 0
            
            for art in articulos:
                art.estado = ArticuloInventario.Estado.VENDIDO
                art.save()
                costo_total += art.costo_adquisicion
                real_count += 1
            
            # Relleno de costo si falta stock físico
            if real_count < cant_abs:
                faltante = cant_abs - real_count
                last_k = KardexMovimiento.objects.filter(producto_id=producto_id).order_by('-fecha').first()
                costo_est = getattr(last_k, 'costo_promedio_resultante', 0) or 0
                costo_total += (Decimal(str(costo_est)) * Decimal(faltante))
            
            tipo_kardex = KardexMovimiento.Tipo.SALIDA_REPARACION
            notas = f"Adición Taller · Responsable: {orden.tecnico.username if orden.tecnico else 'N/A'} · OT: #{orden.id}"

        # --- CASO 2: DEVOLUCIÓN (Se quitaron repuestos) ---
        else:
            # Intentar 'revivir' artículos VENDIDOS (LIFO)
            articulos_recuperar = ArticuloInventario.objects.filter(
                producto_id=producto_id,
                estado=ArticuloInventario.Estado.VENDIDO
            ).order_by('-fecha_ingreso')[:cant_abs]
            
            costo_total = Decimal(0)
            for art in articulos_recuperar:
                art.estado = ArticuloInventario.Estado.DISPONIBLE
                art.save()
                costo_total += art.costo_adquisicion
            
            # Relleno si no hay suficientes artículos vendidos
            recuperados_count = articulos_recuperar.count()
            if recuperados_count < cant_abs:
                faltante = cant_abs - recuperados_count
                last_k = KardexMovimiento.objects.filter(producto_id=producto_id).order_by('-fecha').first()
                costo_est = getattr(last_k, 'costo_promedio_resultante', 0) or 0
                costo_total += (Decimal(str(costo_est)) * Decimal(faltante))

            tipo_kardex = KardexMovimiento.Tipo.ENTRADA_DEVOLUCION
            notas = f"Devolución Taller · Responsable: {orden.tecnico.username if orden.tecnico else 'N/A'} · OT: #{orden.id}"

        # Registro en Kardex
        ultimo = KardexMovimiento.objects.filter(producto_id=producto_id).order_by('-fecha', '-id').first()
        prev_saldo = int(getattr(ultimo, 'saldo_cantidad_resultante', 0) or 0)
        prev_cpp = getattr(ultimo, 'costo_promedio_resultante', 0)
        
        nuevo_saldo = prev_saldo - diferencia 
        costo_unit_kardex = costo_total / Decimal(cant_abs) if cant_abs > 0 else 0

        KardexMovimiento.objects.create(
            producto_id=producto_id,
            tipo=tipo_kardex,
            cantidad=cant_abs,
            costo_unitario=costo_unit_kardex,
            costo_total=costo_total,
            referencia_modelo='OrdenServicio',
            referencia_id=orden.id,
            notas=notas,
            saldo_cantidad_resultante=nuevo_saldo,
            costo_promedio_resultante=prev_cpp,
        )

    def form_valid(self, form):
        if not self._is_editor(self.request.user):
            messages.error(self.request, 'Edición reservada a Técnicos.')
            return redirect('taller_orden_detalle', pk=self.object.pk)

        if self._is_locked(self.object):
            messages.info(self.request, 'Orden bloqueada para edición.')
            return super().form_valid(form)

        # Auto-fecha de entrega
        if form.instance.estado == OrdenServicio.Estado.ENTREGADO and not self.object.fecha_entrega:
            form.instance.fecha_entrega = timezone.now()

        # --- PROCESAMIENTO DEL CARRITO ---
        cart_submit = (self.request.POST.get('cart_submit') or '0') == '1'
        
        if cart_submit:
            items_json = self.request.POST.get('items_json') or '[]'
            servicios_json = self.request.POST.get('servicios_json') or '[]'
            try: items_data = json.loads(items_json)
            except: items_data = []
            try: servicios_data = json.loads(servicios_json)
            except: servicios_data = []

            # 1. Mapa de items existentes
            db_items_map = {it.producto_id: it for it in self.object.items.all()}
            processed_prods = set()

            # 2. Procesar JSON (Crear / Actualizar)
            for item_dict in items_data:
                try:
                    pid = int(item_dict.get('producto_id'))
                    qty_new = int(item_dict.get('cantidad', 1))
                    precio_venta = Decimal(str(item_dict.get('costo', 0) or 0))
                    
                    processed_prods.add(pid)
                    
                    if pid in db_items_map:
                        # UPDATE
                        existing_item = db_items_map[pid]
                        diff = qty_new - existing_item.cantidad
                        
                        if diff != 0:
                            self._gestionar_inventario_edicion(pid, diff, self.object)
                            
                        existing_item.cantidad = qty_new
                        existing_item.costo_unitario = precio_venta
                        existing_item.total_costo = precio_venta * Decimal(qty_new)
                        existing_item.save()
                    else:
                        # CREATE
                        if qty_new > 0:
                            OrdenServicioItem.objects.create(
                                orden=self.object,
                                producto_id=pid,
                                cantidad=qty_new,
                                costo_unitario=precio_venta,
                                total_costo=precio_venta * Decimal(qty_new)
                            )
                            self._gestionar_inventario_edicion(pid, qty_new, self.object)
                except Exception as e:
                    print(f"Error update item: {e}")

            # 3. Eliminar items ausentes (Devolución)
            for pid, item_obj in db_items_map.items():
                if pid not in processed_prods:
                    self._gestionar_inventario_edicion(pid, -item_obj.cantidad, self.object)
                    item_obj.delete()

            # 4. Servicios (Recrear)
            self.object.servicios.all().delete()
            for sv in servicios_data:
                try:
                    sid = int(sv.get('servicio_id'))
                    qty = int(sv.get('cantidad', 1))
                    precio = Decimal(str(sv.get('precio', 0) or 0))
                    if qty > 0:
                        OrdenServicioServicio.objects.create(
                            orden=self.object, servicio_id=sid, cantidad=qty,
                            precio_unitario=precio, total_precio=precio*qty
                        )
                except Exception:
                    pass
        else:
            messages.warning(self.request, 'No se detectaron cambios en los ítems.')

        response = super().form_valid(form)
        self.object.calcular_y_guardar_total()
        messages.success(self.request, 'Orden actualizada correctamente.')
        accion_caja = (self.request.POST.get('accion_caja') or '').strip()
        if accion_caja == 'enviar':
            try:
                from django.urls import reverse
                return redirect(reverse('pos_enviar_servicio_a_caja', args=[self.object.id]))
            except Exception:
                pass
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
    """HTMX: Buscar órdenes 'Listo para Pago y Retiro'."""
    q = (request.GET.get('q') or '').strip()
    qs = OrdenServicio.objects.filter(estado=OrdenServicio.Estado.LISTO_PAGO)
    if q:
        if q.isdigit():
            qs = qs.filter(id=int(q))
        else:
            qs = qs.filter(cliente__nombre__icontains=q)
    qs = qs.select_related('cliente').order_by('-fecha_actualizacion')[:20]
    return render(request, 'taller/servicios_pendientes.html', {'ordenes': qs})


def buscar_servicios_catalogo(request):
    """HTMX: devuelve filas del catálogo de servicios (Diseño unificado)."""
    q = (request.GET.get('q') or '').strip()
    servicios = Servicio.objects.filter(activo=True).order_by('nombre')
    
    if q:
        servicios = servicios.filter(nombre__icontains=q)
    return render(request, 'taller/servicios_catalogo_tbody.html', {'servicios': servicios})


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


# En taller/views.py

def buscar_productos_taller(request):
    """
    HTMX: Busca productos filtrando por defecto la categoría 'Repuestos'.
    Envía el precio de venta sugerido para la UI.
    """
    q_str = (request.GET.get('nombre') or request.GET.get('q') or '').strip()
    
    # 1. Filtro base por texto (Nombre, SKU, Marca)
    q = Q(nombre__icontains=q_str) | Q(sku__icontains=q_str) | Q(marca__icontains=q_str)
    
    # 2. Filtro de Categoría
    cat_id = request.GET.get('categoria')
    
    if cat_id and cat_id.isdigit():
        # Si la petición trae categoría explícita, la usamos
        q &= Q(categoria_id=int(cat_id))
    else:
        # --- RESTAURADO: Filtro automático por "Repuestos" ---
        # Buscamos la categoría que se llame "Repuestos" o contenga "repuesto"
        rep_cat = Categoria.objects.filter(nombre__iexact='Repuestos').first() or \
                  Categoria.objects.filter(nombre__icontains='repuesto').first()
        
        if rep_cat:
            q &= Q(categoria_id=rep_cat.id)

    # 3. Consulta a Base de Datos
    productos_qs = (
        Producto.objects
        .filter(q)
        .annotate(stock_disp=Count('articulos', filter=Qm(articulos__estado='disponible')))
        .order_by('nombre')[:50]
    )
    
    resultados = []
    for p in productos_qs:
        resultados.append({
            'id': p.id,
            'sku': p.sku,
            'nombre': p.nombre,
            'detalle': f"{p.marca} {p.modelo}".strip(),
            # Precio de venta sugerido (Flotante para cálculos)
            'precio': float(getattr(p, 'precio_venta_sugerido', 0) or 0), 
            'stock': getattr(p, 'stock_disp', 0),
        })
        
    return render(request, 'taller/productos_tbody.html', {'productos': resultados})


def cambiar_estado_orden(request, pk):
    """Permite cambiar el estado de la orden mediante POST."""
    if request.method != 'POST':
        return redirect('taller_ordenes')

    orden = get_object_or_404(OrdenServicio, pk=pk)
    estado = (request.POST.get('estado') or '').strip()
    valid_states = {k for k, _ in OrdenServicio.Estado.choices}
    
    if estado in valid_states:
        orden.estado = estado
        if estado == OrdenServicio.Estado.ENTREGADO and not orden.fecha_entrega:
            orden.fecha_entrega = timezone.now()
        orden.save(update_fields=['estado', 'fecha_entrega', 'fecha_actualizacion'])
        # Reconciliar consumo de repuestos y Kardex si faltara registrar
        try:
            from inventario.models import ArticuloInventario, KardexMovimiento
            # Mapa de cantidades por producto en la orden
            items = list(orden.items.select_related('producto').all())
            por_prod = {}
            for it in items:
                por_prod[it.producto_id] = int(por_prod.get(it.producto_id, 0)) + int(it.cantidad or 0)
            # Mapa de cantidades ya registradas en kardex para esta OT
            registrados = {}
            movs = KardexMovimiento.objects.filter(
                referencia_modelo='OrdenServicio', referencia_id=orden.id,
                tipo=KardexMovimiento.Tipo.SALIDA_REPARACION
            )
            for m in movs:
                pid = getattr(m, 'producto_id', None)
                if pid:
                    registrados[pid] = int(registrados.get(pid, 0)) + int(m.cantidad or 0)
            # Consumir faltantes
            for pid, qty in por_prod.items():
                faltante = max(qty - int(registrados.get(pid, 0) or 0), 0)
                if faltante <= 0:
                    continue
                # FIFO: tomar artículos disponibles reales
                arts = ArticuloInventario.objects.filter(
                    producto_id=pid,
                    estado=ArticuloInventario.Estado.DISPONIBLE
                ).order_by('fecha_ingreso')[:faltante]
                from decimal import Decimal
                costo_total = Decimal(0)
                real = 0
                for a in arts:
                    a.estado = ArticuloInventario.Estado.VENDIDO
                    a.save()
                    costo_total += a.costo_adquisicion
                    real += 1
                if real < faltante:
                    last = KardexMovimiento.objects.filter(producto_id=pid).order_by('-fecha', '-id').first()
                    est = getattr(last, 'costo_promedio_resultante', 0) or getattr(last, 'costo_unitario', 0) or 0
                    costo_total += (Decimal(str(est)) * Decimal(faltante - real))
                # Registrar salida en Kardex
                ultimo = KardexMovimiento.objects.filter(producto_id=pid).order_by('-fecha', '-id').first()
                prev_saldo = int(getattr(ultimo, 'saldo_cantidad_resultante', 0) or 0)
                prev_cpp = getattr(ultimo, 'costo_promedio_resultante', 0)
                nuevo_saldo = max(prev_saldo - faltante, 0)
                costo_unit = costo_total / Decimal(faltante) if faltante > 0 else 0
                KardexMovimiento.objects.create(
                    producto_id=pid,
                    tipo=KardexMovimiento.Tipo.SALIDA_REPARACION,
                    cantidad=faltante,
                    costo_unitario=costo_unit,
                    costo_total=costo_total,
                    referencia_modelo='OrdenServicio',
                    referencia_id=orden.id,
                    notas=f'Reconciliación consumo Taller · OT #{orden.id}',
                    saldo_cantidad_resultante=nuevo_saldo,
                    costo_promedio_resultante=prev_cpp,
                )
        except Exception:
            pass
        messages.success(request, f"OT #{orden.id} actualizada a '{orden.get_estado_display()}'.")
    else:
        messages.error(request, 'Estado inválido.')
        
    return redirect('taller_ordenes')
