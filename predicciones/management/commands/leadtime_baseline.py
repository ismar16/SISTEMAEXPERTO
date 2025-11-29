from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db.models import F

from datetime import datetime

from compras.models import OrdenCompra
from predicciones.models import LeadTimeProveedor


class Command(BaseCommand):
    help = "Calcula lead time baseline por proveedor-producto"

    def handle(self, *args, **opts):
        ocs = OrdenCompra.objects.select_related('proveedor').prefetch_related('items').filter(estado=OrdenCompra.Estado.RECIBIDA)
        buckets = {}
        for oc in ocs:
            if not oc.fecha_recibida:
                continue
            lt_days = (oc.fecha_recibida - oc.fecha_creacion).days
            for it in oc.items.all():
                key = (oc.proveedor_id, it.producto_id)
                arr = buckets.setdefault(key, [])
                arr.append(lt_days)

        for (prov_id, prod_id), vals in buckets.items():
            if not vals:
                continue
            n = len(vals)
            avg = sum(vals) / float(n)
            var = sum((v - avg) ** 2 for v in vals) / float(n)
            LeadTimeProveedor.objects.update_or_create(
                proveedor_id=prov_id,
                producto_id=prod_id,
                defaults={
                    'lead_time_pred': int(round(avg)),
                    'varianza': var,
                },
            )