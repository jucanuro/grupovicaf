from django.db import migrations

NUEVOS = (
    ('ver', 'Ver', 'Ver no conformidades y quejas del laboratorio (HU-LIMS-72/73).'),
    ('gestionar', 'Gestionar', 'Evaluar, analizar, verificar y cerrar no conformidades; tratar y responder quejas.'),
)


def forwards(apps, schema_editor):
    """Permisos del módulo Calidad [DP-LIMS-72, propuesto]. No se dan a ningún rol:
    los asigna el administrador (el superusuario siempre los tiene)."""
    ModuloSistema = apps.get_model('trabajadores', 'ModuloSistema')
    AccionPermiso = apps.get_model('trabajadores', 'AccionPermiso')
    PermisoModulo = apps.get_model('trabajadores', 'PermisoModulo')
    # Por código y, si no, por nombre (ambos son únicos): no choca con lo creado a mano.
    modulo = (ModuloSistema.objects.filter(codigo='calidad').first()
              or ModuloSistema.objects.filter(nombre='Calidad').first()
              or ModuloSistema.objects.create(codigo='calidad', nombre='Calidad', orden=22, activo=True,
                                              icono='shield-check'))
    for orden, (codigo, nombre, descripcion) in enumerate(NUEVOS, start=1):
        accion = (AccionPermiso.objects.filter(codigo=codigo).first()
                  or AccionPermiso.objects.filter(nombre=nombre).first()
                  or AccionPermiso.objects.create(codigo=codigo, nombre=nombre, orden=40 + orden, activo=True))
        if PermisoModulo.objects.filter(codigo=f'calidad.{codigo}').exists():
            continue
        PermisoModulo.objects.create(
            modulo_sistema=modulo, accion=accion, codigo=f'calidad.{codigo}',
            nombre=f'{accion.nombre} {modulo.nombre}', descripcion=descripcion,
        )


def backwards(apps, schema_editor):
    PermisoModulo = apps.get_model('trabajadores', 'PermisoModulo')
    PermisoModulo.objects.filter(codigo__in=['calidad.ver', 'calidad.gestionar']).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('trabajadores', '0014_permisos_contabilidad_documentos'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
