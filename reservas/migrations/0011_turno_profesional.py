"""ADR 0009, etapa 3: cada turno pertenece a un profesional."""

import django.db.models.deletion
from django.db import migrations, models

NOMBRE_PROFESIONAL_PRINCIPAL = "Profesional principal"


def _profesional_principal(apps, negocio_id):
    """El primer profesional del negocio, o uno nuevo con todos sus servicios."""
    Profesional = apps.get_model("reservas", "Profesional")
    Servicio = apps.get_model("reservas", "Servicio")
    profesional = (
        Profesional.objects.filter(negocio_id=negocio_id).order_by("pk").first()
    )
    if profesional is None:
        profesional = Profesional.objects.create(
            negocio_id=negocio_id, nombre=NOMBRE_PROFESIONAL_PRINCIPAL
        )
        profesional.servicios.set(Servicio.objects.filter(negocio_id=negocio_id))
    return profesional


def asignar_turnos_al_principal(apps, schema_editor):
    """Los turnos existentes pasan al profesional principal de su negocio."""
    Turno = apps.get_model("reservas", "Turno")
    negocios = Turno.objects.values_list("servicio__negocio_id", flat=True).distinct()
    for negocio_id in negocios:
        Turno.objects.filter(servicio__negocio_id=negocio_id).update(
            profesional=_profesional_principal(apps, negocio_id)
        )


class Migration(migrations.Migration):
    dependencies = [
        ("reservas", "0010_agenda_por_profesional"),
    ]

    operations = [
        migrations.AddField(
            model_name="turno",
            name="profesional",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="turnos",
                to="reservas.profesional",
            ),
        ),
        migrations.RunPython(asignar_turnos_al_principal, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="turno",
            name="profesional",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="turnos",
                to="reservas.profesional",
            ),
        ),
    ]
