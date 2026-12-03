import runpy
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from entity.common import paths
from entity.core.server.app import build_server
from entity.core.server.planes import build_control_app
from entity.entity.safari import safari_url


@pytest.mark.parametrize(
    "prefix, suffix",
    [
        ("open ", ""),
        ("go to\n\n", ""),
        ("abrí la URL ", " en Safari"),
        ("open safari and go to ", ""),
        ("abre Safari y ve a ", ""),
        ("visit ", " in Safari"),
        ("navegá a ", ""),
    ],
)
def test_preserve_complete_url(prefix, suffix):
    url = "https://Example.com:8443/Ab%2fc?q=A%26b+X&y=2#Parte"
    assert safari_url(prefix + url + suffix) == url


@pytest.mark.parametrize(
    "instruction",
    [
        None,
        "no abras https://example.com",
        "open Safari",
        "open ftp://example.com",
        "open https://example.com and send a message",
        "open https://one.com https://two.com",
        "open https:///abc",
        "open http://example.com:123456/folder",
        "open https://me@example.com/",
        "go to https://example.com\\@else.test",
        "open https://example.com/\x1fmore",
    ],
)
def test_only_explicit_single_destination(instruction):
    assert safari_url(instruction) is None


def test_bare_domain_gets_https():
    assert safari_url("Open sentientdash.app") == "https://sentientdash.app"
    assert (
        safari_url("Por favor, abrí ejemplo.org/Página?x=1")
        == "https://ejemplo.org/Página?x=1"
    )
    assert safari_url("Open Shortcuts") is None


@pytest.mark.parametrize(
    "address",
    [
        "www.ejemplo.cr:8080/r?q=A%2FB#Sección",
        "café.example/a",
        "192.0.2.1/r",
        "[2001:db8::1]/r",
        "localhost:8080/app",
    ],
)
def test_safari_shortcut_and_task_accept_bare_web_hosts(address):
    assert safari_url("abrí " + address + " en Safari") == "https://" + address
    assert safari_url("visit //" + address) == "https://" + address


def test_phone_session_sees_only_the_running_shortcut_argument(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "HOME", tmp_path)
    monkeypatch.setenv("ENTITY_ON_DEMAND", "1")
    server = build_server()
    tasks = server.entity
    route = "/entity/api/phone/action"
    request = tasks.submit("Open http://example.com/a?b=c", "phone-safari-1")
    tasks.submit("Open https://private.example/next", "phone-safari-2")
    with TestClient(
        build_control_app(server.mcp), base_url="http://127.0.0.1"
    ) as client:

        def current():
            response = client.get(route)
            assert response.headers["Cache-Control"] == "private, no-store"
            return response.json()

        assert current() == {"action": None}
        assert tasks.claim_due()["id"] == request
        action = {
            "action": {
                "id": request,
                "kind": "safari",
                "url": "http://example.com/a?b=c",
            }
        }
        assert current() == action
        tasks.control(request, "pause")
        assert current() == {"action": None}
        tasks.control(request, "resume")
        assert current() == action
        tasks.control(request, "stop")
        assert current() == {"action": None}
        assert (
            client.post(route, headers={"Origin": "http://127.0.0.1"}).status_code
            == 405
        )
    target = runpy.run_path(
        str(Path(__file__).resolve().parents[2] / "remote/pi/origin.py")
    )["target"]
    assert target(route, "GET") == 8048
    assert target(route, "POST") is None
