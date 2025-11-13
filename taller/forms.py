from django import forms
from django.db.models import Q
from django.contrib.auth import get_user_model
from .models import OrdenServicio, Servicio
from usuarios.models import PerfilUsuario


class OrdenServicioForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Limitar selección de técnico a usuarios con rol 'tecnico' y activos
        User = get_user_model()
        tecnicos_qs = User.objects.filter(perfilusuario__rol=PerfilUsuario.Rol.TECNICO,
                                          perfilusuario__activo=True).order_by('username')
        if 'tecnico' in self.fields:
            self.fields['tecnico'].queryset = tecnicos_qs
            self.fields['tecnico'].widget.attrs.update({'class': 'form-select'})
    class Meta:
        model = OrdenServicio
        fields = [
            'cliente',
            'equipo_tipo',
            'marca',
            'modelo',
            'imei_serie',
            'passcode',
            'patron',
            'problema_reportado',
            'diagnostico_tecnico',
            'tecnico',
            'estado',
            'prioridad',
            'fecha_prometida',
            'costo_mano_obra',
        ]
        widgets = {
            'cliente': forms.Select(attrs={'class': 'form-select'}),
            'equipo_tipo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Tipo de equipo'}),
            'marca': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Marca'}),
            'modelo': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Modelo'}),
            'imei_serie': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'IMEI / N° de serie'}),
            'passcode': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Código de desbloqueo'}),
            'patron': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'problema_reportado': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Descripción del problema'}),
            'diagnostico_tecnico': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Diagnóstico del técnico'}),
            'tecnico': forms.Select(attrs={'class': 'form-select'}),
            'estado': forms.Select(attrs={'class': 'form-select'}),
            'prioridad': forms.Select(attrs={'class': 'form-select'}),
            'fecha_prometida': forms.DateTimeInput(attrs={'class': 'form-control', 'type': 'datetime-local'}),
            'costo_mano_obra': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
        }


class ServicioForm(forms.ModelForm):
    class Meta:
        model = Servicio
        fields = ['nombre', 'descripcion', 'precio', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nombre del servicio'}),
            'descripcion': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Descripción'}),
            'precio': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }