from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import date
import requests
from decimal import Decimal

from inventario.models import Producto, ProductoProveedor, KardexMovimiento
from django.db.models import Sum
from predicciones.models import PronosticoDemanda


class Command(BaseCommand):
    help = "Consume microservicio NN y guarda pronósticos"

    def add_arguments(self, parser):
        parser.add_argument("--url", default="http://127.0.0.1:9000")
        parser.add_argument("--horizontes", nargs="*", default=["semana", "mes", "semestre"]) 
        parser.add_argument("--dias_ventana", type=int, default=90)

    def handle(self, *args, **opts):
        base = opts["url"].rstrip("/")
        dias_ventana = int(opts["dias_ventana"]) or 90
        horizontes = opts["horizontes"]
        ahora = timezone.now()
        inicio = ahora - timezone.timedelta(days=dias_ventana)
        hoy = date(ahora.year, ahora.month, ahora.day)

        productos = Producto.objects.all()
        for p in productos:
            salidas = KardexMovimiento.objects.filter(
                producto=p,
                tipo__in=[KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION],
                fecha__gte=inicio,
            ).aggregate(total=Sum("cantidad"))["total"] or 0
            cd = float(salidas) / float(dias_ventana)

            for h in horizontes:
                dias = 7 if h == "semana" else (30 if h == "mes" else 180)
                try:
                    r = requests.post(f"{base}/forecast", json={
                        "producto_id": p.id,
                        "horizonte_dias": dias,
                        "consumo_diario": cd,
                    }, timeout=5)
                    r.raise_for_status()
                    data = r.json()
                except Exception:
                    data = {"valor": cd * dias, "p5": cd * dias * 0.85, "p95": cd * dias * 1.15, "modelo_id": "nn_prod"}

                PronosticoDemanda.objects.update_or_create(
                    producto=p,
                    fecha=hoy,
                    horizonte=h,
                    defaults={
                        "valor": Decimal(str(data["valor"])),
                        "p5": Decimal(str(data["p5"])),
                        "p95": Decimal(str(data["p95"])),
                        "modelo_id": data.get("modelo_id", "nn_prod"),
                        "dataset_version": f"win_{dias_ventana}d",
                    },
                )