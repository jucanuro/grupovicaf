"""Etiquetas y plantillas de respuesta que trae el correo por defecto (se pueden editar en el administrador)."""
from django.db import migrations

ETIQUETAS = [
    ('Rotura de probetas', '#B91C1C'),
    ('Densidad de campo', '#15803D'),
    ('Estudio de suelos', '#B45309'),
    ('Cotización', '#4338CA'),
    ('Orden de servicio', '#A21CAF'),
    ('Resultados', '#0F766E'),
    ('Queja', '#BE123C'),
    ('Cobranza', '#C2410C'),
]

PLANTILLAS = [
    ('Confirmar recepción', 'Recepción de muestras{proyecto_asunto}',
     '<p>{saludo},</p><p>Confirmamos la recepción de {cantidad} el {fecha_recepcion}{proyecto_texto}. '
     'Les avisaremos cuando los resultados estén listos.</p><p>Quedamos atentos.</p>'),
    ('Pedir información faltante', 'Información faltante{proyecto_asunto}',
     '<p>{saludo},</p><p>Para programar el ensayo{proyecto_texto} nos falta la siguiente información:</p>'
     '<ul><li>Resistencia solicitada (f\'c)</li><li>Fecha de vaciado</li><li>Elemento y códigos de las probetas</li></ul>'
     '<p>Apenas la recibamos continuamos con el trámite.</p>'),
    ('Informar plazo de entrega', 'Plazo de entrega{proyecto_asunto}',
     '<p>{saludo},</p><p>El ensayo{proyecto_texto} está programado para el {fecha_ensayo} y '
     'el informe se entregará el {fecha_entrega}.</p><p>Cualquier cambio se lo comunicaremos a tiempo.</p>'),
    ('Resultados disponibles', 'Resultados disponibles{proyecto_asunto}',
     '<p>{saludo},</p><p>Los resultados{proyecto_texto} ya están disponibles. Adjuntamos el informe de ensayo.</p>'
     '<p>Quedamos atentos a sus comentarios.</p>'),
]


def cargar(apps, schema_editor):
    Etiqueta = apps.get_model('correo', 'Etiqueta')
    PlantillaRespuesta = apps.get_model('correo', 'PlantillaRespuesta')
    for orden, (nombre, color) in enumerate(ETIQUETAS):
        Etiqueta.objects.get_or_create(nombre=nombre, defaults={'color': color, 'orden': orden})
    for orden, (nombre, asunto, cuerpo) in enumerate(PLANTILLAS):
        PlantillaRespuesta.objects.get_or_create(nombre=nombre, defaults={'asunto': asunto, 'cuerpo': cuerpo, 'orden': orden})


class Migration(migrations.Migration):
    dependencies = [('correo', '0013_seguimiento_del_correo')]
    operations = [migrations.RunPython(cargar, migrations.RunPython.noop)]
