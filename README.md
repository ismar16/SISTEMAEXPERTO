# Tienda Móvil - Sistema Django

Proyecto base para una tienda de telefonía móvil con los módulos:

- Inventario y Kardex
- Taller y Reparaciones
- Ventas y Facturación (POS)
- Clientes (CRM)
- Compras
- Usuarios y Roles

## Requisitos

- Python 3.13+
- Entorno virtual (recomendado)

Las dependencias del proyecto están listadas en `requirements.txt`.

## Instalación

1. Crear y activar entorno virtual (Windows):
   - `python -m venv .venv`
   - `.venv\Scripts\Activate.ps1`
2. Instalar dependencias:
   - `pip install -r requirements.txt`
3. Configurar variables de entorno (opcional para producción, ver sección siguiente).
4. Aplicar migraciones:
   - `python manage.py migrate`
5. Crear usuario admin rápido:
   - `python manage.py shell -c "from django.contrib.auth import get_user_model;U=get_user_model();U.objects.filter(username='admin').exists() or U.objects.create_superuser('admin','admin@example.com','admin123')"`
6. Ejecutar servidor:
   - `python manage.py runserver`
   - Acceder a `http://127.0.0.1:8000/admin/`.

## Configuración por entorno

Entorno de desarrollo usa SQLite por defecto. En producción, define variables de entorno obligatorias y seguras:

- `DJANGO_SECRET_KEY` (obligatorio)
- `DJANGO_DEBUG` (`True`/`False`) — en producción debe ser `False`
- `DJANGO_ALLOWED_HOSTS` (coma-separado)
- `DJANGO_CSRF_TRUSTED_ORIGINS` (coma-separado)
- `CORS_ALLOW_ALL` (`True`/`False`) o `CORS_ALLOWED_ORIGINS` (coma-separado)
- `CACHE_TIMEOUT` (segundos, por defecto `300`)

### Base de datos (MySQL)

Para usar MySQL, define:

- `DB_ENGINE=django.db.backends.mysql`
- `DB_NAME` `DB_USER` `DB_PASSWORD` `DB_HOST` `DB_PORT`
- `DB_CONN_MAX_AGE` (segundos) para conexiones persistentes (pooling por Django)

Si no defines `DB_ENGINE`, se usa SQLite (`db.sqlite3`).

## Estructura de modelos clave

- Inventario: `Categoria`, `Producto`, `KardexMovimiento`, `AlertaStock`
- Taller: `OrdenServicio`, `OrdenServicioItem`
- POS: `SesionCaja`, `Venta`, `VentaItem`
- CRM: `Cliente`
- Compras: `Proveedor`, `OrdenCompra`, `OrdenCompraItem`
- Usuarios: `PerfilUsuario` (roles: admin, vendedor, técnico)

## Reglas y Señales de Stock/Kardex

- Cuando se registra un `OrdenServicioItem`, se descuenta stock y se crea movimiento `SALIDA_REPARACION`.
- Cuando se crea un `VentaItem` de tipo `producto`, se descuenta stock y se crea `SALIDA_VENTA`.
- Cuando una `OrdenCompra` está en estado `recibida` y se crean sus `OrdenCompraItem`, se suma stock y se registra `ENTRADA_COMPRA`.

## Próximos pasos sugeridos

- Vistas y APIs para cada módulo (CRUDs y flujos).
- UI para dashboard de reparaciones y POS unificado.
- Reportes de rentabilidad (productos vs servicios).
- Alertas de stock visibles en dashboard y email.
 - Documentar APIs si se agregan (versionado `api/v1/`, OpenAPI).

## Rendimiento y seguridad

- Cache en catálogos del Taller para reducir consultas repetidas.
- Paginación en listados largos (`taller_ordenes_list`).
- Índices añadidos en modelos de Inventario y POS para acelerar consultas frecuentes.
- CORS configurable sin dependencias externas.
- No se versionan credenciales; define todas las variables en el entorno.

## Notas de despliegue

- Define `STATIC_ROOT` y ejecuta `python manage.py collectstatic` para servir estáticos en producción.
- Configura `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS` según tus dominios.
- Usa un WSGI/ASGI server (gunicorn/uvicorn) detrás de un reverse proxy (Nginx) si despliegas en Linux.
