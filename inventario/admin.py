from django.contrib import admin
from .models import (
    Categoria,
    Producto,
    KardexMovimiento,
    AlertaStock,
    ProductoProveedor,
    ArticuloInventario,
)


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ("id", "nombre", "descripcion")
    search_fields = ("nombre",)


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ("id", "sku", "nombre", "marca", "modelo", "tipo", "precio_venta_sugerido", "usa_serial", "stock_disponible")
    list_filter = ("tipo", "usa_serial")
    search_fields = ("sku", "nombre", "marca", "modelo")


@admin.register(KardexMovimiento)
class KardexMovimientoAdmin(admin.ModelAdmin):
    list_display = ("id", "producto", "fecha", "tipo", "cantidad", "costo_unitario", "costo_total")
    list_filter = ("tipo",)
    search_fields = ("producto__nombre", "producto__sku")


@admin.register(AlertaStock)
class AlertaStockAdmin(admin.ModelAdmin):
    list_display = ("id", "producto", "stock_minimo", "activa", "ultima_alerta")


@admin.register(ProductoProveedor)
class ProductoProveedorAdmin(admin.ModelAdmin):
    list_display = ("producto", "proveedor", "codigo_proveedor", "precio_compra", "es_proveedor_principal", "activo")
    list_filter = ("es_proveedor_principal", "activo")
    search_fields = ("producto__nombre", "proveedor__nombre", "codigo_proveedor")


@admin.register(ArticuloInventario)
class ArticuloInventarioAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "producto",
        "imei_1",
        "imei_2",
        "color",
        "condicion",
        "costo_adquisicion",
        "precio_venta_especifico",
        "estado",
        "orden_compra",
        "venta",
    )
    list_filter = ("estado", "condicion", "producto__tipo")
    search_fields = ("producto__nombre", "producto__sku", "imei_1", "imei_2")
