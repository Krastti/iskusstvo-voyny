"""Private LAN admission, per-seat queues and the shared authoritative clock."""
import asyncio
from itertools import count
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.lan import Room, Peer
from app.main import app


def user(room, *, host=False):
    peer = Peer(SimpleNamespace(headers={"x-rts-listener": "8081" if host else "8080"}))
    room.peers.add(peer)
    return peer


serial = count()


def ask(room, peer, kind, *, ok=True, **data):
    uid = str(next(serial))
    room.receive(peer, json.dumps(dict(id=uid, type=kind, **data)))
    assert peer.controls[-1]["type"] == "ack" and peer.controls[-1]["id"] == uid
    assert peer.controls[-1]["ok"] is ok, peer.controls[-1]["message"]


def lobby(layout="duel", n=2, slot=1):
    room = Room("127.0.0.2")
    host, guest = user(room, host=True), user(room)
    options = dict(map="frontier", seed=17, layout=layout,
                   profiles=["bastion", "spark", "kite", "forge", "cedar", "amber", "granite", "reactor"][:n])
    ask(room, host, "create", options=options)
    ask(room, guest, "peek", invite=room.invite)
    assert "seed" not in room.view(guest)["options"] and room.view(guest)["link"] is None
    ask(room, guest, "join", slot=slot, name="Гость")
    return room, host, guest


@pytest.mark.parametrize("ip", ["0.0.0.0", "127.0.0.1", "192.0.2.1", "172.32.0.1", "::", "localhost"])
def test_room_rejects_non_lan_bindings(ip):
    with pytest.raises(ValueError):
        Room(ip)


def test_separate_listeners_and_no_local_save_access(monkeypatch, tmp_path):
    monkeypatch.setenv("RTS_LAN_IP", "192.168.10.8")
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "solo.sqlite3"))
    with TestClient(app) as c:
        assert c.get("/api/health").json()["lan"]
        for host, port in [("127.0.0.1:8081", "8081"), ("192.168.10.8:8081", "8080")]:
            headers = dict(host=host, origin="http://" + host)
            with c.websocket_connect("/api/ws", headers={**headers, "x-rts-listener": port}) as ws:
                assert ws.receive_json()["lan"]["host"] == (port == "8081")
                for command in ["list", "load", "save", "start"]:
                    ws.send_json(dict(id=command, type=command))
                    assert not ws.receive_json()["ok"]
            for other in ({"x-rts-listener": "8080" if port == "8081" else "8081"},
                          {"x-rts-listener": port, "origin": "http://other.invalid"}, {}):
                with pytest.raises(WebSocketDisconnect), c.websocket_connect("/api/ws", headers={**headers, **other}):
                    pass
        assert not c.portal.call(app.state.store.list)
    assert not (tmp_path / "solo.sqlite3").exists()


def test_room_invite_is_not_a_seat_and_expired_links_stay_expired():
    room, host, guest = lobby()
    other = user(room)
    ask(room, other, "join", slot=1, name="Гость", ok=False)
    ask(room, other, "resume", token=room.invite, ok=False)
    ask(room, other, "recover", ok=False)
    ask(room, other, "peek", invite=room.invite)
    ask(room, other, "join", slot=0, name="Гость", ok=False)
    ask(room, other, "join", slot=1, name="Гость", ok=False)
    ask(room, host, "begin", ok=False)
    ask(room, guest, "ready-up", ready=True)
    old = room.seats[1].token
    room.detach(guest)
    ask(room, host, "begin", ok=False)
    ask(room, host, "remove", slot=1)
    ask(room, guest, "resume", token=old, ok=False)
    ask(room, other, "join", slot=1, name="Второй")
    assert old != room.seats[1].token and not room.seats[1].ready
    link = room.invite
    ask(room, host, "close")
    ask(room, guest, "peek", invite=link, ok=False)
    assert room.view(guest) == dict(type="lan-home", occupied=False)


