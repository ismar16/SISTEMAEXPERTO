from django.contrib import admin
from .models import SesionCaja, Venta, VentaItem, MovimientoCaja, Caja
from .models import CajaSaldo


class VentaItemInline(admin.TabularInline):
    model = VentaItem
    extra = 0


@admin.register(SesionCaja)
class SesionCajaAdmin(admin.ModelAdmin):
    list_display = ("id", "vendedor", "fecha_apertura", "fecha_cierre", "monto_inicial", "monto_final", "diferencia")


@admin.register(Venta)
class VentaAdmin(admin.ModelAdmin):
    list_display = ("id", "cliente", "vendedor", "fecha", "total")
    search_fields = ("id", "cliente__nombre")
    inlines = [VentaItemInline]


@admin.register(MovimientoCaja)
class MovimientoCajaAdmin(admin.ModelAdmin):
    list_display = ("id", "sesion_caja", "usuario", "fecha", "tipo", "concepto", "monto")
    list_filter = ("tipo", "concepto")
    search_fields = ("id", "referencia_modelo", "notas")


@admin.register(Caja)
class CajaAdmin(admin.ModelAdmin):
    list_display = ("id", "nombre", "es_principal", "activa", "asignada_a")
    list_filter = ("es_principal", "activa")
    search_fields = ("nombre",)


@admin.register(CajaSaldo)
class CajaSaldoAdmin(admin.ModelAdmin):
    list_display = ("caja", "saldo_actual", "ultima_actualizacion")
