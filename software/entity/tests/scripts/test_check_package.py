"""Release artifacts and retries must fail closed on missing or different bytes."""

import io
import json
import os
import socket
import subprocess
import sys
import tarfile
import urllib.error
import urllib.parse
import zipfile
from contextlib import nullcontext
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace

import pytest

from scripts import check_package
from tests.timing_helpers import PROCESS_TIMEOUT


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("GITHUB_SHA", "GITHUB_REF", "GITHUB_REF_TYPE"):
        monkeypatch.delenv(name, raising=False)
    project = b'[project]\nname = "sentient-entity"\nversion = "1.2.3"\n'
    (tmp_path / "pyproject.toml").write_bytes(project)
    bundle = tmp_path / "bundle"
    dist = bundle / "dist"
    dist.mkdir(parents=True)
    with zipfile.ZipFile(
        dist / "sentient_entity-1.2.3-py3-none-any.whl", "w"
    ) as archive:
        for resource in check_package.RESOURCES:
            archive.writestr("entity/" + resource, "resource")
        archive.writestr("sentient_entity-1.2.3.dist-info/licenses/LICENSE", "MIT")
        archive.writestr(
            "sentient_entity-1.2.3.dist-info/licenses/THIRD_PARTY_NOTICES.md",
            "Upstream MIT",
        )
        archive.writestr(
            "sentient_entity-1.2.3.dist-info/entry_points.txt",
            "[console_scripts]\nentity = entity.entity.cli:main\n",
        )
        archive.writestr(
            "sentient_entity-1.2.3.dist-info/METADATA",
            "Name: sentient-entity\nVersion: 1.2.3\n",
        )
    with tarfile.open(dist / "sentient_entity-1.2.3.tar.gz", "w:gz") as archive:
        member = tarfile.TarInfo("sentient_entity-1.2.3/pyproject.toml")
        member.size = len(project)
        archive.addfile(member, io.BytesIO(project))
    monkeypatch.setattr(
        check_package.subprocess, "check_output", lambda *a, **kw: "a" * 40
    )
    check_package.record(bundle)
    return bundle


def test_manifest_records_both_files_version_and_commit(bundle):
    manifest = check_package.verify_local(bundle)
    assert manifest["version"] == "1.2.3"
    assert manifest["commit"] == "a" * 40
    assert set(manifest["files"]) == check_package.filenames("1.2.3")


@pytest.mark.parametrize("change", ["commit", "version"])
def test_ci_rejects_bundle_from_another_commit_or_tag(bundle, monkeypatch, change):
    monkeypatch.setenv("GITHUB_SHA", "a" * 40 if change == "version" else "b" * 40)
    monkeypatch.setenv("GITHUB_REF_TYPE", "tag")
    monkeypatch.setenv(
        "GITHUB_REF", "refs/tags/v9.0.0" if change == "version" else "refs/tags/v1.2.3"
    )
    with pytest.raises(ValueError, match="does not match"):
        check_package.verify_local(bundle)


def test_ci_accepts_bundle_for_its_commit_and_tag(bundle, monkeypatch):
    monkeypatch.setenv("GITHUB_SHA", "a" * 40)
    monkeypatch.setenv("GITHUB_REF_TYPE", "tag")
    monkeypatch.setenv("GITHUB_REF", "refs/tags/v1.2.3")
    assert check_package.verify_local(bundle)["version"] == "1.2.3"


@pytest.mark.parametrize("change", ["corrupt", "missing", "extra", "manifest"])
def test_changed_bundle_is_rejected(bundle, change):
    path = bundle / "dist" / "sentient_entity-1.2.3.tar.gz"
    if change == "corrupt":
        path.write_bytes(b"different")
    elif change == "missing":
        path.unlink()
    elif change == "extra":
        (path.parent / "old.whl").write_bytes(b"stale")
    else:
        manifest = json.loads(
            (bundle / "dist" / "entity-manifest.json").read_text(encoding="utf-8")
        )
        manifest["files"]["../../unexpected"] = "0" * 64
        (bundle / "dist" / "entity-manifest.json").write_text(
            json.dumps(manifest), encoding="utf-8"
        )
    with pytest.raises(
        ValueError, match="checksum mismatch|do not match|must contain exactly"
    ):
        check_package.verify_local(bundle)


