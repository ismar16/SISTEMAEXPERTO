from django.contrib.auth.decorators import login_required
from django.shortcuts import render


@login_required
def dashboard(request):
    """Vista principal del Sistema Experto.
    Muestra dominios, filtros y acceso rápido a ejecución y reglas.
    """
    context = {
        'engine_status': 'Listo',
        'domains': [
            {'key': 'inventario', 'label': 'Inventario'},
            {'key': 'taller', 'label': 'Taller'},
            {'key': 'ventas', 'label': 'Ventas'},
        ],
    }
    return render(request, 'se/dashboard.html', context)


@login_required
def ejecucion(request):
    """Ejecución del motor para el dominio Inventario (prototipo).
    Por ahora, simula recomendaciones básicas y muestra estructura de salida.
    """
    from .engine.inventario import ejecutar_inventario
    recomendaciones = ejecutar_inventario()
    if not recomendaciones:
        try:
            from predicciones.models import RecomendacionCompra, RiesgoStockout
            recs = []
            for rc in RecomendacionCompra.objects.select_related('producto').filter(cantidad_sugerida__gt=0).order_by('-cantidad_sugerida')[:10]:
                recs.append({
                    'titulo': f"Comprar {getattr(rc.producto, 'nombre', '')}",
                    'detalle': f"Sugerido {int(getattr(rc, 'cantidad_sugerida', 0) or 0)} ({getattr(rc, 'horizonte', '')})",
                })
            if len(recs) < 5:
                for r in RiesgoStockout.objects.select_related('producto').order_by('-prob_riesgo')[:10]:
                    recs.append({
                        'titulo': f"Riesgo de quiebre: {getattr(r.producto, 'nombre', '')}",
                        'detalle': f"Prob {float(getattr(r, 'prob_riesgo', 0) or 0):.2f} · ROP {int(getattr(r, 'punto_reorden', 0) or 0)} · {int(getattr(r, 'horizonte_dias', 0) or 0)}d",
                    })
            recomendaciones = recs
        except Exception:
            recomendaciones = []
        if not recomendaciones:
            try:
                from inventario.models import Producto, KardexMovimiento
                from django.utils import timezone
                from datetime import timedelta
                from django.db.models import Sum
                hoy = timezone.now()
                inicio = hoy - timedelta(days=30)
                recs2 = []
                for p in Producto.objects.all():
                    sal = KardexMovimiento.objects.filter(producto=p, tipo__in=[KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION], fecha__gte=inicio).aggregate(t=Sum('cantidad'))['t'] or 0
                    cd = float(sal) / 30.0
                    stock = p.stock_disponible
                    if stock > 5 and cd == 0.0:
                        recs2.append({'titulo': f"Producto estancado: {p.nombre}", 'detalle': f"Stock {stock} sin movimiento en 30 días"})
                    elif cd > 0.0:
                        cobertura = (stock / cd) if cd > 0 else 0
                        if cobertura < 7:
                            suger = int(max(0, round(cd * 14 - stock)))
                            recs2.append({'titulo': f"Comprar {p.nombre}", 'detalle': f"Cobertura {cobertura:.1f}d · Sugerido {suger} para 2 semanas"})
                recomendaciones = recs2[:10]
            except Exception:
                pass
    context = {
        'dominio': 'Inventario',
        'recomendaciones': recomendaciones,
    }
    return render(request, 'se/ejecucion.html', context)


@login_required
def ejecucion_taller(request):
    """Ejecución del motor para el dominio Taller."""
    from .engine.taller import ejecutar_taller
    recomendaciones = ejecutar_taller()
    context = {
        'dominio': 'Taller',
        'recomendaciones': recomendaciones,
    }
    return render(request, 'se/ejecucion.html', context)


@login_required
def ejecucion_ventas(request):
    """Ejecución del motor para el dominio Ventas."""
    from .engine.ventas import ejecutar_ventas
    recomendaciones = ejecutar_ventas()
    context = {
        'dominio': 'Ventas',
        'recomendaciones': recomendaciones,
    }
    return render(request, 'se/ejecucion.html', context)

@login_required
def accion_crear_oc(request):
    """
    Crea una Orden de Compra en estado BORRADOR basada en la recomendación.
    """
    try:
        producto_id = int(request.POST.get('producto_id'))
        cantidad = int(request.POST.get('cantidad'))
        producto = get_object_or_404(Producto, pk=producto_id)
        
        # 1. Buscar proveedor principal
        rel_prov = ProductoProveedor.objects.filter(producto=producto, activo=True).order_by('-es_proveedor_principal').first()
        
        if not rel_prov:
            messages.error(request, f"No se puede crear OC: El producto {producto.nombre} no tiene proveedor asignado.")
            return redirect('se_ejecucion') # O a donde corresponda

        proveedor = rel_prov.proveedor
        costo = rel_prov.precio_compra

        # 2. Buscar si ya existe una OC borrador para este proveedor
        oc, created = OrdenCompra.objects.get_or_create(
            proveedor=proveedor,
            estado=OrdenCompra.Estado.BORRADOR,
            creada_por=request.user,
            defaults={'notas': 'Generada automáticamente por Sistema Experto'}
        )

        # 3. Agregar o actualizar el item
        item, item_created = OrdenCompraItem.objects.get_or_create(
            orden=oc,
            producto=producto,
            defaults={
                'cantidad': cantidad, 
                'costo_unitario': costo,
                'total_costo': costo * cantidad
            }
        )
        
        if not item_created:
            # Si ya existía, sumamos la cantidad sugerida
            item.cantidad += cantidad
            item.total_costo = item.cantidad * item.costo_unitario
            item.save()

        # Actualizar totales de la OC (lógica simple, idealmente en método save del modelo)
        oc.subtotal = sum(i.total_costo for i in oc.items.all())
        oc.total = oc.subtotal # + impuestos si aplica
        oc.save()

        messages.success(request, f"Acción ejecutada: Se agregó {producto.nombre} (x{cantidad}) a la OC #{oc.id} del proveedor {proveedor.nombre}.")
        
    except Exception as e:
        messages.error(request, f"Error al ejecutar acción: {str(e)}")

    # Volver a la pantalla de ejecución (inventario)
    return redirect('se_ejecucion')
