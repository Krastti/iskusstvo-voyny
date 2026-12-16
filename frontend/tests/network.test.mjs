import test from "node:test";
import assert from "node:assert/strict";
import { networkMenu, roomLink } from "../src/network.ts";

const link = ip => `http://${ip}:8081/#join=abcd1234567890_-ABCD5678`;

test("Lobby invitations work over private LAN and Radmin VPN", () => {
  for (const address of ["192.168.1.23", "10.1.1.1", "172.16.0.1", "172.31.0.2", "26.12.34.56", "127.0.0.2"])
    assert.equal(roomLink(" " + link(address) + "\n"), link(address));
  assert.match(networkMenu, /radmin\.bat/);
  assert.match(networkMenu, /docker compose -f compose\.radmin\.yaml up --build -d --wait/);
  assert.match(networkMenu, /href="http:\/\/127\.0\.0\.1:8081\/"/);
});

test("An invite cannot navigate to an arbitrary host, port or path", () => {
  for (const value of ["", "http://26.1.1.1:8081/", link("26.1.2.3").replace("8081", "8080"),
    link("26.1.2.3") + "&more", link("26.1.2.3").replace("http:", "file:"),
    ...["localhost", "127.0.0.1", "172.32.0.1", "26.1.256.1", "26.0.0.0", "0.0.0.0",
      "10.0.0.1@example.org", "10.0.0.01", "8.8.8.8"].map(link)])
    assert.equal(roomLink(value), null, value);
});
