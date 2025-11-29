from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect
from django.utils import timezone
from django.db.models import Q

from .models import PronosticoDemanda, RiesgoStockout, RecomendacionCompra, ModeloProducto, ModeloNN


@login_required
def home(request):
    ahora = timezone.now().date()
    q = (request.GET.get('q') or '').strip()
    h = (request.GET.get('h') or '').strip()
    origen = (request.GET.get('origen') or '').strip()

    pronos_qs = PronosticoDemanda.objects.select_related('producto').filter(fecha=ahora)
    if h in ['semana', 'mes', 'semestre']:
        pronos_qs = pronos_qs.filter(horizonte=h)
    if origen == 'baseline':
        pronos_qs = pronos_qs.filter(modelo_id='baseline_ma')
    elif origen == 'nn':
        pronos_qs = pronos_qs.filter(modelo_id='nn_prod')
    if q:
        pronos_qs = pronos_qs.filter(Q(producto__nombre__icontains=q) | Q(producto__sku__icontains=q))
    pronos = pronos_qs.order_by('-valor')[:50]
    pronos_count = pronos_qs.count()

    riesgos_qs = RiesgoStockout.objects.select_related('producto')
    if h == 'semana':
        riesgos_qs = riesgos_qs.filter(horizonte_dias=7)
    elif h == 'mes':
        riesgos_qs = riesgos_qs.filter(horizonte_dias=30)
    elif h == 'semestre':
        riesgos_qs = riesgos_qs.filter(horizonte_dias=180)
    if q:
        riesgos_qs = riesgos_qs.filter(Q(producto__nombre__icontains=q) | Q(producto__sku__icontains=q))
    riesgos = riesgos_qs.order_by('-prob_riesgo')[:50]
    def _nivel(prob: float) -> str:
        return 'alto' if prob >= 0.5 else ('medio' if prob >= 0.2 else 'bajo')
    riesgos_levels = [
        _nivel(float(getattr(r, 'prob_riesgo', 0) or 0))
        for r in riesgos_qs
    ]
    riesgos_alto = sum(1 for x in riesgos_levels if x == 'alto')
    riesgos_medio = sum(1 for x in riesgos_levels if x == 'medio')
    riesgos_bajo = sum(1 for x in riesgos_levels if x == 'bajo')

    # Resumen por categoría (top 5 por alto riesgo)
    try:
        from inventario.models import Producto
        cat_counts = {}
        for r in riesgos_qs.select_related('producto__categoria'):
            prob = float(getattr(r, 'prob_riesgo', 0) or 0)
            if prob < 0.5:
                continue
            cat = getattr(getattr(r.producto, 'categoria', None), 'nombre', 'Sin categoría') or 'Sin categoría'
            cat_counts[cat] = cat_counts.get(cat, 0) + 1
        categorias_top = sorted(
            [{'categoria': k, 'alto_riesgo': v} for k, v in cat_counts.items()],
            key=lambda x: x['alto_riesgo'],
            reverse=True
        )[:5]
    except Exception:
        categorias_top = []
    riesgos_count = riesgos_qs.count()

    recom_qs = RecomendacionCompra.objects.select_related('producto')
    if h in ['semana', 'mes', 'semestre']:
        recom_qs = recom_qs.filter(horizonte=h)
    if q:
        recom_qs = recom_qs.filter(Q(producto__nombre__icontains=q) | Q(producto__sku__icontains=q))
    recom = recom_qs.order_by('-cantidad_sugerida')[:50]
    recom_count = recom_qs.count()

    context = {
        'pronosticos': pronos,
        'riesgos': riesgos,
        'recomendaciones': recom,
        'count_pronosticos': pronos_count,
        'count_riesgos': riesgos_count,
        'count_recomendaciones': recom_count,
        'riesgos_alto': riesgos_alto,
        'riesgos_medio': riesgos_medio,
        'riesgos_bajo': riesgos_bajo,
        'categorias_top': categorias_top,
        'f_q': q,
        'f_h': h,
        'f_origen': origen,
    }
    return render(request, 'predicciones/home.html', context)


