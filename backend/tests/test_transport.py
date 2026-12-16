from itertools import count

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from app.simulation import Game
from app.storage import Store


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / "temporary.sqlite3"
    monkeypatch.setenv("SQLITE_PATH", str(path))
    return path


def read(ws, kind):
    for _ in range(32):
        message = ws.receive_json()
        if message["type"] == kind:
            return message
    pytest.fail("No answer of the requested type")


serial = count()


def request(ws, kind, expected="state", ok=True, uid=None, **data):
    uid = uid or f"item-{next(serial)}"
    ws.send_json(dict(id=uid, type=kind, **data))
    ack = read(ws, "ack")
    assert ack["id"] == uid and ack["ok"] is ok, ack
    return read(ws, expected) if ok else ack["message"]


def test_reopen_same_sqlite_and_disconnect_pause(database):
    with TestClient(app) as c, c.websocket_connect("/api/ws") as ws:
        read(ws, "ready")
        first = request(ws, "start", options=dict(seed=42, opponent="bastion"))
        assert first["teams"][1] is None
        active = request(ws, "command", uid="paid", command=dict(action="train", product="worker", ids=[1]))
        assert active["teams"][0]["ore"] == first["teams"][0]["ore"] - 20
        assert request(ws, "command", uid="paid", command={}, ok=False)
        request(ws, "speed", speed=2)
        paused = request(ws, "pause", paused=True)
        assert paused["paused"] and paused["speed"] == 2
        saves = request(ws, "save", "saves", name="Контроль")
        slot = next(s["slot"] for s in saves["saves"] if s["name"] == "Контроль")
        request(ws, "pause", paused=False)
        assert read(ws, "state")["tick"] > paused["tick"]
    with TestClient(app) as c, c.websocket_connect("/api/ws") as ws:
        read(ws, "ready")
        recovered = request(ws, "resume", match=first["match"])
        assert recovered["paused"] and recovered["tick"] > paused["tick"]
        assert recovered["match"] == first["match"]
        request(ws, "leave", "saves")
        loaded = request(ws, "load", slot=slot)
        assert loaded["match"] != paused["match"]
        assert {**loaded, "match": paused["match"]} == paused
        request(ws, "pause", paused=False)
        assert request(
            ws, "command", uid="paid", command=dict(action="train", product="worker", ids=[1]), ok=False
        )
        surrendered = request(ws, "surrender")
        assert surrendered["result"]["winner"] == 1
        listings = request(ws, "leave", "saves")
        assert any(row["result"] for row in listings["saves"])


def test_invalid_requests_and_observer_is_read_only(database):
    with TestClient(app) as c, c.websocket_connect("/api/ws") as ws:
        read(ws, "ready")
        ws.send_text("not-json")
        assert not read(ws, "ack")["ok"]
        assert request(ws, "start", options={"mode": "other"}, ok=False)
        initial = request(ws, "start", options={"mode": "watch", "scenario": 1})
        assert initial["fog"] == "2" * 4096
        assert request(ws, "command", command={"action": "stop", "ids": [4]}, ok=False)
        assert request(ws, "surrender", ok=False)
        assert request(ws, "speed", speed=4)["speed"] == 4
        assert request(ws, "speed", speed=8)["speed"] == 8
        assert request(ws, "speed", speed=16, ok=False)
        assert request(ws, "speed", speed=True, ok=False)
        assert request(ws, "load", slot="does-not-exist", ok=False)
        assert request(ws, "pause", paused=True)["paused"]
        end = request(ws, "end")
        assert end["result"] == {"winner": -1, "reason": "Матч завершён организатором"}
        assert request(ws, "end", ok=False)
        restored = request(ws, "resume", match=end["match"])
        assert restored["tick"] == end["tick"] and restored["result"] == end["result"]


def test_no_cross_site_socket_and_no_second_controller(database):
    with TestClient(app) as c:
        with (
            pytest.raises(WebSocketDisconnect),
            c.websocket_connect("/api/ws", headers={"origin": "https://external.invalid"}),
        ):
            pass
        with c.websocket_connect("/api/ws") as one, c.websocket_connect("/api/ws") as two:
            request(one, "start", options={})
            assert request(two, "start", options={}, ok=False)
            request(one, "leave", "saves")
            assert request(two, "start", options={})["tick"] == 0


def test_no_manual_save_overwrite(database):
    db = Store(database)
    try:
        g = Game()
        first = db.save(g, "match", "Одинаковое имя")
        g.step()
        next_slot = db.save(g, "match", "Одинаковое имя")
        auto = db.save(g, "match")
        g.step()
        assert db.save(g, "match") == auto
        assert len(db.list()) == 3
        assert [db.load(key)[1].tick for key in (first, next_slot, auto)] == [0, 1, 2]
    finally:
        db.close()


def test_long_pause_does_not_accumulate_elapsed_ticks(database, monkeypatch):
    """Simulate a long pause without making a test wait in real time."""
    import asyncio
    import app.main as module

    t = [1000.0]
    monkeypatch.setattr(module, "monotonic", lambda: t[0])
    app.state.store = Store(database)
    app.state.owner = None
    try:
        session = module.Session(None)
        session.handle({"type": "start", "options": {}})
        session.handle({"type": "pause", "paused": True})
        t[0] += 600
        session.handle({"type": "pause", "paused": False})
        assert asyncio.run(session.advance()) == pytest.approx(0.025)
        assert session.game.tick == 0
    finally:
        app.state.owner = None
        app.state.store.close()


