import hashlib
import hmac
import math
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction

from reservas.core.intervalos import es_entero_positivo
from reservas.core.reloj import validar_reloj_con_zona
from reservas.core.excepciones import LimiteFrecuenciaExcedido
from reservas.models import ContadorLimite

RestriccionLimite = tuple[str, str, str]
LimitePreparado = tuple[str, datetime, int, int]


def _clave_limite(categoria: str, tipo: str, identificador: str) -> str:
    """HMAC del identificador: nunca se guarda en claro."""
    valor = f"{categoria}\0{tipo}\0{identificador}".encode()
    return hmac.new(
        settings.SECRET_KEY.encode(),
        valor,
        hashlib.sha256,
    ).hexdigest()


def _validar_reloj(ahora: datetime) -> datetime:
    """Reloj con zona, convertido a UTC."""
    return validar_reloj_con_zona(ahora).astimezone(timezone.utc)


def _leer_configuracion(categoria: str) -> tuple[int, int]:
    """S-13: (máximo de intentos, ventana en segundos) de `LIMITES_FRECUENCIA`."""
    configuracion = settings.LIMITES_FRECUENCIA.get(categoria)
    if not isinstance(configuracion, dict):
        raise ImproperlyConfigured(
            f"Falta la configuración del límite de frecuencia {categoria}."
        )
    max_intentos = configuracion.get("max_intentos")
    ventana_segundos = configuracion.get("ventana_segundos")
    if not _son_valores_positivos(max_intentos, ventana_segundos):
        raise ImproperlyConfigured(
            f"La configuración del límite {categoria} debe tener valores positivos."
        )
    return max_intentos, ventana_segundos


def _son_valores_positivos(max_intentos, ventana_segundos) -> bool:
    """Ambos valores de configuración son enteros positivos."""
    return es_entero_positivo(max_intentos) and es_entero_positivo(ventana_segundos)


def _inicio_de_ventana(ahora_utc: datetime, ventana_segundos: int) -> datetime:
    """Ventanas fijas: el inicio es múltiplo exacto del largo de la ventana."""
    epoch = math.floor(ahora_utc.timestamp() / ventana_segundos) * ventana_segundos
    return datetime.fromtimestamp(epoch, tz=timezone.utc)


def _preparar_limite(
    restriccion: RestriccionLimite, ahora_utc: datetime
) -> LimitePreparado:
    """Clave, inicio de ventana, máximo y ventana de una restricción."""
    categoria, tipo, identificador = restriccion
    max_intentos, ventana_segundos = _leer_configuracion(categoria)
    return (
        _clave_limite(categoria, tipo, identificador),
        _inicio_de_ventana(ahora_utc, ventana_segundos),
        max_intentos,
        ventana_segundos,
    )


def _limites_configurados(
    ahora: datetime,
    restricciones: Sequence[RestriccionLimite],
) -> tuple[datetime, list[LimitePreparado]]:
    """Límites preparados en orden estable de bloqueo."""
    ahora_utc = _validar_reloj(ahora)
    preparados = [_preparar_limite(item, ahora_utc) for item in restricciones]
    # Orden estable para bloquear contadores siempre en la misma secuencia.
    return ahora_utc, sorted(preparados, key=lambda item: (item[0], item[1]))


def _bloquear_contador(clave: str, inicio_ventana: datetime) -> ContadorLimite:
    """Contador de la ventana, creado si falta y bloqueado."""
    ContadorLimite.objects.get_or_create(clave=clave, inicio_ventana=inicio_ventana)
    return ContadorLimite.objects.select_for_update().get(
        clave=clave, inicio_ventana=inicio_ventana
    )


def _segundos_para_reintentar(superados, ahora_utc: datetime) -> int:
    """Espera hasta que cierre la ventana superada más lejana."""
    segundos = max(
        math.ceil((inicio + timedelta(seconds=ventana) - ahora_utc).total_seconds())
        for ventana, inicio in superados
    )
    return max(1, segundos)


def _incrementar(contador: ContadorLimite) -> None:
    """Suma un intento al contador."""
    contador.cantidad += 1
    contador.save(update_fields=["cantidad"])


@transaction.atomic
def consumir_limites_configurados(
    *,
    ahora: datetime,
    restricciones: Sequence[RestriccionLimite],
) -> None:
    """Cuenta un intento en cada límite, o falla sin contar ninguno (S-13).

    Precondiciones:
        Se ejecuta en una transacción propia.

    Args:
        ahora: reloj de referencia, con zona horaria.
        restricciones: tuplas (categoría, tipo, identificador); la
            categoría debe existir en `LIMITES_FRECUENCIA`.

    Raises:
        LimiteFrecuenciaExcedido: alguna ventana ya alcanzó su máximo.
        ImproperlyConfigured: categoría sin configuración válida.
        IntervaloHorarioInvalido: `ahora` no tiene zona horaria.
    """
    ahora_utc, preparados = _limites_configurados(ahora, restricciones)
    contadores = [
        (_bloquear_contador(clave, inicio), maximo, ventana, inicio)
        for clave, inicio, maximo, ventana in preparados
    ]
    superados = [
        (ventana, inicio)
        for contador, maximo, ventana, inicio in contadores
        if contador.cantidad >= maximo
    ]
    if superados:
        raise LimiteFrecuenciaExcedido(_segundos_para_reintentar(superados, ahora_utc))
    for contador, *_ in contadores:
        _incrementar(contador)


def eliminar_limites_configurados(*, restricciones: Sequence[RestriccionLimite]) -> int:
    """Reinicia los contadores de las restricciones (tras un login exitoso).

    Args:
        restricciones: tuplas (categoría, tipo, identificador).

    Returns:
        Cantidad de contadores eliminados.
    """
    claves = {
        _clave_limite(categoria, tipo, identificador)
        for categoria, tipo, identificador in restricciones
    }
    contadores = ContadorLimite.objects.filter(clave__in=claves)
    return contadores.delete()[0] if claves else 0
