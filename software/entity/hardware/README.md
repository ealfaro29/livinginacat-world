# PhysiClaw hardware

Everything you need to build the PhysiClaw rig: parts, assembly instructions,
3D-print packages and frame drawings. The models and documents are generated
from Python source.

## Build your own

Start with the guides and downloads below. Generating files locally is optional.

- **Assembly manual** — step-by-step instructions: [English](https://docs.physiclaw.ai/en/hardware/manual/) · [中文](https://docs.physiclaw.ai/zh/hardware/manual/)
- **Sourcing guide** — parts, suppliers and estimated costs: [English](https://docs.physiclaw.ai/en/hardware/sourcing-guide/) · [中文](https://docs.physiclaw.ai/zh/hardware/sourcing-guide/)
- **[Downloads](https://github.com/physiclaw/PhysiClaw/releases/latest)** — manuals, CAD models, custom parts and frame drawings.

## Generate files locally

Works on macOS, Windows and Linux. Install [uv](https://docs.astral.sh/uv/) and
GNU Make. PDF builds and release preparation also require Chrome or Chromium.
Run all commands from the repository root; Python alternatives are shown below.

Build CAD models, then the assembly manual (HTML/PDF) and sourcing guide (HTML):

```sh
make manual
```

`uv` installs Python and the locked dependencies automatically. The first run
builds all assemblies; subsequent runs reuse the CAD cache. Documents include
English and Chinese editions. Outputs default to `hardware/output/`, with the
manual in `manual/` and sourcing guide in `sourcing/`.

Individual targets (manual builds require illustrations from `make hw-build`):

| Task | Command |
| --- | --- |
| Build assembly models and drawings | `make hw-build` |
| Build the assembly manual (HTML + PDF) | `make hw-manual-pdf` |
| Build the sourcing guide (HTML) | `make hw-sourcing` |
| Build frame cut-and-drill sheets (HTML + PDF) | `make hw-drawing` |
| Package custom parts for 3D printing | `make hw-print` |
| Build one assembly step | `make hw-step ARGS=belt_20_clamp` |
| Include per-step parts lists | `make hw-build ARGS=--bom` |
| Use less memory | `make hw-build ARGS="--jobs 1"` |
| See all commands | `make hw-help` |

Without Make, run these commands in order, stopping if a command fails:

```sh
uv run --locked --group cad python -m hardware build
uv run --locked python -m hardware manual --pdf
uv run --locked python -m hardware sourcing
```

For Python CLI options, run `uv run --locked python -m hardware --help`.

## Directory layout

```text
hardware/
├── parts/                 Part models
│   ├── standard/          Off-the-shelf parts
│   └── custom/            Custom parts
├── assembly/
│   ├── procedures/        Assembly steps
│   └── annotation/        Generated manual highlights and callouts
├── documents/
│   ├── bom/bom.json       Shared purchasing list
│   ├── manual/            Assembly instructions and manual builder
│   ├── sourcing/          Suppliers and sourcing guide builder
│   ├── drawing/           Frame cut-and-drill drawings
│   └── assets/            Styles, scripts, icons and illustrations
├── port/                  Platform-specific helpers
├── __main__.py            Python command-line entry point
├── check.py               Source consistency checks
├── release.py             Release preparation and publishing
└── output/                Generated files (git-ignored)
```

## Make changes

Edit source files, then regenerate the outputs in `hardware/output/`. See the
[document source guide](documents/README.md) for specific files and commands.
After hardware pipeline changes, run:

```sh
make hw-check
uv run --locked --group cad pytest tests/hardware tests/test_architecture.py
```

## Prepare a release

For a release intended for publication, commit and push `main` before preparing.
Replace `X.Y` with the hardware version:

```sh
make hw-prepare HW_VERSION=X.Y   # Build and verify locally
make hw-verify HW_VERSION=X.Y    # Recheck the bundle
```

Both commands are local and upload nothing. Review the files in
`hardware/output/release/physiclaw-hardware-vX.Y/`. If sources change, inspect
and move the old bundle aside, then prepare again.

Entity uses the prepared and verified hardware bundle locally. Existing upstream
hardware releases remain available for reference through the attribution records.
For the current robot and software, see the [operator guides](../guides/operaciones.md).
