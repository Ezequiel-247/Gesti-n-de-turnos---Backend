# Reglas de cambios

Reglas **obligatorias** para modificar el código y la documentación del Sistema de Gestión de Reservas. Complementa `instrucciones_backend.md` (cómo se construye); este documento define **cómo se cambia** sin romper lo que ya funciona.

**Principio central:** ningún cambio entra al código principal sin que **toda** la suite de pruebas pase. No "las pruebas del archivo que toqué": todas.

Las reglas se identifican como `CAM-xx` para citarlas en revisiones. Palabras clave: **DEBE** (obligatorio, sin excepciones), **NO DEBE** (prohibido), **DEBERÍA** (recomendado; apartarse exige justificarlo por escrito en el PR).

## 1. Flujo de trabajo

| ID | Regla |
| :--- | :--- |
| CAM-01 | La rama `main` **DEBE** estar siempre desplegable y con toda la suite en verde. |
| CAM-02 | **NO DEBE** commitearse directo a `main`. Todo cambio entra por Pull Request (PR), aun trabajando solo. |
| CAM-03 | Cada PR **DEBE** tener un solo propósito (una funcionalidad, un arreglo o una refactorización). No mezclar. |
| CAM-04 | Las ramas se nombran `tipo/ID-descripcion-corta`: `feat/RF-17-exportar-excel`, `fix/RN-02-descanso-solapado`, `docs/actualizar-der`. |
| CAM-05 | Los commits siguen **Conventional Commits** y citan el requisito: `feat(turnos): impedir doble reserva (RNF-06)`. Tipos: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `perf`, `build`, `ci`. |
| CAM-06 | Un PR **DEBERÍA** ser chico (idealmente menos de 400 líneas de diferencia). Si es más grande, dividirlo. |
| CAM-07 | Antes de empezar, el trabajo **DEBE** tener un identificador (requisito, incidencia o tarea). Sin ID, no se empieza. |
| CAM-08 | Quien escribió el cambio **NO DEBE** ser la única persona que lo revisa. Trabajando solo: hacer una **auto-revisión** del PR con la lista de la sección 9 y esperar al menos unas horas (o al día siguiente) antes de integrar cambios de riesgo. |

## 2. Regla de oro: todas las pruebas, siempre

Los comandos que usan `manage.py` o `requirements.txt` se ejecutan desde
`backend/`, salvo que se indique una ruta explícita desde la raíz del proyecto.

| ID | Regla |
| :--- | :--- |
| CAM-10 | **Antes de cada commit**, el código **DEBE** pasar lint y formato (`pre-commit`, automático). |
| CAM-11 | **Antes de cada push**, **DEBE** ejecutarse la **suite completa** (`make check`), automáticamente por un hook `pre-push`. |
| CAM-12 | **En cada push y en cada PR**, la integración continua (CI) **DEBE** ejecutar la suite completa en un entorno limpio, con PostgreSQL real. |
| CAM-13 | La rama `main` **DEBE** tener protección: no se integra un PR si algún chequeo de CI falla o si la rama está desactualizada respecto de `main`. |
| CAM-14 | Después de integrar a `main`, la suite **DEBE** correr de nuevo sobre `main`. |
| CAM-15 | Cualquier cambio de **código, configuración, dependencias, migraciones o plantillas** dispara la suite completa. Un cambio de solo documentación puede omitir pruebas, pero **no** lint de enlaces ni formato. |
| CAM-16 | **NO DEBE** ejecutarse solo un subconjunto de pruebas para dar un cambio por bueno. Los subconjuntos sirven para iterar mientras se desarrolla; la verificación final es la suite completa. |
| CAM-17 | **NO DEBE** usarse `git commit --no-verify`, `git push --no-verify`, `--no-verify` en ninguna forma, ni deshabilitar hooks o chequeos para "salir del paso". |
| CAM-18 | Si la suite **falla**: se arregla la causa. **NO DEBE** comentarse, borrarse, marcarse `skip`/`xfail` ni debilitarse una prueba para que pase, salvo que el requisito haya cambiado y la prueba se actualice en el mismo PR explicando por qué. |
| CAM-19 | Una prueba **intermitente** (flaky) es un defecto. Se corrige o se aísla en el mismo día con un ticket; **NO DEBE** repetirse la ejecución hasta que pase. |
| CAM-20 | **Parada de línea:** si `main` queda en rojo, nadie integra otra cosa hasta arreglarlo o revertirlo (`git revert`). Arreglar `main` tiene prioridad sobre cualquier otro trabajo. |

