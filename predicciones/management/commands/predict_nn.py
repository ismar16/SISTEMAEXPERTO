from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db.models import Sum
from datetime import timedelta, date
import math
from io import BytesIO

from inventario.models import KardexMovimiento, Producto
from predicciones.models import ModeloNN, PronosticoDemanda


def daily_series(pid, days):
    hoy = timezone.now().date()
    inicio = hoy - timedelta(days=days)
    m = {}
    qs = KardexMovimiento.objects.filter(
        producto_id=pid,
        tipo__in=[KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION],
        fecha__date__gte=inicio,
    ).values("fecha__date").annotate(total=Sum("cantidad"))
    for r in qs:
        m[r["fecha__date"]] = int(r["total"] or 0)
    seq = [m.get(inicio + timedelta(days=i), 0) for i in range(days)]
    return seq


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("--dias_ventana", type=int, default=180)

    def handle(self, *args, **opts):
        import torch
        import torch.nn as nn

        dias = int(opts["dias_ventana"]) or 180
        hoy = timezone.now().date()
        hmap = {"semana": 7, "mes": 30, "semestre": 180}

        class Model(nn.Module):
            def __init__(self, input_size, hidden):
                super().__init__()
                self.lstm = nn.LSTM(input_size, hidden, batch_first=True)
                self.fc = nn.Linear(hidden, 1)
            def forward(self, x):
                o, _ = self.lstm(x)
                y = self.fc(o[:, -1, :])
                return y

        def _calendar_features(inicio, dias):
            dow_sin = []
            dow_cos = []
            mon_sin = []
            mon_cos = []
            weekend = []
            for i in range(dias):
                d = inicio + timedelta(days=i)
                wd = d.weekday()
                dow_sin.append(math.sin(2.0 * math.pi * (wd / 7.0)))
                dow_cos.append(math.cos(2.0 * math.pi * (wd / 7.0)))
                m = d.month
                mon_sin.append(math.sin(2.0 * math.pi * (m / 12.0)))
                mon_cos.append(math.cos(2.0 * math.pi * (m / 12.0)))
                weekend.append(1.0 if wd in (4, 5, 6) else 0.0)
            return dow_sin, dow_cos, mon_sin, mon_cos, weekend

        def _stock_available_series(pid, inicio, dias):
            entradas = {}
            salidas = {}
            qs_e = KardexMovimiento.objects.filter(
                producto_id=pid,
                tipo__in=[KardexMovimiento.Tipo.ENTRADA_COMPRA, KardexMovimiento.Tipo.ENTRADA_DEVOLUCION],
                fecha__date__gte=inicio,
            ).values("fecha__date").annotate(total=Sum("cantidad"))
            for r in qs_e:
                entradas[r["fecha__date"]] = int(r["total"] or 0)
            qs_s = KardexMovimiento.objects.filter(
                producto_id=pid,
                tipo__in=[KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION, KardexMovimiento.Tipo.SALIDA_MERMA],
                fecha__date__gte=inicio,
            ).values("fecha__date").annotate(total=Sum("cantidad"))
            for r in qs_s:
                salidas[r["fecha__date"]] = int(r["total"] or 0)
            bal = []
            acc = 0
            for i in range(dias):
                d = inicio + timedelta(days=i)
                acc += int(entradas.get(d, 0))
                acc -= int(salidas.get(d, 0))
                bal.append(1.0 if acc > 0 else 0.0)
            return bal

        pids = list(Producto.objects.values_list("id", flat=True))
        inicio = hoy - timedelta(days=dias)
        for pid in pids:
            seq = daily_series(pid, dias)
            prod = Producto.objects.filter(id=pid).first()
            precio = float(getattr(prod, "precio_venta_sugerido", 0) or 0)
            price_norm = float(precio) / 1000.0
            dow_sin, dow_cos, mon_sin, mon_cos, weekend = _calendar_features(inicio, dias)
            stock_ok = _stock_available_series(pid, inicio, dias)
            for hname, _ in hmap.items():
                rec = ModeloNN.objects.filter(producto_id=pid, horizonte=hname).first()
                if not rec:
                    continue
                win = int(getattr(rec, "input_window", 30) or 30)
                hid = int(getattr(rec, "hidden_size", 64) or 64)
                if len(seq) < win:
                    continue
                rows = []
                for j in range(win):
                    k = len(seq) - win + j
                    rows.append([
                        float(seq[k]),
                        float(dow_sin[k]),
                        float(dow_cos[k]),
                        float(mon_sin[k]),
                        float(mon_cos[k]),
                        float(weekend[k]),
                        float(price_norm),
                        0.0,
                        float(stock_ok[k]),
                    ])
                x = torch.tensor([rows], dtype=torch.float32)
                finput = x.shape[-1]
                m = Model(finput, hid)
                buf = BytesIO(rec.state)
                legacy = False
                try:
                    m.load_state_dict(torch.load(buf))
                except Exception:
                    legacy = True
                    m = Model(1, hid)
                    x = torch.tensor([seq[-win:]], dtype=torch.float32).unsqueeze(-1)
                m.eval()
                with torch.no_grad():
                    y = m(x).item()
                val = max(0.0, float(y))
                spread = max(0.1, min(0.3, math.sqrt(float(getattr(rec, "loss_mse", 0) or 0)) / max(val, 1.0)))
                p5 = max(0.0, val * (1.0 - spread))
                p95 = max(val, val * (1.0 + spread))
                val = round(val, 2)
                p5 = round(p5, 2)
                p95 = round(p95, 2)
                PronosticoDemanda.objects.update_or_create(
                    producto_id=pid,
                    fecha=hoy,
                    horizonte=hname,
                    defaults={
                        "valor": val,
                        "p5": p5,
                        "p95": p95,
                        "modelo_id": "nn_prod",
                        "dataset_version": f"win_{dias}_feats_v1" if not legacy else f"win_{dias}",
                    },
                )
