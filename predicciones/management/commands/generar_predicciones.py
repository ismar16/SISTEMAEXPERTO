from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta, date
from decimal import Decimal
from django.db.models import Sum

from inventario.models import Producto, KardexMovimiento, ProductoProveedor
from compras.models import OrdenCompra, OrdenCompraItem
from predicciones.models import PronosticoDemanda, RiesgoStockout, RecomendacionCompra


class Command(BaseCommand):
    help = "Genera datos de pronóstico y recomendaciones"

    def add_arguments(self, parser):
        parser.add_argument("--horizontes", nargs="*", default=["semana", "mes", "semestre"]) 
        parser.add_argument("--dias_ventana", type=int, default=90)

    def handle(self, *args, **options):
        horizontes = options["horizontes"]
        dias_ventana = int(options["dias_ventana"]) or 90
        ahora = timezone.now()
        hoy = date(ahora.year, ahora.month, ahora.day)

        productos = Producto.objects.all()

        for p in productos:
            rel = ProductoProveedor.objects.filter(producto=p, activo=True).order_by("-es_proveedor_principal", "tiempo_entrega_dias").first()
            lead_time = int(getattr(rel, "tiempo_entrega_dias", 7) or 7)

            transit_qs = OrdenCompraItem.objects.filter(
                producto=p,
                orden__estado=OrdenCompra.Estado.ORDENADA,
            )
            en_transito = int(transit_qs.aggregate(s=Sum("cantidad"))["s"] or 0)

            stock = int(getattr(p, "stock_disponible", 0) or 0)

            for h in horizontes:
                if h == "semana":
                    dias = 7
                elif h == "mes":
                    dias = 30
                else:
                    dias = 180

                pred = PronosticoDemanda.objects.filter(producto=p, fecha=hoy, horizonte=h, modelo_id="nn_prod").first()
                if not pred:
                    consumo_diario = 0.0
                else:
                    consumo_diario = float(getattr(pred, "valor", 0) or 0) / float(dias)

                demanda_ciclo = consumo_diario * float(lead_time)
                stock_seguridad = consumo_diario * 3.0
                punto_reorden = int(demanda_ciclo + stock_seguridad)
                deficit = max(punto_reorden - (stock + en_transito), 0)
                base = max(demanda_ciclo + stock_seguridad, 1.0)
                prob = min(0.95, max(0.05, float(deficit) / float(base)))

                RiesgoStockout.objects.update_or_create(
                    producto=p,
                    horizonte_dias=dias,
                    defaults={
                        "prob_riesgo": prob,
                        "punto_reorden": punto_reorden,
                    },
                )

                sugerido = max(int((consumo_diario * float(dias)) - (stock + en_transito)), 0)
                if sugerido > 0:
                    costo = Decimal("0")
                    if rel and getattr(rel, "precio_compra", None) is not None:
                        costo = Decimal(str(sugerido)) * rel.precio_compra
                    RecomendacionCompra.objects.update_or_create(
                        producto=p,
                        horizonte=h,
                        defaults={
                            "cantidad_sugerida": sugerido,
                            "justificacion": "cobertura",
                            "costo_estimado": costo,
                        },
                    )
