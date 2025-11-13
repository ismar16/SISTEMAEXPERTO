from django.contrib import admin
from .models import Proveedor, OrdenCompra, OrdenCompraItem, AutorizacionCompra


@admin.register(Proveedor)
class ProveedorAdmin(admin.ModelAdmin):
    list_display = ("id", "nombre", "telefono", "email", "ruc")
    search_fields = ("nombre", "ruc")


class OrdenCompraItemInline(admin.TabularInline):
    model = OrdenCompraItem
    extra = 0


@admin.register(OrdenCompra)
class OrdenCompraAdmin(admin.ModelAdmin):
    list_display = ("id", "proveedor", "estado", "fecha_creacion", "total")
    list_filter = ("estado",)
    inlines = [OrdenCompraItemInline]


@admin.register(AutorizacionCompra)
class AutorizacionCompraAdmin(admin.ModelAdmin):
    list_display = ("id", "orden", "estado", "solicitada_por", "fecha_solicitud", "aprobada_por", "fecha_aprobacion")
    list_filter = ("estado",)
    search_fields = ("orden__id", "solicitada_por__username")
