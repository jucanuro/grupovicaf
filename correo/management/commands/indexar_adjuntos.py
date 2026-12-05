"""Extrae el texto de los adjuntos ya guardados y vuelve a indexar sus correos para buscar dentro de ellos.

    python manage.py indexar_adjuntos            # solo los que aún no tienen texto
    python manage.py indexar_adjuntos --todos    # vuelve a leerlos todos
"""
from django.core.management.base import BaseCommand

from correo.busqueda import indexar
from correo.models import Adjunto
from correo.vista_documento import texto_de


class Command(BaseCommand):
    help = "Lee el contenido de los adjuntos (Excel, Word, PowerPoint, PDF, texto) para poder buscarlo."

    def add_arguments(self, parser):
        parser.add_argument('--todos', action='store_true', help='Vuelve a leer también los que ya tienen texto.')

    def handle(self, *args, **opciones):
        consulta = Adjunto.objects.filter(incrustado=False).select_related('mensaje')
        if not opciones['todos']:
            consulta = consulta.filter(texto='')
        leidos = mensajes = 0
        vistos = set()
        for adj in consulta.iterator():
            try:
                with adj.archivo.open('rb') as f:
                    texto = texto_de(f.read(), adj.nombre, adj.tipo_mime)
            except Exception as error:  # archivo ausente en el almacén
                self.stderr.write(f'No se pudo leer {adj.nombre}: {error}')
                continue
            if texto:
                Adjunto.objects.filter(pk=adj.pk).update(texto=texto)
                leidos += 1
                if adj.mensaje_id not in vistos:
                    vistos.add(adj.mensaje_id)
                    indexar(adj.mensaje)
                    mensajes += 1
        self.stdout.write(self.style.SUCCESS(f'{leidos} adjunto(s) leídos; {mensajes} correo(s) reindexados.'))
