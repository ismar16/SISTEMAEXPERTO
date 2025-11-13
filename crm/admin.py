from django.contrib import admin
from .models import Cliente


@admin.register(Cliente)
class ClienteAdmin(admin.ModelAdmin):
    list_display = ("id", "nombre", "telefono", "email", "dni_ruc")
    search_fields = ("nombre", "telefono", "dni_ruc")
