from typing import Optional
from django.db.models import Q

def build_producto_query(nombre: str = '', sku: str = '', marca: str = '', categoria_id: Optional[int] = None) -> Q:
    q = Q()
    nombre = (nombre or '').strip()
    sku = (sku or '').strip()
    marca = (marca or '').strip()
    if nombre:
        q &= Q(nombre__icontains=nombre)
    if sku:
        q &= Q(sku__icontains=sku)
    if marca:
        q &= Q(marca__icontains=marca)
    if categoria_id:
        q &= Q(categoria_id=categoria_id)
    return q
