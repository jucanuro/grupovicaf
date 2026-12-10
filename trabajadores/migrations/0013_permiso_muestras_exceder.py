from django.db import migrations

CODIGO = 'muestras.exceder'


def forwards(apps, schema_editor):
    """Permiso para registrar muestras por encima de las previstas en la cotización
    [Decisión Gerente 2026-12-10]. No se da a ningún rol: el Gerente lo asigna
    desde Administración > Roles (el superusuario siempre lo tiene)."""
    ModuloSistema = apps.get_model('trabajadores', 'ModuloSistema')
    AccionPermiso = apps.get_model('trabajadores', 'AccionPermiso')
    PermisoModulo = apps.get_model('trabajadores', 'PermisoModulo')

    if PermisoModulo.objects.filter(codigo=CODIGO).exists():
        return
    modulo, _ = ModuloSistema.objects.get_or_create(
        codigo='muestras', defaults={'nombre': 'Muestras', 'orden': 8, 'activo': True},
    )
    accion, _ = AccionPermiso.objects.get_or_create(
        codigo='exceder', defaults={'nombre': 'Autorizar adicionales', 'orden': 10, 'activo': True},
    )
    PermisoModulo.objects.get_or_create(
        modulo_sistema=modulo, accion=accion,
        defaults={
            'codigo': CODIGO,
            'nombre': 'Autorizar muestras adicionales',
            'descripcion': 'Registra más muestras de las previstas en la cotización y corrige el número previsto '
                           'del proyecto. Queda en la bitácora con el motivo.',
        },
    )


def backwards(apps, schema_editor):
    apps.get_model('trabajadores', 'PermisoModulo').objects.filter(codigo=CODIGO).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('trabajadores', '0012_permiso_editar_datos_informe'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
