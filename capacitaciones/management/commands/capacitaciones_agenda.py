"""Pone (o actualiza) todas las capacitaciones en el calendario del LIMS, en el calendario «Capacitaciones».

    python manage.py capacitaciones_agenda

Sirve para las capacitaciones creadas antes de la integración con la Agenda; las nuevas se sincronizan solas.
"""
from django.core.management.base import BaseCommand

from capacitaciones import agenda
from capacitaciones.models import Capacitacion


class Command(BaseCommand):
    help = 'Sincroniza las capacitaciones con la Agenda del LIMS.'

    def handle(self, *args, **o):
        n = 0
        for cap in Capacitacion.objects.select_related('capacitador__trabajador', 'creado_por'):
            agenda.sincronizar(cap, cap.creado_por)
            n += 1
        self.stdout.write(self.style.SUCCESS(f'{n} capacitaciones en la Agenda.'))
