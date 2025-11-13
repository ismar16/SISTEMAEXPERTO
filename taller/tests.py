from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from crm.models import Cliente
from inventario.models import Producto, Categoria
from .models import OrdenServicio, OrdenServicioItem, Servicio, OrdenServicioServicio
from pos.models import SesionCaja


User = get_user_model()


class TallerPosFlowTests(TestCase):
    def setUp(self):
        # Usuario y login
        self.user = User.objects.create_user(username='tec', password='pass123')
        # Perfil del usuario como Técnico activo para habilitar edición
        from usuarios.models import PerfilUsuario
        perfil, _ = PerfilUsuario.objects.get_or_create(usuario=self.user)
        perfil.rol = PerfilUsuario.Rol.TECNICO
        perfil.activo = True
        perfil.save(update_fields=['rol', 'activo'])
        self.client.login(username='tec', password='pass123')
        # Datos base
        self.cliente = Cliente.objects.create(nombre='Cliente Test')
        self.categoria = Categoria.objects.create(nombre='Repuestos')
        self.producto = Producto.objects.create(
            nombre='Pantalla', sku='PANT-001', categoria=self.categoria,
            precio_venta=100, costo_adquisicion=60, stock=10
        )
        self.servicio = Servicio.objects.create(nombre='Cambio de pantalla', precio=150)

    def _crear_orden_inicial(self):
        orden = OrdenServicio.objects.create(
            cliente=self.cliente,
            tecnico=self.user,
            equipo_tipo='Telefono',
            problema_reportado='No enciende',
            estado=OrdenServicio.Estado.RECIBIDO,
            costo_mano_obra=50,
        )
        OrdenServicioItem.objects.create(
            orden=orden,
            producto=self.producto,
            cantidad=1,
            costo_unitario=60,
            total_costo=60,
        )
        OrdenServicioServicio.objects.create(
            orden=orden,
            servicio=self.servicio,
            cantidad=1,
            precio_unitario=150,
            total_precio=150,
        )
        return orden

    def test_editar_orden_reemplaza_lineas_y_actualiza_total(self):
        orden = self._crear_orden_inicial()
        # Total inicial = 150 (serv) + 60 (rep) + 50 (MO) = 260
        self.assertEqual(float(orden.total), 260.0)

        url = reverse('taller_orden_editar', args=[orden.id])
        # Editar: 2 servicios a 200 cada uno y 2 repuestos a 80, MO 70
        servicios_json = [
            {'servicio_id': self.servicio.id, 'nombre': self.servicio.nombre, 'cantidad': 2, 'precio': 200}
        ]
        items_json = [
            {'producto_id': self.producto.id, 'nombre': self.producto.nombre, 'cantidad': 2, 'costo': 80}
        ]
        resp = self.client.post(url, data={
            'cliente': self.cliente.id,
            'equipo_tipo': 'Telefono',
            'marca': '',
            'modelo': '',
            'imei_serie': '',
            'prioridad': 'media',
            'tecnico': self.user.id,
            'estado': OrdenServicio.Estado.RECIBIDO,
            'fecha_prometida': '',
            'passcode': '',
            'patron': False,
            'problema_reportado': 'No enciende',
            'diagnostico_tecnico': 'Prueba',
            'costo_mano_obra': 70,
            'items_json': self._to_json(items_json),
            'servicios_json': self._to_json(servicios_json),
        }, follow=True)
        self.assertEqual(resp.status_code, 200)

        orden.refresh_from_db()
        # Verificar que se reemplazaron las líneas
        self.assertEqual(orden.items.count(), 1)
        self.assertEqual(orden.servicios.count(), 1)
        item = orden.items.first()
        servicio = orden.servicios.first()
        self.assertEqual(float(item.costo_unitario), 80.0)
        self.assertEqual(int(item.cantidad), 2)
        self.assertEqual(float(item.total_costo), 160.0)
        self.assertEqual(float(servicio.precio_unitario), 200.0)
        self.assertEqual(int(servicio.cantidad), 2)
        self.assertEqual(float(servicio.total_precio), 400.0)
        self.assertEqual(float(orden.costo_mano_obra), 70.0)
        # Nuevo total = servicios 2*200=400 + repuestos 2*80=160 + MO 70 = 630
        self.assertEqual(float(orden.total), 630.0)

    def test_enviar_servicio_a_caja_usa_total_correcto(self):
        orden = self._crear_orden_inicial()
        # Abrir caja para el usuario
        SesionCaja.objects.create(vendedor=self.user, monto_inicial=100)

        url = reverse('pos_enviar_servicio_a_caja', args=[orden.id])
        resp = self.client.get(url, follow=True)
        self.assertEqual(resp.status_code, 200)
        # Carrito en sesión debe tener la orden con total correcto
        cart = self.client.session.get('pos_cart', [])
        self.assertTrue(any(x.get('orden_id') == orden.id for x in cart))
        item = next(x for x in cart if x.get('orden_id') == orden.id)
        self.assertEqual(float(item.get('total', 0)), float(orden.total))

    @staticmethod
    def _to_json(obj):
        import json
        return json.dumps(obj)
