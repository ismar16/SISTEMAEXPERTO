from typing import List, Dict
from experta import KnowledgeEngine, Fact, Rule, AS, MATCH, TEST
from django.utils import timezone
from django.conf import settings
from datetime import timedelta

from taller.models import OrdenServicio, OrdenServicioItem
from inventario.models import Producto, ProductoProveedor
from compras.models import OrdenCompra, OrdenCompraItem


# Umbrales configurables para tiempos en Taller
TALLER_DIAS_MAX_ALTA = getattr(settings, 'TALLER_DIAS_MAX_ALTA', 2)
TALLER_DIAS_MAX_MEDIA = getattr(settings, 'TALLER_DIAS_MAX_MEDIA', 4)
TALLER_DIAS_MAX_BAJA = getattr(settings, 'TALLER_DIAS_MAX_BAJA', 6)


class OrdenFact(Fact):
    """Hecho de orden de servicio con métricas relevantes"""
    orden_id: int
    cliente: str
    estado: str
    prioridad: str
    tecnico_asignado: bool
    diagnostico_ok: bool
    dias_en_taller: int
    dias_atraso: int
    faltantes_repuestos: int
    total: float


class TallerEngine(KnowledgeEngine):
    def __init__(self):
        super().__init__()
        self.recomendaciones: List[Dict] = []

    @Rule(AS.f << OrdenFact(orden_id=MATCH.oid, cliente=MATCH.c, estado=MATCH.e, dias_atraso=MATCH.da),
          TEST(lambda e, da: e != OrdenServicio.Estado.ENTREGADO and da > 0))
    def retraso_entrega(self, oid, c, e, da):
        detalle = f"Orden con atraso de {da} día(s) respecto a fecha prometida. Contactar cliente y replanificar."
        self.recomendaciones.append({'titulo': f"Retraso en entrega: OT #{oid}", 'detalle': detalle})

    @Rule(AS.f << OrdenFact(orden_id=MATCH.oid, estado=MATCH.e, diagnostico_ok=MATCH.diag),
          TEST(lambda e, diag: e in (OrdenServicio.Estado.RECIBIDO, OrdenServicio.Estado.DIAGNOSTICO) and not diag))
    def pendiente_diagnostico(self, oid, e, diag):
        detalle = "Diagnóstico técnico pendiente. Completar diagnóstico para avanzar a proceso o cotización."
        self.recomendaciones.append({'titulo': f"Completar diagnóstico: OT #{oid}", 'detalle': detalle})

    @Rule(AS.f << OrdenFact(orden_id=MATCH.oid, estado=MATCH.e, faltantes_repuestos=MATCH.falt))
    def revisar_repuestos(self, oid, e, falt):
        if e == OrdenServicio.Estado.ESPERANDO_REPUESTO and falt > 0:
            # Generar órdenes de compra en borrador, agrupadas por proveedor
            ot = OrdenServicio.objects.select_related('cliente').prefetch_related('items__producto').get(id=oid)
            creadas = _crear_orden_compra_borrador(ot)
            if creadas:
                for oc in creadas:
                    detalle = f"Faltan repuestos. Se creó OC #{oc.id} para {oc.proveedor.nombre} en estado borrador."
                    self.recomendaciones.append({'titulo': f"Reponer repuestos: OT #{oid}", 'detalle': detalle})
            else:
                detalle = "Faltan repuestos, pero no se encontró proveedor activo para los productos."
                self.recomendaciones.append({'titulo': f"Reponer repuestos: OT #{oid}", 'detalle': detalle})
        elif e == OrdenServicio.Estado.ESPERANDO_REPUESTO and falt == 0:
            detalle = "Repuestos disponibles en stock. Avanzar estado a 'En Proceso'."
            self.recomendaciones.append({'titulo': f"Mover a En Proceso: OT #{oid}", 'detalle': detalle})

    @Rule(AS.f << OrdenFact(orden_id=MATCH.oid, estado=MATCH.e, prioridad=MATCH.p, dias_en_taller=MATCH.dt),
          TEST(lambda e, p, dt: e == OrdenServicio.Estado.EN_PROCESO and (
              (p == 'alta' and dt > TALLER_DIAS_MAX_ALTA) or
              (p == 'media' and dt > TALLER_DIAS_MAX_MEDIA) or
              (p == 'baja' and dt > TALLER_DIAS_MAX_BAJA)
          )))
    def en_proceso_largo(self, oid, p, dt):
        detalle = f"Orden en proceso {dt} día(s). Repriorizar y asignar tiempos adicionales según prioridad {p}."
        self.recomendaciones.append({'titulo': f"Acelerar OT #{oid}", 'detalle': detalle})

    @Rule(AS.f << OrdenFact(orden_id=MATCH.oid, estado=MATCH.e, total=MATCH.t),
          TEST(lambda e, t: e == OrdenServicio.Estado.LISTO_PAGO and (t is None or float(t) <= 0)))
    def listo_pago_sin_cobro(self, oid, e, t):
        detalle = "Orden lista para pago sin cargos registrados. Verificar servicios/mano de obra y emitir comprobante."
        self.recomendaciones.append({'titulo': f"Registrar cobro: OT #{oid}", 'detalle': detalle})

    @Rule(AS.f << OrdenFact(orden_id=MATCH.oid, estado=MATCH.e, tecnico_asignado=MATCH.ta),
          TEST(lambda e, ta: e != OrdenServicio.Estado.ENTREGADO and not ta))
    def sin_tecnico_asignado(self, oid, e, ta):
        detalle = "Orden sin técnico asignado. Asignar responsable para evitar demoras."
        self.recomendaciones.append({'titulo': f"Asignar técnico: OT #{oid}", 'detalle': detalle})


