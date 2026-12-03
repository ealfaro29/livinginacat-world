"""Entity command-line interface."""

import logging
from typing import Annotated

import typer

from entity import __version__ as _pkg_version
from entity.cli.assistive_touch import test_assistive_touch
from entity.cli.auto import auto
from entity.cli.clear import clear
from entity.cli.config import config_app
from entity.cli.debug import debug
from entity.cli.doctor import doctor
from entity.cli.flash import flash
from entity.cli.logs import logs
from entity.cli.macros import macros_app
from entity.cli.mcp_cmd import mcp
from entity.cli.models import models_app
from entity.cli.now import now
from entity.cli.playbooks import playbooks_app
from entity.cli.prompt import prompt_app
from entity.cli.reset import reset
from entity.cli.server import server
from entity.cli.setup import setup_app
from entity.cli.skills import skills_app
from entity.cli.status import status
from entity.cli.studio import studio
from entity.cli.testdrive import testdrive
from entity.cli.uninstall import uninstall
from entity.cli.update import update
from entity.common.proxy import normalize_proxy_env
from entity.entity.cli import preview

app = typer.Typer(
    help=f"Entity {_pkg_version} — let AI agents physically operate a phone.",
    context_settings={"help_option_names": ["-h", "--help"]},
    no_args_is_help=False,
    add_completion=False,
)

app.command()(doctor)
app.command()(server)
app.command()(now)
app.command()(auto)
app.command()(mcp)
app.command()(preview)
app.command()(status)
app.command()(studio)
app.command()(update)
app.command()(flash)
app.command()(testdrive)
app.command("test-assistive-touch")(test_assistive_touch)
app.command()(debug)
app.command()(logs)
app.command()(clear)
app.command()(reset)
app.command()(uninstall)

app.add_typer(
    setup_app,
    name="setup",
    help="One-time configuration: hardware, local models.",
)
app.add_typer(
    config_app,
    name="config",
    help="Show or edit the user config file.",
)
app.add_typer(
    models_app,
    name="models",
    help="List, inspect, and switch the active model.",
)
app.add_typer(
    skills_app,
    name="skills",
    help="Install, list, and remove skills from a git-repo source.",
)
app.add_typer(
    macros_app,
    name="macros",
    help="List, check, rehearse, and track gesture macros.",
)
app.add_typer(
    playbooks_app,
    name="playbooks",
    help="Author, validate, rehearse, and step app packs — routes, pages, macros.",
)
app.add_typer(
    prompt_app,
    name="prompt",
    help="Dump the SYSTEM prompt / full LLM request for inspection.",
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"{_pkg_version} (Entity)")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
def _root(
    ctx: typer.Context,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-v",
            callback=_version_callback,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = False,
) -> None:
    # VPN clients export `all_proxy=socks://…`, a scheme httpx rejects —
    # rewrite it, and pin loopback into NO_PROXY, before any command
    # builds an HTTP client.
    if ctx.invoked_subcommand in (None, "preview"):
        if ctx.invoked_subcommand is None:
            preview()
        return
    normalize_proxy_env()
    # Import-time defaults only keep recovery commands reachable. Never run
    # against them when the user's config is invalid (including bare startup).
    if ctx.invoked_subcommand not in {"config", "doctor", "update", "uninstall"}:
        from entity.cli._format import exit_error
        from entity.common import config

        try:
            config.load()
        except config.ConfigError as e:
            exit_error(f"{e}\nFix with `entity config edit`.")
    from entity.common import paths
    from entity.common.logger import setup_logging

    setup_logging("cli", file_dir=paths.LOG_DIR, file_level=logging.DEBUG, force=False)


__all__ = ["app"]
