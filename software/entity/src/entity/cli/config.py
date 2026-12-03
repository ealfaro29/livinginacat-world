"""``entity config`` — inspect and edit ``~/.local/share/entity/active-profile/config.toml``.

``set`` / ``unset`` use tomlkit so user comments + ordering survive the
round-trip. For secrets like API keys, prefer ``entity config edit``
to keep them out of shell history.
"""

import os
import subprocess
from pathlib import Path
from typing import Annotated

import typer

from entity.cli._format import exit_error, ok
from entity.common import config as _config
from entity.port import desktop

config_app = typer.Typer(
    help="Show or edit the user config file.",
    context_settings={"help_option_names": ["-h", "--help"]},
    no_args_is_help=True,
    add_completion=False,
)


def _load_or_exit(path: Path | None = None) -> _config.Config:
    try:
        return _config.load(path)
    except (_config.ConfigError, OSError) as e:
        exit_error(str(e))


@config_app.command("path")
def _path() -> None:
    """Print the config file path (whether or not it exists)."""
    typer.echo(_config.config_path())


@config_app.command("show")
def _show() -> None:
    """Dump the effective (merged) config as TOML. API keys are masked."""
    cfg = _load_or_exit()
    typer.echo(
        f"# API key values are masked. Read the file directly to see them: "
        f"{_config.config_path()}"
    )
    typer.echo()
    typer.echo(_config.to_toml(cfg, operator_view=True), nl=False)


@config_app.command("get")
def _get(
    dotted: Annotated[
        str,
        typer.Argument(help="Section.key, e.g. engine.max_turns."),
    ],
) -> None:
    """Read one dotted key from the effective config."""
    cfg = _load_or_exit()
    try:
        val = _config.get(cfg, dotted)
    except _config.ConfigError as e:
        exit_error(str(e))
    if dotted.endswith("_api_key"):
        typer.echo("<redacted>" if val else "")
    elif isinstance(val, bool):
        typer.echo("true" if val else "false")
    else:
        typer.echo(val)


@config_app.command("set")
def _set(
    dotted: Annotated[
        str,
        typer.Argument(help="Section.field, e.g. engine.max_turns."),
    ],
    value: Annotated[
        str,
        typer.Argument(help="New value (parsed by type — int/float/bool/str)."),
    ],
) -> None:
    """Set one dotted key. Preserves comments. Note: secrets passed here
    land in shell history — use ``entity config edit`` for API keys."""
    if dotted.startswith("provider.") and dotted != "provider.openai_api_key":
        exit_error(
            "Entity usa OpenAI / Entity uses OpenAI. Run: entity models key openai."
        )
    if dotted in {"agent.model", "decision.model", "conductor.micro_model"} and value:
        from entity.common.model_ref import openai_model_ref

        try:
            openai_model_ref(value)
        except ValueError as exc:
            exit_error(str(exc))
    try:
        _config.set_dotted(dotted, value)
    except (_config.ConfigError, OSError) as e:
        exit_error(str(e))
    typer.echo(ok(f"{dotted} updated"))
    typer.echo("Restart `entity server` to apply.")


@config_app.command("unset")
def _unset(
    dotted: Annotated[
        str,
        typer.Argument(help="Section.field to revert to its built-in default."),
    ],
) -> None:
    """Remove one dotted key from the file so the built-in default applies."""
    try:
        removed = _config.unset_dotted(dotted)
    except (_config.ConfigError, OSError) as e:
        exit_error(str(e))
    if removed:
        typer.echo(ok(f"{dotted} reverted to default"))
        typer.echo("Restart `entity server` to apply.")
    else:
        typer.echo(f"  {dotted} was already at default (not present in file)")


@config_app.command("edit")
def _edit() -> None:
    """Open the config file in ``$EDITOR`` (creates an empty overrides file if
    missing). Editor commands may include arguments such as ``code --wait``."""
    try:
        path = _config.write_default()
    except (_config.ConfigError, OSError) as e:
        exit_error(str(e))
    editor = os.environ.get("EDITOR") or os.environ.get("VISUAL")
    try:
        desktop.edit_file(path, editor=editor)
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        exit_error(f"could not edit {path}: {e}")
    _load_or_exit(path)
    typer.echo(ok("config OK"))
    typer.echo("Restart `entity server` to apply.")


__all__ = ["config_app"]