def _calc_faltantes_repuestos(orden: OrdenServicio) -> int:
    faltantes = 0
    for item in orden.items.select_related('producto').all():
        stock = int(getattr(item.producto, 'stock_disponible', 0) or 0)
        faltantes += max(item.cantidad - stock, 0)
    return int(faltantes)


def _dias(value) -> int:
    if not value:
        return 0
    try:
        return (timezone.now() - value).days
    except Exception:
        return 0


def cargar_hechos(engine: TallerEngine):
    qs = OrdenServicio.objects.select_related('cliente', 'tecnico').prefetch_related('items', 'servicios')
    for ot in qs.all():
        dias_en_taller = _dias(ot.fecha_ingreso)
        dias_atraso = 0
        if ot.fecha_prometida:
            delta = timezone.now() - ot.fecha_prometida
            dias_atraso = max(delta.days, 0)
        diag_ok = bool((ot.diagnostico_tecnico or '').strip())
        faltantes = _calc_faltantes_repuestos(ot)
        total = float(getattr(ot, 'total', 0) or 0)
        engine.declare(OrdenFact(
            orden_id=ot.id,
            cliente=str(ot.cliente),
            estado=ot.estado,
            prioridad=ot.prioridad,
            tecnico_asignado=bool(ot.tecnico_id),
            diagnostico_ok=diag_ok,
            dias_en_taller=dias_en_taller,
            dias_atraso=dias_atraso,
            faltantes_repuestos=faltantes,
            total=total,
        ))


def ejecutar_taller() -> List[Dict]:
    engine = TallerEngine()
    engine.reset()
    cargar_hechos(engine)
    engine.run()
    return engine.recomendaciones


def _buscar_proveedor_para_producto(producto_id: int):
    qs = ProductoProveedor.objects.filter(producto_id=producto_id, activo=True)
    if not qs.exists():
        return None
    principal = qs.filter(es_proveedor_principal=True).order_by('tiempo_entrega_dias').first()
    return principal or qs.order_by('tiempo_entrega_dias').first()


def _oc_borrador_existente(proveedor_id: int, ot_id: int):
    nota = f"Generada por motor Taller para OT #{ot_id}"
    return OrdenCompra.objects.filter(proveedor_id=proveedor_id, estado=OrdenCompra.Estado.BORRADOR, notas=nota).first()


def _crear_orden_compra_borrador(ot: OrdenServicio) -> List[OrdenCompra]:
    # Agrupar faltantes por proveedor
    faltantes_por_prov = {}
    for item in ot.items.select_related('producto').all():
        stock = int(getattr(item.producto, 'stock_disponible', 0) or 0)
        falt = max(item.cantidad - stock, 0)
        if falt <= 0:
            continue
        pp = _buscar_proveedor_para_producto(item.producto_id)
        if not pp:
            continue
        prov_id = pp.proveedor_id
        costo = float(pp.precio_compra or 0)
        faltantes_por_prov.setdefault(prov_id, []).append({
            'producto_id': item.producto_id,
            'cantidad': falt,
            'costo_unitario': costo,
        })

    creadas: List[OrdenCompra] = []
    for prov_id, items in faltantes_por_prov.items():
        # Evitar duplicados si ya existe una OC borrador para esta OT y proveedor
        existente = _oc_borrador_existente(prov_id, ot.id)
        if existente:
            creadas.append(existente)
            continue
        oc = OrdenCompra.objects.create(
            proveedor_id=prov_id,
            creada_por=None,
            estado=OrdenCompra.Estado.BORRADOR,
            fecha_estimada=None,
            subtotal=0,
            impuestos=0,
            total=0,
            notas=f"Generada por motor Taller para OT #{ot.id}",
        )
        subtotal = 0.0
        for it in items:
            total_costo = float(it['costo_unitario']) * int(it['cantidad'])
            subtotal += total_costo
            OrdenCompraItem.objects.create(
                orden=oc,
                producto_id=it['producto_id'],
                cantidad=int(it['cantidad']),
                costo_unitario=float(it['costo_unitario']),
                total_costo=total_costo,
            )
        oc.subtotal = subtotal
        oc.total = subtotal
        oc.save(update_fields=['subtotal', 'total'])
        creadas.append(oc)
    return creadas