def test_two_human_queues_private_reconnect_and_no_disconnect_pause():
    async def run():
        room, host, guest = lobby()
        ask(room, guest, "ready-up", ready=True)
        ask(room, guest, "begin", ok=False)
        ask(room, host, "begin")
        try:
            game = room.game
            ask(room, guest, "speed", speed=8, ok=False)
            ask(room, guest, "pause", paused=True, ok=False)
            ask(room, guest, "end", ok=False)
            ask(room, host, "speed", speed=8)
            ids = [next(u.id for u in game.own(i) if u.kind == "hq") for i in [0, 1]]
            for i, peer in enumerate((host, guest)):
                command = dict(action="train", product="worker", ids=[ids[i]])
                room.receive(peer, json.dumps(dict(id="same", type="command", command=command, side=1-i)))
            assert len(room.seats[0].pending) == len(room.seats[1].pending) == 1
            while not game.tick:
                await asyncio.sleep(.01)
            assert all(p.controls[-1]["ok"] and p.controls[-1]["id"] == "same" for p in (host, guest))
            assert all(game.objects[i].queue for i in ids)
            ask(room, host, "pause", paused=True)
            now = game.tick
            room.detach(guest)
            newcomer = user(room)
            ask(room, newcomer, "peek", invite=room.invite, ok=False)
            ask(room, newcomer, "resume", token=room.seats[0].token, ok=False)
            assert room.view(newcomer)["type"] == "lan-home"
            ask(room, host, "pause", paused=False)
            while game.tick <= now:
                await asyncio.sleep(.01)
            assert room.view(host)["lan"]["offline"] == [1]
            ask(room, guest, "resume", token=room.seats[1].token)
            after = room.view(guest)
            assert after["tick"] > now and after["teams"][0] is None
            assert after["homes"][0] == [-1, -1] and "attempt" not in after
            assert not game.issue(1, "same", command)[0]
            assert not game.issue(1, "other", dict(command, ids=[ids[0]]))[0]
            ask(room, guest, "surrender")
            assert room.view(host)["result"]["winner"] == 0
            assert room.view(guest)["teams"][0] is None and room.view(guest)["options"]["seed"] == 17
        finally:
            await room.shutdown()

    asyncio.run(asyncio.wait_for(run(), 15))


@pytest.mark.parametrize("layout,n,side", [("teams", 4, 2), ("ffa", 4, 3), ("pairs", 8, 7), ("eight", 8, 5)])
def test_mixed_roster_keeps_fog_on_resignation_and_rejoin(layout, n, side):
    async def run():
        room, host, guest = lobby(layout, n, side)
        ask(room, guest, "ready-up", ready=True)
        ask(room, host, "begin")
        try:
            game = room.game
            game.step()
            assert [i for i, team in enumerate(game.teams) if team.profile == "human"] == [0, side]
            assert game.options.layout == layout
            host_world, guest_world = room.view(host), room.view(guest)
            assert (host_world["fog"] == guest_world["fog"]) is (layout == "teams")
            assert all(i == side or team is None for i, team in enumerate(guest_world["teams"]))
            assert guest_world["teams"][side]["name"] == "Гость"
            ask(room, guest, "surrender")
            assert not game.result and side in game.eliminated and not game.own(side)
            returned = user(room)
            ask(room, returned, "resume", token=room.seats[side].token)
            assert room.view(guest)["type"] == "lan-home"
            ask(room, returned, "command", command={}, ok=False)
            view = room.view(returned)
            assert "0" in view["fog"] and view["teams"][0] is None
            assert "seed" not in view["options"]
            assert all(e["side"] < 0 or game.alliances[e["side"]] == game.alliances[side]
                       for e in view["entities"])
            ask(room, host, "end")
            assert room.view(returned)["result"]["winner"] == -1
        finally:
            await room.shutdown()

    asyncio.run(run())


def test_private_compact_frames_restore_terrain_on_change_and_reconnect():
    async def run():
        room, host, guest = lobby()
        ask(room, guest, "ready-up", ready=True)
        ask(room, host, "begin")
        try:
            guest.compact = True
            first = room.view(guest)
            assert first["walls"] and first["biomes"] and first["forest"]
            second = room.view(guest)
            assert "walls" not in second and "sea" not in second and "forest" not in second
            assert second["wildlife"] == first["wildlife"] and second["posts"] == first["posts"]
            assert second["lan"]["sameTerrain"] and second["fog"] == first["fog"]
            assert "entities" in second and "walls" in room.view(host)
            room.game.terrain_revision = getattr(room.game, "terrain_revision", 0) + 1
            assert room.view(guest)["walls"] == first["walls"]
            assert "walls" not in room.view(guest)
            room.detach(guest)
            ask(room, guest, "resume", token=room.seats[1].token, compact=True)
            assert room.view(guest)["walls"] == first["walls"]
        finally:
            await room.shutdown()

    asyncio.run(run())


