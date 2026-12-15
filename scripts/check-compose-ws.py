"""Docker smoke test: create an in-game save and reload after recreation."""

import argparse
import json
from pathlib import Path
from time import monotonic
from uuid import uuid4

from websockets.sync.client import connect

OPTIONS = {
    "mode": "play",
    "map": "valley",
    "seed": 17,
    "opponent": "spark",
    "difficulty": "normal",
}
NAME = "CI compose save"


def receive(socket, predicate):
    deadline = monotonic() + 8
    while monotonic() < deadline:
        message = json.loads(socket.recv(timeout=max(0.01, deadline - monotonic())))
        if predicate(message):
            return message
    raise AssertionError("Expected WebSocket message was not received")


def request(socket, kind, expected, accepted=lambda _: True, **data):
    identifier = uuid4().hex
    socket.send(json.dumps(dict(type=kind, id=identifier, **data)))
    ack = receive(socket, lambda msg: msg["type"] == "ack" and msg["id"] == identifier)
    assert ack["ok"], ack
    return receive(socket, lambda msg: msg["type"] == expected and accepted(msg))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("save", "load"))
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--url", default="ws://127.0.0.1:8080/api/ws")
    args = parser.parse_args()
    with connect(args.url, open_timeout=10, proxy=None) as socket:
        receive(socket, lambda msg: msg["type"] == "ready")
        if args.phase == "save":
            request(socket, "start", "state", options=OPTIONS)
            paused = request(socket, "pause", "state", lambda msg: msg["paused"], paused=True)
            ack_id = uuid4().hex
            socket.send(json.dumps(dict(type="save", id=ack_id, name=NAME)))
            ack = receive(socket, lambda msg: msg["type"] == "ack" and msg["id"] == ack_id)
            assert ack["ok"], ack
            listing = request(socket, "list", "saves")
            slot = next(item["slot"] for item in listing["saves"] if item["name"] == NAME)
            args.snapshot.write_text(json.dumps(dict(slot=slot, tick=paused["tick"])))
        else:
            snapshot = json.loads(args.snapshot.read_text())
            listing = request(socket, "list", "saves")
            assert any(
                row["slot"] == snapshot["slot"] and row["name"] == NAME for row in listing["saves"]
            ), listing
            state = request(socket, "load", "state", slot=snapshot["slot"])
            assert state["paused"] and state["tick"] == snapshot["tick"], state
            assert all(state["options"][k] == v for k, v in OPTIONS.items()), state
    print(f"WebSocket {args.phase}: OK")


if __name__ == "__main__":
    main()