@login_required
def forecast_view(request):
    ahora = timezone.now().date()
    q = (request.GET.get('q') or '').strip()
    h = (request.GET.get('h') or '').strip() or 'mes'
    origen = (request.GET.get('origen') or '').strip() or 'nn'

    qs = PronosticoDemanda.objects.select_related('producto').filter(fecha=ahora, horizonte=h)
    if origen == 'baseline':
        qs = qs.filter(modelo_id='baseline_ma')
    elif origen == 'nn':
        qs = qs.filter(modelo_id='nn_prod')
    if q:
        qs = qs.filter(Q(producto__nombre__icontains=q) | Q(producto__sku__icontains=q))
    pronos = qs.order_by('-valor')[:100]

    context = {'pronosticos': pronos, 'f_q': q, 'f_h': h, 'f_origen': origen}
    return render(request, 'predicciones/forecast.html', context)


@login_required
def riesgo_view(request):
    q = (request.GET.get('q') or '').strip()
    d = request.GET.get('d')
    nivel_f = (request.GET.get('nivel') or '').strip().lower()
    try:
        d_int = int(d) if d else 30
    except Exception:
        d_int = 30

    qs = RiesgoStockout.objects.select_related('producto').filter(horizonte_dias=d_int)
    if q:
        qs = qs.filter(Q(producto__nombre__icontains=q) | Q(producto__sku__icontains=q))
    if nivel_f in ('alto', 'medio', 'bajo'):
        if nivel_f == 'alto':
            qs = qs.filter(prob_riesgo__gte=0.5)
        elif nivel_f == 'medio':
            qs = qs.filter(prob_riesgo__gte=0.2, prob_riesgo__lt=0.5)
        else:
            qs = qs.filter(prob_riesgo__lt=0.2)
    riesgos = qs.order_by('-prob_riesgo')[:100]

    def _nivel(prob: float) -> str:
        return 'alto' if prob >= 0.5 else ('medio' if prob >= 0.2 else 'bajo')

    def _badge_class(nivel: str) -> str:
        return 'bg-danger' if nivel == 'alto' else ('bg-warning text-dark' if nivel == 'medio' else 'bg-success')

    rows = []
    for r in riesgos:
        prob = float(getattr(r, 'prob_riesgo', 0) or 0)
        nivel = _nivel(prob)
        rows.append({
            'producto': getattr(r.producto, 'nombre', ''),
            'horizonte_dias': int(getattr(r, 'horizonte_dias', 0) or 0),
            'prob_riesgo': prob,
            'punto_reorden': int(getattr(r, 'punto_reorden', 0) or 0),
            'nivel': nivel,
            'badge_class': _badge_class(nivel),
        })

    context = {'rows': rows, 'f_q': q, 'f_d': d_int, 'f_nivel': nivel_f}
    return render(request, 'predicciones/riesgo.html', context)


@login_required
def compras_view(request):
    q = (request.GET.get('q') or '').strip()
    h = (request.GET.get('h') or '').strip() or 'mes'
    qs = RecomendacionCompra.objects.select_related('producto').filter(horizonte=h)
    if q:
        qs = qs.filter(Q(producto__nombre__icontains=q) | Q(producto__sku__icontains=q))
    recom = qs.order_by('-cantidad_sugerida')[:100]

    context = {'recomendaciones': recom, 'f_q': q, 'f_h': h}
    return render(request, 'predicciones/compras.html', context)


