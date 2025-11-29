from django.db import migrations, models
import django.utils.timezone
from decimal import Decimal


def init_caja_saldos(apps, schema_editor):
    Caja = apps.get_model('pos', 'Caja')
    SesionCaja = apps.get_model('pos', 'SesionCaja')
    CajaSaldo = apps.get_model('pos', 'CajaSaldo')
    from django.db.models import Sum

    for caja in Caja.objects.all():
        cs, _ = CajaSaldo.objects.get_or_create(caja_id=caja.id, defaults={
            'saldo_actual': Decimal('0'),
            'ultima_actualizacion': django.utils.timezone.now(),
        })
        abiertas = list(SesionCaja.objects.filter(caja_id=caja.id, fecha_cierre__isnull=True))
        if abiertas:
            # sumar saldos esperados de sesiones abiertas
            saldo = Decimal('0')
            MovimientoCaja = apps.get_model('pos', 'MovimientoCaja')
            for s in abiertas:
                ingresos = MovimientoCaja.objects.filter(sesion_caja_id=s.id, tipo='ingreso').aggregate(s=Sum('monto'))['s'] or Decimal('0')
                egresos = MovimientoCaja.objects.filter(sesion_caja_id=s.id, tipo='egreso').aggregate(s=Sum('monto'))['s'] or Decimal('0')
                saldo += Decimal(str(s.monto_inicial or 0)) + Decimal(str(ingresos)) - Decimal(str(egresos))
            cs.saldo_actual = saldo
            cs.ultima_actualizacion = django.utils.timezone.now()
            cs.save(update_fields=['saldo_actual', 'ultima_actualizacion'])
        else:
            ultima = SesionCaja.objects.filter(caja_id=caja.id).order_by('-fecha_cierre', '-fecha_apertura').first()
            if ultima:
                cs.saldo_actual = Decimal(str(ultima.monto_final or 0))
                cs.ultima_actualizacion = django.utils.timezone.now()
                cs.save(update_fields=['saldo_actual', 'ultima_actualizacion'])


class Migration(migrations.Migration):
    dependencies = [
        ('pos', '0007_venta_tipo_venta_alter_movimientocaja_concepto'),
    ]

    operations = [
        migrations.CreateModel(
            name='CajaSaldo',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('saldo_actual', models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ('ultima_actualizacion', models.DateTimeField(default=django.utils.timezone.now)),
                ('caja', models.OneToOneField(on_delete=models.deletion.CASCADE, related_name='saldo', to='pos.caja')),
            ],
            options={
                'verbose_name': 'Saldo de Caja',
                'verbose_name_plural': 'Saldos de Cajas',
            },
        ),
        migrations.RunPython(init_caja_saldos, migrations.RunPython.noop),
    ]