### Qué incluye "toda la suite" (`make check`)

1. `ruff check` (lint).
2. `ruff format --check` (formato).
3. `python manage.py makemigrations --check --dry-run` (no hay modelos sin migración).
4. `python manage.py check --deploy --settings=config.settings_prod` (configuración de producción segura).
5. `pytest` con cobertura: unitarias + integración + concurrencia + seguridad (+ extremo a extremo en CI).
6. `pip-audit` (dependencias sin vulnerabilidades conocidas).

Cualquiera de estos pasos en rojo = el cambio **no** está terminado.

## 3. Pruebas y cobertura

| ID | Regla |
| :--- | :--- |
| CAM-30 | Todo cambio de comportamiento **DEBE** incluir pruebas nuevas o actualizadas en el **mismo PR**. |
| CAM-31 | Todo arreglo de bug **DEBE** empezar por una prueba que **reproduce el bug y falla** (prueba de regresión); recién después se corrige, y la prueba pasa. Esa prueba **NO DEBE** borrarse nunca. |
| CAM-32 | Toda regla de negocio nueva o modificada (RN-xx) **DEBE** tener una prueba que falle si la regla se rompe. |
| CAM-33 | La cobertura **NO DEBE** bajar respecto de `main`. Pisos propuestos: **90 %** en servicios y lógica pura, **80 %** global. CI falla si no se cumplen. |
| CAM-34 | Una prueba **DEBE** verificar comportamiento con aserciones reales. Pruebas sin aserciones o que solo ejecutan código para inflar cobertura **NO DEBEN** aceptarse. |
| CAM-35 | Las pruebas **DEBEN** ser independientes entre sí y del orden, no depender de la hora real (inyectar `ahora`) ni de datos externos. |
| CAM-36 | Cambios en disponibilidad, reservas o estados **DEBEN** incluir la prueba de concurrencia (RNF-06) en PostgreSQL real. |
| CAM-37 | Una refactorización **NO DEBE** modificar pruebas existentes: si hay que cambiarlas, no fue una refactorización (cambió el comportamiento). |

## 4. Migraciones y datos

| ID | Regla |
| :--- | :--- |
| CAM-40 | Toda modificación de modelos **DEBE** incluir su migración en el mismo PR; `makemigrations --check` lo verifica. |
| CAM-41 | Las migraciones **NO DEBEN** editarse después de integrarse a `main`. Para corregir, se crea una nueva. |
| CAM-42 | Cada migración **DEBE** revisarse a mano (qué SQL ejecuta, si bloquea tablas, si pierde datos). |
| CAM-43 | Cambios destructivos (borrar columnas, cambiar tipos, restringir datos existentes) **DEBEN** hacerse en dos releases: primero dejar de usar, luego eliminar. |
| CAM-44 | Nuevas restricciones sobre tablas con datos **DEBEN** probarse contra una copia con datos realistas antes de producción. |
| CAM-45 | **Antes** de migrar producción **DEBE** existir un backup reciente y probado. |
| CAM-46 | Toda migración **DEBE** poder aplicarse sobre una base vacía y sobre la base de la versión anterior (CI aplica ambas). |

## 5. Dependencias

| ID | Regla |
| :--- | :--- |
| CAM-50 | Las dependencias **DEBEN** tener versión fija. Agregar o actualizar una va en su **propio PR**, con la suite completa. |
| CAM-51 | Una dependencia nueva **DEBE** justificarse en el PR (para qué, alternativas, mantenimiento, licencia). Preferir la biblioteca estándar y lo que ya trae Django. |
| CAM-52 | `pip-audit` **DEBE** pasar. Una vulnerabilidad conocida bloquea la integración salvo excepción documentada con plazo. |
| CAM-53 | **NO DEBE** copiarse código de internet (incluido el generado por IA) sin entenderlo, probarlo y verificar su licencia. |

## 6. Seguridad en los cambios

| ID | Regla |
| :--- | :--- |
| CAM-60 | **NO DEBEN** commitearse secretos (claves, contraseñas, tokens, `.env`). Un escáner (`gitleaks`) corre en `pre-commit` y en CI. |
| CAM-61 | Si un secreto se filtró al repositorio: **rotarlo de inmediato** (borrarlo del historial no alcanza). |
| CAM-62 | Todo cambio que toque autenticación, permisos, archivos subidos, exportaciones o datos personales **DEBE** incluir pruebas de seguridad y marcarse en el PR para revisión cuidadosa. |
| CAM-63 | Toda ruta nueva **DEBE** declarar si es pública o de panel; las de panel quedan protegidas por defecto (`instrucciones_backend.md`, S-04). |
| CAM-64 | Los datos personales **NO DEBEN** aparecer en logs, mensajes de commit, capturas ni datos de prueba reales. |