@login_required
def compare(request):
    q = (request.GET.get('q') or '').strip()
    h = (request.GET.get('h') or '').strip() or 'mes'
    export = (request.GET.get('export') or '').strip()

    base_qs = PronosticoDemanda.objects.select_related('producto').filter(horizonte=h, modelo_id='baseline_ma')
    nn_qs = PronosticoDemanda.objects.select_related('producto').filter(horizonte=h, modelo_id='nn_prod')
    if q:
        base_qs = base_qs.filter(Q(producto__nombre__icontains=q) | Q(producto__sku__icontains=q))
        nn_qs = nn_qs.filter(Q(producto__nombre__icontains=q) | Q(producto__sku__icontains=q))

    base_map = {p.producto_id: p for p in base_qs}
    nn_map = {p.producto_id: p for p in nn_qs}
    producto_ids = set(base_map.keys()) | set(nn_map.keys())

    rows = []
    for pid in producto_ids:
        b = base_map.get(pid)
        n = nn_map.get(pid)
        nombre = getattr(getattr(b or n, 'producto', None), 'nombre', '')
        bv = float(getattr(b, 'valor', 0) or 0)
        nv = float(getattr(n, 'valor', 0) or 0)
        delta = nv - bv
        rows.append({'producto_id': pid, 'nombre': nombre, 'baseline': bv, 'nn': nv, 'delta': delta})

    rows.sort(key=lambda x: abs(x['delta']), reverse=True)

    if export == 'csv':
        import csv
        from django.http import HttpResponse
        resp = HttpResponse(content_type='text/csv')
        resp['Content-Disposition'] = f'attachment; filename="comparacion_{h}.csv"'
        w = csv.writer(resp)
        w.writerow(['Producto ID', 'Nombre', 'Baseline', 'NN', 'Delta'])
        for r in rows:
            w.writerow([r['producto_id'], r['nombre'], r['baseline'], r['nn'], r['delta']])
        return resp

    context = {'rows': rows, 'f_q': q, 'f_h': h}
    return render(request, 'predicciones/compare.html', context)


@login_required
def proveedores(request):
    from .models import LeadTimeProveedor
    q = (request.GET.get('q') or '').strip()
    lt_qs = LeadTimeProveedor.objects.select_related('proveedor', 'producto')
    if q:
        lt_qs = lt_qs.filter(Q(proveedor__nombre__icontains=q) | Q(producto__nombre__icontains=q))
    lt = [
        {
            'proveedor': getattr(r.proveedor, 'nombre', ''),
            'producto': getattr(r.producto, 'nombre', ''),
            'lead_time': int(getattr(r, 'lead_time_pred', 0) or 0),
            'varianza': float(getattr(r, 'varianza', 0) or 0),
        }
        for r in lt_qs.order_by('-lead_time_pred')[:100]
    ]
    return render(request, 'predicciones/proveedores.html', {'rows': lt, 'f_q': q})


@login_required
def entrenamiento_view(request):
    q = (request.GET.get('q') or '').strip()
    nn_qs = ModeloNN.objects.select_related('producto')
    if q:
        nn_qs = nn_qs.filter(Q(producto__nombre__icontains=q) | Q(producto__sku__icontains=q))
    rows_nn = [
        {
            'producto': getattr(r.producto, 'nombre', ''),
            'sku': getattr(r.producto, 'sku', ''),
            'horizonte': getattr(r, 'horizonte', ''),
            'input_window': int(getattr(r, 'input_window', 0) or 0),
            'hidden_size': int(getattr(r, 'hidden_size', 0) or 0),
            'loss_mse': float(getattr(r, 'loss_mse', 0) or 0),
            'entrenado_en': getattr(r, 'entrenado_en', None),
        }
        for r in nn_qs.order_by('producto__nombre')[:300]
    ]
    return render(request, 'predicciones/entrenamiento.html', {'rows_nn': rows_nn, 'f_q': q})

@login_required
def entrenar_ahora(request):
    if request.method != 'POST':
        return redirect('predicciones_entrenamiento')
    from django.core.management import call_command
    try:
        call_command('train_nn', dias_ventana=180, input_window=30, hidden_size=64, epochs=8)
        call_command('predict_nn', dias_ventana=180)
    except Exception:
        pass
    return redirect('predicciones_entrenamiento')
