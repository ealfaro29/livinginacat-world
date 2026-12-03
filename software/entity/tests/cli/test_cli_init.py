"""Tests for `entity.cli.__init__` — top-level Typer app wiring."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

import entity
from entity.cli import app

runner = CliRunner()


# ---------- root commands wired ----------


@pytest.mark.parametrize(
    "subcommand",
    [
        "doctor",
        "server",
        "now",
        "auto",
        "mcp",
        "testdrive",
        "test-assistive-touch",
        "status",
        "setup",
        "config",
        "models",
        "skills",
    ],
)
def test_top_level_help_lists_subcommand(subcommand: str) -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert subcommand in result.stdout


# ---------- --version ----------


@pytest.mark.parametrize("flag", ["--version", "-v"])
def test_version_flag_prints_pkg_version(flag: str) -> None:
    result = runner.invoke(app, [flag])

    assert result.exit_code == 0
    assert result.stdout.strip() == f"{entity.__version__} (Entity)"


def test_help_header_includes_pkg_version() -> None:
    """``entity --help`` should show the version in the description line —
    matches the uv / cargo / npm convention so users can sanity-check what
    they have installed."""
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert entity.__version__ in result.stdout


def test_no_subcommand_opens_preview(mocker) -> None:
    preview = mocker.patch("entity.cli.preview")
    assert runner.invoke(app, []).exit_code == 0
    preview.assert_called_once_with()


@pytest.mark.parametrize("args", [["server"], ["now"], ["auto"], ["mcp"]])
def test_invalid_config_blocks_startup_instead_of_using_defaults(
    entity_home, mocker, args
):
    (entity_home / "config.toml").write_text(
        "[server]\nportt = 9000\n", encoding="utf-8"
    )
    server = mocker.patch("entity.cli.server")
    result = runner.invoke(app, args)

    assert result.exit_code == 1
    assert "portt" in result.stderr
    assert "config edit" in result.stderr
    server.assert_not_called()


@pytest.mark.parametrize(
    "args", [["--help"], ["--version"], ["config", "path"], ["update"]]
)
def test_invalid_config_keeps_recovery_commands_available(entity_home, args):
    (entity_home / "config.toml").write_text(
        "[server]\nportt = 9000\n", encoding="utf-8"
    )
    assert runner.invoke(app, args).exit_code == 0
