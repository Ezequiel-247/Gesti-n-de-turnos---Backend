"""ADR 0009, etapa 2: franjas por profesional y bloqueos del local o de uno."""

import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q

NOMBRE_PROFESIONAL_PRINCIPAL = "Profesional principal"


def _profesional_principal(apps, negocio):
    """El primer profesional del negocio, o uno nuevo con todos sus servicios."""
    Profesional = apps.get_model("reservas", "Profesional")
    Servicio = apps.get_model("reservas", "Servicio")
    profesional = Profesional.objects.filter(negocio=negocio).order_by("pk").first()
    if profesional is None:
        profesional = Profesional.objects.create(
            negocio=negocio, nombre=NOMBRE_PROFESIONAL_PRINCIPAL
        )
        profesional.servicios.set(Servicio.objects.filter(negocio=negocio))
    return profesional


def asignar_franjas_al_principal(apps, schema_editor):
    """Las franjas existentes pasan al profesional principal de su negocio."""
    Negocio = apps.get_model("reservas", "Negocio")
    HorarioAtencion = apps.get_model("reservas", "HorarioAtencion")
    for negocio in Negocio.objects.filter(horarios__isnull=False).distinct():
        HorarioAtencion.objects.filter(negocio=negocio).update(
            profesional=_profesional_principal(apps, negocio)
        )


class Migration(migrations.Migration):
    dependencies = [
        ("reservas", "0009_profesional_principal"),
    ]

    operations = [
        migrations.AddField(
            model_name="horarioatencion",
            name="profesional",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="horarios",
                to="reservas.profesional",
            ),
        ),
        migrations.RunPython(asignar_franjas_al_principal, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="horarioatencion",
            name="profesional",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="horarios",
                to="reservas.profesional",
            ),
        ),
        migrations.AddField(
            model_name="diabloqueado",
            name="profesional",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="dias_bloqueados",
                to="reservas.profesional",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="diabloqueado",
            name="dia_bloqueado_unico_por_negocio",
        ),
        migrations.AddConstraint(
            model_name="diabloqueado",
            constraint=models.UniqueConstraint(
                condition=Q(profesional__isnull=True),
                fields=("negocio", "fecha"),
                name="dia_bloqueado_unico_del_local",
            ),
        ),
        migrations.AddConstraint(
            model_name="diabloqueado",
            constraint=models.UniqueConstraint(
                condition=Q(profesional__isnull=False),
                fields=("profesional", "fecha"),
                name="dia_bloqueado_unico_por_profesional",
            ),
        ),
    ]
