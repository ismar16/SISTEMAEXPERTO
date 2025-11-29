from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('pos', '0005_movimientocaja_pos_movimie_sesion__46a445_idx_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='solicitudtrasladocaja',
            name='tipo',
            field=models.CharField(choices=[('ingreso', 'Solicitud de Ingreso'), ('egreso', 'Solicitud de Egreso')], default='ingreso', max_length=10),
        ),
    ]