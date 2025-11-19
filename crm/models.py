from django.db import models
from django.utils import timezone
from django.db.models import Q

class ClienteQuerySet(models.QuerySet):
    def buscar(self, query):
        """Filtra clientes por nombre, email, teléfono o RUC."""
        if not query:
            return self
        return self.filter(
            Q(nombre__icontains=query) |
            Q(email__icontains=query) |
            Q(telefono__icontains=query) |
            Q(dni_ruc__icontains=query)
        )


class Cliente(models.Model):
    nombre = models.CharField(max_length=255, db_index=True)
    telefono = models.CharField(max_length=20, blank=True, db_index=True)
    email = models.EmailField(blank=True, db_index=True)
    dni_ruc = models.CharField(max_length=20, blank=True)
    direccion = models.CharField(max_length=255, blank=True)
    fecha_creacion = models.DateTimeField(default=timezone.now)

    objects = ClienteQuerySet.as_manager()

    class Meta:
        ordering = ['nombre'] # Orden por defecto
        
    def __str__(self):
        return self.nombre

