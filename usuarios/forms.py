from django import forms
from django.contrib.auth import get_user_model
from .models import PerfilUsuario, SolicitudCambioPassword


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
    acceso_dashboard = forms.BooleanField(label='Dashboard', required=False, initial=True)
    acceso_experto = forms.BooleanField(label='Sistema Experto', required=False, initial=False)
    acceso_reportes = forms.BooleanField(label='Reportes', required=False, initial=True)

    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name', 'email']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Usuario'})
        self.fields['first_name'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Nombre'})
        self.fields['last_name'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Apellidos'})
        self.fields['email'].widget.attrs.update({'class': 'form-control', 'placeholder': 'correo@ejemplo.com'})
        self.fields['password1'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Contraseña'})
        self.fields['password2'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Confirmar contraseña'})
        self.fields['rol'].widget.attrs.update({'class': 'form-select'})

    def clean(self):
        cleaned = super().clean()
        username = (cleaned.get('username') or '').strip()
        email = (cleaned.get('email') or '').strip().lower()
        if username and User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('El nombre de usuario ya existe.')
        if email and User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('El correo ya está registrado.')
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
        user.email = (self.cleaned_data.get('email') or '').strip().lower()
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
                    'acceso_dashboard': self.cleaned_data.get('acceso_dashboard'),
                    'acceso_experto': self.cleaned_data.get('acceso_experto'),
                    'acceso_reportes': self.cleaned_data.get('acceso_reportes'),
                }
            )
            # Ajuste automático según rol, si no lo definieron manualmente
            rol = self.cleaned_data.get('rol')
            if rol == PerfilUsuario.Rol.ADMIN:
                perfil.acceso_inventario = perfil.acceso_pos = perfil.acceso_taller = True
                perfil.acceso_compras = perfil.acceso_crm = perfil.acceso_usuarios = True
                perfil.acceso_dashboard = True
                perfil.acceso_experto = True
                perfil.acceso_reportes = True
            elif rol == PerfilUsuario.Rol.VENDEDOR:
                perfil.acceso_pos = perfil.acceso_crm = True
                perfil.acceso_inventario = perfil.acceso_taller = perfil.acceso_compras = perfil.acceso_usuarios = False
                perfil.acceso_dashboard = False
                perfil.acceso_experto = False
            elif rol == PerfilUsuario.Rol.TECNICO:
                perfil.acceso_taller = perfil.acceso_inventario = True
                perfil.acceso_pos = perfil.acceso_compras = perfil.acceso_crm = perfil.acceso_usuarios = False
                perfil.acceso_dashboard = False
                perfil.acceso_experto = False
            perfil.save(update_fields=['acceso_inventario','acceso_pos','acceso_taller','acceso_compras','acceso_crm','acceso_usuarios','acceso_dashboard','acceso_experto','acceso_reportes'])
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
    acceso_dashboard = forms.BooleanField(label='Dashboard', required=False)
    acceso_experto = forms.BooleanField(label='Sistema Experto', required=False)
    acceso_reportes = forms.BooleanField(label='Reportes', required=False)

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email']

    def __init__(self, *args, **kwargs):
        self.user_instance = kwargs.pop('instance', None)
        self.operator_user = kwargs.pop('request_user', None)
        super().__init__(instance=self.user_instance, *args, **kwargs)
        self.fields['first_name'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Nombre'})
        self.fields['last_name'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Apellidos'})
        self.fields['email'].widget.attrs.update({'class': 'form-control', 'placeholder': 'correo@ejemplo.com'})
        self.fields['password1'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Nueva contraseña'})
        self.fields['password2'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Confirmar contraseña'})
        self.fields['rol'].widget.attrs.update({'class': 'form-select'})
        for k in ['activo','acceso_inventario','acceso_pos','acceso_taller','acceso_compras','acceso_crm','acceso_usuarios','acceso_dashboard','acceso_experto','acceso_reportes']:
            self.fields[k].widget.attrs.update({'class': 'form-check-input'})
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
            self.fields['acceso_dashboard'].initial = perfil.acceso_dashboard
            self.fields['acceso_experto'].initial = perfil.acceso_experto
            self.fields['acceso_reportes'].initial = perfil.acceso_reportes
            if perfil.rol == PerfilUsuario.Rol.ADMIN and self.operator_user and self.user_instance == self.operator_user:
                self.fields['rol'].widget.attrs['disabled'] = True
                for k in ['activo','acceso_inventario','acceso_pos','acceso_taller','acceso_compras','acceso_crm','acceso_usuarios','acceso_dashboard','acceso_experto','acceso_reportes']:
                    self.fields[k].widget.attrs['disabled'] = True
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
        email = (cleaned.get('email') or '').strip().lower()
        if email:
            qs = User.objects.filter(email__iexact=email)
            if self.user_instance:
                qs = qs.exclude(pk=self.user_instance.pk)
            if qs.exists():
                raise forms.ValidationError('El correo ya está registrado en otro usuario.')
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
        user.email = (self.cleaned_data.get('email') or '').strip().lower()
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
            perfil.acceso_dashboard = self.cleaned_data.get('acceso_dashboard')
            perfil.acceso_experto = self.cleaned_data.get('acceso_experto')
            perfil.acceso_reportes = self.cleaned_data.get('acceso_reportes')
            if perfil.rol == PerfilUsuario.Rol.ADMIN and self.operator_user and self.user_instance == self.operator_user:
                perfil.activo = True
                perfil.acceso_inventario = True
                perfil.acceso_pos = True
                perfil.acceso_taller = True
                perfil.acceso_compras = True
                perfil.acceso_crm = True
                perfil.acceso_usuarios = True
                perfil.acceso_dashboard = True
                perfil.acceso_experto = True
                perfil.acceso_reportes = True
            perfil.save(update_fields=['rol','activo','acceso_inventario','acceso_pos','acceso_taller','acceso_compras','acceso_crm','acceso_usuarios','acceso_dashboard','acceso_experto','acceso_reportes'])
        return user


class PerfilPropioForm(forms.ModelForm):
    password1 = forms.CharField(label='Nueva contraseña', widget=forms.PasswordInput, required=False)
    password2 = forms.CharField(label='Confirmar contraseña', widget=forms.PasswordInput, required=False)

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['first_name'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Nombre'})
        self.fields['last_name'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Apellidos'})
        self.fields['email'].widget.attrs.update({'class': 'form-control', 'placeholder': 'correo@ejemplo.com'})
        self.fields['password1'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Nueva contraseña'})
        self.fields['password2'].widget.attrs.update({'class': 'form-control', 'placeholder': 'Confirmar contraseña'})

    def clean(self):
        cleaned = super().clean()
        email = (cleaned.get('email') or '').strip().lower()
        if email:
            from django.contrib.auth import get_user_model
            UserLocal = get_user_model()
            qs = UserLocal.objects.filter(email__iexact=email)
            if self.instance and getattr(self.instance, 'pk', None):
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError('El correo ya está registrado en otro usuario.')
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
        user.email = (self.cleaned_data.get('email') or '').strip().lower()
        p1 = self.cleaned_data.get('password1')
        if p1:
            user.set_password(p1)
        if commit:
            user.save()
        return user


class SolicitudResetForm(forms.ModelForm):
    class Meta:
        model = SolicitudCambioPassword
        fields = ['username', 'email', 'mensaje']
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Tu usuario'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'tu@correo.com'}),
            'mensaje': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Motivo o detalles opcionales'}),
        }

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get('username') and not cleaned.get('email'):
            raise forms.ValidationError('Debes indicar tu usuario o tu correo.')
        return cleaned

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
