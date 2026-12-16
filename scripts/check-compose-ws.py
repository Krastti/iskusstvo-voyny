"""Docker smoke test: create an in-game save and reload after recreation."""

import argparse
import hashlib
import json
from pathlib import Path
from time import monotonic
from uuid import uuid4

from websockets.sync.client import connect

OPTIONS = {
    "mode": "play",
    "map": "frontier",
    "layout": "teams",
    "profiles": ["bastion", "spark", "kite", "forge"],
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


def digest(state):
    assert state["size"] == 128 and state["alliances"] == [0, 1, 0, 1]
    # Loading a manual slot creates a new live match, otherwise the public
    # position including map, fog, active orders and teams must be identical.
    payload = {k: v for k, v in state.items() if k != "match"}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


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
            request(socket, "command", "state", command=dict(action="train", ids=[1], product="worker"))
            paused = request(socket, "pause", "state", lambda msg: msg["paused"], paused=True)
            ack_id = uuid4().hex
            socket.send(json.dumps(dict(type="save", id=ack_id, name=NAME)))
            ack = receive(socket, lambda msg: msg["type"] == "ack" and msg["id"] == ack_id)
            assert ack["ok"], ack
            listing = request(socket, "list", "saves")
            slot = next(item["slot"] for item in listing["saves"] if item["name"] == NAME)
            assert paused["tick"] > 0
            args.snapshot.write_text(
                json.dumps(dict(slot=slot, tick=paused["tick"], digest=digest(paused)))
            )
        else:
            snapshot = json.loads(args.snapshot.read_text())
            listing = request(socket, "list", "saves")
            assert any(
                row["slot"] == snapshot["slot"] and row["name"] == NAME for row in listing["saves"]
            ), listing
            state = request(socket, "load", "state", slot=snapshot["slot"])
            assert state["paused"] and state["tick"] == snapshot["tick"], state
            assert all(state["options"][k] == v for k, v in OPTIONS.items())
            assert digest(state) == snapshot["digest"]
            request(socket, "pause", "state", paused=False)
            receive(socket, lambda msg: msg["type"] == "state" and msg["tick"] > state["tick"])
    print(f"WebSocket {args.phase}: OK")


if __name__ == "__main__":
    main()
