"""Two independent Chromium players. Use only a fresh LAN_IP=127.0.0.2 test room."""
import argparse
import json
import os
from pathlib import Path
from time import monotonic

from playwright.sync_api import sync_playwright


class Player:
    def __init__(self, browser):
        self.context = browser.new_context(viewport={"width": 1366, "height": 768})
        self.page = self.context.new_page()
        self.page.set_default_timeout(35000)
        self.errors = []
        self.state = {}
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        self.page.on("websocket", lambda ws: ws.on("framereceived", self.frame))

    def frame(self, data):
        # Record only the ordinary private world on this client's own socket.
        msg = json.loads(data)
        if msg["type"] == "state":
            self.state = msg
        elif msg["type"] == "lobby":
            self.state = {}

    def wait(self, condition):
        until = monotonic() + 40
        while monotonic() < until:
            if self.state and condition(self.state):
                return
            assert not self.errors, self.errors
            self.page.wait_for_timeout(50)
        raise AssertionError(("No matching client state", self.state.get("tick"), self.errors))

    def click(self, selector):
        self.page.locator(selector).first.click()

    def photo(self, name):
        self.page.screenshot(path=str(args.out / (name + ".jpg")), type="jpeg", quality=90, timeout=50000)

    def verify_view(self, side, count):
        self.page.locator("#battle").wait_for()
        self.wait(lambda s: s["tick"] > 0 and s["lan"]["side"] == side)
        s = self.state
        assert s["size"] == (80 if count == 2 else 128 if count == 4 else 256)
        assert s["teams"][side] and sum(bool(t) for t in s["teams"]) == 1
        if side:
            assert "seed" not in s["options"] and "attempt" not in s
        assert "0" in s["fog"] and all(
            e["side"] < 0 or s["fog"][e["pos"][1] * s["size"] + e["pos"][0]] == "2"
            for e in s["entities"]
        )
        assert self.page.locator("#speed").is_disabled() == bool(side)
        assert self.page.locator("#pause").is_disabled() == bool(side)
        assert not self.errors, self.errors

    def train(self):
        own = self.state["lan"]["side"]
        before = self.state["teams"][own]["stats"]["produced"]
        self.click(".info-panel [data-ui=home]")
        self.click("[data-product=worker]")
        self.wait(lambda s: s["teams"][own]["stats"]["produced"] > before or any(
            e["side"] == own and e["kind"] == "hq" and e["queue"] for e in s["entities"]
        ))


