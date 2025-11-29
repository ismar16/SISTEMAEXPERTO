from django.core.management.base import BaseCommand
from django.core.management import call_command
from django.utils import timezone


class Command(BaseCommand):
    help = "Resetea datos no de usuarios, carga históricos realistas y entrena/predice NN"

    def add_arguments(self, parser):
        parser.add_argument("--meses", type=int, default=18)
        parser.add_argument("--ventas_por_dia", type=int, default=6)
        parser.add_argument("--ordenes_taller_por_dia", type=int, default=2)
        parser.add_argument("--dias_ventana", type=int, default=180)
        parser.add_argument("--input_window", type=int, default=30)
        parser.add_argument("--hidden_size", type=int, default=64)
        parser.add_argument("--epochs", type=int, default=8)

    def handle(self, *args, **opts):
        meses = int(opts.get("meses") or 18)
        ventas_d = int(opts.get("ventas_por_dia") or 6)
        ots_d = int(opts.get("ordenes_taller_por_dia") or 2)
        dias = int(opts.get("dias_ventana") or 180)
        win = int(opts.get("input_window") or 30)
        hid = int(opts.get("hidden_size") or 64)
        epochs = int(opts.get("epochs") or 8)

        call_command("seed_demo", meses=meses, ventas_por_dia=ventas_d, ordenes_taller_por_dia=ots_d)
        call_command("train_nn", dias_ventana=dias, input_window=win, hidden_size=hid, epochs=epochs)
        call_command("predict_nn", dias_ventana=dias)

        hoy = timezone.now().date()
        from predicciones.models import PronosticoDemanda
        total = PronosticoDemanda.objects.filter(fecha=hoy).count()
        self.stdout.write(self.style.SUCCESS(f"Reset y predicciones generadas: {total} pronósticos de NN"))
