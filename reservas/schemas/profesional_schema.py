from django import forms

from reservas.models import Profesional, Servicio


class ProfesionalForm(forms.Form):
    nombre = forms.CharField(max_length=120)
    esta_activo = forms.BooleanField(required=False)
    # RN-19: solo servicios del propio negocio; otros ids son elecciones inválidas.
    servicios = forms.ModelMultipleChoiceField(
        queryset=Servicio.objects.none(),
        required=False,
    )

    def __init__(self, *args, negocio, **kwargs) -> None:
        """Limita `servicios` a los del negocio (RN-19)."""
        super().__init__(*args, **kwargs)
        self.fields["servicios"].queryset = Servicio.objects.filter(negocio=negocio)


class ConProfesionalDelNegocio:
    """Mezcla para formularios con un campo `profesional` opcional (RN-21).

    Solo admite profesionales del negocio indicado; un id ajeno es una
    elección inválida (R-04).
    """

    def __init__(self, *args, negocio, **kwargs) -> None:
        """Limita `profesional` a los del negocio y lo vuelve opcional."""
        super().__init__(*args, **kwargs)
        campo = self.fields["profesional"]
        campo.queryset = Profesional.objects.filter(negocio=negocio)
        campo.required = False


def valores_actuales(profesional: Profesional) -> dict:
    """Valores vigentes para completar una actualización parcial (PATCH).

    Args:
        profesional: profesional existente.

    Returns:
        `nombre`, `esta_activo` y los ids de `servicios`.
    """
    return {
        "nombre": profesional.nombre,
        "esta_activo": profesional.esta_activo,
        "servicios": [servicio.pk for servicio in profesional.servicios.all()],
    }


def serialize_professional(profesional: Profesional) -> dict:
    """Representación JSON de un profesional (RF-24, RF-25).

    Args:
        profesional: profesional del negocio.

    Returns:
        `id`, `nombre`, `activo` y los ids de `servicios` ordenados.
    """
    return {
        "id": profesional.pk,
        "nombre": profesional.nombre,
        "activo": profesional.esta_activo,
        "servicios": sorted(servicio.pk for servicio in profesional.servicios.all()),
    }
