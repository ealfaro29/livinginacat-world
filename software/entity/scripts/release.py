"""Build, version, or check the local Entity distribution."""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory

VERSION_PATTERN = (
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:(a|b|rc)(0|[1-9][0-9]*))?"
)


def version_key(version: str) -> tuple[int, ...]:
    """Our public version policy: X.Y.Z, optionally followed by aN/bN/rcN."""
    match = re.fullmatch(VERSION_PATTERN, version)
    if match is None:
        raise ReleaseError(f"Invalid version: {version}; use X.Y.Z or X.Y.ZrcN")
    major, minor, patch, stage, number = match.groups()
    return (
        int(major),
        int(minor),
        int(patch),
        {"a": 0, "b": 1, "rc": 2, None: 3}[stage],
        int(number or 0),
    )


class ReleaseError(Exception):
    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


def read_version() -> str:
    with Path("pyproject.toml").open("rb") as source:
        version = tomllib.load(source).get("project", {}).get("version")
    if not isinstance(version, str):
        raise ReleaseError("Couldn't read version from pyproject.toml")
    version_key(version)
    return version


def artifact_paths(version: str) -> tuple[Path, Path]:
    return (
        Path(f"dist/sentient_entity-{version}-py3-none-any.whl"),
        Path(f"dist/sentient_entity-{version}.tar.gz"),
    )


class Release:
    def __init__(self):
        self.verbose = os.environ.get("VERBOSE") == "1"
        self.json_output = os.environ.get("JSON") == "1"
        self.color = (
            sys.stdout.isatty()
            and "NO_COLOR" not in os.environ
            and os.environ.get("TERM") != "dumb"
        )
        self.started = time.monotonic()

    def style(self, text: str, code: int) -> str:
        return f"\033[{code}m{text}\033[0m" if self.color else text

    def stage(self, text: str) -> None:
        self.started = time.monotonic()
        print(f"\n  {self.style(text, 36)}", flush=True)

    def done(self, text: str) -> None:
        elapsed = int(time.monotonic() - self.started)
        print(f"        {self.style('OK', 32)} {text} ({elapsed}s)", flush=True)

    def run(
        self,
        *command: str,
        capture: bool = False,
        check: bool = True,
        stream: bool = False,
    ):
        """Pass argument lists directly; show successful logs only with VERBOSE=1."""
        if self.verbose:
            print(
                f"        $ {' '.join(command)}",
                flush=True,
                file=sys.stderr if self.json_output else sys.stdout,
            )
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE
            if capture or (not stream and not self.verbose)
            else None,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if check and result.returncode:
            if result.stdout:
                print(result.stdout, end="", file=sys.stderr)
            raise ReleaseError(
                f"Failed (exit {result.returncode}): {' '.join(command)}",
                result.returncode,
            )
        return result

    def bump(self) -> None:
        current = read_version()
        new = os.environ.get("VERSION")
        if not new:
            prefix, separator, last = current.rpartition(".")
            if not re.fullmatch(r"[0-9]+", last):
                raise ReleaseError(
                    f"Can't auto-bump '{current}'; use make bump VERSION=X.Y.Z"
                )
            new = f"{prefix}{separator}{int(last) + 1}"
        if version_key(new) <= version_key(current):
            raise ReleaseError(f"Version must increase: {current} -> {new}")
        self.stage(f"Version {current} -> {new}")
        path = Path("pyproject.toml")
        with path.open(encoding="utf-8", newline="") as source:
            text = source.read()
        # Edit only [project].version, retaining comments and line endings.
        project = re.search(
            r"(?ms)^\[project\][^\S\r\n]*(?:#[^\r\n]*)?\r?\n(.*?)(?=^\[|\Z)", text
        )
        version = (
            re.search(
                r"""(?m)^[ \t]*version[ \t]*=[ \t]*(["'])([^"'\r\n]*)\1""", project[1]
            )
            if project
            else None
        )
        if version is None or version[2] != current:
            raise ReleaseError("Couldn't update [project].version in pyproject.toml")
        start = project.start(1) + version.start(2)
        end = project.start(1) + version.end(2)
        updated = text[:start] + new + text[end:]
        expected = tomllib.loads(text)
        expected["project"]["version"] = new
        # A regex can also match examples inside TOML multiline strings. Validate
        # the semantic change before writing or running any release commands.
        if tomllib.loads(updated) != expected:
            raise ReleaseError("Couldn't update [project].version in pyproject.toml")
        self.run("uv", "lock", "--check")
        lock = Path("uv.lock")
        original_project, original_lock = path.read_bytes(), lock.read_bytes()
        expected_lock = tomllib.loads(original_lock.decode("utf-8"))
        packages = [
            package
            for package in expected_lock.get("package", [])
            if package.get("name") == expected["project"]["name"]
            and package.get("source") in ({"editable": "."}, {"virtual": "."})
        ]
        if len(packages) != 1 or packages[0].get("version") != current:
            raise ReleaseError("Lockfile must contain this project's current version")
        packages[0]["version"] = new
        try:
            with path.open("w", encoding="utf-8", newline="") as target:
                target.write(updated)
            self.run("uv", "lock")
            if tomllib.loads(lock.read_text(encoding="utf-8")) != expected_lock:
                raise ReleaseError(
                    "Version bump changed dependencies or lockfile metadata; "
                    "retry with CI's uv version (see RELEASING.md), or update "
                    "and commit the lockfile separately before releasing"
                )
        except (ReleaseError, OSError, ValueError, KeyboardInterrupt):
            path.write_bytes(original_project)
            lock.write_bytes(original_lock)
            raise
        self.done("Updated pyproject.toml and uv.lock")

    def build(self) -> None:
        current = read_version()
        artifacts = artifact_paths(current)
        self.stage(f"Build packages - {current}")
        # Record the checksums of the new build before replacing a working pair.
        with TemporaryDirectory(prefix=".entity-build-", dir=".") as workspace:
            bundle = Path(workspace)
            self.run("uv", "build", "--no-sources", "--out-dir", str(bundle / "dist"))
            for path in artifacts:
                if not (bundle / path).is_file():
                    raise ReleaseError(f"Expected artifact missing: {path.as_posix()}")
            self.run(
                sys.executable,
                "scripts/check_package.py",
                "record",
                "--bundle",
                workspace,
            )
            Path("dist").mkdir(exist_ok=True)
            for path in (*artifacts, Path("dist/entity-manifest.json")):
                (bundle / path).replace(path)
        for path in artifacts:
            size = path.stat().st_size
            label = (
                f"{size / 1048576:.1f} MiB"
                if size >= 1048576
                else f"{size / 1024:.1f} KiB"
            )
            print(f"        {path.as_posix()}  {self.style(label, 2)}")
        self.done("Built Entity wheel and source archive in dist/")

    def release_check(self) -> None:
        self.run("uv", "lock", "--check")
        manifest = json.loads(
            Path("dist/entity-manifest.json").read_text(encoding="utf-8")
        )
        if manifest["version"] != read_version():
            raise ReleaseError("Build the current version with make build first")
        self.run(sys.executable, "scripts/check_package.py", "check", "--bundle", ".")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "bump", "release-check"))
    args = parser.parse_args(argv)
    try:
        getattr(Release(), args.action.replace("-", "_"))()
    except (ReleaseError, OSError, ValueError) as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return exc.code if isinstance(exc, ReleaseError) else 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
