from django.db import migrations

NUEVOS = (
    ('contabilidad', 'Contabilidad y finanzas', 'Entrar al módulo de contabilidad y finanzas.', 20),
    ('documentos', 'Administración (documentos)', 'Entrar al módulo de administración: contratos, auditoría y normas.', 21),
)


def forwards(apps, schema_editor):
    """Permiso «ver» de los módulos nuevos del inicio (HU-LIMS-59) [Propuesto].
    No se da a ningún rol: lo asigna el admin principal (el superusuario siempre lo tiene)."""
    ModuloSistema = apps.get_model('trabajadores', 'ModuloSistema')
    AccionPermiso = apps.get_model('trabajadores', 'AccionPermiso')
    PermisoModulo = apps.get_model('trabajadores', 'PermisoModulo')

    accion, _ = AccionPermiso.objects.get_or_create(
        codigo='ver', defaults={'nombre': 'Ver', 'orden': 1, 'activo': True},
    )
    for codigo, nombre, descripcion, orden in NUEVOS:
        if PermisoModulo.objects.filter(codigo=f'{codigo}.ver').exists():
            continue
        modulo, _ = ModuloSistema.objects.get_or_create(
            codigo=codigo, defaults={'nombre': nombre, 'orden': orden, 'activo': True},
        )
        PermisoModulo.objects.create(
            modulo_sistema=modulo, accion=accion, codigo=f'{codigo}.ver',
            nombre=f'{accion.nombre} {modulo.nombre}', descripcion=descripcion,
        )


def backwards(apps, schema_editor):
    PermisoModulo = apps.get_model('trabajadores', 'PermisoModulo')
    PermisoModulo.objects.filter(codigo__in=[f'{c}.ver' for c, *_ in NUEVOS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('trabajadores', '0013_permiso_muestras_exceder'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
