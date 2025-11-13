from django.shortcuts import render
from django.views.generic import ListView, CreateView
from django.urls import reverse_lazy
from .models import Cliente
from .forms import ClienteForm
from django.http import HttpResponseBadRequest
from django.db import models
from pos.models import Venta
from taller.models import OrdenServicio


def home(request):
    """Página principal del módulo CRM"""
    context = {
        'clientes_total': Cliente.objects.count(),
    }
    return render(request, 'modulos/crm.html', context)


class ClienteListView(ListView):
    model = Cliente
    template_name = 'modulos/crm_clientes_list.html'
    context_object_name = 'clientes'

    def get_queryset(self):
        qs = super().get_queryset()
        q = (self.request.GET.get('q') or '').strip()
        if q:
            qs = qs.filter(
                models.Q(nombre__icontains=q) |
                models.Q(email__icontains=q) |
                models.Q(telefono__icontains=q) |
                models.Q(dni_ruc__icontains=q)
            )
        return qs.order_by('nombre')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update({
            'form': ClienteForm(),
            'q': (self.request.GET.get('q') or ''),
        })
        return ctx


class ClienteCreateView(CreateView):
    model = Cliente
    form_class = ClienteForm
    template_name = 'modulos/crm_cliente_form.html'
    success_url = reverse_lazy('crm_clientes')


def buscar_clientes(request):
    """HTMX: Devuelve el tbody de la tabla de clientes filtrado por 'q'."""
    from django.db import models
    q = (request.GET.get('q') or '').strip()
    qs = Cliente.objects.all()
    if q:
        qs = qs.filter(
            models.Q(nombre__icontains=q) |
            models.Q(email__icontains=q) |
            models.Q(telefono__icontains=q) |
            models.Q(dni_ruc__icontains=q)
        )
    qs = qs.order_by('nombre')
    return render(request, 'modulos/crm_clientes_tbody.html', {'clientes': qs})


def crear_cliente_htmx(request):
    """HTMX: Crea un cliente desde el modal y devuelve el tbody actualizado."""
    if request.method != 'POST':
        return HttpResponseBadRequest('Método no permitido')
    form = ClienteForm(request.POST)
    if form.is_valid():
        form.save()
        # Devolver confirmación mínima y disparar evento para refrescar la tabla
        resp = render(request, 'modulos/crm_cliente_modal_form.html', {'form': ClienteForm()})
        resp['HX-Trigger'] = 'clientes-refresh'
        return resp
    # Si hay errores, devolver el fragmento del formulario con errores
    return render(request, 'modulos/crm_cliente_modal_form.html', {'form': form})


def cliente_historial(request, cliente_id: int):
    """Vista de historial del cliente: órdenes de servicio y ventas POS."""
    cliente = Cliente.objects.filter(id=cliente_id).first()
    if not cliente:
        return render(request, 'modulos/crm_cliente_historial.html', {
            'cliente': None,
            'ordenes': [],
            'ventas': [],
        })
    ordenes = (
        OrdenServicio.objects.filter(cliente_id=cliente_id)
        .select_related('cliente', 'tecnico')
        .order_by('-fecha_ingreso')
    )
    ventas = (
        Venta.objects.filter(cliente_id=cliente_id)
        .select_related('vendedor')
        .order_by('-fecha')
    )
    context = {
        'cliente': cliente,
        'ordenes': ordenes,
        'ventas': ventas,
    }
    return render(request, 'modulos/crm_cliente_historial.html', context)
