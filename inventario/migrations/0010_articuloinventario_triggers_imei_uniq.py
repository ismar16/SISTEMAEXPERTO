from django.db import migrations


TRIGGER_INSERT = r"""
DROP TRIGGER IF EXISTS inventario_ai_imei_uniq_ins;
CREATE TRIGGER inventario_ai_imei_uniq_ins BEFORE INSERT ON inventario_articuloinventario
FOR EACH ROW
BEGIN
  IF NEW.imei_1 IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM inventario_articuloinventario WHERE imei_1 = NEW.imei_1 OR imei_2 = NEW.imei_1) THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'IMEI duplicado (imei_1)';
    END IF;
  END IF;
  IF NEW.imei_2 IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM inventario_articuloinventario WHERE imei_1 = NEW.imei_2 OR imei_2 = NEW.imei_2) THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'IMEI duplicado (imei_2)';
    END IF;
  END IF;
END;
"""

TRIGGER_UPDATE = r"""
DROP TRIGGER IF EXISTS inventario_ai_imei_uniq_upd;
CREATE TRIGGER inventario_ai_imei_uniq_upd BEFORE UPDATE ON inventario_articuloinventario
FOR EACH ROW
BEGIN
  IF NEW.imei_1 IS NOT NULL THEN
    IF EXISTS (
      SELECT 1 FROM inventario_articuloinventario
      WHERE (imei_1 = NEW.imei_1 OR imei_2 = NEW.imei_1) AND id <> NEW.id
    ) THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'IMEI duplicado en actualización (imei_1)';
    END IF;
  END IF;
  IF NEW.imei_2 IS NOT NULL THEN
    IF EXISTS (
      SELECT 1 FROM inventario_articuloinventario
      WHERE (imei_1 = NEW.imei_2 OR imei_2 = NEW.imei_2) AND id <> NEW.id
    ) THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'IMEI duplicado en actualización (imei_2)';
    END IF;
  END IF;
END;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('inventario', '0009_remove_articuloinventario_uniq_articulo_imei1_and_more'),
    ]

    operations = [
        migrations.RunSQL(sql=TRIGGER_INSERT, reverse_sql="DROP TRIGGER IF EXISTS inventario_ai_imei_uniq_ins;"),
        migrations.RunSQL(sql=TRIGGER_UPDATE, reverse_sql="DROP TRIGGER IF EXISTS inventario_ai_imei_uniq_upd;"),
    ]