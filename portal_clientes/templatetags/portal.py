from django import template

from servicios.oferta_pdf import soles as _soles

register = template.Library()


@register.filter
def soles(valor):
    """Mismo formato de montos que la oferta en PDF: S/ 1 310,00."""
    return _soles(valor)