def test_lan_rate_switch_and_pause_preserve_tick_fraction(monkeypatch):
    import app.lan as module

    t = [20.]
    monkeypatch.setattr(module, "monotonic", lambda: t[0])

    async def run():
        room, host, guest = lobby()
        ask(room, guest, "ready-up", ready=True)
        ask(room, host, "begin")
        try:
            ask(room, host, "speed", speed=.5)
            t[0] += .125
            ask(room, host, "speed", speed=8)
            assert room.debt == pytest.approx(.625)
            t[0] += .00625
            ask(room, host, "pause", paused=True)
            t[0] += 300
            ask(room, host, "speed", speed=2)
            ask(room, host, "pause", paused=False)
            assert room.debt == pytest.approx(1.125)
        finally:
            await room.shutdown()

    asyncio.run(run())


@pytest.mark.parametrize("layout,n,side", [("ffa", 4, 1), ("pairs", 8, 7)])
def test_resigning_cancels_own_lab_order_but_not_an_allys_control(layout, n, side):
    from app.market import landmarks, site, self_study

    async def run():
        room, host, guest = lobby(layout, n, side)
        ask(room, guest, "ready-up", ready=True)
        ask(room, host, "begin")
        try:
            game = room.game
            assert game.board.laboratory and len(game.board.posts) >= 2
            assert self_study(game, side) is (side == 7)  # manual Reactor
            owner = game.alliances[side]
            for p in landmarks(game.board):
                site(game, p).update(owner=owner, claim=owner, held=1)
            game.teams[side].lab_job = dict(product="warden", end=12000)
            private = room.view(host)
            assert all("owner" not in record and "claim" not in record and "held" not in record
                       for record in [*private["posts"], private["laboratory"]] if not record["visible"])
            ask(room, guest, "surrender")
            assert game.teams[side].lab_job is None
            expected = owner if layout == "pairs" else None
            for p in landmarks(game.board):
                assert site(game, p)["owner"] == site(game, p)["claim"] == expected
        finally:
            await room.shutdown()

    asyncio.run(run())


@pytest.mark.parametrize("ip,mode", [
    ("26.12.34.56", "lan"), ("26.12.34.56", "other"),
    ("26.0.0.0", "radmin"), ("26.255.255.255", "radmin"),
    ("26.1.2.3/8", "radmin"), ("0.0.0.0", "radmin"), ("8.8.8.8", "radmin"),
    ("127.0.0.2", "radmin"), ("192.168.10.8", "radmin"), ("::1", "radmin"),
])
def test_radmin_and_private_lan_are_disjoint(ip, mode):
    with pytest.raises(ValueError):
        Room(ip, mode=mode)


def test_radmin_explicit_address_and_invitation(monkeypatch):
    address = "26.12.34.56"
    monkeypatch.setenv("RTS_LAN_IP", address)
    monkeypatch.delenv("RTS_LAN_MODE", raising=False)
    with pytest.raises(ValueError), TestClient(app):
        pass
    monkeypatch.setenv("RTS_LAN_MODE", "radmin")
    with TestClient(app) as c:
        host = {"host": "127.0.0.1:8081", "origin": "http://127.0.0.1:8081", "x-rts-listener": "8081"}
        guest = {"host": address + ":8081", "origin": "http://" + address + ":8081", "x-rts-listener": "8080"}
        for delta in [{"host": "26.12.34.57:8081", "origin": "http://26.12.34.57:8081"},
                      {"origin": "http://26.12.34.57:8081"}, {"x-rts-listener": "8081"}]:
            with pytest.raises(WebSocketDisconnect), c.websocket_connect("/api/ws", headers={**guest, **delta}):
                pass
        with c.websocket_connect("/api/ws", headers=host) as owner:
            assert owner.receive_json()["lan"]["host"]
            owner.send_json(dict(id="1", type="create", options=dict(map="frontier", seed=17, profiles=["spark", "kite"])))
            reply = owner.receive_json()
            while reply["type"] != "lobby":
                assert reply.get("ok", True), reply
                reply = owner.receive_json()
            assert reply["link"] == f"http://{address}:8081/#join={app.state.room.invite}"
            with c.websocket_connect("/api/ws", headers=guest) as visitor:
                assert not visitor.receive_json()["lan"]["host"]
                visitor.send_json(dict(id="2", type="peek", invite=app.state.room.invite))
                assert visitor.receive_json()["ok"]
                assert visitor.receive_json()["link"] is None
