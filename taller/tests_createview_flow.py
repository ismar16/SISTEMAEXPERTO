from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from crm.models import Cliente
from inventario.models import Producto, Categoria
from .models import OrdenServicio, OrdenServicioItem, Servicio, OrdenServicioServicio


User = get_user_model()


class TallerCreateViewFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='tec_create', password='pass123')
        from usuarios.models import PerfilUsuario
        perfil, _ = PerfilUsuario.objects.get_or_create(usuario=self.user)
        perfil.rol = PerfilUsuario.Rol.TECNICO
        perfil.activo = True
        perfil.save(update_fields=['rol', 'activo'])
        self.client.login(username='tec_create', password='pass123')

        self.cliente = Cliente.objects.create(nombre='Cliente Nuevo')
        self.categoria = Categoria.objects.create(nombre='Repuestos')
        self.producto = Producto.objects.create(
            sku='SKU-NEW-001', nombre='Batería', categoria=self.categoria
        )
        self.servicio = Servicio.objects.create(nombre='Instalación batería', precio=120)

    @staticmethod
    def _to_json(obj):
        import json
        return json.dumps(obj)

    def test_crear_orden_guarda_lineas_y_total(self):
        url = reverse('taller_orden_nueva')
        servicios_json = [
            {'servicio_id': self.servicio.id, 'nombre': self.servicio.nombre, 'cantidad': 1, 'precio': 120}
        ]
        items_json = [
            {'producto_id': self.producto.id, 'nombre': self.producto.nombre, 'cantidad': 2, 'costo': 50}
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
            'problema_reportado': 'Cambio de batería',
            'diagnostico_tecnico': 'N/A',
            'items_json': self._to_json(items_json),
            'servicios_json': self._to_json(servicios_json),
        }, follow=True)
        self.assertEqual(resp.status_code, 200)

        orden = OrdenServicio.objects.order_by('-id').first()
        self.assertIsNotNone(orden)
        self.assertEqual(orden.items.count(), 1)
        self.assertEqual(orden.servicios.count(), 1)
        item = orden.items.first()
        servicio = orden.servicios.first()
        self.assertEqual(int(item.cantidad), 2)
        self.assertEqual(float(item.costo_unitario), 50.0)
        self.assertEqual(float(item.total_costo), 100.0)
        self.assertEqual(int(servicio.cantidad), 1)
        self.assertEqual(float(servicio.precio_unitario), 120.0)
        self.assertEqual(float(servicio.total_precio), 120.0)
        self.assertEqual(float(orden.total), 220.0)