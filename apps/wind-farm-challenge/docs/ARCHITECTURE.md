# Architecture

FastAPI serves local HTML, CSS and JavaScript. `engine.py` validates map and event JSON and evaluates plans. `game.py` applies actions to the active room. `main.py` controls authentication, role snapshots, WebSocket updates and storage.

The normal sequence is lobby → naming → tutorial → round → review → checkpoint → round or final → complete. Reopen from review, checkpoint or final when more planning is needed. Progression is host-driven. A persisted server deadline or paused remaining duration drives the advisory clock.

SQLite stores one active room with copied map and event definitions, settings, rosters, credential hashes, drafts, proposal versions, ballots, official plans, hearings and ledgers. Separate tables hold custom scenarios, events and archived winning records. Writes use `BEGIN IMMEDIATE`; revision checks reject stale actions. An action ID makes a retried write idempotent within the current revision/receipt window. Dropped credentials require host recovery. Restarting retains student identity and active gameplay, with host sign-in required again.

`POST /api/login` and `POST /api/join` establish separate HTTP-only cookies. `GET /api/state/{role}` returns filtered state. `POST /api/action/{role}` accepts `action`, `data`, `revision` and `id`. Conflicts return 409 and the latest visible snapshot. `/ws/{role}` streams replacement snapshots and checks student credentials again before sending. Student snapshots expose aggregate votes and the student's own selection. Display snapshots omit player identities and private team data. Host APIs include catalog and filtered Hall of Fame access.

Review state and archives are confined to the host laptop database. Finalization writes winner records and removes temporary rosters and plans in one transaction. SQLite secure deletion is enabled for ordinary writes. SQLite files, filesystem copies, backup history and downloaded exports are outside any forensic deletion guarantee. Use a trusted LAN. HTTP gives no transport confidentiality, and the PIN and local rate limits serve classroom admission.
