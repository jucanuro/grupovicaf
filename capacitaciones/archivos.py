"""Evidencias y exámenes en el almacén privado del correo (carpeta local o R2 privado, DP-LIMS-84).

Nunca en MEDIA_ROOT. Se descargan siempre a través de Django, tras revisar quién pide (el token de R2 está
filtrado por IP del servidor, así que el navegador no puede leer el bucket).
"""
import hashlib
import mimetypes
import os
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile

from correo.almacen import obtener_almacen

from .models import Evidencia

EXTENSIONES = {
    '.jpg', '.jpeg', '.png', '.webp', '.heic', '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.odt',
    '.ods', '.txt',
}
IMAGENES = {'.jpg', '.jpeg', '.png', '.webp', '.heic'}


def validar(archivo, *, solo_imagen=False):
    if not archivo or not archivo.size:
        raise ValidationError('Falta el archivo.')
    if archivo.size > settings.CAPACITACIONES_MAX_ARCHIVO_BYTES:
        raise ValidationError('El archivo supera los 10 MB.')
    ext = os.path.splitext(archivo.name or '')[1].lower()
    permitidas = IMAGENES if solo_imagen else EXTENSIONES
    if ext not in permitidas:
        raise ValidationError('Tipo de archivo no admitido.' if not solo_imagen else 'Debe ser una foto.')


def almacenar(archivo, capacitacion, tipo):
    """Sube el archivo al almacén privado y devuelve los campos de la Evidencia (sin crearla)."""
    validar(archivo)
    contenido = archivo.read()
    ext = os.path.splitext(archivo.name)[1].lower()
    ruta = f'capacitaciones/{capacitacion.pk}/{tipo}/{uuid.uuid4().hex}{ext}'
    nombre_guardado = obtener_almacen().save(ruta, ContentFile(contenido))
    return {'archivo': nombre_guardado, 'nombre': os.path.basename(archivo.name)[:255],
            'tipo_mime': mimetypes.guess_type(archivo.name)[0] or 'application/octet-stream',
            'tamano': len(contenido), 'sha256': hashlib.sha256(contenido).hexdigest()}


def guardar(archivo, capacitacion, tipo, usuario):
    return Evidencia.objects.create(capacitacion=capacitacion, tipo=tipo, subido_por=usuario,
                                    **almacenar(archivo, capacitacion, tipo))


def abrir(evidencia):
    return obtener_almacen().open(evidencia.archivo, 'rb')


def borrar(rutas):
    """Quita archivos del almacén (tras borrar su registro). Uno que ya no está no es un error."""
    almacen = obtener_almacen()
    for ruta in rutas:
        try:
            almacen.delete(ruta)
        except Exception:  # noqa: BLE001 — el registro ya se borró; un archivo huérfano no debe romper nada
            pass
