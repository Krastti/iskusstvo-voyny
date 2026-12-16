"""Smoke-test separate host and guest listeners in an isolated LAN or Radmin setup."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
from ipaddress import IPv4Address
import json
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from websockets.sync.client import connect


class Client:
    token = None

    def __init__(self, socket):
        self.socket = socket

    def read(self, kind, condition=lambda _: True):
        limit = monotonic() + 15
        while monotonic() < limit:
            msg = json.loads(self.socket.recv(timeout=max(.01, limit - monotonic())))
            if msg["type"] == "lan-seat":
                self.token = msg["token"]
            if msg["type"] == kind and condition(msg):
                return msg
        raise AssertionError(f"Missing message: {kind}")

    def ask(self, kind, *, ok=True, **kwargs):
        uid = uuid4().hex
        self.socket.send(json.dumps(dict(id=uid, type=kind, **kwargs)))
        ack = self.read("ack", lambda m: m["id"] == uid)
        assert ack["ok"] is ok, (kind, ack["message"])


@contextmanager
def client(guest_ip, *, host=False):
    address = "127.0.0.1:8081" if host else f"{guest_ip}:8081"
    end = monotonic() + 15
    while True:
        try:
            sock = connect(
                "ws://" + address + "/api/ws", origin="http://" + address,
                open_timeout=5, close_timeout=2, proxy=None, max_size=8_000_000,
            )
            break
        except OSError:
            if monotonic() >= end:
                raise
            sleep(.25)
    with sock:
        player = Client(sock)
        assert player.read("ready")["lan"]["host"] is host
        yield player


def headquarters(frame, index):
    assert frame["lan"]["side"] == index
    assert frame["teams"][index] and frame["teams"][1 - index] is None
    assert frame["homes"][1 - index] == [-1, -1]
    assert all(o["side"] in (index, -1) for o in frame["entities"])
    return next(o["id"] for o in frame["entities"] if o["kind"] == "hq")


def main(guest_ip):
    with client(guest_ip, host=True) as host:
        host.ask("create", options=dict(map="frontier", seed=17, profiles=["bastion", "spark"]))
        invite = urlsplit(host.read("lobby")["link"])
        assert invite.netloc == f"{guest_ip}:8081" and host.token
        with client(guest_ip) as guest:
            guest.ask("peek", invite=parse_qs(invite.fragment)["join"][0])
            assert guest.read("lobby")["link"] is None
            guest.ask("join", name="Гость", slot=1)
            assert guest.token and guest.token != host.token
            host.ask("begin", ok=False)
            guest.ask("ready-up", ready=True)
            host.ask("begin")
            local, remote = host.read("state"), guest.read("state")
            assert local["match"] == remote["match"]
            hq, other = headquarters(local, 0), headquarters(remote, 1)
            assert local["fog"] != remote["fog"]
            guest.ask("pause", paused=True, ok=False)
            guest.ask("list", ok=False)
            guest.ask("command", command=dict(action="train", product="worker", ids=[hq]), ok=False)
            guest.ask("command", command=dict(action="train", product="worker", ids=[other]))
            host.ask("command", command=dict(action="train", product="worker", ids=[hq]))
            host.ask("speed", speed=8)
        offline = host.read("state", lambda m: m["lan"]["offline"] == [1])
        later = host.read("state", lambda m: m["tick"] > offline["tick"] and m["speed"] == 8)
        with client(guest_ip) as again:
            again.ask("resume", token=guest.token)
            returned = again.read("state")
            assert returned["match"] == local["match"] and returned["tick"] >= later["tick"]
            assert headquarters(returned, 1) == other
            again.ask("surrender")
            for player in (host, again):
                final = player.read("state", lambda m: m["result"])
                assert final["result"]["winner"] == 0
            host.ask("close")
            print("LAN OK: two private seats, orders, clock ×8, disconnect, resume, result, close")


def eight(guest_ip):
    """Report delivered ticks separately from browser rendering and AI load."""
    profiles = ["bastion", "spark", "kite", "forge", "cedar", "amber", "granite", "reactor"]
    with ExitStack() as stack:
        peers = [stack.enter_context(client(guest_ip, host=i == 0)) for i in range(8)]
        host = peers[0]
        options = dict(map="frontier", seed=17, layout="eight", profiles=profiles)
        host.ask("create", compact=True, options=options)
        invite = parse_qs(urlsplit(host.read("lobby")["link"]).fragment)["join"][0]
        for i, peer in enumerate(peers[1:], 1):
            peer.ask("peek", invite=invite)
            peer.ask("join", compact=True, slot=i, name=f"Гость {i}")
            peer.ask("ready-up", ready=True)
        host.ask("begin")
        for i, peer in enumerate(peers):
            state = peer.read("state")
            assert state["lan"]["side"] == i and state["teams"][i] and sum(map(bool, state["teams"])) == 1
            assert state["size"] == 196 and state["walls"]
        host.ask("speed", speed=8)

        def watch(i):
            peer = peers[i]
            first = peer.read("state", lambda m: m["speed"] == 8)
            start = monotonic()
            frames = 0
            while monotonic() - start < 5:
                last = peer.read("state")
                assert last["lan"]["side"] == i and "0" in last["fog"]
                frames += 1
            delivered = (last["tick"] - first["tick"]) / (monotonic() - start)
            return i, frames, round(delivered, 1), len(json.dumps(last))

        with ThreadPoolExecutor(max_workers=8) as pool:
            print("LAN ×8 (seat, frames, ticks/s, last JSON chars):", list(pool.map(watch, range(8))))
        host.ask("end")
        host.ask("close")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eight", action="store_true", help="Run the optional eight-client load check")
    parser.add_argument("--guest-ip", type=IPv4Address, default="127.0.0.2",
                        help="IPv4 configured for the disposable guest listener")
    args = parser.parse_args()
    (eight if args.eight else main)(args.guest_ip)
