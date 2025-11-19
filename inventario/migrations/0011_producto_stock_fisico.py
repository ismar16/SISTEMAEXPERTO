from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('inventario', '0010_articuloinventario_triggers_imei_uniq'),
    ]

    operations = [
        migrations.AddField(
            model_name='producto',
            name='stock_fisico',
            field=models.IntegerField(default=0),
        ),
    ]