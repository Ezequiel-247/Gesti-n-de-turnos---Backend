from django import forms

from reservas.core.validadores import normalizar_telefono_internacional
from reservas.models import (
    INTERVALOS_INICIO_SUGERIDOS,
    Negocio,
    PLAZOS_CANCELACION_SUGERIDOS,
)


class NegocioForm(forms.ModelForm):
    def clean_telefono(self) -> str:
        """Normaliza el teléfono a formato internacional (wa.me).

        Returns:
            El teléfono normalizado, o el guardado si no cambió aunque sea
            un teléfono local anterior a la regla.

        Raises:
            ValidationError: teléfono nuevo que no es internacional.
        """
        telefono = self.cleaned_data["telefono"]
        try:
            normalizado = normalizar_telefono_internacional(telefono)
        except forms.ValidationError as exc:
            normalizado = self._conservar_si_ya_estaba(telefono, exc)
        return normalizado

    def _conservar_si_ya_estaba(
        self, telefono: str, error: forms.ValidationError
    ) -> str:
        """Teléfonos locales previos se conservan hasta que se editen."""
        if not self._es_telefono_ya_guardado(telefono):
            raise error
        return telefono

    def _es_telefono_ya_guardado(self, telefono: str) -> bool:
        """El valor coincide con el ya guardado."""
        return bool(self.instance.pk) and telefono == self.instance.telefono

    class Meta:
        model = Negocio
        fields = [
            "nombre",
            "rubro",
            "telefono",
            "direccion",
            "email",
            "alias",
            "plazo_cancelacion_horas",
            "intervalo_inicios_minutos",
        ]


def serialize_business(business) -> dict:
    """Datos públicos del negocio para la reserva y el panel.

    Args:
        business: el negocio.

    Returns:
        Contacto, alias, plazo de cancelación e intervalo de inicios;
        sin datos internos.
    """
    return {
        "nombre": business.nombre,
        "rubro": business.rubro,
        "telefono": business.telefono,
        "direccion": business.direccion,
        "email": business.email,
        "alias": business.alias,
        "plazo_cancelacion_horas": business.plazo_cancelacion_horas,
        "intervalo_inicios_minutos": business.intervalo_inicios_minutos,
    }


def serialize_business_configuration(business) -> dict:
    """Configuración editable del negocio con las opciones sugeridas.

    Args:
        business: el negocio del usuario autenticado.

    Returns:
        `negocio` y las opciones de plazo de cancelación (RN-06) y de
        intervalo de inicios (RN-11).
    """
    return {
        "negocio": serialize_business(business),
        "opciones_plazo_cancelacion_horas": list(PLAZOS_CANCELACION_SUGERIDOS),
        "permite_plazo_personalizado": True,
        "opciones_intervalo_inicios_minutos": list(INTERVALOS_INICIO_SUGERIDOS),
    }
