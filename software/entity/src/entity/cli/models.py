"""OpenAI model selection and credentials for the active Entity profile.

``entity models key openai`` saves a key from a hidden prompt.
``entity models keys`` shows its presence and source offline.
``entity models discover openai`` refreshes the model catalog on request.
"""

from typing import Annotated

import typer

from entity.cli._format import exit_error, next_hint, ok, section, warn
from entity.common import config as _config

# Provider package imports happen inside command bodies — pulling
# `entity.provider` at module load drags httpx (~80ms) into every
# `entity --help` invocation.


SUPPORTED_PROVIDERS = ("openai",)


models_app = typer.Typer(
    help="Configurar OpenAI / Configure OpenAI for Entity.",
    context_settings={"help_option_names": ["-h", "--help"]},
    invoke_without_command=True,
    add_completion=False,
)


def _format_key_row(provider_id: str, *, indent: int = 2) -> str:
    """One-line key status for a provider, masked. Resolution lives in
    `provider.provider_key_status` — same source the runtime uses."""
    from entity.provider import provider_key_status

    pad = " " * indent
    masked, source = provider_key_status(provider_id)
    if masked is None:
        return f"{pad}{provider_id} api key: (unset)"
    return f"{pad}{provider_id} api key: {masked}  [{source}]"


@models_app.callback()
def _root(ctx: typer.Context) -> None:
    """Bare `entity models` shows status; subcommands handle the rest."""
    if ctx.invoked_subcommand is not None:
        return
    typer.echo(section("Active model"))
    try:
        ref, source = _config.model_ref_with_source()
    except RuntimeError:
        typer.echo(
            warn(
                "none — run `entity models key openai`, "
                "then `entity models use openai/gpt-5-mini`"
            )
        )
        typer.echo()
        typer.echo(next_hint("entity models list"))
        return
    try:
        from entity.common.model_ref import openai_model_ref

        provider_id, model_id = openai_model_ref(ref)
    except ValueError as e:
        typer.echo(warn(f"{ref} (from {source}) — invalid ref: {e}"))
        return
    typer.echo(ok(f"{ref}  (from {source})"))
    typer.echo(f"  {provider_id}/{model_id}")
    typer.echo(_format_key_row(provider_id, indent=2))


@models_app.command("list")
def _list(
    provider: Annotated[
        str | None,
        typer.Argument(
            help="Proveedor de Entity / Entity provider: openai.",
        ),
    ] = None,
) -> None:
    """List discovered models per provider.

    Reads each provider's discovery cache. If a provider has never been
    discovered, prints a hint to run `entity models discover`.
    """
    from entity.provider import discovery

    known_all = SUPPORTED_PROVIDERS
    if provider is not None and provider not in known_all:
        typer.echo(
            warn(f"unknown provider {provider!r} (known: {', '.join(known_all)})")
        )
        raise typer.Exit(code=1)

    targets = (provider,) if provider else known_all
    for pid in targets:
        typer.echo(section(pid))
        ids = sorted(discovery.model_ids(pid))
        if not ids:
            typer.echo(f"  (no discovery cache — run `entity models discover {pid}`)")
        else:
            for mid in ids:
                typer.echo(f"  {pid}/{mid}")
        typer.echo()


@models_app.command("use")
def _use(
    ref: Annotated[
        str,
        typer.Argument(
            help="Modelo de OpenAI / OpenAI model, e.g. openai/gpt-5-mini.",
        ),
    ],
) -> None:
    """Save an exact `provider/model` ref; the provider API validates the model."""
    from entity.common.model_ref import openai_model_ref

    if "/" not in ref:
        exit_error(
            f"{ref!r} is not a `provider/model` ref. "
            "Pass an exact ref like `openai/gpt-5.4` "
            "(run `entity models list` to see candidates)."
        )

    try:
        provider_id, model_id = openai_model_ref(ref)
    except ValueError as e:
        exit_error(str(e))

    try:
        _config.set_dotted("agent.model", ref)
    except (_config.ConfigError, OSError) as e:
        exit_error(str(e))
    typer.echo(ok(f"agent.model = {ref}"))
    typer.echo(f"  {provider_id}/{model_id}")
    typer.echo("Restart `entity server` to apply.")


models_app.command("set", hidden=True)(_use)


@models_app.command("key")
def _key(
    provider: Annotated[
        str,
        typer.Argument(help="Proveedor de Entity / Entity provider: openai."),
    ],
    value: Annotated[
        str | None,
        typer.Argument(
            help="Key value. Omit for an interactive hidden prompt "
            "(keeps the secret out of shell history).",
        ),
    ] = None,
) -> None:
    """Guardar una clave de OpenAI / Save an OpenAI key in the active profile."""
    known_all = SUPPORTED_PROVIDERS
    if provider not in known_all:
        exit_error(f"unknown provider {provider!r} (known: {', '.join(known_all)})")
    if value is None:
        value = typer.prompt(
            "Clave privada de OpenAI / OpenAI API key", hide_input=True
        )
    if not value.strip():
        exit_error("La clave está vacía / The API key is empty.")
    path = f"provider.{provider}_api_key"
    try:
        _config.set_dotted(path, value)
    except (_config.ConfigError, OSError) as e:
        exit_error(str(e))
    typer.echo(ok("Clave de OpenAI guardada / OpenAI API key saved"))
    typer.echo(next_hint("entity models keys"))


def _fetch_live_models(provider: str) -> list[dict]:
    """Fetch the live catalog and close its client. Fetch errors propagate;
    ordinary cleanup errors warn without replacing the discovery outcome."""
    import asyncio

    from entity.provider import make_chat_catalog

    async def _run():
        p = make_chat_catalog(provider)
        try:
            return await p.list_models()
        finally:
            try:
                await p.aclose()
            except Exception as e:
                typer.echo(
                    warn(f"couldn't close provider client — {type(e).__name__}: {e}"),
                    err=True,
                )

    return asyncio.run(_run())


def _print_live_models_table(
    provider: str,
    models: list[dict],
) -> None:
    """Save the live list to the provider's discovery cache and print it."""
    from entity.provider import discovery

    discovery.save(provider, models)

    typer.echo(section(f"{provider} — {len(models)} model(s) live"))
    for m in models:
        typer.echo(f"    {m.get('id', '')}")
    typer.echo()
    typer.echo(next_hint(f"entity models use {provider}/<id>           # pick one"))
    typer.echo(
        next_hint(
            f"entity models discover {provider}     # re-fetch later for new releases"
        )
    )


@models_app.command("keys")
def _keys() -> None:
    """List registered chat providers' API-key status (masked, with source —
    env var or config file). Uses the same credential declaration as provider
    construction so what's shown is what the server will use."""
    typer.echo(section("Claves de API / API keys"))
    for pid in SUPPORTED_PROVIDERS:
        typer.echo(_format_key_row(pid, indent=2))


@models_app.command("discover")
def _discover(
    provider: Annotated[
        str,
        typer.Argument(help="Proveedor de Entity / Entity provider: openai."),
    ],
) -> None:
    """Consultar los modelos disponibles / Fetch the available OpenAI models."""
    known_all = SUPPORTED_PROVIDERS
    if provider not in known_all:
        exit_error(f"unknown provider {provider!r} (known: {', '.join(known_all)})")

    try:
        models = _fetch_live_models(provider)
    except Exception as e:
        exit_error(f"discover failed — {type(e).__name__}: {e}")
    _print_live_models_table(provider, models)


__all__ = ["models_app"]
