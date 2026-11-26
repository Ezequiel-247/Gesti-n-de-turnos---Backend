from decimal import Decimal

from django import forms

from reservas.models import EstadoTurno, Negocio, Servicio


class _DatosDeReservaForm(forms.Form):
    """Campos comunes a la reserva pública y a la manual (RN-09, RN-10)."""

    servicio = forms.ModelChoiceField(queryset=Servicio.objects.none())
    # RN-20: el servicio de dominio valida que atienda el servicio elegido.
    profesional = forms.IntegerField(required=False, min_value=1)
    fecha = forms.DateField(input_formats=["%Y-%m-%d"])
    hora_inicio = forms.TimeField(input_formats=["%H:%M"])
    nombre = forms.CharField(max_length=100)
    apellido = forms.CharField(max_length=100)
    telefono = forms.CharField(max_length=30)
    email = forms.EmailField()
    # ADR 0010: nombre de quien reserva para otra persona; vacío si es para sí.
    reservado_por = forms.CharField(required=False, max_length=200)
    abonar_sena = forms.BooleanField(required=False)
    monto_sena = forms.DecimalField(
        required=False,
        max_digits=10,
        decimal_places=2,
    )

    def _ofrecer_servicios_activos_de(self, negocio) -> None:
        """Restringe `servicio` a los activos del negocio, por nombre."""
        self.fields["servicio"].queryset = Servicio.objects.filter(
            negocio=negocio,
            esta_activo=True,
        ).order_by("nombre")

    def clean(self) -> dict:
        """Valida la seña elegida contra la modalidad del servicio (RN-07).

        Returns:
            Los datos validados; `monto_sena` queda resuelto (mínimo si se
            omitió, None si no corresponde seña).
        """
        cleaned_data = super().clean()
        _validar_monto_sena(cleaned_data, self, cleaned_data.get("servicio"))
        return cleaned_data


class ReservaPublicaForm(_DatosDeReservaForm):
    servicio = forms.ModelChoiceField(
        queryset=Servicio.objects.none(),
        empty_label="Elegí un servicio",
    )

    def __init__(self, *args, **kwargs) -> None:
        """Ofrece los servicios activos del negocio público."""
        super().__init__(*args, **kwargs)
        self._ofrecer_servicios_activos_de(Negocio.objects.first())


class ReservaManualForm(_DatosDeReservaForm):
    email = forms.EmailField(required=False)  # RN-10

    def __init__(self, *args, negocio, **kwargs) -> None:
        """Ofrece los servicios activos del negocio del panel."""
        super().__init__(*args, **kwargs)
        self._ofrecer_servicios_activos_de(negocio)


def _validar_monto_sena(cleaned_data, form, servicio) -> None:
    """RN-07 y ADR 0007, con errores por campo para el formulario."""
    if servicio is not None:
        _validar_sena_del_servicio(cleaned_data, form, servicio)


def _validar_sena_del_servicio(cleaned_data, form, servicio) -> None:
    """Agrega errores por campo según la modalidad de seña."""
    abonar_sena = cleaned_data.get("abonar_sena", False)
    if servicio.rechaza_sena_elegida(abonar_sena):
        form.add_error("abonar_sena", "Este servicio no admite el pago de una seña.")
    if servicio.requiere_sena(abonar_sena):
        _validar_importe_elegido(cleaned_data, form, servicio)
    else:
        _descartar_importe(cleaned_data, form)


def _descartar_importe(cleaned_data, form) -> None:
    """Sin seña no se admite importe; se limpia el campo."""
    if cleaned_data.get("monto_sena") is not None:
        form.add_error(
            "monto_sena",
            "No se puede indicar un monto si no se va a abonar una seña.",
        )
    cleaned_data["monto_sena"] = None


