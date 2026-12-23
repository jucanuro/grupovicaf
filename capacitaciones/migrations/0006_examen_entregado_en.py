from django.db import migrations, models
from django.db.models import F


def marcar_existentes(apps, schema_editor):
    # Todo examen guardado hasta hoy lo armó RR. HH.: ya cuenta como entregado.
    Examen = apps.get_model('capacitaciones', 'Examen')
    Examen.objects.filter(entregado_en__isnull=True).update(entregado_en=F('creado'))


class Migration(migrations.Migration):

    dependencies = [
        ('capacitaciones', '0005_hora_de_la_capacitacion'),
    ]

    operations = [
        migrations.AddField(
            model_name='examen',
            name='entregado_en',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(marcar_existentes, migrations.RunPython.noop),
    ]