def test_record_rejects_missing_runtime_resources(bundle):
    wheel = bundle / "dist" / "sentient_entity-1.2.3-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("entity/__init__.py", "")
    with pytest.raises(ValueError, match="resources or license"):
        check_package.record(bundle)


@pytest.mark.parametrize("invalid_output", [False, True])
def test_package_smoke_uses_utf8_and_rejects_invalid_cli_output(
    bundle, monkeypatch, capsys, invalid_output
):
    monkeypatch.setenv("PYTHONUTF8", "0")
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    native_run = subprocess.run
    help_calls = []

    def run(command, **kwargs):
        if command[-1] == "--help":
            help_calls.append(command)
            script = (
                "import sys; sys.stdout.buffer.write(bytes([0x97]))"
                if invalid_output
                else "print('PhysiClaw \\u2014 caf\\u00e9')"
            )
            return native_run([sys.executable, "-c", script], **kwargs)
        output = "1.2.3\n" if command[-1] == "--version" else ""
        return subprocess.CompletedProcess(
            command, 0, stdout=output if kwargs.get("text") else output.encode()
        )

    monkeypatch.setattr(check_package.subprocess, "run", run)
    with pytest.raises(UnicodeDecodeError) if invalid_output else nullcontext():
        check_package.smoke(bundle)
    assert len(help_calls) == (1 if invalid_output else 2)
    if not invalid_output:
        assert capsys.readouterr().out.count("PhysiClaw — café") == 2


@pytest.mark.parametrize("output", ["install failed\nretry", b"install failed\nretry"])
def test_failed_package_command_keeps_readable_diagnostics(
    monkeypatch, mocker, capsys, output
):
    monkeypatch.setattr(sys, "argv", ["check_package.py", "smoke"])
    mocker.patch.object(
        check_package,
        "smoke",
        side_effect=subprocess.CalledProcessError(7, ["uv", "pip", "install"], output),
    )

    with pytest.raises(SystemExit, match="Package check failed"):
        check_package.main()
    assert capsys.readouterr().err == "install failed\nretry\n"


def test_installer_uses_built_wheel_and_runs_doctor_in_isolation(
    bundle, tmp_path, monkeypatch, mocker
):
    temporary = tmp_path / "installer with spaces"
    temporary.mkdir()
    monkeypatch.setattr(check_package.tempfile, "tempdir", str(temporary))
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
        monkeypatch.setenv(key, "must-not-leak")
    monkeypatch.setenv("ENTITY_DRY_RUN", "1")
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    monkeypatch.setenv("ENTITY_PYTHON", "not-the-test-interpreter")
    server = mocker.patch.object(check_package, "smoke_server")
    calls = []

    def run(command, *, cwd, env, check, timeout):
        assert check
        assert cwd.parent == temporary
        assert not {"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"} & env.keys()
        assert env["ENTITY_HOME"] == str(cwd / "home")
        assert env["ENTITY_VERSION"] == "1.2.3"
        assert env["ENTITY_DRY_RUN"] == "0"
        assert env["ENTITY_DISABLE_UPDATE_CHECK"] == "1"
        assert env["PYTHONIOENCODING"] == "utf-8"
        assert env["UV_TOOL_DIR"] == str(cwd / "tools")
        assert env["UV_TOOL_BIN_DIR"] == str(cwd / "bin")
        assert (
            env["ENTITY_PYTHON"] == f"{sys.version_info.major}.{sys.version_info.minor}"
        )
        assert env["PATH"].split(os.pathsep)[0] == str(cwd / "bin")
        wheel = bundle / "dist" / "sentient_entity-1.2.3-py3-none-any.whl"
        assert env["ENTITY_INSTALL_SOURCE"] == str(wheel)
        calls.append(command)

    monkeypatch.setattr(check_package.subprocess, "run", run)
    check_package.smoke_installer(bundle)
    repository = Path(__file__).resolve().parents[2]
    script = repository / ("install.ps1" if os.name == "nt" else "install.sh")
    assert calls[0][-1] == str(script)
    assert calls[-1][1:] == ["doctor"]
    assert Path(calls[-1][0]).is_relative_to(temporary)
    assert Path(calls[-1][0]).parent.name == "bin"
    server.assert_called_once()
    cli, root, env = server.call_args.args
    assert str(cli) == calls[-1][0]
    assert root.parent == temporary
    assert env["ENTITY_HOME"] == str(root / "home")


