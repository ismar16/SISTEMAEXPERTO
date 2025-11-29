from django.db import models
from django.db.models import Q
from django.utils import timezone


class Categoria(models.Model):
    nombre = models.CharField(max_length=100)
    descripcion = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return self.nombre


class Producto(models.Model):
    sku = models.CharField(max_length=100, unique=True, verbose_name='Código')
    nombre = models.CharField(max_length=255, db_index=True)
    descripcion = models.TextField(blank=True)
    marca = models.CharField(max_length=100, blank=True, db_index=True)
    modelo = models.CharField(max_length=100, blank=True, db_index=True)
    categoria = models.ForeignKey(Categoria, null=True, blank=True, on_delete=models.SET_NULL)
    # Catálogo maestro: sugerido y bandera de serialización
    precio_venta_sugerido = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    usa_serial = models.BooleanField(default=False, help_text="Requiere identificación por IMEI/serial")
    fecha_creacion = models.DateTimeField(default=timezone.now)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.nombre} ({self.sku})"

    @property
    def stock_disponible(self) -> int:
        try:
            return self.articulos.filter(estado=ArticuloInventario.Estado.DISPONIBLE).count()
        except Exception:
            return 0


class KardexMovimiento(models.Model):
    class Tipo(models.TextChoices):
        ENTRADA_COMPRA = 'entrada_compra', 'Entrada por Compra'
        ENTRADA_DEVOLUCION = 'entrada_devolucion', 'Entrada por Devolución'
        SALIDA_VENTA = 'salida_venta', 'Salida por Venta'
        SALIDA_REPARACION = 'salida_reparacion', 'Salida por Reparación'
        SALIDA_MERMA = 'salida_merma', 'Salida por Merma'
        AJUSTE = 'ajuste', 'Ajuste de Stock'

    producto = models.ForeignKey(Producto, on_delete=models.CASCADE)
    fecha = models.DateTimeField(default=timezone.now)
    tipo = models.CharField(max_length=30, choices=Tipo.choices)
    cantidad = models.IntegerField()
    costo_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    costo_total = models.DecimalField(max_digits=12, decimal_places=2)
    referencia_modelo = models.CharField(max_length=50, blank=True)
    referencia_id = models.IntegerField(null=True, blank=True)
    notas = models.CharField(max_length=255, blank=True)
    # Desnormalización para lecturas rápidas
    saldo_cantidad_resultante = models.IntegerField(null=True, blank=True)
    costo_promedio_resultante = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)

    class Meta:
        ordering = ['-fecha']
        indexes = [
            models.Index(fields=['producto', 'fecha']),
            models.Index(fields=['tipo']),
            models.Index(fields=['referencia_modelo', 'referencia_id']),
        ]

    def __str__(self):
        return f"{self.producto} {self.tipo} x{self.cantidad}"


class AlertaStock(models.Model):
    producto = models.OneToOneField(Producto, on_delete=models.CASCADE)
    stock_minimo = models.IntegerField(default=0)
    ultima_alerta = models.DateTimeField(null=True, blank=True)
    activa = models.BooleanField(default=True)

    def debe_alertar(self) -> bool:
        return self.activa and (getattr(self.producto, 'stock_disponible', 0) <= self.stock_minimo)


class ProductoProveedor(models.Model):
    """Tabla intermedia para la relación muchos a muchos entre Producto y Proveedor"""
    producto = models.ForeignKey(Producto, on_delete=models.CASCADE)
    proveedor = models.ForeignKey('compras.Proveedor', on_delete=models.CASCADE)
    codigo_proveedor = models.CharField(max_length=100, blank=True, help_text="SKU del proveedor")
    precio_compra = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    precio_compra_anterior = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    tiempo_entrega_dias = models.IntegerField(default=0, help_text="Días de entrega del proveedor")
    es_proveedor_principal = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)
    fecha_creacion = models.DateTimeField(default=timezone.now)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ['producto', 'proveedor']
        verbose_name = 'Producto-Proveedor'
        verbose_name_plural = 'Productos-Proveedores'

    def __str__(self):
        return f"{self.producto.nombre} - {self.proveedor.nombre}"


class ArticuloInventario(models.Model):
    class Estado(models.TextChoices):
        DISPONIBLE = 'disponible', 'Disponible'
        VENDIDO = 'vendido', 'Vendido'
        DANADO = 'danado', 'Dañado'

    class Condicion(models.TextChoices):
        NUEVO = 'nuevo', 'Nuevo'
        USADO = 'usado', 'Usado'

    producto = models.ForeignKey(Producto, related_name='articulos', on_delete=models.CASCADE)
    # Identificadores de hardware (IMEI dual)
    imei_1 = models.CharField(max_length=20, blank=True, null=True, unique=True)
    imei_2 = models.CharField(max_length=20, blank=True, null=True, unique=True)
    color = models.CharField(max_length=50, blank=True)

    costo_adquisicion = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    condicion = models.CharField(max_length=10, choices=Condicion.choices, default=Condicion.NUEVO)
    precio_venta_especifico = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.DISPONIBLE)

    # Trazabilidad
    orden_compra = models.ForeignKey('compras.OrdenCompra', null=True, blank=True, on_delete=models.SET_NULL)
    venta = models.ForeignKey('pos.Venta', null=True, blank=True, on_delete=models.SET_NULL)
    fecha_ingreso = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [
            models.Index(fields=['producto', 'estado']),
            models.Index(fields=['imei_1']),
            models.Index(fields=['imei_2']),
        ]
        # Unique por columna permite múltiples NULL en MySQL; triggers refuerzan unicidad cruzada
        verbose_name = 'Artículo de inventario'
        verbose_name_plural = 'Artículos de inventario'

    def __str__(self):
        ident = self.imei_1 or self.id
        return f"{self.producto.nombre} - {ident}"
