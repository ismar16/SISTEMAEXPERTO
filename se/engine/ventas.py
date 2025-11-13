from typing import List, Dict
from experta import KnowledgeEngine, Fact, Rule, AS, MATCH
from django.utils import timezone
from datetime import timedelta
from django.db.models import Sum, Count, Q as Qm

from pos.models import VentaItem
from inventario.models import Producto, KardexMovimiento


class CrossSellFact(Fact):
    """Hecho de venta reciente para sugerencias de cross-selling"""
    venta_id: int
    cliente: str
    producto_id: int
    producto_nombre: str
    producto_tipo: str
    producto_categoria: str


class VentasEngine(KnowledgeEngine):
    def __init__(self):
        super().__init__()
        self.recomendaciones: List[Dict] = []

    @Rule(AS.f << CrossSellFact(venta_id=MATCH.vid, cliente=MATCH.c, producto_id=MATCH.pid,
                                producto_nombre=MATCH.pn, producto_tipo=MATCH.pt, producto_categoria=MATCH.pc))
    def sugerir_accesorios(self, vid, c, pid, pn, pt, pc):
        # Buscar accesorios con stock disponible (>0) usando ArticuloInventario
        accesorios = (
            Producto.objects
            .filter(tipo=Producto.Tipo.ACCESORIO)
            .annotate(stock_disponible=Count('articulos', filter=Qm(articulos__estado='disponible')))
            .filter(stock_disponible__gt=0)
            .order_by('-stock_disponible')[:5]
        )
        if accesorios:
            nombres = ', '.join(a.nombre for a in accesorios)
            detalle = f"Cliente {c} compró {pn}. Ofrecer accesorios: {nombres}."
        else:
            detalle = f"Cliente {c} compró {pn}. Ofrecer accesorios (no hay sugerencias específicas en stock)."
        self.recomendaciones.append({
            'titulo': f"Cross-selling en Venta #{vid}",
            'detalle': detalle,
        })

    @Rule(AS.f << CrossSellFact(producto_id=MATCH.pid, producto_nombre=MATCH.pn))
    def promocionar_baja_rotacion(self, pid, pn):
        # Si el producto tiene baja rotación pero alto stock, sugerir promoción
        desde = timezone.now() - timedelta(days=30)
        ventas_30d = KardexMovimiento.objects.filter(
            producto_id=pid,
            tipo=KardexMovimiento.Tipo.SALIDA_VENTA,
            fecha__gte=desde,
        ).aggregate(s=Sum('cantidad'))['s'] or 0
        # Stock disponible basado en artículos no vendidos
        try:
            p = Producto.objects.get(pk=pid)
            stock = int(getattr(p, 'stock_disponible', 0))
        except Producto.DoesNotExist:
            stock = 0
        if int(ventas_30d or 0) <= 2 and stock >= 5:
            detalle = f"Baja rotación (30d: {int(ventas_30d or 0)}), stock {stock}. Considerar promoción/pack con accesorios."
            self.recomendaciones.append({'titulo': f"Promoción: {pn}", 'detalle': detalle})


def cargar_hechos(engine: VentasEngine):
    # Ventas de los últimos 14 días
    desde = timezone.now() - timedelta(days=14)
    items = (
        VentaItem.objects.select_related('venta', 'producto')
        .filter(venta__fecha__gte=desde, producto__isnull=False)
        .order_by('-venta__fecha')[:200]
    )
    for it in items:
        p = it.producto
        engine.declare(CrossSellFact(
            venta_id=it.venta_id,
            cliente=str(getattr(it.venta.cliente, 'nombre', '') or ''),
            producto_id=p.id,
            producto_nombre=p.nombre,
            producto_tipo=p.tipo,
            producto_categoria=p.categoria.nombre if p.categoria else '',
        ))


def ejecutar_ventas() -> List[Dict]:
    engine = VentasEngine()
    engine.reset()
    cargar_hechos(engine)
    engine.run()
    return engine.recomendaciones