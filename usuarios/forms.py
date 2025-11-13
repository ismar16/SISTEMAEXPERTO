from django import forms
from django.contrib.auth import get_user_model
from .models import PerfilUsuario


User = get_user_model()


class UsuarioCreateForm(forms.ModelForm):
    password1 = forms.CharField(label='Contraseña', widget=forms.PasswordInput)
    password2 = forms.CharField(label='Confirmar contraseña', widget=forms.PasswordInput)
    rol = forms.ChoiceField(label='Rol', choices=PerfilUsuario.Rol.choices)
    activo = forms.BooleanField(label='Activo', required=False, initial=True)
    acceso_inventario = forms.BooleanField(label='Inventario', required=False, initial=True)
    acceso_pos = forms.BooleanField(label='POS', required=False, initial=True)
    acceso_taller = forms.BooleanField(label='Taller', required=False, initial=True)
    acceso_compras = forms.BooleanField(label='Compras', required=False, initial=True)
    acceso_crm = forms.BooleanField(label='CRM', required=False, initial=True)
    acceso_usuarios = forms.BooleanField(label='Gestión de Usuarios', required=False, initial=False)

    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name', 'email']

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('password1')
        p2 = cleaned.get('password2')
        if p1 or p2:
            if p1 != p2:
                raise forms.ValidationError('Las contraseñas no coinciden.')
            if len(p1) < 6:
                raise forms.ValidationError('La contraseña debe tener al menos 6 caracteres.')
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        password = self.cleaned_data.get('password1')
        if password:
            user.set_password(password)
        if commit:
            user.save()
            perfil, _ = PerfilUsuario.objects.get_or_create(
                usuario=user,
                defaults={
                    'rol': self.cleaned_data.get('rol'),
                    'activo': self.cleaned_data.get('activo'),
                    'acceso_inventario': self.cleaned_data.get('acceso_inventario'),
                    'acceso_pos': self.cleaned_data.get('acceso_pos'),
                    'acceso_taller': self.cleaned_data.get('acceso_taller'),
                    'acceso_compras': self.cleaned_data.get('acceso_compras'),
                    'acceso_crm': self.cleaned_data.get('acceso_crm'),
                    'acceso_usuarios': self.cleaned_data.get('acceso_usuarios'),
                }
            )
            # Ajuste automático según rol, si no lo definieron manualmente
            rol = self.cleaned_data.get('rol')
            if rol == PerfilUsuario.Rol.ADMIN:
                perfil.acceso_inventario = perfil.acceso_pos = perfil.acceso_taller = True
                perfil.acceso_compras = perfil.acceso_crm = perfil.acceso_usuarios = True
            elif rol == PerfilUsuario.Rol.VENDEDOR:
                perfil.acceso_pos = perfil.acceso_crm = True
                perfil.acceso_inventario = perfil.acceso_taller = perfil.acceso_compras = perfil.acceso_usuarios = False
            elif rol == PerfilUsuario.Rol.TECNICO:
                perfil.acceso_taller = perfil.acceso_inventario = True
                perfil.acceso_pos = perfil.acceso_compras = perfil.acceso_crm = perfil.acceso_usuarios = False
            perfil.save(update_fields=['acceso_inventario','acceso_pos','acceso_taller','acceso_compras','acceso_crm','acceso_usuarios'])
        return user


class UsuarioUpdateForm(forms.ModelForm):
    password1 = forms.CharField(label='Nueva contraseña', widget=forms.PasswordInput, required=False)
    password2 = forms.CharField(label='Confirmar contraseña', widget=forms.PasswordInput, required=False)
    rol = forms.ChoiceField(label='Rol', choices=PerfilUsuario.Rol.choices)
    activo = forms.BooleanField(label='Activo', required=False)
    acceso_inventario = forms.BooleanField(label='Inventario', required=False)
    acceso_pos = forms.BooleanField(label='POS', required=False)
    acceso_taller = forms.BooleanField(label='Taller', required=False)
    acceso_compras = forms.BooleanField(label='Compras', required=False)
    acceso_crm = forms.BooleanField(label='CRM', required=False)
    acceso_usuarios = forms.BooleanField(label='Gestión de Usuarios', required=False)

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email']

    def __init__(self, *args, **kwargs):
        self.user_instance = kwargs.pop('instance', None)
        super().__init__(instance=self.user_instance, *args, **kwargs)
        # Inicializar rol/activo desde PerfilUsuario si existe
        try:
            perfil = PerfilUsuario.objects.get(usuario=self.user_instance)
            self.fields['rol'].initial = perfil.rol
            self.fields['activo'].initial = perfil.activo
            self.fields['acceso_inventario'].initial = perfil.acceso_inventario
            self.fields['acceso_pos'].initial = perfil.acceso_pos
            self.fields['acceso_taller'].initial = perfil.acceso_taller
            self.fields['acceso_compras'].initial = perfil.acceso_compras
            self.fields['acceso_crm'].initial = perfil.acceso_crm
            self.fields['acceso_usuarios'].initial = perfil.acceso_usuarios
        except PerfilUsuario.DoesNotExist:
            self.fields['rol'].initial = PerfilUsuario.Rol.VENDEDOR
            self.fields['activo'].initial = True
            self.fields['acceso_inventario'].initial = False
            self.fields['acceso_pos'].initial = True
            self.fields['acceso_taller'].initial = False
            self.fields['acceso_compras'].initial = False
            self.fields['acceso_crm'].initial = True
            self.fields['acceso_usuarios'].initial = False

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('password1')
        p2 = cleaned.get('password2')
        if p1 or p2:
            if p1 != p2:
                raise forms.ValidationError('Las contraseñas no coinciden.')
            if p1 and len(p1) < 6:
                raise forms.ValidationError('La contraseña debe tener al menos 6 caracteres.')
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        p1 = self.cleaned_data.get('password1')
        if p1:
            user.set_password(p1)
        if commit:
            user.save()
            perfil, _ = PerfilUsuario.objects.get_or_create(usuario=user)
            perfil.rol = self.cleaned_data.get('rol')
            perfil.activo = self.cleaned_data.get('activo')
            perfil.acceso_inventario = self.cleaned_data.get('acceso_inventario')
            perfil.acceso_pos = self.cleaned_data.get('acceso_pos')
            perfil.acceso_taller = self.cleaned_data.get('acceso_taller')
            perfil.acceso_compras = self.cleaned_data.get('acceso_compras')
            perfil.acceso_crm = self.cleaned_data.get('acceso_crm')
            perfil.acceso_usuarios = self.cleaned_data.get('acceso_usuarios')
            perfil.save(update_fields=['rol','activo','acceso_inventario','acceso_pos','acceso_taller','acceso_compras','acceso_crm','acceso_usuarios'])
        return user


class PerfilPropioForm(forms.ModelForm):
    password1 = forms.CharField(label='Nueva contraseña', widget=forms.PasswordInput, required=False)
    password2 = forms.CharField(label='Confirmar contraseña', widget=forms.PasswordInput, required=False)

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email']

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('password1')
        p2 = cleaned.get('password2')
        if p1 or p2:
            if p1 != p2:
                raise forms.ValidationError('Las contraseñas no coinciden.')
            if p1 and len(p1) < 6:
                raise forms.ValidationError('La contraseña debe tener al menos 6 caracteres.')
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        p1 = self.cleaned_data.get('password1')
        if p1:
            user.set_password(p1)
        if commit:
            user.save()
        return user