"""Software releases work without a POSIX shell and stop on failed steps."""

import json
import subprocess
import tomllib
from pathlib import Path

import pytest

from scripts import release

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def project(tmp_path, monkeypatch):
    project = tmp_path / "release checkout"
    project.mkdir()
    monkeypatch.chdir(project)
    for name in (
        "VERSION",
        "VERBOSE",
        "RUN_ID",
        "JSON",
        "RELEASE_FLOW",
        "UV_PUBLISH_TOKEN",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_COLOR", "1")
    (project / "pyproject.toml").write_text(
        '[project]\nname = "sentient-entity"\nversion = "0.8.4"\nrequires-python = ">=3.12"\n',
        encoding="utf-8",
    )
    (project / "uv.lock").write_text(
        'version = 1\nrequires-python = ">=3.12"\n'
        '[[package]]\nname = "sentient-entity"\nversion = "0.8.4"\n'
        'source = { virtual = "." }\n',
        encoding="utf-8",
    )
    (project / "Makefile").write_bytes((REPO_ROOT / "Makefile").read_bytes())
    (project / "scripts").mkdir()
    (project / "scripts" / "release.py").write_bytes(
        (REPO_ROOT / "scripts" / "release.py").read_bytes()
    )
    return project


@pytest.fixture
def commands(project, mocker):
    def run(command, **kwargs):
        output, code = "", 0
        if command == ("uv", "lock"):
            path = Path("uv.lock")
            text = path.read_text(encoding="utf-8")
            locked = tomllib.loads(text)["package"][0]["version"]
            path.write_text(
                text.replace(
                    f'version = "{locked}"', f'version = "{release.read_version()}"'
                ),
                encoding="utf-8",
            )
        elif command[:3] == ("uv", "build", "--no-sources"):
            assert command[3] == "--out-dir"
            destination = Path(command[4])
            destination.mkdir()
            for path in release.artifact_paths(release.read_version()):
                (destination / path.name).write_bytes(b"package")
        elif len(command) > 2 and command[2] == "record":
            manifest = Path(command[-1]) / "dist" / "entity-manifest.json"
            manifest.write_text(
                json.dumps({"version": release.read_version()}), encoding="utf-8"
            )
        return subprocess.CompletedProcess(command, code, output)

    return mocker.patch.object(release.subprocess, "run", side_effect=run)


def invoked(commands):
    return [call.args[0] for call in commands.call_args_list]


def test_bump_override_preserves_other_fields_comments_and_crlf(
    project, commands, monkeypatch, capsys
):
    text = (
        '# 中文\r\n[project]\r\nname = "sentient-entity"\r\n'
        "version = '0.8.4' # release\r\n\r\n[tool.example]\r\nversion = '9.9'\r\n"
    )
    path = project / "pyproject.toml"
    path.write_bytes(text.encode("utf-8"))
    monkeypatch.setenv("VERSION", "1.0.0rc1")

    assert release.main(["bump"]) == 0

    assert path.read_bytes() == text.replace("'0.8.4'", "'1.0.0rc1'").encode("utf-8")
    assert not any(args[0] == "git" for args in invoked(commands))
    assert "Updated pyproject.toml and uv.lock" in capsys.readouterr().out


def test_bump_rejects_version_match_inside_multiline_text(project, commands, capsys):
    path = project / "pyproject.toml"
    text = (
        '[project]\nname = "sentient-entity"\n'
        "description = '''\nversion = \"0.8.4\"\n'''\n"
        'version = "0.8.4"\n'
    )
    path.write_text(text, encoding="utf-8")
    before = path.read_bytes()

    assert release.main(["bump"]) == 1

    assert path.read_bytes() == before
    assert not any(args[0] == "uv" for args in invoked(commands))
    assert "Couldn't update [project].version" in capsys.readouterr().err


@pytest.mark.parametrize(
    "failure", ["preflight", "lock", "metadata", "dependencies", "invalid", "interrupt"]
)
def test_failed_bump_restores_files_without_staging(project, commands, failure):
    before = {
        name: (project / name).read_bytes() for name in ("pyproject.toml", "uv.lock")
    }
    original = commands.side_effect

    def fail(args, **kwargs):
        if args == ("uv", "lock", "--check") and failure == "preflight":
            return subprocess.CompletedProcess(
                args, 7, "Incompatible uv or stale lockfile"
            )
        if args == ("uv", "lock"):
            original(args, **kwargs)
            lock = Path("uv.lock")
            if failure == "metadata":
                lock.write_text(
                    lock.read_text(encoding="utf-8").replace(
                        "version = 1\n", "version = 1\nrevision = 999\n", 1
                    ),
                    encoding="utf-8",
                )
            if failure == "dependencies":
                lock.write_text(
                    lock.read_text(encoding="utf-8")
                    + '\ndependencies = [{ name = "unexpected" }]\n',
                    encoding="utf-8",
                )
            if failure == "lock":
                return subprocess.CompletedProcess(args, 7, "Failed to resolve")
            if failure == "interrupt":
                raise KeyboardInterrupt
            if failure == "invalid":
                Path("uv.lock").write_text("version = [broken", encoding="utf-8")
            return subprocess.CompletedProcess(args, 0, "")
        return original(args, **kwargs)

    commands.side_effect = fail
    assert release.main(["bump"]) != 0
    assert {name: (project / name).read_bytes() for name in before} == before
    assert not any(
        args[:2] in {("git", "add"), ("git", "commit")} for args in invoked(commands)
    )


def test_bump_rejects_missing_project_in_lockfile(project, commands, capsys):
    lock = project / "uv.lock"
    lock.write_text(
        lock.read_text(encoding="utf-8").replace('"sentient-entity"', '"other"'),
        encoding="utf-8",
    )
    before = (project / "pyproject.toml").read_bytes()
    assert release.main(["bump"]) == 1
    assert "current version" in capsys.readouterr().err
    assert (project / "pyproject.toml").read_bytes() == before
    assert ("uv", "lock") not in invoked(commands)


def test_build_checks_new_artifacts_before_replacing_the_current_pair(
    project, commands
):
    artifacts = release.artifact_paths("0.8.4")
    (project / "dist").mkdir()
    for path in artifacts:
        path.write_bytes(b"stale")
    older = project / "dist" / "sentient_entity-0.8.3.tar.gz"
    older.write_bytes(b"older")
    original = commands.side_effect

    def build(args, **kwargs):
        assert all(path.read_bytes() == b"stale" for path in artifacts)
        return original(args, **kwargs)

    commands.side_effect = build

    assert release.main(["build"]) == 0
    manifest = (project / "dist" / "entity-manifest.json").read_bytes()
    assert older.read_bytes() == b"older"
    assert all(path.read_bytes() == b"package" for path in artifacts)

    commands.reset_mock()
    commands.side_effect = original
    assert release.main(["release-check"]) == 0
    assert [call[2] for call in invoked(commands) if call[0] != "uv"] == ["check"]
    assert (project / "dist" / "entity-manifest.json").read_bytes() == manifest


def test_build_rejects_missing_artifact_and_preserves_existing_build(
    project, commands, capsys
):
    dist = project / "dist"
    dist.mkdir()
    wheel, _sdist = release.artifact_paths("0.8.4")
    wheel.write_bytes(b"existing build")
    commands.return_value = subprocess.CompletedProcess((), 0, "")
    commands.side_effect = None

    assert release.main(["build"]) == 1

    assert invoked(commands)[-1][:3] == ("uv", "build", "--no-sources")
    assert "Expected artifact missing" in capsys.readouterr().err
    assert wheel.read_bytes() == b"existing build"


@pytest.mark.parametrize(
    "version",
    ["0.8.4", "0.8.3", "0.8.4rc1", "01.0.0", "1.0", "1.0.0+local", "1.0.0.post1"],
)
def test_bump_rejects_non_increasing_or_unsupported_versions(
    project, commands, monkeypatch, version
):
    monkeypatch.setenv("VERSION", version)
    original = (project / "pyproject.toml").read_bytes()
    assert release.main(["bump"]) == 1
    assert (project / "pyproject.toml").read_bytes() == original
    assert not any(args[0] == "uv" for args in invoked(commands))


@pytest.mark.parametrize(
    "current,new",
    [("0.9.0rc1", "0.9.0rc2"), ("0.9.0rc2", "0.9.0"), ("0.9.0", "0.10.0a1")],
)
def test_bump_accepts_prerelease_progression_on_release_branch(
    project, commands, monkeypatch, current, new
):
    (project / "pyproject.toml").write_text(
        f'[project]\nname = "sentient-entity"\nversion = "{current}"\n',
        encoding="utf-8",
    )
    lock = project / "uv.lock"
    lock.write_text(
        lock.read_text(encoding="utf-8").replace('"0.8.4"', f'"{current}"'),
        encoding="utf-8",
    )
    monkeypatch.setenv("VERSION", new)
    original = commands.side_effect

    def branch(args, **kwargs):
        if args == ("git", "rev-parse", "--abbrev-ref", "HEAD"):
            return subprocess.CompletedProcess(args, 0, "release/candidate\n")
        return original(args, **kwargs)

    commands.side_effect = branch
    assert release.main(["bump"]) == 0
    assert release.read_version() == new
    assert not any(
        args[:2] in {("git", "push"), ("git", "tag")} for args in invoked(commands)
    )


@pytest.mark.parametrize(
    "action", ["publish", "release-start", "release-approve", "release"]
)
def test_upstream_publication_is_not_a_release_action(action, mocker):
    run = mocker.patch.object(subprocess, "run")
    with pytest.raises(SystemExit) as error:
        release.main([action])
    assert error.value.code == 2
    run.assert_not_called()
