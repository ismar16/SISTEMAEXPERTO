from typing import List, Dict
from experta import KnowledgeEngine, Fact, Rule, AS, MATCH, TEST
from django.db.models import Sum, F, Avg
from django.utils import timezone
from datetime import timedelta
import math

# Modelos
from inventario.models import Producto, AlertaStock, KardexMovimiento, ProductoProveedor

class StockFact(Fact):
    """
    Hecho enriquecido con datos predictivos.
    - consumo_diario: Promedio de unidades que salen por día (Venta + Taller).
    - lead_time: Días que tarda el proveedor en entregar.
    - stock_seguridad_sugerido: Colchón calculado estadísticamente.
    """
    producto_id: int
    nombre: str
    stock_actual: int
    consumo_diario: float
    lead_time: int
    stock_en_transito: int # Órdenes de compra 'ordenadas' pero no 'recibidas'
    es_critico: bool

class InventarioEngine(KnowledgeEngine):
    def __init__(self):
        super().__init__()
        self.recomendaciones: List[Dict] = []

    # --- REGLA 1: Punto de Reorden Dinámico (ROP) ---
    # ROP = (Consumo Diario * Lead Time) + Stock Seguridad
    @Rule(AS.f << StockFact(nombre=MATCH.n, stock_actual=MATCH.s, consumo_diario=MATCH.cd, 
                            lead_time=MATCH.lt, stock_en_transito=MATCH.transit),
          TEST(lambda s, cd, lt, transit: (s + transit) < ((cd * lt) + (cd * 3)))) # (cd*3) es un buffer de 3 días
    def riesgo_quiebre_stock(self, f, n, s, cd, lt, transit):
        # Cálculo del stock necesario para cubrir el ciclo del proveedor
        demanda_ciclo = cd * lt
        stock_seguridad = cd * 3  # Buffer simple de 3 días (puede ser más complejo)
        punto_reorden = demanda_ciclo + stock_seguridad
        
        sugerido_compra = math.ceil(punto_reorden - (s + transit))
        
        if sugerido_compra > 0:
            detalle = (
                f"Ritmo de salida: {cd:.2f} u/día. El proveedor tarda {lt} días. "
                f"Stock actual ({s}) + Tránsito ({transit}) es insuficiente para cubrir la demanda prevista. "
                f"Comprar al menos {sugerido_compra} unidades inmediatamente."
            )
            self.recomendaciones.append({
                'titulo': f"⚠️ Riesgo de Quiebre: {n}",
                'detalle': detalle,
                'accion': 'crear_oc', # Sugerencia para UI
                'producto_id': f['producto_id'],
                'cantidad': sugerido_compra
            })

    # --- REGLA 2: Sobre-Stock (Dinero estancado) ---
    # Si tengo stock para más de 60 días según el consumo actual
    @Rule(AS.f << StockFact(nombre=MATCH.n, stock_actual=MATCH.s, consumo_diario=MATCH.cd),
          TEST(lambda s, cd: cd > 0 and (s / cd) > 60))
    def deteccion_sobrestock(self, n, s, cd):
        dias_cobertura = int(s / cd)
        detalle = (
            f"Tienes stock para {dias_cobertura} días al ritmo actual ({cd:.2f} u/día). "
            "Considera lanzar una oferta o no reponer en mucho tiempo para liberar flujo de caja."
        )
        self.recomendaciones.append({
            'titulo': f"📉 Exceso de Stock: {n}",
            'detalle': detalle,
            'accion': 'oferta'
        })

    # --- REGLA 3: Productos "Muertos" ---
    @Rule(AS.f << StockFact(nombre=MATCH.n, stock_actual=MATCH.s, consumo_diario=MATCH.cd),
          TEST(lambda s, cd: s > 5 and cd == 0)) # Tiene stock pero 0 movimiento
    def producto_hueso(self, n, s):
        self.recomendaciones.append({
            'titulo': f"☠️ Producto Estancado: {n}",
            'detalle': f"Hay {s} unidades y 0 movimiento en los últimos 30 días. Revisar precio o visibilidad.",
            'accion': 'revisar'
        })

def cargar_hechos(engine: InventarioEngine):
    # 1. Obtener IDs de productos activos
    productos = Producto.objects.all()
    
    # Ventana de análisis: últimos 30 días
    fecha_inicio = timezone.now() - timedelta(days=30)
    
    # Diccionario para cachear tránsitos (Compras ordenadas no recibidas)
    # Nota: Esto requeriría importar OrdenCompraItem, lo omito por brevedad pero es vital.
    
    for p in productos:
        # A. Calcular Consumo Diario (Ventas + Reparaciones)
        salidas = KardexMovimiento.objects.filter(
            producto=p,
            tipo__in=[KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION],
            fecha__gte=fecha_inicio
        ).aggregate(total=Sum('cantidad'))['total'] or 0
        
        consumo_diario = float(salidas) / 30.0
        
        # B. Obtener Lead Time del Proveedor Principal
        prov_rel = ProductoProveedor.objects.filter(producto=p, activo=True).order_by('-es_proveedor_principal', 'tiempo_entrega_dias').first()
        lead_time = prov_rel.tiempo_entrega_dias if prov_rel else 7 # Default 7 días si no hay data
        
        # C. Stock Actual
        stock = p.stock_disponible
        
        engine.declare(StockFact(
            producto_id=p.id,
            nombre=p.nombre,
            stock_actual=int(stock),
            consumo_diario=consumo_diario,
            lead_time=int(lead_time),
            stock_en_transito=0, # Implementar query a OrdenCompraItem si deseas más precisión
            es_critico=False
        ))

def ejecutar_inventario() -> List[Dict]:
    engine = InventarioEngine()
    engine.reset()
    cargar_hechos(engine)
    engine.run()
    return engine.recomendaciones