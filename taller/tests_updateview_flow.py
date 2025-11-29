from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from crm.models import Cliente
from inventario.models import Producto, Categoria
from .models import OrdenServicio, OrdenServicioItem, Servicio, OrdenServicioServicio


User = get_user_model()


class TallerUpdateViewFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='tec2', password='pass123')
        from usuarios.models import PerfilUsuario
        perfil, _ = PerfilUsuario.objects.get_or_create(usuario=self.user)
        perfil.rol = PerfilUsuario.Rol.TECNICO
        perfil.activo = True
        perfil.save(update_fields=['rol', 'activo'])
        self.client.login(username='tec2', password='pass123')

        self.cliente = Cliente.objects.create(nombre='Cliente Flow')
        self.categoria = Categoria.objects.create(nombre='Repuestos')
        self.producto = Producto.objects.create(
            sku='SKU-TEST-001', nombre='Pantalla Genérica', categoria=self.categoria
        )
        self.servicio = Servicio.objects.create(nombre='Cambio de pantalla', precio=150)

    def _crear_orden(self):
        orden = OrdenServicio.objects.create(
            cliente=self.cliente,
            tecnico=self.user,
            equipo_tipo='Telefono',
            problema_reportado='No enciende',
            estado=OrdenServicio.Estado.RECIBIDO,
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

    @staticmethod
    def _to_json(obj):
        import json
        return json.dumps(obj)

    def test_update_replaces_lines_when_json_present(self):
        orden = self._crear_orden()
        url = reverse('taller_orden_editar', args=[orden.id])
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
            'items_json': self._to_json(items_json),
            'servicios_json': self._to_json(servicios_json),
        }, follow=True)
        self.assertEqual(resp.status_code, 200)

        orden.refresh_from_db()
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
        self.assertEqual(float(orden.total), 560.0)