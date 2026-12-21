"""Da de alta en capacitaciones a una persona (p. ej. el administrador inicial de RR. HH., P-CAP-02).

    python manage.py capacitaciones_alta --correo rrhh@grupovicaf.com --usuario raquel   # ya tiene usuario del LIMS
    python manage.py capacitaciones_alta --correo x@grupovicaf.com --nombre "Ana Pérez" --cargo Técnica

No da permisos: el permiso «Administrar capacitaciones» se asigna a su rol en Administración > Roles.
"""
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from capacitaciones import operaciones as op
from trabajadores.models import TrabajadorProfile


class Command(BaseCommand):
    help = 'Alta de una persona en capacitaciones (con o sin usuario del LIMS).'

    def add_arguments(self, parser):
        parser.add_argument('--correo', required=True)
        parser.add_argument('--usuario', help='Nombre de usuario del LIMS (si ya lo tiene).')
        parser.add_argument('--nombre', help='Nombre completo (si no tiene usuario del LIMS).')
        parser.add_argument('--cargo', default='')
        parser.add_argument('--area', default='')

    def handle(self, *args, **o):
        trabajador = None
        if o['usuario']:
            trabajador = TrabajadorProfile.objects.filter(user__username=o['usuario']).first()
            if trabajador is None:
                raise CommandError(f"No hay ficha de trabajador para el usuario {o['usuario']}.")
        elif not o['nombre']:
            raise CommandError('Indica --usuario (si ya está en el LIMS) o --nombre.')
        try:
            perfil = op.alta_persona(nombre=trabajador.nombre_completo if trabajador else o['nombre'],
                                     correo=o['correo'], cargo=o['cargo'], area=o['area'], trabajador=trabajador)
        except ValidationError as exc:
            raise CommandError('; '.join(exc.messages))
        self.stdout.write(self.style.SUCCESS(f'Listo: {perfil.nombre} entra con {perfil.correo_acceso}.'))
