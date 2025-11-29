from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from inventario.models import Producto, Categoria, KardexMovimiento
from compras.models import Proveedor, OrdenCompra
from pos.models import SesionCaja, Venta, VentaItem


User = get_user_model()


class ComprasInventarioKardexFlowTests(TestCase):
    def setUp(self):
        # Usuario y login
        self.user = User.objects.create_user(username='comprador', password='pass123')
        self.client.login(username='comprador', password='pass123')
        # Abrir sesión de caja para permitir facturar compras
        SesionCaja.objects.create(vendedor=self.user, monto_inicial=1000)
        # Datos base
        self.categoria = Categoria.objects.create(nombre='General')
        self.producto = Producto.objects.create(
            nombre='Producto No Serial', sku='PRD-001', categoria=self.categoria, usa_serial=False, precio_venta_sugerido=150
        )
        self.proveedor = Proveedor.objects.create(nombre='Proveedor Test')

    @staticmethod
    def _to_json(obj):
        import json
        return json.dumps(obj)

    def test_compra_recepcion_actualiza_inventario_y_kardex_y_venta_registra_salida(self):
        # Crear orden de compra con items_json
        items_json = [
            {
                'producto_id': self.producto.id,
                'nombre': self.producto.nombre,
                'cantidad': 3,
                'costo': 100,
                'precio_venta': 160,
            }
        ]

        crear_url = reverse('compras_orden_nueva')
        resp = self.client.post(crear_url, data={
            'proveedor': self.proveedor.id,
            'estado': OrdenCompra.Estado.ORDENADA,
            'fecha_estimada': '',
            'notas': 'Orden de prueba',
            'impuesto_porcentaje': 0,
            'descuento_monto': 0,
            'items_json': self._to_json(items_json),
        }, follow=True)
        self.assertEqual(resp.status_code, 200)

        oc = OrdenCompra.objects.order_by('-id').first()
        self.assertIsNotNone(oc)
        self.assertEqual(oc.items.count(), 1)

        # Recibir y pagar ahora desde UpdateView
        editar_url = reverse('compras_orden_editar', args=[oc.id])
        resp2 = self.client.post(editar_url, data={
            'proveedor': self.proveedor.id,
            'estado': OrdenCompra.Estado.ORDENADA,
            'fecha_estimada': '',
            'notas': 'Recepción inmediata',
            'impuesto_porcentaje': 0,
            'descuento_monto': 0,
            'items_json': self._to_json(items_json),
            'accion_guardar': 'recibir_pagar',
        }, follow=True)
        self.assertEqual(resp2.status_code, 200)

        oc.refresh_from_db()
        self.assertEqual(oc.estado, OrdenCompra.Estado.RECIBIDA)
        # Ejecutar facturación explícita
        facturar_url = reverse('compras_orden_facturar', args=[oc.id])
        resp3 = self.client.get(facturar_url, follow=True)
        self.assertEqual(resp3.status_code, 200)
        oc.refresh_from_db()
        self.assertTrue(oc.facturada_en_caja)

        # Inventario: artículos creados para producto no serial
        stock_disponible = Producto.objects.get(pk=self.producto.id).stock_disponible
        self.assertEqual(int(stock_disponible), 3)

        # Kardex: verificar entrada de compra y saldos
        mov_entrada = KardexMovimiento.objects.filter(producto=self.producto, tipo=KardexMovimiento.Tipo.ENTRADA_COMPRA).order_by('-fecha').first()
        self.assertIsNotNone(mov_entrada)
        self.assertEqual(int(mov_entrada.cantidad), 3)
        self.assertEqual(float(mov_entrada.costo_unitario), 100.0)
        self.assertEqual(float(mov_entrada.costo_total), 300.0)
        self.assertEqual(int(mov_entrada.saldo_cantidad_resultante or 0), 3)
        self.assertEqual(round(float(mov_entrada.costo_promedio_resultante or 0), 2), 100.0)

        # Venta: crear movimiento de salida que descuente stock y use CPP como costo unitario
        venta = Venta.objects.create(vendedor=self.user)
        VentaItem.objects.create(
            venta=venta,
            tipo=VentaItem.Tipo.PRODUCTO,
            producto=self.producto,
            cantidad=2,
            precio_unitario=200,
            total_precio=400,
        )

        mov_salida = KardexMovimiento.objects.filter(producto=self.producto, tipo=KardexMovimiento.Tipo.SALIDA_VENTA).order_by('-fecha').first()
        self.assertIsNotNone(mov_salida)
        self.assertEqual(int(mov_salida.cantidad), 2)
        self.assertEqual(round(float(mov_salida.costo_unitario or 0), 2), 100.0)
        self.assertEqual(round(float(mov_salida.costo_total or 0), 2), 200.0)
        self.assertEqual(int(mov_salida.saldo_cantidad_resultante or 0), 1)
        self.assertEqual(round(float(mov_salida.costo_promedio_resultante or 0), 2), 100.0)

    def test_compra_serial_captura_imei_crea_articulos_y_kardex(self):
        # Producto con IMEI
        producto_serial = Producto.objects.create(
            nombre='Telefono Serial', sku='TEL-001', categoria=self.categoria, usa_serial=True, precio_venta_sugerido=500
        )

        items_json = [{
            'producto_id': producto_serial.id,
            'nombre': producto_serial.nombre,
            'cantidad': 2,
            'costo': 300,
            'precio_venta': 550,
        }]

        crear_url = reverse('compras_orden_nueva')
        resp = self.client.post(crear_url, data={
            'proveedor': self.proveedor.id,
            'estado': OrdenCompra.Estado.ORDENADA,
            'fecha_estimada': '',
            'notas': 'OC con seriales',
            'impuesto_porcentaje': 0,
            'descuento_monto': 0,
            'items_json': self._to_json(items_json),
        }, follow=True)
        self.assertEqual(resp.status_code, 200)

        oc = OrdenCompra.objects.order_by('-id').first()
        self.assertIsNotNone(oc)
        self.assertEqual(oc.items.count(), 1)
        it = oc.items.first()

        # Marcar recibida (no crea artículos para seriales)
        editar_url = reverse('compras_orden_editar', args=[oc.id])
        resp2 = self.client.post(editar_url, data={
            'proveedor': self.proveedor.id,
            'estado': OrdenCompra.Estado.ORDENADA,
            'fecha_estimada': '',
            'notas': 'Recepción preparada',
            'impuesto_porcentaje': 0,
            'descuento_monto': 0,
            'items_json': self._to_json(items_json),
            'accion_guardar': 'recibir_pagar',
        }, follow=True)
        self.assertEqual(resp2.status_code, 200)
        oc.refresh_from_db()
        self.assertEqual(oc.estado, OrdenCompra.Estado.RECIBIDA)

        # Capturar IMEIs para cada unidad
        cap_url = reverse('compras_orden_capturar_imei', args=[oc.id])
        post_data = {
            f'imei_1_{it.id}_1': '123456789012345',
            f'imei_2_{it.id}_1': '223456789012345',
            f'color_{it.id}_1': 'Negro',
            f'imei_1_{it.id}_2': '323456789012345',
            f'imei_2_{it.id}_2': '423456789012345',
            f'color_{it.id}_2': 'Azul',
            f'condicion_{it.id}': 'nuevo',
            'condicion_no_serial': 'nuevo',
        }
        resp3 = self.client.post(cap_url, data=post_data, follow=True)
        self.assertEqual(resp3.status_code, 200)

        # Artículos creados con IMEIs
        from inventario.models import ArticuloInventario
        arts = ArticuloInventario.objects.filter(producto=producto_serial)
        self.assertEqual(arts.count(), 2)
        self.assertTrue(arts.filter(imei_1='123456789012345').exists())
        self.assertTrue(arts.filter(imei_1='323456789012345').exists())

        # Kardex entrada con saldo y CPP
        mov = KardexMovimiento.objects.filter(producto=producto_serial, tipo=KardexMovimiento.Tipo.ENTRADA_COMPRA).order_by('-fecha').first()
        self.assertIsNotNone(mov)
        self.assertEqual(int(mov.cantidad), 2)
        self.assertEqual(round(float(mov.costo_unitario), 2), 300.0)
        self.assertEqual(round(float(mov.costo_total), 2), 600.0)
        self.assertEqual(int(mov.saldo_cantidad_resultante or 0), 2)
        self.assertEqual(round(float(mov.costo_promedio_resultante or 0), 2), 300.0)

    def test_impuestos_y_descuentos_total_y_caja_y_kardex(self):
        items_json = [{
            'producto_id': self.producto.id,
            'nombre': self.producto.nombre,
            'cantidad': 10,
            'costo': 100,
            'precio_venta': 160,
        }]

        crear_url = reverse('compras_orden_nueva')
        resp = self.client.post(crear_url, data={
            'proveedor': self.proveedor.id,
            'estado': OrdenCompra.Estado.ORDENADA,
            'fecha_estimada': '',
            'notas': 'OC con impuestos',
            'impuesto_porcentaje': 18,
            'descuento_monto': 100,
            'items_json': self._to_json(items_json),
        }, follow=True)
        self.assertEqual(resp.status_code, 200)
        oc = OrdenCompra.objects.order_by('-id').first()
        self.assertIsNotNone(oc)

        # Recibir y pagar
        editar_url = reverse('compras_orden_editar', args=[oc.id])
        resp2 = self.client.post(editar_url, data={
            'proveedor': self.proveedor.id,
            'estado': OrdenCompra.Estado.ORDENADA,
            'fecha_estimada': '',
            'notas': 'Recepción impuestos',
            'impuesto_porcentaje': 18,
            'descuento_monto': 100,
            'items_json': self._to_json(items_json),
            'accion_guardar': 'recibir_pagar',
        }, follow=True)
        self.assertEqual(resp2.status_code, 200)
        oc.refresh_from_db()
        self.assertEqual(int(oc.subtotal), 1000)
        self.assertEqual(int(oc.impuestos), 180)
        self.assertEqual(int(oc.total), 1080)

        # Facturar compra
        fact_url = reverse('compras_orden_facturar', args=[oc.id])
        resp3 = self.client.get(fact_url, follow=True)
        self.assertEqual(resp3.status_code, 200)
        oc.refresh_from_db()
        self.assertTrue(oc.facturada_en_caja)

        # Kardex entrada debe reflejar subtotal y costos
        mov = KardexMovimiento.objects.filter(producto=self.producto, tipo=KardexMovimiento.Tipo.ENTRADA_COMPRA).order_by('-fecha').first()
        self.assertIsNotNone(mov)
        self.assertEqual(int(mov.cantidad), 10)
        self.assertEqual(round(float(mov.costo_unitario), 2), 100.0)
        self.assertEqual(round(float(mov.costo_total), 2), 1000.0)
        self.assertEqual(int(mov.saldo_cantidad_resultante or 0), 10)
        self.assertEqual(round(float(mov.costo_promedio_resultante or 0), 2), 100.0)