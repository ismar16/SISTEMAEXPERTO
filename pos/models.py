from django.db import models
from django.core.exceptions import ValidationError
from django.db.models import Sum
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.utils import timezone
from inventario.models import Producto
from taller.models import OrdenServicio
from crm.models import Cliente


User = get_user_model()


class Caja(models.Model):
    nombre = models.CharField(max_length=50)
    es_principal = models.BooleanField(default=False)
    activa = models.BooleanField(default=True)
    asignada_a = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='caja_asignada')

    def __str__(self):
        tipo = 'Principal' if self.es_principal else 'Operativa'
        return f"Caja {self.nombre} ({tipo})"


class SesionCaja(models.Model):
    vendedor = models.ForeignKey(User, on_delete=models.PROTECT)
    caja = models.ForeignKey(Caja, null=True, blank=True, on_delete=models.PROTECT, related_name='sesiones')
    fecha_apertura = models.DateTimeField(default=timezone.now)
    monto_inicial = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    fecha_cierre = models.DateTimeField(null=True, blank=True)
    monto_final = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    diferencia = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    def __str__(self):
        return f"Caja {self.id} - {self.vendedor}"

    class Meta:
        indexes = [
            models.Index(fields=['vendedor', 'fecha_cierre']),
            models.Index(fields=['fecha_apertura']),
        ]


class CajaSaldo(models.Model):
    caja = models.OneToOneField(Caja, on_delete=models.CASCADE, related_name='saldo')
    saldo_actual = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    ultima_actualizacion = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"Saldo {self.caja.nombre}: {self.saldo_actual}"

    class Meta:
        verbose_name = 'Saldo de Caja'
        verbose_name_plural = 'Saldos de Cajas'


class Venta(models.Model):
    # --- NUEVO: Opciones para clasificar el ticket ---
    class TipoVenta(models.TextChoices):
        VENTA = 'venta', 'Venta Productos'
        SERVICIO = 'servicio', 'Servicio Taller'
        MIXTO = 'mixto', 'Mixto'

    cliente = models.ForeignKey(Cliente, on_delete=models.SET_NULL, null=True, blank=True)
    vendedor = models.ForeignKey(User, on_delete=models.PROTECT)
    sesion_caja = models.ForeignKey(SesionCaja, on_delete=models.SET_NULL, null=True, blank=True)
    fecha = models.DateTimeField(default=timezone.now)
    
    # --- NUEVO: Campo que guarda qué tipo de ticket es ---
    tipo_venta = models.CharField(
        max_length=10, 
        choices=TipoVenta.choices, 
        default=TipoVenta.VENTA
    )
    
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    impuestos = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notas = models.CharField(max_length=255, blank=True)

    def __str__(self):
        # Ahora el string mostrará si fue Servicio o Venta
        return f"{self.get_tipo_venta_display()} #{self.id} - {self.fecha.date()}"


class VentaItem(models.Model):
    class Tipo(models.TextChoices):
        PRODUCTO = 'producto', 'Producto'
        SERVICIO = 'servicio', 'Servicio de Reparación'

    venta = models.ForeignKey(Venta, related_name='items', on_delete=models.CASCADE)
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    producto = models.ForeignKey(Producto, null=True, blank=True, on_delete=models.PROTECT)
    orden_servicio = models.ForeignKey(OrdenServicio, null=True, blank=True, on_delete=models.PROTECT)
    cantidad = models.IntegerField(default=1)
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    total_precio = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f"{self.tipo} x{self.cantidad}"


class MovimientoCaja(models.Model):
    class Tipo(models.TextChoices):
        INGRESO = 'ingreso', 'Ingreso'
        EGRESO = 'egreso', 'Egreso'

    class Concepto(models.TextChoices):
        VENTA = 'venta', 'Venta Productos'
        SERVICIO = 'servicio', 'Cobro Servicio' # <--- NUEVO: Para separar el dinero del taller
        COMPRA = 'compra', 'Compra'
        GASTO = 'gasto', 'Gasto'
        INGRESO_MANUAL = 'ingreso_manual', 'Ingreso manual'

    sesion_caja = models.ForeignKey(SesionCaja, on_delete=models.CASCADE, related_name='movimientos')
    usuario = models.ForeignKey(User, on_delete=models.PROTECT)
    fecha = models.DateTimeField(default=timezone.now)
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    concepto = models.CharField(max_length=20, choices=Concepto.choices)
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    referencia_modelo = models.CharField(max_length=50, blank=True)
    referencia_id = models.IntegerField(null=True, blank=True)
    notas = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return f"{self.get_tipo_display()} {self.monto} ({self.get_concepto_display()})"

    class Meta:
        indexes = [
            models.Index(fields=['sesion_caja', 'tipo']),
            models.Index(fields=['tipo']),
            models.Index(fields=['concepto']),
            models.Index(fields=['fecha']),
            models.Index(fields=['referencia_modelo', 'referencia_id']),
        ]

    def save(self, *args, **kwargs):
        if self.monto is None:
            self.monto = Decimal('0')
        if Decimal(str(self.monto)) < Decimal('0'):
            raise ValidationError("El monto del movimiento no puede ser negativo.")
        if self.tipo == MovimientoCaja.Tipo.EGRESO:
            caja = getattr(self.sesion_caja, 'caja', None)
            saldo = None
            if caja and getattr(caja, 'saldo', None):
                try:
                    saldo = Decimal(str(caja.saldo.saldo_actual or 0))
                except Exception:
                    saldo = Decimal('0')
            else:
                ingresos = MovimientoCaja.objects.filter(sesion_caja=self.sesion_caja, tipo='ingreso').aggregate(total=Sum('monto'))['total'] or Decimal('0')
                egresos = MovimientoCaja.objects.filter(sesion_caja=self.sesion_caja, tipo='egreso').aggregate(total=Sum('monto'))['total'] or Decimal('0')
                saldo = Decimal(str(self.sesion_caja.monto_inicial or 0)) + Decimal(str(ingresos)) - Decimal(str(egresos))
            if saldo < Decimal(str(self.monto)):
                raise ValidationError("Fondos insuficientes en la caja para registrar el egreso.")
        super().save(*args, **kwargs)


class SolicitudTrasladoCaja(models.Model):
    class Tipo(models.TextChoices):
        INGRESO = 'ingreso', 'Solicitud de Ingreso'
        EGRESO = 'egreso', 'Solicitud de Egreso'
    class Estado(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente'
        APROBADO = 'aprobado', 'Aprobado'
        RECHAZADO = 'rechazado', 'Rechazado'

    sesion_destino = models.ForeignKey(SesionCaja, on_delete=models.CASCADE, related_name='traslados_solicitados')
    solicitante = models.ForeignKey(User, on_delete=models.PROTECT, related_name='traslados_solicitados_por')
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    notas = models.CharField(max_length=255, blank=True)
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.INGRESO)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    fecha_solicitud = models.DateTimeField(default=timezone.now)
    aprobador = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='traslados_aprobados')
    fecha_aprobacion = models.DateTimeField(null=True, blank=True)
    comentario_admin = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return f"Traslado C$ {self.monto} a caja #{self.sesion_destino_id} - {self.estado}"
