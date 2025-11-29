from django.db import models
from django.conf import settings
from django.utils import timezone
"""
Evitar imports directos entre apps en models para no romper cuando el
registro de apps aún no está listo. Usar referencia en string.
"""




class Proveedor(models.Model):
    nombre = models.CharField(max_length=255, db_index=True)
    telefono = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    ruc = models.CharField(max_length=20, blank=True)
    direccion = models.CharField(max_length=255, blank=True)
    fecha_creacion = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return self.nombre


class OrdenCompra(models.Model):
    class Estado(models.TextChoices):
        BORRADOR = 'borrador', 'Borrador'
        ORDENADA = 'ordenada', 'Ordenada'
        RECIBIDA = 'recibida', 'Recibida'
        CANCELADA = 'cancelada', 'Cancelada'

    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT)
    creada_por = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.BORRADOR)
    fecha_creacion = models.DateTimeField(default=timezone.now)
    fecha_recibida = models.DateTimeField(null=True, blank=True)
    fecha_estimada = models.DateField(null=True, blank=True)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    impuestos = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    impuesto_porcentaje = models.DecimalField(max_digits=5, decimal_places=2, default=0)  # porcentaje, ej. 18.00
    descuento_monto = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notas = models.CharField(max_length=255, blank=True)
    facturada_en_caja = models.BooleanField(default=False)
    fecha_facturada = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=['estado']),
            models.Index(fields=['fecha_creacion']),
            models.Index(fields=['fecha_recibida']),
        ]

    def __str__(self):
        return f"OC #{self.id} - {self.proveedor} - {self.estado}"


class OrdenCompraItem(models.Model):
    orden = models.ForeignKey(OrdenCompra, related_name='items', on_delete=models.CASCADE)
    producto = models.ForeignKey('inventario.Producto', on_delete=models.PROTECT)
    cantidad = models.IntegerField()
    costo_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    total_costo = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f"{self.producto} x{self.cantidad}"


class AutorizacionCompra(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente'
        APROBADA = 'aprobada', 'Aprobada'
        RECHAZADA = 'rechazada', 'Rechazada'

    orden = models.ForeignKey(OrdenCompra, on_delete=models.CASCADE, related_name='autorizaciones')
    solicitada_por = models.ForeignKey('auth.User', on_delete=models.PROTECT)
    fecha_solicitud = models.DateTimeField(default=timezone.now)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    notas = models.CharField(max_length=255, blank=True)
    aprobada_por = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='autorizaciones_aprobadas')
    fecha_aprobacion = models.DateTimeField(null=True, blank=True)
    sesion_caja_aprobada = models.ForeignKey('pos.SesionCaja', null=True, blank=True, on_delete=models.SET_NULL)

    def __str__(self):
        return f"Aut OC #{self.orden_id} - {self.estado}"
