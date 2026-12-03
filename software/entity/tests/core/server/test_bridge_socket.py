"""No hardware: exercise the phone entry point and the actual relay handshake."""

import importlib.util
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from wsproto import ConnectionType, WSConnection
from wsproto.events import AcceptConnection, CloseConnection, Request, TextMessage

from entity.core.bridge import BridgeState, CalibrationState, PageState
from entity.core.server.bridge import register_phone
from entity.core.server.planes import REMOTE_BRIDGE_SOCKET, PhoneApp

HOST = "127.0.0.1"
HEADERS = {"Origin": "http://testserver", "X-Entity-Bridge-Lease": "5"}
VIEWER = "a" * 24


def rig():
    app = PhoneApp()
    bridge, cal = BridgeState(), CalibrationState()
    page = PageState(bridge, cal)
    register_phone(app, bridge, cal, page)
    return app.build(), page


def test_phone_socket_accepts_only_loopback_origin_and_bounded_lease():
    app, _ = rig()
    lan = TestClient(app, client=("192.0.2.42", 5000))
    loop = TestClient(app, client=(HOST, 5000))
    assert loop.get("/bridge").is_success
    for client, headers in [
        (lan, HEADERS),
        (loop, {}),
        (loop, {**HEADERS, "Origin": "https://other.invalid"}),
    ]:
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(REMOTE_BRIDGE_SOCKET, headers=headers),
        ):
            pass


def test_disconnect_background_timeout_and_new_view_cannot_reuse_an_ack():
    app, page = rig()
    client = TestClient(app, client=(HOST, 5000))
    page.set_mode("calibrate", "dot", require_visible=True)
    with client.websocket_connect(REMOTE_BRIDGE_SOCKET, headers=HEADERS) as ws:
        ws.send_json({"viewer": VIEWER})
        frame = ws.receive_json()
        assert not page.displayed("calibrate", frame["phase_id"])
        ws.send_text(frame["view_challenge"])
        ws.receive_json()
        assert page.displayed("calibrate", frame["phase_id"], viewer=VIEWER)
    assert not page.displayed("calibrate", frame["phase_id"])
    with client.websocket_connect(REMOTE_BRIDGE_SOCKET, headers=HEADERS) as ws:
        ws.send_json({"viewer": "b" * 24})
        latest = ws.receive_json()
        ws.send_text(frame["view_challenge"])
        ws.receive_json()
        assert not page.displayed("calibrate", latest["phase_id"])

    with client.websocket_connect(REMOTE_BRIDGE_SOCKET, headers=HEADERS) as ws:
        ws.send_json({"viewer": "c" * 24})
        latest = ws.receive_json()
        ws.send_text(latest["view_challenge"])
        ws.receive_json()
        assert page.displayed("calibrate", latest["phase_id"])
        # Simulate iOS suspension without a clean close: no additional
        # painted-frame acknowledgements. The lease cannot keep it displayed.
        with pytest.raises(WebSocketDisconnect):
            ws.receive_text()
        assert not page.displayed("calibrate", latest["phase_id"])


def test_local_gateway_relays_a_real_upgrade_and_frames():
    app, page = rig()
    origin_file = Path(__file__).resolve().parents[3] / "remote/pi/origin.py"
    spec = importlib.util.spec_from_file_location("entity_test_origin", origin_file)
    origin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(origin)
    with socket.socket() as listener:
        listener.bind((HOST, 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(app, ws="wsproto", lifespan="off", log_level="error")
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [listener]}, daemon=True
        )
        thread.start()
        try:
            deadline = time.monotonic() + 3
            while (
                not server.started and thread.is_alive() and time.monotonic() < deadline
            ):
                time.sleep(0.01)
            assert server.started

            class TestRelay(origin.OperatorHandler):
                bridge_port = port

            with origin.ThreadingHTTPServer((HOST, 0), TestRelay) as relay:
                relay.relay_key = b"k" * 32
                relay_thread = threading.Thread(target=relay.serve_forever, daemon=True)
                relay_thread.start()
                try:
                    with socket.create_connection(
                        relay.server_address, timeout=3
                    ) as wire:
                        client = WSConnection(ConnectionType.CLIENT)

                        def send(event):
                            wire.sendall(client.send(event))

                        def receive(kind):
                            while True:
                                packet = wire.recv(4096)
                                assert packet, "relay closed before the requested event"
                                client.receive_data(packet)
                                for event in client.events():
                                    if isinstance(event, kind):
                                        return event

                        send(
                            Request(
                                host=f"{HOST}:{relay.server_port}",
                                target=REMOTE_BRIDGE_SOCKET,
                                extra_headers=[
                                    (b"x-entity-relay", relay.relay_key),
                                    (b"x-entity-bridge-lease", b"5"),
                                ],
                            )
                        )
                        receive(AcceptConnection)
                        send(TextMessage(data='{"viewer":"' + VIEWER + '"}'))
                        import json

                        state = json.loads(receive(TextMessage).data)
                        send(TextMessage(data=state["view_challenge"]))
                        receive(TextMessage)
                        assert page.displayed("bridge", viewer=VIEWER)
                        send(CloseConnection(code=1000))
                finally:
                    relay.shutdown()
                    relay_thread.join(timeout=3)
        finally:
            server.should_exit = True
            thread.join(timeout=4)
