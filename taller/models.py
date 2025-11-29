from django.db import models
from django.contrib.auth import get_user_model
from django.utils import timezone
from inventario.models import Producto
from crm.models import Cliente


User = get_user_model()


class EstadoReparacion(models.Model):
    """Estados específicos para el proceso de reparación"""
    nombre = models.CharField(max_length=100, unique=True)
    descripcion = models.CharField(max_length=255, blank=True)
    orden = models.IntegerField(default=0, help_text="Orden de secuencia en el proceso")
    activo = models.BooleanField(default=True)
    fecha_creacion = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['orden', 'nombre']
        verbose_name = 'Estado de Reparación'
        verbose_name_plural = 'Estados de Reparación'

    def __str__(self):
        return self.nombre


class OrdenServicio(models.Model):
    class Estado(models.TextChoices):
        RECIBIDO = 'recibido', 'Recibido'
        DIAGNOSTICO = 'diagnostico', 'En Diagnóstico'
        ESPERANDO_REPUESTO = 'esperando_repuesto', 'Esperando Repuesto'
        EN_PROCESO = 'en_proceso', 'En Proceso'
        LISTO_PAGO = 'listo_pago', 'Listo para Pago y Retiro'
        ENTREGADO = 'entregado', 'Entregado'

    cliente = models.ForeignKey(Cliente, on_delete=models.CASCADE)
    tecnico = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    equipo_tipo = models.CharField(max_length=100)
    marca = models.CharField(max_length=100, blank=True, db_index=True)
    modelo = models.CharField(max_length=100, blank=True, db_index=True)
    imei_serie = models.CharField(max_length=50, blank=True, db_index=True)
    problema_reportado = models.TextField()
    diagnostico_tecnico = models.TextField(blank=True)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.RECIBIDO)
    fecha_ingreso = models.DateTimeField(default=timezone.now)
    fecha_prometida = models.DateTimeField(null=True, blank=True)
    fecha_entrega = models.DateTimeField(null=True, blank=True)
    # Nuevos campos de UI
    prioridad = models.CharField(
        max_length=20,
        choices=(
            ('baja', 'Baja'),
            ('media', 'Media'),
            ('alta', 'Alta'),
        ),
        default='media'
    )
    passcode = models.CharField(max_length=100, blank=True, default='')
    patron = models.BooleanField(default=False)
    fecha_creacion = models.DateTimeField(default=timezone.now)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['estado']),
            models.Index(fields=['fecha_ingreso']),
            models.Index(fields=['fecha_entrega']),
        ]

    def __str__(self):
        return f"OT #{self.id} - {self.cliente} - {self.estado}"

    @property
    def total_repuestos(self):
        return sum(item.total_costo for item in self.items.all())

    @property
    def total(self):
        servicios = getattr(self, 'servicios', None)
        total_servicios = sum(s.total_precio for s in servicios.all()) if servicios is not None else 0
        return self.total_repuestos + total_servicios

    def calcular_y_guardar_total(self):
        from django.utils import timezone
        _ = float(self.total)
        self.fecha_actualizacion = timezone.now()
        self.save(update_fields=['fecha_actualizacion'])

    @property
    def folio(self):
        return f"ORD-{self.id:07d}" if self.id else "ORD-0000000"


class OrdenServicioItem(models.Model):
    orden = models.ForeignKey(OrdenServicio, related_name='items', on_delete=models.CASCADE)
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT)
    cantidad = models.IntegerField(default=1)
    costo_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    total_costo = models.DecimalField(max_digits=12, decimal_places=2)
    fecha = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.producto} x{self.cantidad}"


class Servicio(models.Model):
    """Catálogo de servicios del Taller con precio unitario."""
    nombre = models.CharField(max_length=150)
    descripcion = models.CharField(max_length=255, blank=True)
    precio = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    activo = models.BooleanField(default=True)
    fecha_creacion = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Servicio de Taller'
        verbose_name_plural = 'Servicios de Taller'

    def __str__(self):
        return self.nombre


class OrdenServicioServicio(models.Model):
    """Líneas de servicios asociados a una orden de Taller."""
    orden = models.ForeignKey(OrdenServicio, related_name='servicios', on_delete=models.CASCADE)
    servicio = models.ForeignKey(Servicio, on_delete=models.PROTECT)
    cantidad = models.IntegerField(default=1)
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    total_precio = models.DecimalField(max_digits=12, decimal_places=2)
    fecha = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.servicio} x{self.cantidad}"
