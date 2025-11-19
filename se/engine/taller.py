from typing import List, Dict
from experta import KnowledgeEngine, Fact, Rule, AS, MATCH, TEST
from django.utils import timezone
from django.db.models import Count, Q

from taller.models import OrdenServicio, EstadoReparacion

class TecnicoFact(Fact):
    """Estado de carga de cada técnico"""
    user_id: int
    nombre: str
    ordenes_activas: int
    ordenes_alta_prioridad: int

class OrdenStuckFact(Fact):
    """Orden que lleva demasiado tiempo en un estado"""
    orden_id: int
    estado: str
    dias_en_estado: int
    tecnico_nombre: str

class TallerEngine(KnowledgeEngine):
    def __init__(self):
        super().__init__()
        self.recomendaciones: List[Dict] = []

    # --- REGLA 1: Sobrecarga de Técnico ---
    @Rule(AS.f << TecnicoFact(nombre=MATCH.n, ordenes_activas=MATCH.oa, ordenes_alta_prioridad=MATCH.oap),
          TEST(lambda oa, oap: oa > 5 or oap > 2)) # Umbrales de "saturación"
    def tecnico_saturado(self, n, oa, oap):
        detalle = f"El técnico {n} tiene {oa} órdenes activas ({oap} de alta prioridad). Evitar asignarle nuevas reparaciones hoy."
        self.recomendaciones.append({
            'titulo': f"🔥 Sobrecarga: Técnico {n}",
            'detalle': detalle,
            'accion': 'reasignar'
        })

    # --- REGLA 2: Orden "Congelada" (Cuello de botella) ---
    @Rule(AS.f << OrdenStuckFact(orden_id=MATCH.oid, estado=MATCH.e, dias_en_estado=MATCH.d, tecnico_nombre=MATCH.tn),
          TEST(lambda e, d: (e == 'diagnostico' and d > 2) or (e == 'en_proceso' and d > 7)))
    def orden_congelada(self, oid, e, d, tn):
        responsable = tn if tn else "Sin asignar"
        detalle = f"La OT #{oid} lleva {d} días en estado '{e}' (Técnico: {responsable}). Riesgo de queja del cliente."
        self.recomendaciones.append({
            'titulo': f"🐢 Orden Atascada: #{oid}",
            'detalle': detalle,
            'accion': 'ver_orden'
        })

def cargar_hechos(engine: TallerEngine):
    # 1. Carga de Técnicos
    # Asumimos que los técnicos son usuarios con rol 'tecnico' (filtrar por perfil si es necesario)
    # Aquí hacemos una query agrupada para ver carga
    from django.contrib.auth import get_user_model
    User = get_user_model()
    
    tecnicos = User.objects.filter(perfilusuario__rol='tecnico').annotate(
        total_activas=Count('ordenservicio', filter=~Q(ordenservicio__estado__in=['entregado', 'listo_pago'])),
        total_alta=Count('ordenservicio', filter=Q(ordenservicio__prioridad='alta') & ~Q(ordenservicio__estado__in=['entregado', 'listo_pago']))
    )

    for t in tecnicos:
        engine.declare(TecnicoFact(
            user_id=t.id,
            nombre=t.get_username(),
            ordenes_activas=t.total_activas,
            ordenes_alta_prioridad=t.total_alta
        ))

    # 2. Carga de Órdenes "Stuck"
    ordenes_activas = OrdenServicio.objects.exclude(estado__in=[OrdenServicio.Estado.ENTREGADO, OrdenServicio.Estado.LISTO_PAGO])
    now = timezone.now()
    
    for o in ordenes_activas:
        # Calculamos días desde la última actualización
        # OJO: Idealmente usaríamos un log de cambios de estado, pero usaremos fecha_actualizacion como proxy
        delta = (now - o.fecha_actualizacion).days
        
        engine.declare(OrdenStuckFact(
            orden_id=o.id,
            estado=o.estado,
            dias_en_estado=delta,
            tecnico_nombre=o.tecnico.username if o.tecnico else None
        ))

def ejecutar_taller() -> List[Dict]:
    engine = TallerEngine()
    engine.reset()
    cargar_hechos(engine)
    engine.run()
    return engine.recomendaciones