@pytest.mark.parametrize("failure", ["installer", "doctor"])
def test_installer_smoke_propagates_failures(bundle, mocker, failure):
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        if failure == "installer" or command[-1] == "doctor":
            raise subprocess.CalledProcessError(1, command)

    mocker.patch.object(check_package.subprocess, "run", side_effect=run)
    with pytest.raises(subprocess.CalledProcessError):
        check_package.smoke_installer(bundle)
    if failure == "installer":
        assert len(commands) == 1
    else:
        assert commands[-1][-1] == "doctor"


def test_installer_rejects_corrupt_wheel_before_running(bundle, mocker):
    (bundle / "dist" / "sentient_entity-1.2.3-py3-none-any.whl").write_bytes(b"corrupt")
    run = mocker.patch.object(check_package.subprocess, "run")
    with pytest.raises(ValueError, match="checksum mismatch"):
        check_package.smoke_installer(bundle)
    run.assert_not_called()


@pytest.mark.slow
@pytest.mark.parametrize(
    "damaged,phase",
    [
        (None, "installer"),
        *((name, "installer") for name in check_package.UPGRADE_FILES),
        ("log/sessions/upgrade-canary/events.jsonl", "reload"),
    ],
)
def test_upgrade_checks_real_state_and_rejects_data_loss(
    bundle, tmp_path, monkeypatch, damaged, phase
):
    native_run = subprocess.run
    older_wheel = tmp_path / "sentient_entity-1.2.2-py3-none-any.whl"
    older_wheel.touch()
    calls = []
    scripts = []

    def run(command, **kwargs):
        calls.append((command, kwargs["env"].copy()))
        home = Path(kwargs["env"]["ENTITY_HOME"])
        result = subprocess.CompletedProcess(command, 0)
        current_phase = None
        if len(command) == 4 and command[2] == "-c":
            # Execute state creation and validation against real application
            # APIs. Only the external package installation is substituted.
            scripts.append(command[3])
            result = native_run([sys.executable, *command[1:]], **kwargs)
            if command[3] == check_package.UPGRADE_CHECK and len(scripts) == 3:
                current_phase = "reload"
        elif command[0] in {"bash", "powershell"}:
            assert all((home / name).is_file() for name in check_package.UPGRADE_FILES)
            current_phase = "installer"
        if damaged and current_phase == phase:
            path = home / damaged
            # Still parseable: detect changed bytes even if reload succeeds.
            path.write_bytes(path.read_bytes() + b"\n")
        return result

    def server(cli, root, env):
        (root / "server-1.log").write_text("server stopped cleanly\n", encoding="utf-8")

    monkeypatch.setattr(check_package.subprocess, "run", run)
    monkeypatch.setattr(check_package, "smoke_server", server)
    logs = tmp_path / "retained logs"
    with (
        pytest.raises(ValueError, match="Upgrade changed user data")
        if damaged
        else nullcontext()
    ):
        check_package.smoke_installer(bundle, upgrade_from=older_wheel, log_dir=logs)
    command, env = calls[0]
    assert command[:5] == ["uv", "--no-config", "tool", "install", str(older_wheel)]
    assert "UV_CONSTRAINT" not in env
    assert calls[1][0][-1] == "1.2.2"  # Verify the recorded baseline before seeding.
    assert scripts == [
        check_package.UPGRADE_SEED,
        check_package.UPGRADE_CHECK,
        check_package.UPGRADE_CHECK,
    ]
    assert (logs / "server-1.log").read_text(
        encoding="utf-8"
    ) == "server stopped cleanly\n"


@pytest.mark.parametrize(
    "name", ["sentient_entity-1.2.3-py3-none-any.whl", "other-1.2.2-py3-none-any.whl"]
)
def test_upgrade_rejects_wrong_local_wheel(bundle, mocker, tmp_path, name):
    wrong = tmp_path / name
    wrong.touch()
    run = mocker.patch.object(check_package.subprocess, "run")
    with pytest.raises(ValueError, match="older Entity wheel"):
        check_package.smoke_installer(bundle, upgrade_from=wrong)
    run.assert_not_called()


def test_installer_preserves_logs_when_interrupt_check_fails(bundle, tmp_path, mocker):
    mocker.patch.object(check_package.subprocess, "run")
    logs = tmp_path / "logs"

    def fail(cli, root, env):
        (root / "server-1.log").write_text("interrupt failed", encoding="utf-8")
        raise RuntimeError("interrupt failed")

    mocker.patch.object(check_package, "smoke_server", side_effect=fail)
    with pytest.raises(RuntimeError, match="interrupt failed"):
        check_package.smoke_installer(bundle, log_dir=logs)
    assert (logs / "server-1.log").read_text(encoding="utf-8") == "interrupt failed"


