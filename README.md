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

El proyecto viene listo para desarrollo con SQLite sin variables de entorno.
Para producción o bases de datos externas, define estas variables:

- `DJANGO_SECRET_KEY` (obligatorio en producción)
- `DJANGO_DEBUG` (`True`/`False`)
- `DJANGO_ALLOWED_HOSTS` (coma-separado, p.ej. `midominio.com,api.midominio.com`)
- `DJANGO_CSRF_TRUSTED_ORIGINS` (coma-separado, p.ej. `https://midominio.com,https://api.midominio.com`)

### Base de datos (MySQL u otro backend)

Para usar MySQL (o cualquier backend soportado por Django), define:

- `DB_ENGINE=django.db.backends.mysql`
- `DB_NAME=mi_base`
- `DB_USER=usuario`
- `DB_PASSWORD=clave`
- `DB_HOST=localhost`
- `DB_PORT=3306`

Si no se define `DB_ENGINE`, se usa SQLite (`db.sqlite3`). Si se usa MySQL, 
el `settings.py` aplica `charset=utf8mb4` automáticamente.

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

## Notas de despliegue

- Define `STATIC_ROOT` y ejecuta `python manage.py collectstatic` para servir estáticos en producción.
- Configura `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS` según tus dominios.
- Usa un WSGI/ASGI server (gunicorn/uvicorn) detrás de un reverse proxy (Nginx) si despliegas en Linux.