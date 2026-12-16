"""Copia los PDF de informes de MEDIA_ROOT (público para nginx) a la carpeta privada (INFORMES_PRIVADO_DIR).

    python manage.py mover_informes_privados            # solo informa qué copiaría (simulación)
    python manage.py mover_informes_privados --aplicar  # copia y verifica cada archivo (tamaño y SHA-256)

NUNCA borra nada: los originales quedan en MEDIA_ROOT hasta que se decida quitarlos a mano (tras bloquear
`/media/informes_finales/` en nginx y comprobar el respaldo). Se puede repetir sin riesgo: lo ya copiado se salta.
"""
import hashlib
import os
import shutil

from django.conf import settings
from django.core.management.base import BaseCommand

from proyectos.models import InformeFinal


def _sha256(ruta):
    h = hashlib.sha256()
    with open(ruta, 'rb') as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b''):
            h.update(bloque)
    return h.hexdigest()


class Command(BaseCommand):
    help = "Copia (sin borrar) los PDF de informes a la carpeta privada y verifica cada copia."

    def add_arguments(self, parser):
        parser.add_argument('--aplicar', action='store_true', help="Copia de verdad (por defecto solo simula).")

    def handle(self, *args, **opciones):
        raiz_publica = os.path.abspath(settings.MEDIA_ROOT)
        raiz_privada = os.path.abspath(settings.INFORMES_PRIVADO_DIR)
        aplicar = opciones['aplicar']
        copiados = ya = faltan = errores = 0
        self.stdout.write(f"Origen:  {raiz_publica}\nDestino: {raiz_privada}\n{'APLICANDO' if aplicar else 'SIMULACIÓN (usa --aplicar)'}\n")
        for informe in InformeFinal.objects.exclude(archivo_pdf='').only('id', 'codigo_informe', 'archivo_pdf'):
            nombre = informe.archivo_pdf.name
            origen = os.path.join(raiz_publica, nombre)
            destino = os.path.join(raiz_privada, nombre)
            if os.path.isfile(destino):
                ya += 1
                continue
            if not os.path.isfile(origen):
                faltan += 1
                self.stdout.write(self.style.WARNING(f"  sin archivo: {informe.codigo_informe} ({nombre})"))
                continue
            if not aplicar:
                copiados += 1
                continue
            try:
                os.makedirs(os.path.dirname(destino), exist_ok=True)
                shutil.copy2(origen, destino)
                if os.path.getsize(origen) != os.path.getsize(destino) or _sha256(origen) != _sha256(destino):
                    os.remove(destino)  # solo la copia incompleta que acabamos de crear
                    raise OSError("la copia no coincide con el original")
                copiados += 1
            except OSError as exc:
                errores += 1
                self.stdout.write(self.style.ERROR(f"  ERROR {informe.codigo_informe}: {exc}"))
        verbo = 'copiados' if aplicar else 'por copiar'
        self.stdout.write(self.style.SUCCESS(
            f"{verbo}: {copiados} · ya en la carpeta privada: {ya} · sin archivo de origen: {faltan} · errores: {errores}"))
        if aplicar and not errores:
            self.stdout.write("Los originales NO se borraron. Siguiente paso: bloquear /media/informes_finales/ en nginx.")