@pytest.mark.parametrize(
    "mode,error",
    [
        ("ready", None),
        ("slow-page", None),
        ("exit", "exited before HTTP readiness"),
        ("hang", "did not become HTTP-ready"),
        ("bad-status", "Unexpected fresh-server status"),
        ("bad-json", "Expecting value"),
        ("http-error", "HTTP Error 503"),
        ("redirect", "Unexpected HTTP response"),
        ("bad-page", "did not serve the packaged /setup-hardware page"),
        ("bad-bridge", "did not serve the packaged /bridge page"),
        ("shutdown-error", "failed during interrupt"),
        ("stale-state", "state survived interrupt"),
        ("control-collision", None),
        ("bridge-collision", None),
        ("control-collision-exhausted", "after 3 port collisions"),
        ("bridge-collision-exhausted", "after 3 port collisions"),
        ("permission", "exited before HTTP readiness"),
    ],
)
def test_server_smoke_checks_http_and_always_stops(
    tmp_path, monkeypatch, capsys, mode, error
):
    script = tmp_path / "server-fixture.py"
    script.write_text(
        dedent("""\
            import http.server
            import json
            import os
            import signal
            import socketserver
            import sys
            import threading
            import time
            from pathlib import Path
            from unittest.mock import patch

            mode = os.environ["SMOKE_MODE"]
            if os.name == "nt":
                signal.signal(signal.SIGBREAK, signal.default_int_handler)
            print("fixture server starting", flush=True)
            print("café 校准", flush=True)
            print("café 校准", file=sys.stderr, flush=True)
            if mode == "exit":
                sys.exit(2)
            if mode == "hang":
                threading.Event().wait()
            port = int(sys.argv[sys.argv.index("--port") + 1])
            if mode == "permission":
                print(f"cannot listen on 0.0.0.0:{port + 1}: [Errno 10013] Access denied", flush=True)
                sys.exit(1)

            class Handler(http.server.BaseHTTPRequestHandler):
                def do_GET(self):
                    print(self.path, flush=True)
                    if mode == "slow-page" and self.path == "/setup-hardware":
                        time.sleep(1.2)  # mDNS fallback plus page rendering.
                    if mode == "redirect" and self.path == "/api/status":
                        self.send_response(302)
                        self.send_header("Location", "/redirect-status")
                        self.end_headers()
                        return
                    self.send_response(503 if mode == "http-error" else 200)
                    if self.path in ("/api/status", "/redirect-status"):
                        self.send_header("Content-Type", "application/json")
                        body = json.dumps({"ready": False, "arm": False, "camera": False})
                        if mode == "bad-status":
                            body = "{}"
                        if mode == "bad-json":
                            body = "not JSON"
                    else:
                        self.send_header("Content-Type", "text/html")
                        body = "<html>packaged page</html>"
                        if (mode == "bad-page" and self.path == "/setup-hardware") or (
                            mode == "bad-bridge" and self.path == "/bridge"
                        ):
                            body = "missing page"
                    self.end_headers()
                    self.wfile.write(body.encode())

            class Server(http.server.ThreadingHTTPServer):
                allow_reuse_address = False

                def server_bind(self):
                    # Loopback fixtures must not wait for reverse DNS.
                    socketserver.TCPServer.server_bind(self)
                    self.server_name, self.server_port = self.server_address

            def listen(host, number):
                try:
                    return Server((host, number), Handler)
                except OSError as error:
                    print(f"cannot listen on {host}:{number}: {error}", flush=True)
                    sys.exit(1)

            with patch("socket.getfqdn", side_effect=AssertionError("Unexpected DNS lookup")):
                control = listen("127.0.0.1", port)
                bridge = listen("0.0.0.0", port + 1)
                state = Path(os.environ["ENTITY_HOME"]) / "run" / "server.json"
                state.parent.mkdir(parents=True, exist_ok=True)
                state.write_text(json.dumps({"pid": os.getpid(), "host": "127.0.0.1", "port": port}), encoding="utf-8")
                threading.Thread(target=bridge.serve_forever, daemon=True).start()
                try:
                    control.serve_forever()
                except KeyboardInterrupt:
                    print("CONSOLE_INTERRUPT", flush=True)
                finally:
                    bridge.shutdown()
                    bridge.server_close()
                    control.server_close()
                    if mode != "stale-state":
                        state.unlink()
                if mode == "shutdown-error":
                    sys.exit(3)
            """),
        encoding="utf-8",
    )
    # Execute a real child and real HTTP requests; replace only its application.
    popen = subprocess.Popen
    children = []
    collisions = {}
    response = check_package._server_response

    def probe(opener, url, deadline):
        assert urllib.parse.urlsplit(url).port not in collisions
        return response(opener, url, deadline)

    monkeypatch.setattr(check_package, "_server_response", probe)

    def spawn(command, **kwargs):
        if command[0] == "taskkill":
            return popen(command, **kwargs)
        assert command[1:4] == ["server", "--host", "127.0.0.1"]
        assert command[-2:] == ["--no-runtime", "--no-setup-hardware"]
        if mode.endswith("collision-exhausted") or (
            mode in {"control-collision", "bridge-collision"} and not children
        ):
            control = mode.startswith("control-")
            host = "127.0.0.1" if control else "0.0.0.0"
            number = int(command[5]) + (not control)
            # Claim the port after selection, before the child binds. This
            # listener belongs to another process and must survive cleanup.
            # Match the child's address: Windows can bind loopback and wildcard
            # sockets to the same port without reporting a collision.
            collisions[number] = socket.create_server((host, number))
        child = popen([sys.executable, str(script), *command[1:]], **kwargs)
        children.append((child, int(command[5])))
        return child

    monkeypatch.setattr(check_package.subprocess, "Popen", spawn)
    # A runner's proxy settings must not intercept local readiness probes.
    for key in ("HTTP_PROXY", "http_proxy"):
        monkeypatch.setenv(key, "http://127.0.0.1:1")
    for key in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(key, "")
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in {"PATH", "SYSTEMROOT", "TEMP", "TMP"}
    }
    env["SMOKE_MODE"] = mode
    env["ENTITY_HOME"] = str(tmp_path / "home")
    # Redirected children must write UTF-8 even with an inherited legacy encoding.
    env["PYTHONIOENCODING"] = "cp1252"
    expectation = (
        pytest.raises(
            (RuntimeError, TimeoutError, ValueError, urllib.error.HTTPError),
            match=error,
        )
        if error
        else nullcontext()
    )
    try:
        with expectation:
            check_package.smoke_server(
                Path(sys.executable),
                tmp_path,
                env,
                timeout=0.2 if mode == "hang" else PROCESS_TIMEOUT,
            )
        expected_attempts = (
            3 if mode.endswith("collision-exhausted") else 2 if collisions else 1
        )
        assert len(children) == expected_attempts
        assert len({port for _, port in children}) == expected_attempts
        for attempt, (child, port) in enumerate(children, 1):
            assert child.poll() is not None
            log = (tmp_path / f"server-{attempt}.log").read_text(encoding="utf-8")
            if mode != "hang":
                assert log.count("café 校准") == 2
            for number in (port, port + 1):
                if number in collisions:
                    host = collisions[number].getsockname()[0]
                    assert child.returncode != 0
                    assert f"cannot listen on {host}:{number}:" in log
                with socket.socket() as connection:
                    connection.settimeout(0.2)
                    listening = connection.connect_ex(("127.0.0.1", number)) == 0
                    assert listening == (number in collisions)
    finally:
        for listener in collisions.values():
            listener.close()
    assert env["PYTHONIOENCODING"] == "cp1252"
    output = capsys.readouterr().out
    if mode != "hang":
        assert "fixture server starting" in output
    if mode in {"ready", "slow-page", "control-collision", "bridge-collision"}:
        assert "CONSOLE_INTERRUPT" in output
        assert "interrupt passed; state cleared and both listeners closed" in output
        assert all(
            path in output for path in ("/api/status", "/setup-hardware", "/bridge")
        )