## 7. Documentación

| ID | Regla |
| :--- | :--- |
| CAM-70 | La documentación **DEBE** actualizarse **en el mismo PR** que el código (especificación, docs de backend, trazabilidad, README). Código y documentos desactualizados entre sí bloquean la integración. |
| CAM-71 | **NO DEBE** implementarse una regla marcada **Pendiente**. Primero se decide, se registra en la especificación como **Definido** y recién entonces se programa. |
| CAM-72 | Toda decisión de arquitectura o de negocio relevante **DEBE** quedar en un **registro de decisiones** (`docs/decisiones/NNNN-titulo.md`): contexto, decisión, alternativas, consecuencias. |
| CAM-73 | Un cambio de comportamiento visible para el emprendedor **DEBE** actualizar el `CHANGELOG.md` (formato "Keep a Changelog", versionado semántico). |

## 8. Lanzamientos (releases) y despliegue

| ID | Regla |
| :--- | :--- |
| CAM-80 | Se despliega **solo desde `main`**, y solo un commit con CI en verde. Nunca desde una rama ni desde la máquina local. |
| CAM-81 | Cada despliegue **DEBE** corresponder a una **etiqueta de versión** (`v1.2.0`, versionado semántico) y a una entrada del `CHANGELOG.md`. |
| CAM-82 | Antes de desplegar: backup de la base; `check --deploy` en verde; migraciones revisadas. |
| CAM-83 | Después de desplegar: **pruebas de humo** (la página de reserva carga, se puede consultar disponibilidad, el panel exige login, un turno de prueba se crea y se cancela). |
| CAM-84 | Debe existir un **plan de reversa** por release: volver a la versión anterior (`git revert`/redeploy de la etiqueta previa) y, si hubo migración, saber si es reversible. |
| CAM-85 | En la cuenta del cliente: variables de entorno y accesos son del cliente; documentar el procedimiento para que otra persona pueda desplegar. |

### Arreglos urgentes (hotfix)

Una urgencia **no suspende las reglas**: acelera el flujo, no lo salta.

1. Rama `fix/...` desde `main` (CAM-04).
2. Prueba de regresión que reproduce el fallo (CAM-31).
3. Corrección mínima, sin refactorizar nada más.
4. Suite completa en verde (CAM-11, CAM-12).
5. PR, integración, etiqueta de versión de parche (`v1.2.1`), despliegue y pruebas de humo (CAM-80..83).
6. Registrar la causa raíz y la acción para que no se repita.

## 9. Lista de revisión de un PR

Quien revisa (o se auto-revisa) marca **todo** antes de integrar:

- [ ] Un solo propósito; cita requisito/ID (CAM-03, CAM-07).
- [ ] CI en verde: lint, formato, migraciones, `check --deploy`, suite completa, `pip-audit`, cobertura (CAM-12, CAM-33).
- [ ] Hay pruebas nuevas o actualizadas; los bugs tienen prueba de regresión (CAM-30, CAM-31).
- [ ] Ninguna prueba fue borrada, saltada o debilitada sin justificación (CAM-18).
- [ ] Las reglas implementadas son **Definido** (o **Propuesto** aprobado); nada **Pendiente** (CAM-71).
- [ ] Migraciones incluidas y revisadas; no se tocaron migraciones viejas (CAM-40, CAM-41).
- [ ] Sin secretos ni datos personales (CAM-60, CAM-64).
- [ ] Rutas nuevas con acceso correcto y pruebas de permisos (CAM-62, CAM-63).
- [ ] Documentación y `CHANGELOG.md` actualizados (CAM-70, CAM-73).
- [ ] Sin código muerto, `print` ni `TODO` sin ID.
- [ ] Si lo generó o asistió una IA: sección 10 cumplida.

## 10. Código asistido por IA

La IA es una herramienta de apoyo; **la responsabilidad es de quien integra el cambio**.

