"""Arma y encola los correos del portal."""
from django.db import transaction
from django.template.loader import render_to_string

from .tasks import enviar_correo_portal


def encolar(destinatario, asunto, plantilla, contexto):
    texto = render_to_string(f'portal_clientes/correo/{plantilla}.txt', contexto)
    html = render_to_string(f'portal_clientes/correo/{plantilla}.html', contexto)
    transaction.on_commit(lambda: enviar_correo_portal.delay(destinatario, asunto, texto, html))
