# Test and deployment checks

Use the app-local virtual environment. Run `python -m pip install -r requirements-test.txt`, then `python -m unittest discover -s tests -v`. GitHub Actions runs the Python app matrix on 3.10 and 3.12.

| Check | Local result |
| --- | --- |
| Python 3.12.14 on Linux | 11 engine and integration tests passed |
| True LAN-interface transport | 4, 12, 24 and 36 concurrent WebSocket clients passed naming and reconnect against the Cloud IPv4 interface |
| Chromium smoke | Passed with a 1366×768 student viewport, keyboard map navigation, draft save and reload, voting, event preview, projector and archival |
| Scripted end-to-end | Two teams, global event retry, hearing and funding, redesign, standings, winner-only purge and restart passed |
| Shared repo checks | Wager Game 3 tests, Quiz 2, and the Wireless Scope C++ helper passed |
| Desktop and hardware | Physical Chromebook, school Wi-Fi, Windows firewall and Arduino hardware remain untested |

## Reproduce live tests

Start a dedicated synthetic server with an empty temporary database and a test password set through `WIND_HOST_PASSWORD`. Never run the scripts against an in-use room.

```sh
python main.py --port 18001 --data /tmp/wind-synthetic.sqlite3
python tests/live_load.py http://YOUR_LAN_IPV4:18001 --synthetic-room
```

For the Chromium smoke test, use Node.js with Playwright installed and point `CHROMIUM_PATH` at system Chromium if needed. Provide the same test password to the script. Use a fresh synthetic database or a completed room.

```sh
WIND_TEST_URL=http://localhost:18001 node tests/browser.cjs
```

The browser smoke covers one student. Transport load covers lobby and naming with four room sizes, with one reconnect per run. The API tests cover concurrent write rejection, midgame recovery and major state transitions. Load during later phases and reconnect in every phase have not been profiled.

## Classroom checklist

1. Launch on the laptop and note Wi-Fi IPv4, port and PIN. Confirm host and display pages open.
2. On a real Chromebook on school Wi-Fi, join with a synthetic nickname. Refresh and verify identity.
3. Practice with two devices. Verify a private team vote, a projector bulletin and a restart.
4. If connection fails, verify Windows private firewall permissions and school peer isolation with IT.
5. Delete the synthetic room and any test archives before class.
