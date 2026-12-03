"""Hardware-free operator preview and installed Entity entry point."""

import webbrowser
from pathlib import Path


def preview() -> None:
    """Abrir la vista previa local / Open the local panel preview."""
    source = Path(__file__).resolve().parents[1] / "static" / "entity" / "index.html"
    url = source.as_uri()
    print(f"Entity by Sentient · {url}")
    webbrowser.open(url)


def main() -> None:
    from entity.cli import app

    app(prog_name="entity")


if __name__ == "__main__":
    main()
