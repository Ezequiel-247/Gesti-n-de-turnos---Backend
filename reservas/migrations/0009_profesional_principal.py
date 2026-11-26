from django.db import migrations

NOMBRE_PROFESIONAL_PRINCIPAL = "Profesional principal"


def crear_profesional_principal(apps, schema_editor):
    """ADR 0009, etapa 1: cada negocio existente queda con un profesional que
    realiza todos sus servicios, para no perder la agenda actual."""
    Negocio = apps.get_model("reservas", "Negocio")
    Profesional = apps.get_model("reservas", "Profesional")
    Servicio = apps.get_model("reservas", "Servicio")
    for negocio in Negocio.objects.all():
        if Profesional.objects.filter(negocio=negocio).exists():
            continue
        profesional = Profesional.objects.create(
            negocio=negocio,
            nombre=NOMBRE_PROFESIONAL_PRINCIPAL,
        )
        profesional.servicios.set(Servicio.objects.filter(negocio=negocio))


class Migration(migrations.Migration):
    dependencies = [
        ("reservas", "0008_profesional"),
    ]

    operations = [
        # Revertir no borra datos: la migración 0008 elimina la tabla completa.
        migrations.RunPython(crear_profesional_principal, migrations.RunPython.noop),
    ]
