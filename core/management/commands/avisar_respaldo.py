"""Avisa por correo al negocio de un problema del respaldo externo (lo llama deploy/scripts/respaldo_externo.sh)."""
from django.conf import settings
from django.core.mail import EmailMessage
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Envía un aviso de respaldo al correo del negocio."

    def add_arguments(self, parser):
        parser.add_argument('--asunto', required=True)
        parser.add_argument('--mensaje', required=True)

    def handle(self, *args, **opts):
        from siteconfig.models import NegocioConfig
        negocio = NegocioConfig.objects.first()
        destino = negocio.correo if negocio else settings.DEFAULT_FROM_EMAIL
        EmailMessage(subject=opts['asunto'], body=opts['mensaje'], to=[destino]).send(fail_silently=False)
        self.stdout.write(f"Aviso enviado a {destino}")
