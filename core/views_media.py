"""Media protegida del LIMS: los archivos subidos (vouchers, firmas, logos…) solo los ve quien tiene sesión.

Las direcciones no cambian (`/media/<ruta>`): el LIMS las pide a Django, que revisa la sesión y, en producción, le
pasa el archivo a nginx con `X-Accel-Redirect` (nginx lo envía sin que Python lo cargue). En local lo entrega Django.
Se mantiene pública solo `correo/firmas/` (los clientes de correo de quien recibe un mensaje cargan esas imágenes).
"""
import mimetypes
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponse

PUBLICAS = ('correo/firmas/',)
# Tipos que el navegador puede abrir en la misma pestaña; el resto se descarga.
MOSTRABLES = ('image/', 'application/pdf')


def _entregar(request, ruta):
    base = Path(settings.MEDIA_ROOT).resolve()
    destino = (base / ruta).resolve()
    if base not in destino.parents or not destino.is_file():
        raise Http404
    tipo = mimetypes.guess_type(destino.name)[0] or 'application/octet-stream'
    mostrable = tipo.startswith(MOSTRABLES)
    cabeceras = {'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, max-age=300'}
    disposicion = 'inline' if mostrable else 'attachment'
    if settings.MEDIA_ACCEL_PREFIX:
        respuesta = HttpResponse(content_type=tipo)
        respuesta['X-Accel-Redirect'] = f"{settings.MEDIA_ACCEL_PREFIX.rstrip('/')}/{destino.relative_to(base).as_posix()}"
    else:
        respuesta = FileResponse(open(destino, 'rb'), content_type=tipo)
    respuesta['Content-Disposition'] = f'{disposicion}; filename="{destino.name}"'
    for k, v in cabeceras.items():
        respuesta[k] = v
    if tipo == 'image/svg+xml':   # un SVG subido no debe ejecutar scripts
        respuesta['Content-Security-Policy'] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    return respuesta


def media(request, ruta):
    """Sirve /media/<ruta>: pública solo la carpeta permitida; todo lo demás exige sesión."""
    if not ruta.startswith(PUBLICAS) and not request.user.is_authenticated:
        # Sin sesión: 404, igual que si no existiera (no se confirma qué archivos hay).
        raise Http404
    return _entregar(request, ruta)
