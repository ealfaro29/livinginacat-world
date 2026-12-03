# Hardware instructions

Read [README.md](README.md) for setup and common commands. Run commands from the
repository root; paths below are relative to that root.

## Edit sources

- Fix source files, then regenerate outputs. Do not fix builds by editing files
  under `hardware/output/`.
- Preserve CLI commands, generated paths and release asset names when
  reorganizing sources.
- Under `hardware/documents/`, `manual/` contains assembly instructions,
  `sourcing/` contains suppliers and optional tools, and `drawing/` renders
  technical drawings. See the [document source guide](documents/README.md).
- All three documents use `hardware/documents/bom/bom.json` as the purchasing
  list. Do not copy its rows into chapters or replace it with CAD-generated
  per-step parts lists.
- `hardware/documents/MANUAL_VERSION` sets the manual cover date. It is separate
  from the numeric hardware release version and is updated at the user's discretion.

## Check pipeline changes

Run both commands after hardware pipeline changes. CAD tests must run without
being skipped:

```sh
make hw-check
uv run --locked --group cad pytest tests/hardware
```

These checks cover source consistency and software behavior. Geometry changes also
need engineering review for physical fit, tolerances and assembly safety.

## Prepare a release locally

Replace `X.Y` with the hardware version. Chrome or Chromium is required:

```sh
make hw-prepare HW_VERSION=X.Y
make hw-verify HW_VERSION=X.Y
```

Preparing a new bundle runs the hardware tests and consistency checks, then
generates every assembly step, document and print package in a private output
directory. Preparation uploads nothing. Reuse the validated CAD cache; do not
force a fresh CAD build for a release or package files from ordinary local builds.

An existing bundle can be reused only after verification against the current
commit and sources. If sources change, inspect and move the old bundle aside,
then prepare again. Do the same for damaged bundles. Do not edit manifests by hand.

## Distribution in this project

Use the verified bundle locally. Current Entity software packaging instructions
are in [RELEASING.md](../RELEASING.md).
