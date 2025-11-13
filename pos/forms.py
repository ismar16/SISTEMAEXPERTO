from django import forms
from .models import Venta


class VentaForm(forms.ModelForm):
    class Meta:
        model = Venta
        fields = ['cliente', 'sesion_caja', 'subtotal', 'impuestos', 'total', 'notas']