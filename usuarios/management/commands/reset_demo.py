from django.core.management.base import BaseCommand
from django.core.management import call_command
from django.contrib.auth import get_user_model
from django.utils import timezone
from decimal import Decimal

class Command(BaseCommand):
    help = "Resetea TODOS los datos y carga un dataset demo coherente (usuarios, inventario, compras, POS)."

    def add_arguments(self, parser):
        parser.add_argument('--yes', action='store_true', help='Confirmar operación destructiva')
        parser.add_argument('--admin_user', default='admin')
        parser.add_argument('--admin_pass', default='admin123')

    def handle(self, *args, **opts):
        if not opts.get('yes'):
            self.stdout.write(self.style.ERROR('Debes confirmar con --yes (esta operación BORRA todos los datos).'))
            return

        call_command('flush', interactive=False)

        User = get_user_model()
        admin = User.objects.create_user(username=opts['admin_user'], password=opts['admin_pass'], first_name='Admin', last_name='Demo')

        from usuarios.models import PerfilUsuario
        PerfilUsuario.objects.update_or_create(usuario=admin, defaults={
            'rol': PerfilUsuario.Rol.ADMIN,
            'activo': True,
            'acceso_inventario': True,
            'acceso_pos': True,
            'acceso_taller': True,
            'acceso_compras': True,
            'acceso_crm': True,
            'acceso_usuarios': True,
            'acceso_dashboard': True,
            'acceso_experto': True,
        })

        from inventario.models import Categoria, Producto, ProductoProveedor, ArticuloInventario
        from compras.models import Proveedor, OrdenCompra, OrdenCompraItem
        from pos.models import Caja, SesionCaja, MovimientoCaja

        cat_tel = Categoria.objects.create(nombre='Teléfonos', descripcion='Smartphones')
        cat_acc = Categoria.objects.create(nombre='Accesorios', descripcion='Accesorios móviles')
        cat_rep = Categoria.objects.create(nombre='Repuestos', descripcion='Repuestos móviles')

        prov = Proveedor.objects.create(nombre='Proveedor General', telefono='999-999', email='proveedor@demo.com', ruc='123456789', direccion='Av. Principal 123')

        productos_def = [
            # sku, nombre, categoria, precio venta, serial
            ('A100', 'Samsung Galaxy S25', cat_tel, Decimal('1499.00'), True),
            ('A101', 'iPhone 17 Pro', cat_tel, Decimal('1999.00'), True),
            ('B200', 'Protector de pantalla i17', cat_acc, Decimal('12.00'), False),
            ('B201', 'Cargador USB-C 25W', cat_acc, Decimal('18.00'), False),
            ('B202', 'Case iPhone 17', cat_acc, Decimal('20.00'), False),
            ('R300', 'Pantalla Samsung S25', cat_rep, Decimal('250.00'), False),
        ]

        productos = []
        for sku, nombre, cat, pv, serial in productos_def:
            p = Producto.objects.create(
                sku=sku,
                nombre=nombre,
                categoria=cat,
                precio_venta_sugerido=pv,
                usa_serial=serial,
            )
            productos.append(p)
            ProductoProveedor.objects.create(
                producto=p,
                proveedor=prov,
                codigo_proveedor=sku,
                precio_compra=(pv * Decimal('0.6')),
                tiempo_entrega_dias=7,
                es_proveedor_principal=True,
                activo=True,
            )

        oc = OrdenCompra.objects.create(
            proveedor=prov,
            creada_por=admin,
            estado=OrdenCompra.Estado.RECIBIDA,
            fecha_creacion=timezone.now(),
            fecha_recibida=timezone.now(),
            impuesto_porcentaje=Decimal('18.00'),
            notas='Orden demo recibida para poblar stock',
        )

        subtotal = Decimal('0')
        for p in productos:
            cantidad = 5 if not p.usa_serial else 3
            costo_unit = (Decimal(str(p.precio_venta_sugerido)) * Decimal('0.6')).quantize(Decimal('0.01'))
            total_costo = (costo_unit * cantidad).quantize(Decimal('0.01'))
            OrdenCompraItem.objects.create(orden=oc, producto=p, cantidad=cantidad, costo_unitario=costo_unit, total_costo=total_costo)
            subtotal += total_costo
            for i in range(cantidad):
                ArticuloInventario.objects.create(
                    producto=p,
                    imei_1=(f"{p.sku}{i:02d}000000000000" if p.usa_serial else None),
                    estado='disponible',
                    costo_adquisicion=costo_unit,
                )

        impuestos = (subtotal * Decimal('0.18')).quantize(Decimal('0.01'))
        total = (subtotal + impuestos).quantize(Decimal('0.01'))
        oc.subtotal = subtotal
        oc.impuestos = impuestos
        oc.total = total
        oc.save(update_fields=['subtotal', 'impuestos', 'total'])

        caja = Caja.objects.create(nombre='Principal Admin', es_principal=True, activa=True, asignada_a=admin)
        sesion = SesionCaja.objects.create(vendedor=admin, caja=caja, monto_inicial=Decimal('1000.00'))
        MovimientoCaja.objects.create(
            sesion_caja=sesion,
            usuario=admin,
            tipo='ingreso',
            concepto='ingreso_manual',
            monto=Decimal('500.00'),
            notas='Semilla de caja demo'
        )

        self.stdout.write(self.style.SUCCESS('Datos reseteados y demo cargado.'))
        self.stdout.write(self.style.SUCCESS(f"Acceso: usuario='{opts['admin_user']}' contraseña='{opts['admin_pass']}'"))