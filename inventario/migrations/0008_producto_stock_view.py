from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('inventario', '0007_articuloinventario_uniq_articulo_imei1_and_more'),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                DROP VIEW IF EXISTS inventario_producto_stock;
                CREATE VIEW inventario_producto_stock AS
                SELECT p.id AS producto_id,
                       COUNT(a.id) AS stock_disponible
                FROM inventario_producto p
                LEFT JOIN inventario_articuloinventario a
                  ON a.producto_id = p.id AND a.estado = 'disponible'
                GROUP BY p.id;
            """,
            reverse_sql="""
                DROP VIEW IF EXISTS inventario_producto_stock;
            """,
        ),
    ]