def play(host, guest, layout, slot, count):
    host.page.get_by_role("button", name="Создать комнату").click()
    host.page.locator("#newForm [name=layout]").select_option(layout)
    host.page.locator("#newForm [name=seed]").fill("17")
    host.click("#newForm button.primary")
    link = host.page.locator("#lanLink").input_value()
    assert link.startswith("http://127.0.0.2:8081/#join=")
    if args.from_menu and layout == "duel":
        guest.page.goto("http://127.0.0.1:8080/")
        guest.click("[data-ui=network]")
        guest.page.locator("#networkInvite").fill(link)
        guest.click("#networkJoin button")
    else:
        guest.page.goto(link)
    guest.page.locator("#lanName").fill("Север")
    guest.click(f'[data-lan=join][data-index="{slot}"]')
    guest.page.locator("[data-lan=ready]").wait_for()
    assert host.page.locator("[data-lan=begin]").is_disabled()
    guest.click("[data-lan=ready]")
    guest.page.get_by_text("Ждём старта матча.").wait_for()
    assert guest.page.locator(".lan-seat").count() == count
    assert not guest.page.locator("#toast").is_visible()
    guest.photo(layout + "-lobby")
    host.click("[data-lan=begin]")
    host.verify_view(0, count)
    guest.verify_view(slot, count)
    assert host.state["match"] == guest.state["match"]
    assert host.state["lan"]["players"] == {"0": "Организатор", str(slot): "Север"}
    host.click("#pause")
    guest.wait(lambda s: s["paused"])
    host.wait(lambda s: s["paused"])
    assert host.state["tick"] == guest.state["tick"]
    if layout == "duel":
        assert host.state["fog"] != guest.state["fog"]
        assert guest.state["homes"][0] == [-1, -1]
        host.page.locator("#speed").select_option("2")
        guest.wait(lambda s: s["speed"] == 2)
        host.click("#pause")
        host.wait(lambda s: not s["paused"])
        guest.wait(lambda s: not s["paused"])
        host.train()
        guest.train()
        guest.photo("duel-guest")
        original = guest.state
        guest.state = {}
        guest.page.reload()
        guest.verify_view(slot, count)
        guest.wait(lambda s: s["tick"] > original["tick"])
        assert guest.state["match"] == original["match"]
        assert guest.state["homes"][slot] == original["homes"][slot]
        guest.click("[data-ui=gameMenu]")
        guest.click("[data-ui=surrender]")
        guest.click("[data-ui=surrenderYes]")
        host.page.get_by_role("heading", name="Победа", exact=True).wait_for()
        guest.page.get_by_role("heading", name="Поражение", exact=True).wait_for()
    else:
        assert host.state["alliances"] == guest.state["alliances"]
        if layout == "teams":
            assert host.state["fog"] == guest.state["fog"]
            assert host.state["homes"][slot] == guest.state["homes"][slot] != [-1, -1]
        guest.photo(layout + "-guest")
        if layout == "teams":
            guest.click("[data-ui=gameMenu]")
            guest.click("[data-ui=surrender]")
            guest.click("[data-ui=surrenderYes]")
            guest.wait(lambda m: slot in m["eliminated"])
            assert not guest.state["result"] and "0" in guest.state["fog"]
            assert not any(e["side"] == slot for e in guest.state["entities"])
            assert "чужому обзору" in guest.page.locator("#guide").inner_text()
            guest.state = {}
            guest.page.reload()
            guest.verify_view(slot, count)
            assert slot in guest.state["eliminated"] and not guest.state["result"]
            assert guest.state["homes"][1] == guest.state["homes"][3] == [-1, -1]
            guest.photo("teams-after-surrender")
        host.click("[data-ui=gameMenu]")
        host.click("[data-ui=lanFinish]")
        host.click("[data-ui=lanFinishYes]")
        guest.page.get_by_role("heading", name="Матч завершён", exact=True).wait_for()
        assert guest.state["result"] == {"winner": -1, "reason": "Матч завершён организатором"}
    host.click("[data-ui=lanClose]")
    host.page.get_by_role("button", name="Создать комнату").wait_for()
    guest.page.locator(".menu").wait_for()
    assert not host.errors and not guest.errors, (host.errors, guest.errors)
    print(layout, "OK:", count, "seats, host + guest", slot + 1, "and", count - 2, "bots")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--from-menu", action="store_true", help="Also test the solo menu on 127.0.0.1:8080")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"), args=[
            "--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader", "--no-proxy-server",
        ])
        host, guest = Player(browser), Player(browser)
        try:
            if args.from_menu:
                host.page.goto("http://127.0.0.1:8080/")
                host.page.get_by_role("button", name="Играть по сети").click()
                host.page.get_by_text("radmin.bat", exact=True).wait_for()
                host.page.get_by_text("docker compose -f compose.radmin.yaml up", exact=False).wait_for()
                host.page.locator("#networkInvite").fill("http://26.1.2.3:8081/")
                host.click("#networkJoin button")
                host.page.get_by_text("Вставьте полную ссылку", exact=False).wait_for()
                host.click("#dialog [data-ui=close]")
                host.photo("main-menu")
                host.click("[data-ui=network]")
                host.photo("network-menu")
                with host.context.expect_page() as opened:
                    host.page.get_by_role("link", name="Открыть запущенный сервер").click()
                host.page = opened.value
                host.page.on("pageerror", lambda exc: host.errors.append(str(exc)))
                host.page.on("websocket", lambda ws: ws.on("framereceived", host.frame))
                host.page.wait_for_url("http://127.0.0.1:8081/")
            else:
                host.page.goto("http://127.0.0.1:8081/")
            play(host, guest, "duel", 1, 2)
            play(host, guest, "teams", 2, 4)
            play(host, guest, "pairs", 7, 8)
        finally:
            print("Page errors:", host.errors, guest.errors)
            browser.close()
