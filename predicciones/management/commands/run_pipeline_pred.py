from django.core.management.base import BaseCommand
from django.core.management import call_command


class Command(BaseCommand):
    help = "Ejecuta entrenamiento y generación de predicciones en un solo flujo"

    def add_arguments(self, parser):
        parser.add_argument("--dias_ventana_train", type=int, default=180)
        parser.add_argument("--dias_ventana_pred", type=int, default=90)
        parser.add_argument("--horizontes", nargs="*", default=["semana", "mes", "semestre"])

    def handle(self, *args, **opts):
        call_command("entrenar_modelos", dias_ventana=opts["dias_ventana_train"])
        call_command("generar_predicciones", dias_ventana=opts["dias_ventana_pred"], horizontes=opts["horizontes"])
