from typing import List, Dict
from experta import KnowledgeEngine, Fact, Rule, AS, MATCH, TEST
from inventario.models import Producto, AlertaStock, KardexMovimiento, ProductoProveedor
from django.db.models import Count, Q as Qm
from django.utils import timezone
from django.conf import settings
from datetime import timedelta
from decimal import Decimal

# Umbrales configurables
ROTACION_ALTA_30D = getattr(settings, 'INV_ROTACION_ALTA_30D', 10)
ROTACION_BAJA_30D = getattr(settings, 'INV_ROTACION_BAJA_30D', 2)
# Factor de safety stock (proporción de demanda durante lead time)
SAFETY_STOCK_FACTOR = float(getattr(settings, 'INV_SAFETY_STOCK_FACTOR', 0.5))
# Mínimos por categoría (override opcional del AlertaStock)
MINIMO_POR_CATEGORIA: Dict[str, int] = getattr(settings, 'INV_MINIMO_POR_CATEGORIA', {}) or {}


class StockFact(Fact):
    """Hecho de stock y métricas de producto"""
    producto_id: int
    nombre: str
    stock: int
    minimo: int
    categoria: str
    activa: bool
    rotacion_30d: int
    cpp: float
    lead_time_dias: int
    safety_stock: int


class InventarioEngine(KnowledgeEngine):
    def __init__(self):
        super().__init__()
        self.recomendaciones: List[Dict] = []

    @Rule(AS.f << StockFact(stock=MATCH.s, minimo=MATCH.m, nombre=MATCH.n, activa=True),
            TEST(lambda s, m: isinstance(s, int) and isinstance(m, int) and s <= m))
    def recomendar_reposicion(self, f, s, m, n):
        faltante = max(m - s, 0)
        detalle = f"Faltan {faltante} unidades para alcanzar mínimo ({m})."
        self.recomendaciones.append({'titulo': f"Reponer: {n}", 'detalle': detalle})

    @Rule(AS.f << StockFact(nombre=MATCH.n, stock=MATCH.s, minimo=MATCH.m, rotacion_30d=MATCH.r),
          TEST(lambda s, m, r: r >= max(ROTACION_ALTA_30D, m) and s <= m))
    def alta_rotacion_bajo_stock(self, n, s, m, r):
        detalle = f"Alta rotación (30d: {r}) y stock bajo (actual {s}, mínimo {m}). Acelerar compra."
        self.recomendaciones.append({'titulo': f"Acelerar compra: {n}", 'detalle': detalle})

    @Rule(AS.f << StockFact(nombre=MATCH.n, stock=MATCH.s, minimo=MATCH.m, rotacion_30d=MATCH.r),
          TEST(lambda s, m, r: r <= max(ROTACION_BAJA_30D, m//2) and s >= m + max(2, m//2)))
    def baja_rotacion_exceso_stock(self, n, s, m, r):
        detalle = f"Baja rotación (30d: {r}) y stock alto (actual {s}, mínimo {m}). Reducir compras y considerar promoción."
        self.recomendaciones.append({'titulo': f"Reducir compras: {n}", 'detalle': detalle})

    @Rule(AS.f << StockFact(nombre=MATCH.n, cpp=MATCH.cpp),
          TEST(lambda cpp: cpp is None or cpp == 0))
    def cpp_no_disponible(self, n, cpp):
        detalle = "Sin costo promedio ponderado (CPP). Registrar costos de compra para recomendaciones más precisas."
        self.recomendaciones.append({'titulo': f"Completar costos: {n}", 'detalle': detalle})

    @Rule(AS.f << StockFact(nombre=MATCH.n, stock=MATCH.s, minimo=MATCH.m, rotacion_30d=MATCH.r, lead_time_dias=MATCH.lt, safety_stock=MATCH.ss, activa=True),
          TEST(lambda s, m, r, lt, ss: s < int((r / 30.0) * max(lt, 0)) + max(m, ss)))
    def punto_reorden_por_lead_time(self, n, s, m, r, lt, ss):
        demanda_diaria = r / 30.0
        rop = int(demanda_diaria * max(lt, 0)) + max(m, ss)
        faltante = max(rop - s, 0)
        detalle = f"Lead time {lt} días, demanda diaria ~{demanda_diaria:.2f}. Safety {ss}. Punto de reorden {rop}. Recomendar comprar {faltante} unidades."
        self.recomendaciones.append({'titulo': f"Reorden por lead time: {n}", 'detalle': detalle})


def _calc_rotacion_30d(producto_id: int) -> int:
    desde = timezone.now() - timedelta(days=30)
    return sum(
        m.cantidad for m in KardexMovimiento.objects.filter(
            producto_id=producto_id,
            tipo=KardexMovimiento.Tipo.SALIDA_VENTA,
            fecha__gte=desde
        )
    )

def _calc_cpp(producto_id: int) -> float | None:
    # Aproximación: promedio ponderado de entradas de compra
    entradas = KardexMovimiento.objects.filter(
        producto_id=producto_id,
        tipo=KardexMovimiento.Tipo.ENTRADA_COMPRA,
    )
    total_cantidad = sum(e.cantidad for e in entradas)
    if total_cantidad <= 0:
        return None
    total_costo = sum(float(e.costo_unitario) * e.cantidad for e in entradas)
    return round(total_costo / total_cantidad, 2)

def _calc_lead_time(producto_id: int) -> int:
    qs = ProductoProveedor.objects.filter(producto_id=producto_id, activo=True)
    if not qs.exists():
        return 0
    principal = qs.filter(es_proveedor_principal=True).order_by('tiempo_entrega_dias').first()
    if principal:
        return int(principal.tiempo_entrega_dias or 0)
    menor = qs.order_by('tiempo_entrega_dias').first()
    return int(menor.tiempo_entrega_dias or 0)

def cargar_hechos(engine: InventarioEngine):
    # Carga hechos desde la BD con métricas
    productos = (
        Producto.objects
        .select_related('categoria')
        .annotate(stock_disponible=Count('articulos', filter=Qm(articulos__estado='disponible')))
        .all()
    )
    alertas = {a.producto_id: a for a in AlertaStock.objects.filter(activa=True)}
    for p in productos:
        alerta = alertas.get(p.id)
        minimo_base = alerta.stock_minimo if alerta else 0
        # Override por categoría si corresponde
        cat_nombre = p.categoria.nombre if p.categoria else ''
        minimo_cat = int(MINIMO_POR_CATEGORIA.get(cat_nombre, 0) or 0)
        minimo = int(max(minimo_base, minimo_cat))
        activa = bool(alerta and alerta.activa)
        rotacion = _calc_rotacion_30d(p.id)
        cpp = _calc_cpp(p.id)
        lead_time = _calc_lead_time(p.id)
        # Safety stock proporcional a la demanda durante el lead time
        demanda_diaria = (rotacion or 0) / 30.0
        ss_calculado = int(demanda_diaria * max(lead_time, 0) * SAFETY_STOCK_FACTOR)
        engine.declare(StockFact(producto_id=p.id,
                                 nombre=p.nombre,
                                 stock=int(getattr(p, 'stock_disponible', 0) or 0),
                                 minimo=int(minimo or 0),
                                 categoria=cat_nombre,
                                 activa=activa,
                                 rotacion_30d=int(rotacion or 0),
                                 cpp=cpp if cpp is not None else 0,
                                 lead_time_dias=int(lead_time or 0),
                                 safety_stock=int(ss_calculado or 0)))


def ejecutar_inventario() -> List[Dict]:
    engine = InventarioEngine()
    engine.reset()
    cargar_hechos(engine)
    engine.run()
    return engine.recomendaciones