@pytest.mark.parametrize(
    "message,expected",
    [
        ("cannot listen on 127.0.0.1:20000: [Errno 48] Address in use", 20000),
        ("cannot listen on 0.0.0.0:20001: [Errno 98] Address in use", 20001),
        ("cannot listen on 0.0.0.0:20001: [Errno 10048] Localized OS text", 20001),
        ("cannot listen on 0.0.0.0:20001: [WinError 10048] Localized OS text", 20001),
        ("port 20001 is already accepting connections on 127.0.0.1", 20001),
        ("cannot listen on 0.0.0.0:20001: [Errno 10013] Access denied", None),
        ("cannot listen on 0.0.0.0:20001: [Errno 13] Access denied", None),
        ("cannot listen on 0.0.0.0:30001: [Errno 10048] Address in use", None),
        ("unrelated failure: [Errno 10048]", None),
    ],
)
def test_bind_conflict_requires_a_known_collision_on_the_selected_pair(
    message, expected
):
    assert check_package._bind_conflict(message, 20000) == expected


def test_port_retry_keeps_the_original_startup_deadline(tmp_path, mocker):
    mocker.patch.object(check_package.time, "monotonic", side_effect=[0.0, 0.0, 1.0])
    select = mocker.patch.object(check_package, "_smoke_port", return_value=20000)
    attempt = mocker.patch.object(
        check_package, "_smoke_server_attempt", return_value=False
    )

    with pytest.raises(TimeoutError, match="did not become HTTP-ready"):
        check_package.smoke_server(Path("entity"), tmp_path, {}, timeout=0.5)

    select.assert_called_once()
    attempt.assert_called_once_with(
        Path("entity"), tmp_path, {}, port=20000, deadline=0.5, attempt=1
    )


