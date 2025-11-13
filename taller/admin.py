from django.contrib import admin
from .models import EstadoReparacion, OrdenServicio, OrdenServicioItem, Servicio, OrdenServicioServicio


@admin.register(EstadoReparacion)
class EstadoReparacionAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'orden', 'activo', 'fecha_creacion')
    list_filter = ('activo',)
    search_fields = ('nombre', 'descripcion')
    ordering = ('orden', 'nombre')


class OrdenServicioItemInline(admin.TabularInline):
    model = OrdenServicioItem
    extra = 0


class OrdenServicioServicioInline(admin.TabularInline):
    model = OrdenServicioServicio
    extra = 0


@admin.register(OrdenServicio)
class OrdenServicioAdmin(admin.ModelAdmin):
    list_display = ("id", "cliente", "equipo_tipo", "marca", "modelo", "estado", "fecha_ingreso", "fecha_prometida")
    list_filter = ("estado",)
    search_fields = ("id", "cliente__nombre", "imei_serie", "marca", "modelo")
    inlines = [OrdenServicioItemInline, OrdenServicioServicioInline]


@admin.register(Servicio)
class ServicioAdmin(admin.ModelAdmin):
    list_display = ("nombre", "precio", "activo", "fecha_creacion")
    list_filter = ("activo",)
    search_fields = ("nombre",)
