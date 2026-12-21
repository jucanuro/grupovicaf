from django.db import migrations

PERMISOS = (
    ('ver', 'Ver', 'Ver capacitaciones', 'Ve el plan anual, todas las capacitaciones, resultados e historial.'),
    ('administrar', 'Administrar', 'Administrar capacitaciones',
     'RR. HH.: programa, convoca, reprograma, arma exámenes, gestiona recuperaciones, reaperturas y personal.'),
)


def forwards(apps, schema_editor):
    """Permisos del módulo Capacitaciones (HU-LIMS-80 a 92) [Decisión Gerente 2026-12-21, DP-LIMS-80 a 87].
    No se dan a ningún rol: el Gerente los asigna en Administración > Roles (el superusuario siempre los tiene)."""
    ModuloSistema = apps.get_model('trabajadores', 'ModuloSistema')
    AccionPermiso = apps.get_model('trabajadores', 'AccionPermiso')
    PermisoModulo = apps.get_model('trabajadores', 'PermisoModulo')
    modulo, _ = ModuloSistema.objects.get_or_create(
        codigo='capacitaciones', defaults={'nombre': 'Capacitaciones', 'orden': 22, 'activo': True})
    for accion_codigo, accion_nombre, nombre, descripcion in PERMISOS:
        codigo = f'capacitaciones.{accion_codigo}'
        if PermisoModulo.objects.filter(codigo=codigo).exists():
            continue
        accion, _ = AccionPermiso.objects.get_or_create(
            codigo=accion_codigo, defaults={'nombre': accion_nombre, 'orden': 1, 'activo': True})
        PermisoModulo.objects.create(modulo_sistema=modulo, accion=accion, codigo=codigo, nombre=nombre,
                                     descripcion=descripcion)


def backwards(apps, schema_editor):
    apps.get_model('trabajadores', 'PermisoModulo').objects.filter(codigo__startswith='capacitaciones.').delete()


class Migration(migrations.Migration):

    dependencies = [
        ('capacitaciones', '0001_initial'),
        ('trabajadores', '0014_permisos_contabilidad_documentos'),
    ]

    operations = [migrations.RunPython(forwards, backwards)]