def _validar_importe_elegido(cleaned_data, form, servicio) -> None:
    """Importe entre el mínimo y el precio; si falta, el mínimo (ADR 0007)."""
    monto_sena = cleaned_data.get("monto_sena")
    if monto_sena is None:
        cleaned_data["monto_sena"] = servicio.monto_sena
    elif monto_sena < servicio.monto_sena:
        form.add_error(
            "monto_sena",
            "El importe debe ser igual o mayor al mínimo de seña configurado.",
        )
    elif monto_sena > servicio.precio:
        form.add_error(
            "monto_sena",
            "El importe no puede superar el precio total del servicio.",
        )


class ReprogramarTurnoForm(forms.Form):
    fecha = forms.DateField(input_formats=["%Y-%m-%d"])
    hora_inicio = forms.TimeField(input_formats=["%H:%M"])
    profesional = forms.IntegerField(required=False, min_value=1)  # RN-25


ESTADOS_SIN_SALDO = (EstadoTurno.ATENDIDO, EstadoTurno.CANCELADO)


def calcular_saldo_pendiente(turn) -> Decimal:
    """Lo que falta cobrar del turno (ADR 0007).

    Args:
        turn: turno con `precio_cobrado`, `monto_sena` y estado.

    Returns:
        Precio menos la seña validada; cero si el turno está Atendido
        (se considera cobrado) o Cancelado (no se cobra).
    """
    # ADR 0007: la seña es parte del precio; solo descuenta si fue validada.
    # Atendido se considera cobrado (CU-07) y Cancelado no se cobra.
    sena_validada = turn.monto_sena if turn.sena_recibida else Decimal("0.00")
    sin_saldo = turn.estado in ESTADOS_SIN_SALDO
    return Decimal("0.00") if sin_saldo else turn.precio_cobrado - sena_validada


def esta_pagado_por_completo(turn) -> bool:
    """Indica si la seña validada cubre todo el precio del turno (RN-07).

    Args:
        turn: turno con seña y precio histórico.

    Returns:
        True si la seña fue validada y es igual a `precio_cobrado`.
    """
    return turn.sena_recibida and turn.monto_sena == turn.precio_cobrado


def serialize_turn(turn, *, include_client: bool) -> dict:
    """Representación JSON de un turno.

    Args:
        turn: turno con `servicio` y, si se pide, `cliente` precargados.
        include_client: agrega `notificado` y los datos del cliente;
            solo para el panel (RNF-04, ADR 0003).

    Returns:
        Datos del turno, importes como cadenas decimales y
        `saldo_pendiente`.
    """
    serialized = {
        "id": turn.pk,
        "fecha": turn.fecha.isoformat(),
        "hora_inicio": turn.hora_inicio.isoformat(timespec="minutes"),
        "hora_fin": turn.hora_fin.isoformat(timespec="minutes"),
        "estado": turn.estado,
        "servicio": {
            "id": turn.servicio_id,
            "nombre": turn.servicio.nombre,
        },
        "profesional": {
            "id": turn.profesional_id,
            "nombre": turn.profesional.nombre,
        },
        "precio_cobrado": str(turn.precio_cobrado),
        "monto_sena": str(turn.monto_sena),
        "sena_recibida": turn.sena_recibida,
        "servicio_pagado": esta_pagado_por_completo(turn),
        "saldo_pendiente": str(calcular_saldo_pendiente(turn)),
        "comprobante_adjunto": bool(turn.comprobante),
        "estado_comprobante": turn.estado_comprobante,
    }
    if include_client:
        serialized |= _datos_privados(turn)
    return serialized


def _datos_privados(turn) -> dict:
    """Solo para el panel: datos de contacto del cliente (RNF-04)."""
    cliente = turn.cliente
    return {
        "notificado": turn.notificado,
        "cliente": {
            "id": turn.cliente_id,
            "nombre": cliente.nombre,
            "apellido": cliente.apellido,
            "telefono": cliente.telefono,
            "email": cliente.email,
            "reservado_por": cliente.reservado_por,
        },
    }
