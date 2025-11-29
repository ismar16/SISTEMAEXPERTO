from typing import Callable
from django.http import HttpRequest, HttpResponse
from django.conf import settings

class CorsMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        allow_all = getattr(settings, 'CORS_ALLOW_ALL', False)
        allowed_origins = set(getattr(settings, 'CORS_ALLOWED_ORIGINS', []))
        origin = request.headers.get('Origin') or ''
        if allow_all:
            response.headers['Access-Control-Allow-Origin'] = '*'
        elif origin and origin in allowed_origins:
            response.headers['Access-Control-Allow-Origin'] = origin
        if 'Access-Control-Allow-Origin' in response.headers:
            response.headers['Vary'] = 'Origin'
            response.headers['Access-Control-Allow-Methods'] = ','.join(getattr(settings, 'CORS_ALLOW_METHODS', []))
            response.headers['Access-Control-Allow-Headers'] = ','.join(getattr(settings, 'CORS_ALLOW_HEADERS', []))
        if request.method == 'OPTIONS' and 'Access-Control-Allow-Origin' in response.headers:
            response.status_code = 200
        return response


