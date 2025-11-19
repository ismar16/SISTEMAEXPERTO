from typing import List, Dict
from experta import KnowledgeEngine, Fact, Rule, AS, MATCH, TEST
from django.utils import timezone
from datetime import timedelta
from django.db.models import Sum, Count, Q
from django.db import connection

# Modelos
from pos.models import VentaItem, Venta
from inventario.models import Producto, KardexMovimiento

class OportunidadVentaFact(Fact):
    """
    Representa una oportunidad detectada basada en hechos históricos.
    - tipo: 'cross_selling' | 'liquidacion'
    - producto_origen: El producto que el cliente compró o que está estancado.
    - producto_destino: El producto sugerido (para venta cruzada).
    - confianza: % de veces que ocurre la asociación (0.0 a 1.0).
    """
    tipo: str
    producto_origen_id: int
    producto_origen_nombre: str
    producto_destino_id: int
    producto_destino_nombre: str
    cantidad_stock: int
    confianza: float

class VentasEngine(KnowledgeEngine):
    def __init__(self):
        super().__init__()
        self.recomendaciones: List[Dict] = []

    # --- REGLA 1: Cross-Selling por Asociación Fuerte ---
    # Si detectamos que el Producto A se vende con B más del 20% de las veces
    @Rule(AS.f << OportunidadVentaFact(tipo='cross_selling', 
                                       producto_origen_nombre=MATCH.nom_orig,
                                       producto_destino_id=MATCH.id_dest,
                                       producto_destino_nombre=MATCH.nom_dest,
                                       confianza=MATCH.conf),
          TEST(lambda conf: conf >= 0.2)) # Umbral de confianza (20%)
    def regla_asociacion_detectada(self, f, nom_orig, id_dest, nom_dest, conf):
        porcentaje = int(conf * 100)
        detalle = (
            f"El {porcentaje}% de los clientes que compran '{nom_orig}' también llevan '{nom_dest}'. "
            "Sugerencia: Crear un 'Pack de Oferta' o instruir a vendedores para ofrecerlo activamente."
        )
        self.recomendaciones.append({
            'titulo': f"💡 Oportunidad de Venta Cruzada",
            'detalle': detalle,
            'accion': 'crear_promocion', # Acción para la UI
            'params': {'producto_id': id_dest, 'origen_id': f['producto_origen_id']}
        })

    # --- REGLA 2: Liquidación de Productos Estancados ---
    @Rule(AS.f << OportunidadVentaFact(tipo='liquidacion', 
                                       producto_origen_nombre=MATCH.nom, 
                                       cantidad_stock=MATCH.stock),
          TEST(lambda stock: stock > 10))
    def regla_liquidacion_urgente(self, nom, stock):
        detalle = (
            f"El producto '{nom}' tiene {stock} unidades y muy baja rotación reciente. "
            "Se recomienda liquidar con descuento del 15% para recuperar capital."
        )
        self.recomendaciones.append({
            'titulo': f"📉 Sugerencia de Liquidación: {nom}",
            'detalle': detalle,
            'accion': 'aplicar_descuento',
            'params': {'producto_id': f['producto_origen_id'], 'porcentaje': 15}
        })

def _obtener_reglas_asociacion():
    """
    Ejecuta una consulta SQL para encontrar pares de productos vendidos juntos frecuentemente.
    Retorna una lista de diccionarios: {origen_id, destino_id, frecuencia, confianza}
    """
    # Consulta para obtener pares (A, B) en la misma venta (últimos 6 meses)
    query = """
        WITH VentasRecientes AS (
            SELECT id FROM pos_venta 
            WHERE fecha >= %s
        ),
        Items AS (
            SELECT venta_id, producto_id 
            FROM pos_ventaitem 
            WHERE venta_id IN (SELECT id FROM VentasRecientes)
        )
        SELECT 
            t1.producto_id as origen, 
            t2.producto_id as destino, 
            COUNT(*) as frecuencia
        FROM Items t1
        JOIN Items t2 ON t1.venta_id = t2.venta_id
        WHERE t1.producto_id != t2.producto_id
        GROUP BY t1.producto_id, t2.producto_id
        HAVING COUNT(*) > 3
        ORDER BY frecuencia DESC
        LIMIT 15;
    """
    fecha_inicio = timezone.now() - timedelta(days=180) # 6 meses
    
    parejas = []
    with connection.cursor() as cursor:
        cursor.execute(query, [fecha_inicio])
        rows = cursor.fetchall()
        
        # Calcular el total de veces que se vendió el origen para sacar % confianza
        for origen_id, destino_id, frecuencia in rows:
            total_origen = VentaItem.objects.filter(
                producto_id=origen_id, 
                venta__fecha__gte=fecha_inicio
            ).count()
            
            confianza = frecuencia / total_origen if total_origen > 0 else 0
            parejas.append({
                'origen': origen_id,
                'destino': destino_id,
                'confianza': confianza
            })
    return parejas

def cargar_hechos(engine: VentasEngine):
    # 1. Cargar Oportunidades de Cross-Selling
    asociaciones = _obtener_reglas_asociacion()
    
    # Cache simple de nombres para no saturar la DB
    ids_productos = set()
    for a in asociaciones:
        ids_productos.add(a['origen'])
        ids_productos.add(a['destino'])
    
    nombres = {p.id: p.nombre for p in Producto.objects.filter(id__in=ids_productos)}

    for a in asociaciones:
        engine.declare(OportunidadVentaFact(
            tipo='cross_selling',
            producto_origen_id=a['origen'],
            producto_origen_nombre=nombres.get(a['origen'], 'Desc'),
            producto_destino_id=a['destino'],
            producto_destino_nombre=nombres.get(a['destino'], 'Desc'),
            cantidad_stock=0, # Irrelevante para esta regla
            confianza=a['confianza']
        ))

    # 2. Cargar Productos Lentos (Para Liquidación)
    # Productos con stock > 10 y ventas < 2 en el último mes
    fecha_mes = timezone.now() - timedelta(days=30)
    productos_lentos = []
    
    # Iteramos productos con stock (optimizar esto en producción con query directa)
    for p in Producto.objects.all():
        stock = p.stock_disponible
        if stock < 10: continue
        
        ventas_mes = KardexMovimiento.objects.filter(
            producto=p, 
            tipo=KardexMovimiento.Tipo.SALIDA_VENTA,
            fecha__gte=fecha_mes
        ).aggregate(s=Sum('cantidad'))['s'] or 0
        
        if ventas_mes <= 2:
            engine.declare(OportunidadVentaFact(
                tipo='liquidacion',
                producto_origen_id=p.id,
                producto_origen_nombre=p.nombre,
                producto_destino_id=0,
                producto_destino_nombre='',
                cantidad_stock=int(stock),
                confianza=0.0
            ))

def ejecutar_ventas() -> List[Dict]:
    engine = VentasEngine()
    engine.reset()
    cargar_hechos(engine)
    engine.run()
    return engine.recomendaciones