@pytest.mark.parametrize(("speed", "seconds"), [(0.5, 240), (1, 120), (2, 60), (4, 30), (8, 15)])
def test_two_minute_clock_at_every_speed(database, monkeypatch, speed, seconds):
    import asyncio
    import app.main as module

    class Sink:
        async def send_json(self, message):
            self.state = message

    t = [1000.0]
    monkeypatch.setattr(module, "monotonic", lambda: t[0])
    app.state.store = Store(database)
    app.state.owner = None
    try:
        session = module.Session(Sink())
        session.handle({"type": "start", "options": {"map": "frontier"}})
        session.handle({"type": "speed", "speed": speed})
        async def drain():
            # A large artificial clock jump is split into bounded service turns.
            while True:
                previous = session.game.tick
                wait = await session.advance()
                assert 0 < session.game.tick - previous <= 8
                if wait:
                    break

        t[0] += seconds - 1
        asyncio.run(drain())
        assert session.game.truce
        t[0] += 1
        asyncio.run(drain())
        assert session.game.tick == session.socket.state["truceUntil"] == 1200
        assert not session.game.truce
    finally:
        app.state.owner = None
        app.state.store.close()


def test_large_observer_delta_is_opt_in_and_resets_on_load(database):
    with TestClient(app) as c, c.websocket_connect("/api/ws") as ws:
        read(ws, "ready")
        options = dict(layout="pairs", mode="watch", seed=42)
        first = request(ws, "start", compact=True, options=options)
        assert not first.get("delta") and first["sea"] and first["walls"]
        assert any(e["side"] < 0 for e in first["entities"])
        next_frame = request(ws, "pause", paused=True)
        assert next_frame["delta"] and not next_frame["sea"] and not next_frame["walls"]
        assert not next_frame["removed"] and all(e["side"] >= 0 for e in next_frame["entities"])
        resumed = request(ws, "resume", compact=True, match=first["match"])
        assert not resumed.get("delta") and first["sea"] == resumed["sea"]
        # The request flag never promotes the human player's redacted view.
        human = request(ws, "start", compact=True, options=dict(options, mode="play"))
        assert human["teams"][1] is None and not human.get("delta")
        assert not request(ws, "pause", paused=True).get("delta")


def test_unbounded_observer_frames_keep_only_recent_decisions():
    from app.model import public_world

    game = Game(dict(mode="watch"))
    for n in range(500):
        game.notice(1, f"Сторона · Utility AI · {n}")
    for n in range(30):
        game.notice(-1, f"Мир {n}")
    view = game.state()["events"]
    assert len(view) == 150
    assert view[0]["text"].endswith("380") and view[-1]["text"] == "Мир 29"
    assert all("serial" not in event for event in view)
    assert len(public_world(game, 0)["events"]) == 30
    assert len(Game.restore(game.dump()).events) == 530


def test_crossing_changes_force_new_spectator_base_frame(database):
    import app.main as module

    app.state.store = Store(database)
    app.state.owner = None
    try:
        session = module.Session(None)
        _, initial = session.begin({"type": "start", "compact": True,
                                    "options": {"layout": "pairs", "mode": "watch", "seed": 42}})
        game = session.game
        assert session.snapshot()["delta"]
        game.tick = game.next_weather - 1
        game.step()
        warning = session.snapshot()
        assert warning["worldEvent"]["phase"] == "warning" and warning["delta"]
        game.tick = game.next_weather - 1
        game.step()
        active = session.snapshot()
        assert not active.get("delta") and active["walls"] != initial["walls"]
        assert active["terrainRevision"] == 1
        assert session.snapshot()["delta"]
        game.tick = game.next_weather - 1
        game.step()
        restored = session.snapshot()
        assert not restored.get("delta") and restored["walls"] == initial["walls"]
        assert restored["terrainRevision"] == 2 and not restored["worldEvent"]
    finally:
        app.state.owner = None
        app.state.store.close()


def test_explicit_finish_is_not_a_surrender():
    g = Game(dict(mode="watch", seed=17, map="frontier"))
    for _ in range(31):
        g.step()
    g.paused = True
    g.end_by_host()
    assert g.result["winner"] == -1 and "организатором" in g.result["reason"]
    assert g.replay().dump() == g.dump()


def test_speed_switch_credits_prior_interval_only_once(database, monkeypatch):
    import app.main as module

    t = [20.]
    monkeypatch.setattr(module, "monotonic", lambda: t[0])
    app.state.store = Store(database)
    app.state.owner = None
    try:
        session = module.Session(None)
        session.handle({"type": "start", "options": {}})
        session.handle({"type": "speed", "speed": .5})
        t[0] += .125
        session.handle({"type": "speed", "speed": 8})
        assert session.accumulated == pytest.approx(.625)
        t[0] += .00625
        session.handle({"type": "pause", "paused": True})
        t[0] += 300
        session.handle({"type": "speed", "speed": 2})
        session.handle({"type": "pause", "paused": False})
        assert session.accumulated == pytest.approx(1.125)
    finally:
        app.state.owner = None
        app.state.store.close()
