"""Run Entity's on-demand worker and MCP server for Alfonsito."""

import os
from typing import Annotated

import typer

from entity.cli.server import server
from entity.common.config import CONFIG


def mcp(
    port: Annotated[
        int, typer.Option("--port", min=1, max=65534, help="Puerto de Entity / Entity MCP port.")
    ] = CONFIG.server.port,
    host: Annotated[
        str, typer.Option("--host", help="Bind address.")
    ] = CONFIG.server.host,
    verbose: Annotated[
        bool,
        typer.Option("-v", "--verbose", help="Show detailed debug output."),
    ] = False,
    warm_start: Annotated[
        bool,
        typer.Option(
            "--warm-start",
            help="Auto-connect hardware from the saved calibration bundle "
            "and verify with a sanity tap, skipping `setup hardware`.",
        ),
    ] = False,
    hot_start: Annotated[
        bool,
        typer.Option(
            "-H",
            "--hot-start",
            help="Like --warm-start, but trust that the arm still sits where "
            "it parked — ready as soon as hardware reconnects. Use only "
            "when nothing moved since the last run.",
        ),
    ] = False,
    cam_index: Annotated[
        int | None,
        typer.Option(
            "--cam-index",
            help="Camera index override for --warm-start / --hot-start "
            "(default: value stored in the bundle).",
        ),
    ] = None,
    no_setup_hardware: Annotated[
        bool,
        typer.Option(
            "--no-setup-hardware",
            help="Don't auto-open the browser hardware-setup wizard on start.",
        ),
    ] = True,
) -> None:
    """Iniciar la cola y el panel de Entity / Start the Entity queue and panel."""
    os.environ["ENTITY_ON_DEMAND"] = "1"
    os.environ["ENTITY_DISABLE_UPDATE_CHECK"] = "1"
    typer.echo(f"Entity by Sentient · http://{host}:{port}/entity/")
    server(
        port=port,
        host=host,
        verbose=verbose,
        no_runtime=True,
        warm_start=warm_start,
        hot_start=hot_start,
        cam_index=cam_index,
        no_setup_hardware=no_setup_hardware,
    )
