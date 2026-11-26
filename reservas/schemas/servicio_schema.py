from django import forms

from reservas.models import Servicio


class ServicioAdministracionForm(forms.ModelForm):
    class Meta:
        model = Servicio
        fields = [
            "nombre",
            "duracion_servicio",
            "precio",
            "modalidad_sena",
            "monto_sena",
            "esta_activo",
        ]


def serialize_service(service) -> dict:
    """Representación JSON de un servicio (RF-01, RF-11).

    Args:
        service: servicio del negocio.

    Returns:
        Datos públicos del servicio; importes como cadenas decimales.
    """
    return {
        "id": service.pk,
        "nombre": service.nombre,
        "duracion_minutos": service.duracion_servicio,
        "precio": str(service.precio),
        "modalidad_sena": service.modalidad_sena,
        "modalidad_sena_label": service.get_modalidad_sena_display(),
        "monto_sena": str(service.monto_sena),
        "activo": service.esta_activo,
    }
