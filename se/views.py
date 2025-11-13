from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from .engine.inventario import ejecutar_inventario
from .engine.taller import ejecutar_taller
from .engine.ventas import ejecutar_ventas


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
    recomendaciones = ejecutar_inventario()
    context = {
        'dominio': 'Inventario',
        'recomendaciones': recomendaciones,
    }
    return render(request, 'se/ejecucion.html', context)


@login_required
def ejecucion_taller(request):
    """Ejecución del motor para el dominio Taller."""
    recomendaciones = ejecutar_taller()
    context = {
        'dominio': 'Taller',
        'recomendaciones': recomendaciones,
    }
    return render(request, 'se/ejecucion.html', context)


@login_required
def ejecucion_ventas(request):
    """Ejecución del motor para el dominio Ventas."""
    recomendaciones = ejecutar_ventas()
    context = {
        'dominio': 'Ventas',
        'recomendaciones': recomendaciones,
    }
    return render(request, 'se/ejecucion.html', context)