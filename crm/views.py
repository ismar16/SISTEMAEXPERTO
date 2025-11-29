from django.shortcuts import render, get_object_or_404
from django.views.generic import ListView, CreateView
from django.http import HttpResponse
from django.views.decorators.http import require_http_methods
from .models import Cliente
from .forms import ClienteForm
from pos.models import Venta
from taller.models import OrdenServicio

def home(request):
    """Dashboard principal del módulo CRM."""
    context = {
        'clientes_total': Cliente.objects.count(),
    }
    return render(request, 'crm/home.html', context)

class ClienteListView(ListView):
    model = Cliente
    template_name = 'crm/clientes_list.html'
    context_object_name = 'clientes'
    paginate_by = 25

    def get_paginate_by(self, queryset):
        size = self.request.GET.get('page_size', 25)
        try:
            return int(size) if int(size) in (10, 25, 50) else 25
        except ValueError:
            return 25

    def get_queryset(self):
        qs = super().get_queryset()
        q = self.request.GET.get('q', '').strip()
        # Asumimos que tienes el Manager .buscar() en tu models.py
        return qs.buscar(q)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['q'] = self.request.GET.get('q', '')
        return ctx

class ClienteCreateView(CreateView):
    """
    Maneja exclusivamente la creación via Modal (HTMX).
    """
    model = Cliente
    form_class = ClienteForm
    template_name = 'crm/cliente_modal_form.html'

    def form_valid(self, form):
        self.object = form.save()
        
        # Renderizamos el formulario limpio
        response = render(self.request, 'crm/cliente_modal_form.html', {'form': ClienteForm()})
        
        # Disparamos eventos: refrescar tabla, cerrar modal y mostrar toast
        response['HX-Trigger'] = 'clientes-refresh, close-modal, show-success'
        return response

# --- HTMX VIEWS ---

def buscar_clientes(request):
    """Devuelve solo el cuerpo de la tabla filtrado."""
    q = request.GET.get('q', '').strip()
    qs = Cliente.objects.buscar(q)
    return render(request, 'crm/clientes_tbody.html', {'clientes': qs[:50]})

def cliente_historial(request, cliente_id: int):
    """Vista detallada."""
    cliente = Cliente.objects.filter(id=cliente_id).first()

    if not cliente:
        return render(request, 'crm/cliente_historial.html', {'cliente': None})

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
    return render(request, 'crm/cliente_historial.html', context)


def editar_cliente_htmx(request, cliente_id: int):
    cliente = get_object_or_404(Cliente, id=cliente_id)
    if request.method == 'POST':
        form = ClienteForm(request.POST, instance=cliente)
        if form.is_valid():
            form.save()
            resp = render(request, 'crm/cliente_modal_edit_form.html', {'form': ClienteForm(instance=cliente), 'cliente': cliente})
            resp['HX-Trigger'] = 'clientes-refresh, close-modal, show-success'
            return resp
        return render(request, 'crm/cliente_modal_edit_form.html', {'form': form, 'cliente': cliente})
    form = ClienteForm(instance=cliente)
    return render(request, 'crm/cliente_modal_edit_form.html', {'form': form, 'cliente': cliente})


def eliminar_cliente_htmx(request, cliente_id: int):
    cliente = Cliente.objects.filter(id=cliente_id).first()
    if not cliente:
        from django.http import HttpResponseBadRequest
        return HttpResponseBadRequest('Cliente no encontrado')
    if request.method == 'POST':
        cliente.delete()
        resp = render(request, 'crm/cliente_modal_delete_confirm.html', {'cliente': None})
        resp['HX-Trigger'] = 'clientes-refresh, close-modal, show-success'
        return resp
    return render(request, 'crm/cliente_modal_delete_confirm.html', {'cliente': cliente})