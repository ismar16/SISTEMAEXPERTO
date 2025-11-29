from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta, date
from django.db.models import Sum
from math import sqrt

from inventario.models import KardexMovimiento, Producto
from predicciones.models import ModeloProducto


def _daily_series(producto_id, dias_ventana):
    hoy = timezone.now().date()
    inicio = hoy - timedelta(days=dias_ventana)
    series = {}
    qs = KardexMovimiento.objects.filter(
        producto_id=producto_id,
        tipo__in=[KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION],
        fecha__date__gte=inicio,
    ).values("fecha__date").annotate(total=Sum("cantidad"))
    for r in qs:
        series[r["fecha__date"]] = int(r["total"] or 0)
    days = [inicio + timedelta(days=i) for i in range(dias_ventana)]
    return [series.get(d, 0) for d in days]


def _train_alpha_window(x, alphas, ventanas):
    best = {"alpha": 0.3, "ventana": 30, "mse": float("inf"), "last_s": 0.0}
    n = len(x)
    for w in ventanas:
        if n < max(2, w + 2):
            continue
        init = sum(x[:w]) / float(w)
        for a in alphas:
            s = init
            errs = []
            for i in range(w, n):
                y = x[i]
                yhat = s
                errs.append((y - yhat) ** 2)
                s = a * y + (1.0 - a) * s
            mse = sum(errs) / float(len(errs) or 1)
            if mse < best["mse"]:
                best = {"alpha": a, "ventana": w, "mse": mse, "last_s": s}
    return best


class Command(BaseCommand):
    help = "Entrena parámetros por producto para pronóstico de demanda"

    def add_arguments(self, parser):
        parser.add_argument("--dias_ventana", type=int, default=180)
        parser.add_argument("--alphas", nargs="*", default=[0.1, 0.2, 0.3, 0.5, 0.7, 0.9])
        parser.add_argument("--ventanas", nargs="*", default=[7, 30])

    def handle(self, *args, **opts):
        dias_ventana = int(opts["dias_ventana"]) or 180
        alphas = [float(a) for a in opts["alphas"]]
        ventanas = [int(v) for v in opts["ventanas"]]
        productos = Producto.objects.all().values_list("id", flat=True)
        for pid in productos:
            x = _daily_series(pid, dias_ventana)
            res = _train_alpha_window(x, alphas, ventanas)
            ModeloProducto.objects.update_or_create(
                producto_id=pid,
                modelo_id="exp_smoothing",
                defaults={
                    "alpha": res["alpha"],
                    "ventana": res["ventana"],
                    "error_mse": float(res["mse"] or 0.0),
                    "consumo_est": float(res["last_s"] or 0.0),
                },
            )
