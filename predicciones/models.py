from django.db import models


class PronosticoDemanda(models.Model):
    class Horizonte(models.TextChoices):
        SEMANA = "semana", "Semana"
        MES = "mes", "Mes"
        SEMESTRE = "semestre", "Semestre"

    producto = models.ForeignKey("inventario.Producto", on_delete=models.CASCADE)
    fecha = models.DateField()
    horizonte = models.CharField(max_length=10, choices=Horizonte.choices)
    valor = models.DecimalField(max_digits=12, decimal_places=2)
    p5 = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    p95 = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    modelo_id = models.CharField(max_length=50, blank=True, default="")
    dataset_version = models.CharField(max_length=50, blank=True, default="")
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["producto", "fecha", "horizonte"]),
        ]


class RiesgoStockout(models.Model):
    producto = models.ForeignKey("inventario.Producto", on_delete=models.CASCADE)
    horizonte_dias = models.IntegerField()
    prob_riesgo = models.FloatField()
    punto_reorden = models.IntegerField()
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["producto", "horizonte_dias"]),
        ]


class LeadTimeProveedor(models.Model):
    proveedor = models.ForeignKey("compras.Proveedor", on_delete=models.CASCADE)
    producto = models.ForeignKey("inventario.Producto", on_delete=models.SET_NULL, null=True, blank=True)
    lead_time_pred = models.IntegerField()
    varianza = models.FloatField(default=0)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["proveedor", "producto"]),
        ]


class RecomendacionCompra(models.Model):
    class Horizonte(models.TextChoices):
        SEMANA = "semana", "Semana"
        MES = "mes", "Mes"
        SEMESTRE = "semestre", "Semestre"

    producto = models.ForeignKey("inventario.Producto", on_delete=models.CASCADE)
    cantidad_sugerida = models.IntegerField()
    justificacion = models.TextField(blank=True, default="")
    costo_estimado = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    horizonte = models.CharField(max_length=10, choices=Horizonte.choices)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["producto", "horizonte"]),
        ]


class CrossSell(models.Model):
    producto = models.ForeignKey("inventario.Producto", related_name="crosssell_origen", on_delete=models.CASCADE)
    recomendado = models.ForeignKey("inventario.Producto", related_name="crosssell_destino", on_delete=models.CASCADE)
    score = models.FloatField()
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("producto", "recomendado")
        indexes = [
            models.Index(fields=["producto"]),
        ]


class ModeloProducto(models.Model):
    producto = models.ForeignKey("inventario.Producto", on_delete=models.CASCADE)
    modelo_id = models.CharField(max_length=50, default="exp_smoothing")
    alpha = models.FloatField(default=0.3)
    ventana = models.IntegerField(default=30)
    error_mse = models.FloatField(default=0)
    consumo_est = models.FloatField(default=0)
    entrenado_en = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["producto", "modelo_id"]),
        ]


class ModeloNN(models.Model):
    producto = models.ForeignKey("inventario.Producto", on_delete=models.CASCADE)
    horizonte = models.CharField(max_length=10)
    input_window = models.IntegerField(default=30)
    hidden_size = models.IntegerField(default=64)
    state = models.BinaryField()
    loss_mse = models.FloatField(default=0)
    dataset_version = models.CharField(max_length=50, blank=True, default="")
    entrenado_en = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["producto", "horizonte"]),
        ]
