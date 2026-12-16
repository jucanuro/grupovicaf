from django import template

from servicios.oferta_pdf import soles as _soles

register = template.Library()


@register.filter
def soles(valor):
    """Mismo formato de montos que la oferta en PDF: S/ 1 310,00."""
    return _soles(valor)


@register.simple_tag
def estatico(ruta):
    """URL de un estático con su fecha de modificación (?v=): el navegador nunca usa una copia vieja del CSS/JS."""
    import os

    from django.contrib.staticfiles import finders
    from django.templatetags.static import static
    url = static(ruta)
    archivo = finders.find(ruta)
    if archivo and os.path.exists(archivo):
        url += f'?v={int(os.path.getmtime(archivo))}'
    return url
