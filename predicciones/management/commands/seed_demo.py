from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db import transaction
from datetime import timedelta
from decimal import Decimal
import random

from usuarios.models import User  # no se modifican usuarios
from crm.models import Cliente
from compras.models import Proveedor, OrdenCompra, OrdenCompraItem
from inventario.models import Producto, Categoria, ArticuloInventario, KardexMovimiento, ProductoProveedor
from predicciones.models import RiesgoStockout, RecomendacionCompra, LeadTimeProveedor
from pos.models import Caja, SesionCaja, Venta, VentaItem, MovimientoCaja
from taller.models import Servicio, OrdenServicio, OrdenServicioItem, OrdenServicioServicio


def _rand_price(base: float, spread: float = 0.15) -> float:
    return round(base * (1.0 + random.uniform(-spread, spread)), 2)


class Command(BaseCommand):
    help = "Restablece datos (sin tocar usuarios) y carga históricos coherentes para pruebas"

    def add_arguments(self, parser):
        parser.add_argument("--meses", type=int, default=18)
        parser.add_argument("--ventas_por_dia", type=int, default=6)
        parser.add_argument("--ordenes_taller_por_dia", type=int, default=2)

    @transaction.atomic
    def handle(self, *args, **opts):
        meses = int(opts["meses"]) or 18
        ventas_d = int(opts["ventas_por_dia"]) or 6
        ots_d = int(opts["ordenes_taller_por_dia"]) or 2

        # 1) Limpiar datos existentes (excepto usuarios)
        MovimientoCaja.objects.all().delete()
        SesionCaja.objects.all().delete()
        VentaItem.objects.all().delete()
        Venta.objects.all().delete()
        OrdenServicioItem.objects.all().delete()
        OrdenServicioServicio.objects.all().delete()
        OrdenServicio.objects.all().delete()
        KardexMovimiento.objects.all().delete()
        ArticuloInventario.objects.all().delete()
        OrdenCompraItem.objects.all().delete()
        OrdenCompra.objects.all().delete()
        Servicio.objects.all().delete()
        Producto.objects.all().delete()
        Categoria.objects.all().delete()
        Proveedor.objects.all().delete()
        Cliente.objects.all().delete()

        # 2) Semillas base
        prov = Proveedor.objects.create(nombre="Global Mobile Supply", email="ventas@gms.com", telefono="+1-555-100")
        accprov = Proveedor.objects.create(nombre="Accesorios Centro", email="contacto@acc.com", telefono="+505-222-3333")

        cat_phone = Categoria.objects.create(nombre="Smartphones")
        cat_acc = Categoria.objects.create(nombre="Accesorios")
        cat_tab = Categoria.objects.create(nombre="Tablets")

        p_phone = [
            {"sku": "0001", "nombre": "Samsung Galaxy S25", "marca": "Samsung", "modelo": "S25", "categoria": cat_phone, "usa_serial": True, "precio_venta_sugerido": Decimal("900")},
            {"sku": "0002", "nombre": "Iphone 17 pro 128GB", "marca": "Apple", "modelo": "iPhone 17 Pro", "categoria": cat_phone, "usa_serial": True, "precio_venta_sugerido": Decimal("1200")},
            {"sku": "0004", "nombre": "Pantalla iPhone 17", "marca": "OEM", "modelo": "PI17", "categoria": cat_acc, "usa_serial": False, "precio_venta_sugerido": Decimal("150")},
            {"sku": "0005", "nombre": "Xiaomi Mi 15", "marca": "Xiaomi", "modelo": "Mi 15", "categoria": cat_phone, "usa_serial": True, "precio_venta_sugerido": Decimal("650")},
            {"sku": "0006", "nombre": "Nokia XR30", "marca": "Nokia", "modelo": "XR30", "categoria": cat_phone, "usa_serial": True, "precio_venta_sugerido": Decimal("550")},
            {"sku": "0015", "nombre": "Tablet Galaxy Tab 12" , "marca": "Samsung", "modelo": "Tab12", "categoria": cat_tab, "usa_serial": True, "precio_venta_sugerido": Decimal("700")},
        ]
        p_acc = [
            {"sku": "0003", "nombre": "Cargador USB-C 25W", "marca": "Anker", "modelo": "A25", "categoria": cat_acc, "usa_serial": False, "precio_venta_sugerido": Decimal("25")},
            {"sku": "0007", "nombre": "Funda Silicona Universal", "marca": "Genérica", "modelo": "FSU", "categoria": cat_acc, "usa_serial": False, "precio_venta_sugerido": Decimal("12")},
            {"sku": "0008", "nombre": "Vidrio Templado Premium", "marca": "Genérica", "modelo": "VTP", "categoria": cat_acc, "usa_serial": False, "precio_venta_sugerido": Decimal("8")},
            {"sku": "0009", "nombre": "Cable USB-C 2m", "marca": "Anker", "modelo": "C2M", "categoria": cat_acc, "usa_serial": False, "precio_venta_sugerido": Decimal("9")},
            {"sku": "0010", "nombre": "Power Bank 10.000mAh", "marca": "Anker", "modelo": "PB10", "categoria": cat_acc, "usa_serial": False, "precio_venta_sugerido": Decimal("35")},
            {"sku": "0011", "nombre": "Auriculares BT", "marca": "JBL", "modelo": "Tune", "categoria": cat_acc, "usa_serial": False, "precio_venta_sugerido": Decimal("45")},
            {"sku": "0012", "nombre": "Batería iPhone 17", "marca": "OEM", "modelo": "BI17", "categoria": cat_acc, "usa_serial": False, "precio_venta_sugerido": Decimal("60")},
            {"sku": "0013", "nombre": "Carcasa iPhone 17", "marca": "OEM", "modelo": "CI17", "categoria": cat_acc, "usa_serial": False, "precio_venta_sugerido": Decimal("20")},
            {"sku": "0014", "nombre": "Cargador MagSafe", "marca": "Apple", "modelo": "MSafe", "categoria": cat_acc, "usa_serial": False, "precio_venta_sugerido": Decimal("40")},
        ]
        productos = []
        for d in p_phone + p_acc:
            prod = Producto.objects.create(
                sku=d["sku"], nombre=d["nombre"], marca=d["marca"], modelo=d["modelo"],
                categoria=d["categoria"], usa_serial=d["usa_serial"], precio_venta_sugerido=d["precio_venta_sugerido"]
            )
            productos.append(prod)

        # Servicios de taller
        srv_diag = Servicio.objects.create(nombre="Diagnóstico", precio=Decimal("10"))
        srv_pant = Servicio.objects.create(nombre="Cambio de pantalla", precio=Decimal("45"))

        # Clientes
        clientes = [
            Cliente.objects.create(nombre="Juan Pérez", telefono="555-001"),
            Cliente.objects.create(nombre="María García", telefono="555-002"),
            Cliente.objects.create(nombre="Empresa ACME", telefono="555-003"),
        ]

        # Caja principal y sesión
        caja_p, _ = Caja.objects.get_or_create(nombre="Principal", es_principal=True, activa=True)
        user = User.objects.first()  # no se modifica usuarios
        sesion = SesionCaja.objects.create(vendedor=user, fecha_apertura=timezone.now() - timedelta(days=30), monto_inicial=Decimal("0"))

        # 3) Compras históricas y artículos (entrada a inventario)
        hoy = timezone.now()
        start = hoy - timedelta(days=meses * 30)
        current = start
        random.seed(42)

        # Variaciones estacionales y promociones
        promo_weeks = set()
        tmp_day = start
        while tmp_day <= hoy:
            if random.random() < 0.06:
                promo_weeks.add(tmp_day.isocalendar()[1])
            tmp_day += timedelta(days=7)

        while current <= hoy:
            if current.day in (1, 10, 20):
                oc = OrdenCompra.objects.create(
                    proveedor=prov if random.random() < 0.7 else accprov,
                    creada_por=user,
                    estado=OrdenCompra.Estado.RECIBIDA,
                    fecha_creacion=current,
                    fecha_recibida=current,
                    subtotal=0, impuestos=0, total=0
                )
                total_oc = Decimal("0")
                for prod in productos:
                    cantidad = random.randint(3, 12)
                    costo_u = Decimal(str(_rand_price(float(prod.precio_venta_sugerido) * 0.6, 0.1)))
                    total_c = costo_u * cantidad
                    OrdenCompraItem.objects.create(orden=oc, producto=prod, cantidad=cantidad, costo_unitario=costo_u, total_costo=total_c)
                    try:
                        pp, _ = ProductoProveedor.objects.get_or_create(producto=prod, proveedor=oc.proveedor, defaults={
                            'codigo_proveedor': prod.sku,
                            'precio_compra': costo_u,
                            'precio_compra_anterior': costo_u,
                            'tiempo_entrega_dias': random.randint(5, 12),
                            'es_proveedor_principal': True,
                            'activo': True,
                        })
                        if not pp.es_proveedor_principal:
                            pp.es_proveedor_principal = True
                            pp.save(update_fields=['es_proveedor_principal'])
                    except Exception:
                        pass
                    # Kardex entrada
                    KardexMovimiento.objects.create(
                        producto=prod, tipo=KardexMovimiento.Tipo.ENTRADA_COMPRA, cantidad=cantidad,
                        costo_unitario=costo_u, costo_total=total_c,
                        referencia_modelo='OrdenCompra', referencia_id=oc.id,
                        notas=f'OC #{oc.id} {prod.nombre}'
                    )
                    # Crear artículos físicos
                    for i in range(cantidad):
                        imei1 = None
                        if getattr(prod, 'usa_serial', False):
                            imei1 = f"{prod.sku}{current.strftime('%y%m%d')}{i:04d}"
                        ArticuloInventario.objects.create(
                            producto=prod,
                            imei_1=imei1,
                            color='Negro' if getattr(prod, 'usa_serial', False) else '',
                            costo_adquisicion=costo_u,
                            condicion=ArticuloInventario.Condicion.NUEVO,
                            estado=ArticuloInventario.Estado.DISPONIBLE,
                            orden_compra=oc,
                            fecha_ingreso=current
                        )
                    total_oc += total_c
                oc.subtotal = total_oc
                oc.total = total_oc
                oc.save()
            current += timedelta(days=1)

        # Órdenes en tránsito
        for _ in range(2):
            oc2 = OrdenCompra.objects.create(
                proveedor=prov,
                creada_por=user,
                estado=OrdenCompra.Estado.ORDENADA,
                fecha_creacion=hoy,
                subtotal=0, impuestos=0, total=0
            )
            for prod in productos:
                if random.random() < 0.3:
                    cantidad = random.randint(2, 6)
                    costo_u = Decimal(str(_rand_price(float(prod.precio_venta_sugerido) * 0.6, 0.1)))
                    total_c = costo_u * cantidad
                    OrdenCompraItem.objects.create(orden=oc2, producto=prod, cantidad=cantidad, costo_unitario=costo_u, total_costo=total_c)

        # 4) Ventas y taller (salidas)
        current = start
        while current <= hoy:
            # Ventas diarias
            for _ in range(ventas_d):
                cli = random.choice(clientes)
                # Seleccionar producto disponible
                disp = ArticuloInventario.objects.filter(estado=ArticuloInventario.Estado.DISPONIBLE).order_by('?').first()
                if not disp:
                    continue
                base_precio = float(getattr(disp.producto, 'precio_venta_sugerido', 0) or 0)
                # Estacionalidad: diciembre aumenta demanda y precios, enero baja accesorios
                season_factor = 1.0
                if current.month == 12:
                    season_factor = 1.12
                elif current.month in (1, 2) and disp.producto.categoria == cat_acc:
                    season_factor = 0.95
                # Día de semana: fin de semana mayor venta
                weekday_factor = 1.0
                if current.weekday() in (4, 5, 6):
                    weekday_factor = 1.08
                # Promoción: descuento de 10–20%
                promo_factor = 1.0
                if current.isocalendar()[1] in promo_weeks and disp.producto.categoria == cat_acc:
                    promo_factor = random.uniform(0.80, 0.90)
                precio_u = Decimal(str(_rand_price(base_precio * season_factor * weekday_factor * promo_factor, 0.08)))
                total_v = precio_u
                venta = Venta.objects.create(
                    cliente=cli, vendedor=user, sesion_caja=sesion, fecha=current,
                    tipo_venta=Venta.TipoVenta.VENTA, subtotal=total_v, impuestos=0, total=total_v
                )
                VentaItem.objects.create(venta=venta, tipo=VentaItem.Tipo.PRODUCTO, producto=disp.producto, cantidad=1, precio_unitario=precio_u, total_precio=precio_u)
                disp.estado = ArticuloInventario.Estado.VENDIDO
                disp.venta = venta
                disp.save()
                # Kardex salida venta (usar costo real del artículo)
                KardexMovimiento.objects.create(
                    producto=disp.producto, tipo=KardexMovimiento.Tipo.SALIDA_VENTA, cantidad=1,
                    costo_unitario=disp.costo_adquisicion, costo_total=disp.costo_adquisicion,
                    referencia_modelo='Venta', referencia_id=venta.id,
                    notas=f'Venta #{venta.id} {disp.producto.nombre}'
                )
                # Caja ingreso
                MovimientoCaja.objects.create(
                    sesion_caja=sesion, usuario=user, fecha=current,
                    tipo=MovimientoCaja.Tipo.INGRESO, concepto=MovimientoCaja.Concepto.VENTA,
                    monto=total_v, referencia_modelo='Venta', referencia_id=venta.id,
                    notas=f'Ingreso por Venta #{venta.id}'
                )

            # Órdenes de taller
            for _ in range(ots_d):
                cli = random.choice(clientes)
                ot = OrdenServicio.objects.create(
                    cliente=cli, equipo_tipo='Celular', marca='Genérica', modelo='Modelo X', estado=OrdenServicio.Estado.LISTO_PAGO,
                    fecha_ingreso=current, problema_reportado='Pantalla rota', tecnico=user
                )
                # Repuesto
                prod_rep = Producto.objects.filter(categoria=cat_acc).order_by('?').first()
                if prod_rep:
                    costo_u = Decimal(str(_rand_price(float(prod_rep.precio_venta_sugerido) * 0.5, 0.2)))
                    OrdenServicioItem.objects.create(
                        orden=ot, producto=prod_rep, cantidad=1, costo_unitario=costo_u, total_costo=costo_u
                    )
                    # Consumir un artículo disponible de ese producto
                    art_rep = ArticuloInventario.objects.filter(producto=prod_rep, estado=ArticuloInventario.Estado.DISPONIBLE).first()
                    if art_rep:
                        art_rep.estado = ArticuloInventario.Estado.VENDIDO
                        art_rep.save()
                        KardexMovimiento.objects.create(
                            producto=prod_rep, tipo=KardexMovimiento.Tipo.SALIDA_REPARACION, cantidad=1,
                            costo_unitario=art_rep.costo_adquisicion, costo_total=art_rep.costo_adquisicion,
                            referencia_modelo='OrdenServicio', referencia_id=ot.id,
                            notas=f'Repuesto Taller · Responsable: {user.username} · OT: #{ot.id}'
                        )
                # Servicio mano de obra
                OrdenServicioServicio.objects.create(orden=ot, servicio=srv_diag, cantidad=1, precio_unitario=srv_diag.precio, total_precio=srv_diag.precio)
                OrdenServicioServicio.objects.create(orden=ot, servicio=srv_pant, cantidad=1, precio_unitario=srv_pant.precio, total_precio=srv_pant.precio)
                ot.calcular_y_guardar_total()
                # Cobro servicio a caja
                total_ot = Decimal(str(ot.total))
                MovimientoCaja.objects.create(
                    sesion_caja=sesion, usuario=user, fecha=current,
                    tipo=MovimientoCaja.Tipo.INGRESO, concepto=MovimientoCaja.Concepto.SERVICIO,
                    monto=total_ot, referencia_modelo='OrdenServicio', referencia_id=ot.id,
                    notas=f'Cobro Servicio OT #{ot.id}'
                )

            current += timedelta(days=1)

        # Cierre de sesión
        total_ing = sum(m.monto for m in MovimientoCaja.objects.filter(sesion_caja=sesion, tipo=MovimientoCaja.Tipo.INGRESO))
        sesion.monto_final = Decimal(str(total_ing))
        sesion.fecha_cierre = hoy
        sesion.save()

        # 5) Predicciones auxiliares: Riesgo de stock, recomendaciones de compra y lead time por proveedor
        try:
            # Limpiar existentes para regenerar coherentemente
            RiesgoStockout.objects.all().delete()
            RecomendacionCompra.objects.all().delete()
            LeadTimeProveedor.objects.all().delete()
        except Exception:
            pass

        ventana_dias = 30
        inicio = hoy - timedelta(days=ventana_dias)
        for prod in Producto.objects.all():
            salidas = KardexMovimiento.objects.filter(
                producto=prod,
                tipo__in=[KardexMovimiento.Tipo.SALIDA_VENTA, KardexMovimiento.Tipo.SALIDA_REPARACION],
                fecha__gte=inicio
            ).aggregate(total=Sum('cantidad'))['total'] or 0
            consumo_diario = float(salidas) / float(ventana_dias)
            stock_disp = ArticuloInventario.objects.filter(producto=prod, estado=ArticuloInventario.Estado.DISPONIBLE).count()

            for hname, dias_h in [('semana', 7), ('mes', 30), ('semestre', 180)]:
                demanda_h = consumo_diario * dias_h
                punto_reorden = int(max(0.0, demanda_h * 0.5))
                # Probabilidad simple basada en cobertura
                cobertura = (stock_disp / demanda_h) if demanda_h > 0 else (0 if stock_disp == 0 else 999)
                if cobertura < 0.5:
                    prob = 0.8
                elif cobertura < 1.0:
                    prob = 0.4
                else:
                    prob = 0.1
                try:
                    RiesgoStockout.objects.create(
                        producto=prod,
                        horizonte_dias=dias_h,
                        prob_riesgo=prob,
                        punto_reorden=punto_reorden,
                    )
                except Exception:
                    pass
                cantidad_sugerida = int(max(0.0, demanda_h - stock_disp))
                try:
                    RecomendacionCompra.objects.create(
                        producto=prod,
                        cantidad_sugerida=cantidad_sugerida,
                        justificacion=f"Cobertura {dias_h}d basada en consumo diario {consumo_diario:.2f}",
                        costo_estimado=Decimal("0.00"),
                        horizonte=hname,
                    )
                except Exception:
                    pass

            # Lead time por proveedor principal
            try:
                pp = ProductoProveedor.objects.filter(producto=prod, activo=True).order_by('-es_proveedor_principal').first()
                if pp:
                    LeadTimeProveedor.objects.update_or_create(
                        proveedor=pp.proveedor,
                        producto=prod,
                        defaults={
                            'lead_time_pred': int(pp.tiempo_entrega_dias or random.randint(5, 12)),
                            'varianza': round(random.uniform(0.1, 2.5), 2),
                        }
                    )
            except Exception:
                pass

        self.stdout.write(self.style.SUCCESS("Datos de prueba históricos y auxiliares (riesgos, compras, lead time) cargados correctamente"))
