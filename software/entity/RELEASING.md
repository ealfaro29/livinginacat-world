# Distribución local de Entity / Local distribution of Entity

## Español

Ejecutá estos comandos desde `software/entity`. El proyecto genera la distribución Python `sentient-entity`, el módulo `entity` y el comando `entity`.

```sh
make build
make release-check
```

La carpeta `dist/` contiene la rueda, el archivo fuente y el manifiesto de sumas SHA-256. La validación comprueba los recursos, la licencia, la atribución de terceros y el punto de entrada del operador. Para una instalación de prueba en entornos virtuales temporales usá `uv run --no-project python scripts/check_package.py smoke --bundle .`.

Para instalar desde esta copia ejecutá `./install.sh` en macOS y Linux o `.\install.ps1` en Windows. Para instalar una rueda específica, asigná su ruta local completa a `ENTITY_INSTALL_SOURCE` antes de ejecutar el instalador. La opción de versión elige una rueda ya construida en `dist/`. Configurá la clave de OpenAI con `entity models key openai`. Para actualizar la Raspberry consultá la [guía de operaciones](guides/operaciones.md#español).

## English

Run these commands from `software/entity`. The project builds the `sentient-entity` Python distribution with the `entity` module and command.

```sh
make build
make release-check
```

The `dist/` directory contains the wheel, source archive and SHA-256 manifest. Verification checks package resources, licenses, third-party notices and the operator entry point. To test installation in disposable virtual environments, run `uv run --no-project python scripts/check_package.py smoke --bundle .`.

To install from the checkout, run `./install.sh` on macOS or Linux, or `.\install.ps1` on Windows. To install a particular wheel, set `ENTITY_INSTALL_SOURCE` to its full local path before running the installer. The version option selects a previously built wheel from `dist/`. Configure the OpenAI key with `entity models key openai`. For Raspberry Pi updates, follow the [operations guide](guides/operaciones.md#english).