def test_http_response_cannot_pass_after_the_deadline(mocker):
    opener = mocker.MagicMock()
    response = opener.open.return_value.__enter__.return_value
    response.status = 200
    response.geturl.return_value = "http://127.0.0.1:1234/api/status"
    mocker.patch.object(check_package.time, "monotonic", side_effect=[0.0, 2.0])

    with pytest.raises(TimeoutError, match="did not become HTTP-ready"):
        check_package._server_response(opener, response.geturl(), deadline=1.0)
    assert opener.open.call_args.kwargs["timeout"] == 1.0


@pytest.fixture
def listener_connection(mocker):
    sockets = mocker.patch.object(check_package.socket, "socket")
    connection = sockets.return_value.__enter__.return_value
    connection.connect_ex.return_value = 1
    return connection


def test_shutdown_checks_for_surviving_listeners_after_parent_exit(
    mocker, listener_connection
):
    process = mocker.Mock(returncode=0)
    process.poll.return_value = 0
    listener_connection.connect_ex.return_value = 0
    mocker.patch.object(check_package.time, "monotonic", side_effect=[0.0, 6.0])

    with pytest.raises(RuntimeError, match="listener 1234 survived shutdown"):
        check_package._stop_server(process, (1234, 1235))
    process.wait.assert_called_once_with(timeout=15)


def test_windows_shutdown_tolerates_an_already_exited_launcher(
    mocker, monkeypatch, listener_connection
):
    monkeypatch.setattr(check_package, "os", SimpleNamespace(name="nt"))
    process = mocker.Mock(pid=42, returncode=0)
    process.poll.side_effect = [None, 0]
    taskkill = mocker.patch.object(check_package.subprocess, "run")
    taskkill.return_value.returncode = 128

    check_package._stop_server(process, (1234, 1235))

    taskkill.return_value.check_returncode.assert_not_called()
    process.wait.assert_called_once_with(timeout=15)


@pytest.mark.parametrize("platform", ["posix", "nt"])
def test_shutdown_timeout_forces_cleanup_and_still_fails(
    mocker, monkeypatch, listener_connection, platform
):
    monkeypatch.setattr(check_package, "os", SimpleNamespace(name=platform))
    process = mocker.Mock(pid=42, returncode=0)
    process.poll.return_value = None
    process.wait.side_effect = [subprocess.TimeoutExpired("server", 15), 0]
    taskkill = mocker.patch.object(check_package.subprocess, "run")
    taskkill.return_value.returncode = 0

    with pytest.raises(subprocess.TimeoutExpired):
        check_package._stop_server(process, (1234, 1235))

    process.kill.assert_called_once_with()
    assert process.wait.call_count == 2
    if platform == "nt":
        assert taskkill.call_count == 2
        assert all(
            call.args[0][-2:] == ["/T", "/F"] for call in taskkill.call_args_list
        )


def test_builds_coexist_without_selecting_an_old_wheel(bundle):
    previous = "sentient_entity-1.2.2-py3-none-any.whl"
    (bundle / "dist" / previous).touch()
    check_package.record(bundle)
    assert previous not in check_package.verify_local(bundle)["files"]
