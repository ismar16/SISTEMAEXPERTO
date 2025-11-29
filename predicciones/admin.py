from django.contrib import admin
from .models import PronosticoDemanda, RiesgoStockout, LeadTimeProveedor, RecomendacionCompra, CrossSell


@admin.register(PronosticoDemanda)
class PronosticoDemandaAdmin(admin.ModelAdmin):
    list_display = ("producto", "fecha", "horizonte", "valor")
    list_filter = ("horizonte",)
    search_fields = ("producto__nombre",)


@admin.register(RiesgoStockout)
class RiesgoStockoutAdmin(admin.ModelAdmin):
    list_display = ("producto", "horizonte_dias", "prob_riesgo", "punto_reorden")
    search_fields = ("producto__nombre",)


@admin.register(LeadTimeProveedor)
class LeadTimeProveedorAdmin(admin.ModelAdmin):
    list_display = ("proveedor", "producto", "lead_time_pred", "varianza")
    search_fields = ("proveedor__nombre", "producto__nombre")


@admin.register(RecomendacionCompra)
class RecomendacionCompraAdmin(admin.ModelAdmin):
    list_display = ("producto", "cantidad_sugerida", "horizonte")
    list_filter = ("horizonte",)
    search_fields = ("producto__nombre",)


@admin.register(CrossSell)
class CrossSellAdmin(admin.ModelAdmin):
    list_display = ("producto", "recomendado", "score")
    search_fields = ("producto__nombre", "recomendado__nombre")