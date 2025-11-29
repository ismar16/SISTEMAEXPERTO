from django import forms
from .models import Producto, Categoria


class ProductoForm(forms.ModelForm):
    class Meta:
        model = Producto
        fields = [
            'sku', 'nombre', 'descripcion', 'marca', 'modelo',
            'categoria', 'precio_venta_sugerido', 'usa_serial'
        ]
        widgets = {
            'sku': forms.HiddenInput(),
            'nombre': forms.TextInput(attrs={'class': 'form-control form-control-sm rounded-3', 'placeholder': 'Nombre'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-control form-control-sm rounded-3', 'rows': 3, 'placeholder': 'Descripción del producto'}),
            'marca': forms.TextInput(attrs={'class': 'form-control form-control-sm rounded-3', 'placeholder': 'Marca'}),
            'modelo': forms.TextInput(attrs={'class': 'form-control form-control-sm rounded-3', 'placeholder': 'Modelo'}),
            'precio_venta_sugerido': forms.NumberInput(attrs={'class': 'form-control form-control-sm rounded-3', 'step': '0.01', 'min': '0', 'placeholder': '0.00'}),
            'usa_serial': forms.CheckboxInput(attrs={'class': 'form-check-input ms-1'}),
            'categoria': forms.Select(attrs={'class': 'form-select form-select-sm rounded-3'}),
        }


class CategoriaForm(forms.ModelForm):
    class Meta:
        model = Categoria
        fields = ['nombre', 'descripcion']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre de la categoría'}),
            'descripcion': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Descripción (opcional)'}),
        }
