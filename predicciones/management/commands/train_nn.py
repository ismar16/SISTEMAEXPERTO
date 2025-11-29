from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db.models import Sum
from datetime import timedelta, date
from io import BytesIO
import math

from inventario.models import KardexMovimiento, Producto
from predicciones.models import ModeloNN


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
        parser.add_argument("--input_window", type=int, default=30)
        parser.add_argument("--hidden_size", type=int, default=64)
        parser.add_argument("--epochs", type=int, default=10)

    def handle(self, *args, **opts):
        import torch
        import torch.nn as nn
        import torch.optim as optim

        dias = int(opts["dias_ventana"]) or 180
        win = int(opts["input_window"]) or 30
        hid = int(opts["hidden_size"]) or 64
        epochs = int(opts["epochs"]) or 10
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
        hoy = timezone.now().date()
        inicio = hoy - timedelta(days=dias)
        for pid in pids:
            seq = daily_series(pid, dias)
            if len(seq) < win + 2:
                continue
            prod = Producto.objects.filter(id=pid).first()
            precio = float(getattr(prod, "precio_venta_sugerido", 0) or 0)
            price_norm = float(precio) / 1000.0
            dow_sin, dow_cos, mon_sin, mon_cos, weekend = _calendar_features(inicio, dias)
            stock_ok = _stock_available_series(pid, inicio, dias)
            xall = []
            for i in range(len(seq) - win - 1):
                rows = []
                for j in range(win):
                    k = i + j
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
                xall.append(rows)
            xall = torch.tensor(xall, dtype=torch.float32)
            finput = xall.shape[-1]
            for hname, hdays in hmap.items():
                ysum = []
                for i in range(len(seq) - win - 1):
                    ysum.append(sum(seq[i + 1 : i + 1 + min(hdays, len(seq) - (i + 1))]))
                ysum = torch.tensor(ysum, dtype=torch.float32).unsqueeze(-1)
                model = Model(finput, hid)
                opt = optim.Adam(model.parameters(), lr=1e-3)
                lossf = nn.MSELoss()
                model.train()
                for _ in range(epochs):
                    opt.zero_grad()
                    out = model(xall)
                    loss = lossf(out, ysum)
                    loss.backward()
                    opt.step()
                model.eval()
                with torch.no_grad():
                    out = model(xall)
                    loss = lossf(out, ysum).item()
                buf = BytesIO()
                torch.save(model.state_dict(), buf)
                ModeloNN.objects.update_or_create(
                    producto_id=pid,
                    horizonte=hname,
                    defaults={
                        "input_window": win,
                        "hidden_size": hid,
                        "state": buf.getvalue(),
                        "loss_mse": float(loss or 0.0),
                        "dataset_version": f"win_{dias}_feats_v1",
                    },
                )
