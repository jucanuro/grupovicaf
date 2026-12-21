"""Catálogo base de unidades de medida para la recepción de muestras.

Sin ninguna `UnidadMedida` activa, el selector «Unidad» del registro de muestras queda vacío y no se puede elegir
nada (reportado el 2026-12-19). Solo crea las que faltan: no cambia ni reactiva las que ya existen.

Va en `servicios` (y no en `proyectos`, dueña del modelo) para no chocar con las migraciones 0022/0023 de
`proyectos` que trae otro PR abierto; depende de la última de `proyectos` en main.
"""
from django.db import migrations

UNIDADES = [
    ('Unidad', 'UND'),
    ('Kilogramo', 'KG'),
    ('Saco', 'SACO'),
    ('Bolsa', 'BOLSA'),
    ('Litro', 'L'),
    ('Metro cúbico', 'M3'),
]


def crear(apps, schema_editor):
    UnidadMedida = apps.get_model('proyectos', 'UnidadMedida')
    for nombre, codigo in UNIDADES:
        if UnidadMedida.objects.filter(codigo__iexact=codigo).exists() \
                or UnidadMedida.objects.filter(nombre__iexact=nombre).exists():
            continue
        UnidadMedida.objects.create(nombre=nombre, codigo=codigo, activo=True)


class Migration(migrations.Migration):

    dependencies = [
        ('servicios', '0009_documento_firmado_opcional_imagen'),
        ('proyectos', '0021_informes_almacen_privado'),
    ]

    operations = [
        migrations.RunPython(crear, migrations.RunPython.noop),
    ]
