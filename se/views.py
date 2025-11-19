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