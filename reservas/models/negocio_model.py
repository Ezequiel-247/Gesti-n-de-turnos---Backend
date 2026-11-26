from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

INTERVALO_INICIOS_MINIMO = 5
INTERVALO_INICIOS_MAXIMO = 240
INTERVALOS_INICIO_SUGERIDOS = (15, 20, 30, 45, 60)


class Negocio(models.Model):
    nombre = models.CharField(max_length=150)
    rubro = models.CharField(max_length=100, blank=True)
    telefono = models.CharField(max_length=30, blank=True)
    direccion = models.CharField(max_length=255, blank=True)
    email = models.EmailField(blank=True)
    alias = models.CharField(max_length=100, blank=True)
    plazo_cancelacion_horas = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        default=None,
        validators=[MinValueValidator(1), MaxValueValidator(32767)],
        help_text="Sin configurar, no se permite cancelación pública.",
    )
    # RN-11 / ADR 0008: cada cuántos minutos se ofrece un inicio de turno.
    intervalo_inicios_minutos = models.PositiveSmallIntegerField(
        default=30,
        validators=[
            MinValueValidator(INTERVALO_INICIOS_MINIMO),
            MaxValueValidator(INTERVALO_INICIOS_MAXIMO),
        ],
        help_text="Minutos entre inicios de turno ofrecidos.",
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(plazo_cancelacion_horas__isnull=True)
                | Q(plazo_cancelacion_horas__gt=0),
                name="negocio_plazo_cancelacion_positivo",
            ),
            models.CheckConstraint(
                condition=Q(
                    intervalo_inicios_minutos__gte=INTERVALO_INICIOS_MINIMO,
                    intervalo_inicios_minutos__lte=INTERVALO_INICIOS_MAXIMO,
                ),
                name="negocio_intervalo_inicios_valido",
            ),
        ]

    def __str__(self) -> str:
        """Representación legible en el admin y en los logs."""
        return self.nombre


def _es_id_de_negocio(valor) -> bool:
    """`createsuperuser` entrega el ID del negocio y no la instancia."""
    return valor is not None and not isinstance(valor, Negocio)


class UsuarioManager(BaseUserManager):
    use_in_migrations = True

    def _crear_usuario(
        self, email: str, password: str | None, **extra_fields
    ) -> "Usuario":
        """Crea el usuario con email normalizado y contraseña hasheada (M-09)."""
        if not email:
            raise ValueError("El email es obligatorio.")
        if _es_id_de_negocio(extra_fields.get("negocio")):
            # createsuperuser entrega el ID ingresado, no la instancia.
            extra_fields["negocio_id"] = extra_fields.pop("negocio")
        usuario = self.model(email=self.normalize_email(email), **extra_fields)
        usuario.set_password(password)
        usuario.save(using=self._db)
        return usuario

    def create_user(
        self, email: str, password: str | None = None, **extra_fields
    ) -> "Usuario":
        """Crea la cuenta del emprendedor, sin permisos de staff (RF-10).

        Precondiciones:
            El negocio existe y todavía no tiene usuario (relación 1 a 1).

        Args:
            email: identificador de inicio de sesión; se normaliza.
            password: contraseña en claro; se guarda solo su hash.
            **extra_fields: campos del modelo, como `nombre` y `negocio`.

        Returns:
            El usuario guardado.

        Raises:
            ValueError: falta el email.
        """
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._crear_usuario(email, password, **extra_fields)

    def create_superuser(
        self, email: str, password: str | None = None, **extra_fields
    ) -> "Usuario":
        """Crea un administrador para `createsuperuser` (ADR 0001, S-19).

        Args:
            email: identificador de inicio de sesión.
            password: contraseña en claro; se guarda solo su hash.
            **extra_fields: campos del modelo; `negocio` puede ser un ID.

        Returns:
            El superusuario guardado.

        Raises:
            ValueError: falta el email o se forzó `is_staff` o
                `is_superuser` en False.
        """
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        if extra_fields["is_staff"] is not True:
            raise ValueError("Un superusuario debe tener is_staff=True.")
        if extra_fields["is_superuser"] is not True:
            raise ValueError("Un superusuario debe tener is_superuser=True.")
        return self._crear_usuario(email, password, **extra_fields)


class Usuario(AbstractBaseUser, PermissionsMixin):
    negocio = models.OneToOneField(
        Negocio,
        on_delete=models.PROTECT,
        related_name="usuario",
    )
    email = models.EmailField(unique=True)
    nombre = models.CharField(max_length=150)
    is_staff = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    date_joined = models.DateTimeField(auto_now_add=True)

    objects = UsuarioManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["nombre", "negocio"]

    def __str__(self) -> str:
        """Representación legible en el admin y en los logs."""
        return self.email


PLAZOS_CANCELACION_SUGERIDOS = (12, 24, 48, 72)