| ID | Regla |
| :--- | :--- |
| CAM-90 | El código generado por IA **DEBE** leerse y entenderse línea por línea antes de integrarlo. Si no se puede explicar, no se integra. |
| CAM-91 | **DEBE** pasar exactamente los mismos chequeos que el código escrito a mano (secciones 2 a 6). No hay vía rápida. |
| CAM-92 | Se **DEBERÍA** pedir a la IA que escriba primero las pruebas a partir del requisito, y verificar que **fallan** antes de la implementación. |
| CAM-93 | **NO DEBE** aceptarse que la IA "arregle" una prueba que falla modificándola, sin revisar si el error está en el código. |
| CAM-94 | **NO DEBEN** pegarse en herramientas de IA secretos ni datos personales reales de clientes. |
| CAM-95 | Las APIs, funciones y opciones de configuración sugeridas por IA **DEBEN** verificarse contra la documentación oficial: pueden estar inventadas o desactualizadas. |
| CAM-96 | La IA **NO DEBE** decidir reglas de negocio: esas salen de la especificación (sección 0 de `instrucciones_backend.md`). |

## 11. Excepciones

Las reglas **DEBE** / **NO DEBE** no admiten excepciones en silencio. Si una situación real obliga a apartarse:

1. Se escribe en el PR qué regla se incumple, por qué y hasta cuándo.
2. Se crea una tarea para regularizarlo.
3. Se registra en `docs/decisiones/`.

Un incumplimiento no documentado es un defecto del proceso y se trata como tal.

## Apéndice A. Configuración lista para usar

### A.1 `Makefile`

Este archivo de ejemplo va en `backend/Makefile`; sus comandos se ejecutan
desde esa carpeta.

```makefile
.PHONY: check lint test audit

check: lint test audit

lint:
	ruff check .
	ruff format --check .
	python manage.py makemigrations --check --dry-run
	python manage.py check --deploy --settings=config.settings_prod

test:
	pytest --cov=reservas --cov-fail-under=80

audit:
	pip-audit -r requirements.txt
```

`check --deploy` necesita `DJANGO_SECRET_KEY` y `DJANGO_ALLOWED_HOSTS` definidos; en local y CI se usan valores de prueba.

### A.2 `pytest` (`pytest.ini`)

```ini
[pytest]
DJANGO_SETTINGS_MODULE = config.settings
python_files = test_*.py
addopts = -q --strict-markers
```

`--strict-markers` hace fallar las pruebas con marcas mal escritas, en vez de ignorarlas.

### A.3 `.pre-commit-config.yaml`

```yaml
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.8.0
    hooks:
      - id: ruff
        args: [--fix]
      - id: ruff-format
  - repo: https://github.com/gitleaks/gitleaks
    rev: v8.21.2
    hooks:
      - id: gitleaks
  - repo: local
    hooks:
      - id: suite-completa
        name: suite completa antes de push
        entry: make -C backend check
        language: system
        pass_filenames: false
        always_run: true
        stages: [pre-push]
```

Instalación (una vez por clon): `pre-commit install --hook-type pre-commit --hook-type pre-push`.

Las versiones `rev` son un ejemplo: al instalarlo, correr `pre-commit autoupdate` y fijar las vigentes.

### A.4 CI en GitHub Actions (`.github/workflows/ci.yml`)

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:

jobs:
  checks:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: backend
    services:
      postgres:
        image: postgres:16
        env:
          POSTGRES_PASSWORD: postgres
          POSTGRES_DB: reservas
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U postgres"
          --health-interval 5s
          --health-timeout 5s
          --health-retries 10
    env:
      DATABASE_URL: postgres://postgres:postgres@localhost:5432/reservas
      DJANGO_SECRET_KEY: clave-solo-para-ci-no-usar-en-produccion
      DJANGO_ALLOWED_HOSTS: ejemplo.com
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: pip
          cache-dependency-path: backend/requirements.txt
      - run: pip install -r requirements.txt -r requirements-dev.txt
      - name: Suite completa
        run: make check
```

Después de crear el repositorio: en GitHub, **Settings -> Branches -> Branch protection rule** para `main`: exigir PR, exigir que el chequeo `checks` pase y que la rama esté actualizada, y prohibir push directo (incluso a administradores).

El proyecto debe leer `DATABASE_URL` en la configuración para que CI use PostgreSQL.

### A.5 Plantilla de PR (`.github/pull_request_template.md`)

```markdown
## Qué cambia y por qué
Requisito / ID:

## Cómo se probó
- [ ] Suite completa en verde (`make check`)
- [ ] Pruebas nuevas o actualizadas
- [ ] Prueba de regresión (si es un bug)

## Riesgos
- [ ] Toca migraciones / seguridad / datos personales (revisar con cuidado)
- [ ] Plan de reversa

## Documentación
- [ ] Especificación / docs de backend / CHANGELOG actualizados
- [ ] Nada **Pendiente** implementado
```
