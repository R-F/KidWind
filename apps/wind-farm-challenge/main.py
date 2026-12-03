"""One-process LAN server. Every write uses a SQLite transaction."""
import argparse
import asyncio
from collections import defaultdict, deque
from contextlib import contextmanager
from copy import deepcopy
import csv
import getpass
import io
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import time
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from engine import hearing_for, Event, Scenario, digest, factory, score, world
from game import (PRESETS, apply_event, create, host, join, player_id, proposal_choices,
                  require, roster, standings, student, token, totals)

ROOT = Path(__file__).resolve().parent
MAX_BODY = 128 * 1024


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS room (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT);
              CREATE TABLE IF NOT EXISTS hall (id TEXT PRIMARY KEY, body TEXT);
              CREATE TABLE IF NOT EXISTS scenarios (id TEXT PRIMARY KEY, body TEXT);
              CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, body TEXT);
            """)

    @contextmanager
    def connection(self, write=False):
        db = sqlite3.connect(self.path)
        try:
            db.execute("PRAGMA secure_delete=ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def load(db):
        row = db.execute("SELECT body FROM room WHERE id=1").fetchone()
        if not row:
            return None
        room = json.loads(row[0])
        if "hearings" not in room:
            shared = room["hearings"] = {}
            for team in room["teams"].values():
                for site, legacy in team["hearings"].items():
                    revision = legacy.get("opened_revision", 0)
                    if site not in shared or revision > shared[site]["opened_revision"]:
                        shared[site] = dict(concern=legacy["concern"], scenario=legacy.get("scenario", ""),
                                            opened_revision=revision)
            for team in room["teams"].values():
                team["hearings"] = {
                    site: dict(decision=legacy["decision"], fingerprint=legacy.get("fingerprint"),
                               opened_revision=shared[site]["opened_revision"])
                    for site, legacy in team["hearings"].items()
                    if legacy["concern"] == shared[site]["concern"]
                    and legacy.get("scenario", "") == shared[site]["scenario"]
                }
        return room

    @staticmethod
    def save(db, room):
        db.execute("INSERT OR REPLACE INTO room VALUES (1, ?)", (json.dumps(room),))

    @staticmethod
    def entries(db, table):
        return {key:json.loads(raw) for key,raw in db.execute(f"SELECT id, body FROM {table}")}


def public_plan(room, team):
    if team["official"] is None:
        return None
    return dict(plan=team["official"], score=score(room,team,team["official"]))


def team_state(room, key, pid=None):
    team = room["teams"][key]
    choices = proposal_choices(room, team)
    eligible = [p for p,s in choices.items() if s["selectable"]]
    counts = totals(room,key,team["votes"],eligible)
    quorum = len(roster(room,key))
    official = public_plan(room,team)
    resolved = team.get("resolved",False)
    if room["phase"] == "round":
        ready = quorum > 0 and any(counts.get(key) == quorum and result["valid"]
                                   for key, result in choices.items())
    else:
        ready = bool(resolved and official and official["score"]["valid"])
    names = team["name_runoff"] if team["name_runoff"] is not None else [
        p for p in team["names"] if p in roster(room,key)]
    name_counts = totals(room,key,team["name_votes"],names)
    return dict(id=key, name=team["name"], quorum=quorum, own_vote=team["votes"].get(pid),
                own_name_vote=team["name_votes"].get(pid),
                ready=ready, resolved=resolved,
                named=team.get("named",False), runoff=team["runoff"], official=official,
                names=[dict(id=p, name=team["names"][p], votes=name_counts[p]) for p in names],
                proposals=[dict(id=p, plan=team["proposals"][p]["plan"], score=s,
                                author=room["players"][team["proposals"][p]["author"]]["name"],
                                own=team["proposals"][p]["author"]==pid, votes=counts.get(p,0))
                           for p,s in choices.items()],
                awards=team["awards"], hearings={site: hearing_for(room,team,site) for site in room["hearings"]})


def snapshot(room, role, pid, lan_url, connected):
    if not room:
        return {"phase":"idle","url":lan_url}
    phase = room["phase"]
    result = {key:room[key] for key in ("revision","phase","round","pin","remaining","deadline",
                                       "difficulty","settings","budget","bulletin","challenge","display")}
    result.update(url=lan_url, now=time.time())
    if phase in {"final","complete"}:
        result.update(results=room["results"], winners=room["winners"])
    elif room["show_standings"]:
        result["standings"] = standings(room)
    if phase == "complete":
        if room.get("show_designs"):
            result["designs"] = room.get("designs",[])
        return result
    if role in {"host","student"}:
        result.update(scenario=world(room), events=room["events"])
    result["readiness"] = dict(total=len(room["teams"]), ready=sum(
        t["ready"] for t in (team_state(room,k) for k in room["teams"])))
    if room["show_designs"] and phase == "final":
        result["designs"] = [dict(name=t["name"], official=public_plan(room,t)) for t in room["teams"].values()]
    if role == "host":
        result.update(players=[dict(id=k, name=p["name"], active=p["active"], team=p["team"],
                                    connected=k in connected) for k,p in room["players"].items()],
                      teams=[team_state(room,k) for k in room["teams"]],
                      team_count=room["team_count"], event_library=list(room["event_library"].values()),
                      class_label=room["class_label"], hearings=room["hearings"])
    elif role == "student" and pid:
        p = room["players"][pid]
        result.update(identity=p["name"], active=p["active"], draft=p["draft"])
        if p["team"]:
            team = room["teams"][p["team"]]
            result.update(team=team_state(room,p["team"],pid), draft_score=score(room, team, p["draft"]))
    elif role == "display":
        scenario = room["scenario"]
        result["map"] = dict(id=scenario["id"], name=scenario["name"], substation=scenario["substation"], sites=[
            {key: site[key] for key in ("id", "name", "x", "y", "terrain", "restriction")}
            for site in scenario["sites"]
        ])
        if room["display"] == "hearings":
            sites = {site["id"]: site for site in scenario["sites"]}
            hearings = [
                dict(site=sites[key]["name"], terrain=sites[key]["terrain"],
                     concern=hearing["concern"], scenario=hearing["scenario"],
                     opened_revision=hearing["opened_revision"],
                     teams=[team["name"] for team in room["teams"].values() if key in (team["official"] or {})],
                     options=[measure["name"] for measure in sites[key]["measures"]])
                for key, hearing in room["hearings"].items()
            ]
            result["hearings"] = sorted(hearings, key=lambda hearing: hearing["opened_revision"], reverse=True)
    return result


def make_app(path, password, lan_url="http://localhost:8001"):
    store = Store(path)
    content = factory()
    base_maps = {row["id"]:row for row in content["maps"]}
    base_events = {row["id"]:row for row in content["events"]}
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    host_session = token()
    signals = {}
    attempts = defaultdict(deque)

    def notify():
        for signal, _ in signals.values():
            signal.set()

    def limited(request, action, limit):
        now = time.monotonic()
        if len(attempts) > 1000:
            for key in list(attempts):
                if not attempts[key] or now - attempts[key][-1] > 60:
                    del attempts[key]
        queue = attempts[(request.client.host, action)]
        while queue and now - queue[0] >= 60:
            queue.popleft()
        if len(queue) >= limit:
            raise HTTPException(429, "Wait before retrying")
        queue.append(now)

    def same_origin(connection):
        origin = connection.headers.get("origin")
        if not origin:
            return False
        parsed = urlsplit(origin)
        return parsed.scheme in {"http","https"} and parsed.netloc == connection.headers.get("host")

    def is_host(connection):
        return secrets.compare_digest(connection.cookies.get("wind_host",""), host_session)

    def authorize(connection, role, room):
        if role == "host":
            if not is_host(connection):
                raise HTTPException(401,"Host sign-in required")
        elif role == "student" and room:
            return player_id(room,connection.cookies.get("wind_player"))
        return None

    def current(room, role, pid=None):
        return snapshot(room,role,pid,lan_url,{p for _,p in signals.values() if p})

    async def body(request):
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > MAX_BODY:
                raise HTTPException(413,"Payload too large")
        try:
            result = json.loads(raw)
            if not isinstance(result,dict):
                raise ValueError
            return result
        except (ValueError, RecursionError):
            raise HTTPException(400,"Expected a JSON object")

    @app.middleware("http")
    async def guard(request, call_next):
        if request.method not in {"GET","HEAD"} and not same_origin(request):
            return JSONResponse({"detail":"Same-origin request required"},403)
        response = await call_next(request)
        # Keep shared artwork cached through live renders. Classroom state stays private.
        cache = "public, max-age=3600" if request.url.path.startswith("/static/maps/") and response.status_code in {200, 304} else "no-store"
        response.headers.update({"Cache-Control":cache,"X-Content-Type-Options":"nosniff",
                                 "Referrer-Policy":"no-referrer",
                                 "Content-Security-Policy":"default-src 'self'; connect-src 'self' ws: wss:; object-src 'none'; frame-ancestors 'none'"})
        return response

    @app.get("/")
    @app.get("/host")
    @app.get("/display")
    def page():
        return FileResponse(ROOT / "static/index.html")

    @app.get("/api/catalog")
    def catalog(request: Request):
        authorize(request,"host",None)
        with store.connection() as db:
            return dict(maps=list((base_maps|store.entries(db,"scenarios")).values()),
                        presets=PRESETS, events=list((base_events|store.entries(db,"events")).values()))

    @app.post("/api/login")
    async def login(request: Request):
        limited(request,"login",12)
        data = await body(request)
        supplied = data.get("password")
        if not isinstance(supplied,str) or not secrets.compare_digest(digest(supplied),digest(password)):
            raise HTTPException(401,"Incorrect host password")
        response = JSONResponse({"ok":True})
        response.set_cookie("wind_host",host_session,httponly=True,samesite="strict")
        return response

    @app.post("/api/join")
    async def join_room(request: Request):
        limited(request,"join",80)
        data = await body(request)
        with store.connection(write=True) as db:
            room = store.load(db)
            require(room and room["phase"]!="complete","No active room")
            secret = data.get("recovery")
            pid = authorize(request,"student",room)
            if secret:
                require(isinstance(secret,str) and player_id(room,secret), "Recovery code is invalid")
            elif pid:
                return current(room,"student",pid)
            else:
                require(data.get("pin")==room["pin"],"Incorrect PIN")
                secret = join(room,data.get("name"))
                room["revision"] += 1
                store.save(db,room)
            pid = player_id(room,secret)
        notify()
        response = JSONResponse(current(room,"student",pid))
        response.set_cookie("wind_player",secret,httponly=True,samesite="strict",max_age=86400*7)
        return response

    @app.get("/api/state/{role}")
    def state(role: str, request: Request):
        require(role in {"host","student","display"},"Unknown view")
        with store.connection() as db:
            room = store.load(db)
            pid = authorize(request,role,room)
            if role == "student" and not pid:
                return dict(phase="join",url=lan_url,finished=bool(room and room["phase"]=="complete"))
            return current(room,role,pid)

    @app.post("/api/action/{role}")
    async def action(role: str, request: Request):
        require(role in {"host","student"},"Unknown role")
        payload = await body(request)
        name, data = payload.get("action"), payload.get("data",{})
        require(isinstance(name,str) and isinstance(data,dict),"Malformed action")
        with store.connection(write=True) as db:
            room = store.load(db)
            pid = authorize(request,role,room)
            if role=="student" and not pid:
                raise HTTPException(401,"Student recovery required")
            if role=="host" and name in {"save_scenario","save_event"}:
                model, table, base = (Scenario,"scenarios",base_maps) if name=="save_scenario" else (Event,"events",base_events)
                require(data.get("id") not in base,"Use a new ID for a factory variant")
                old = store.entries(db,table).get(data.get("id"))
                if model is Scenario:
                    data["version"] = (old["version"] if old else 0)+1
                item = model.model_validate(data).model_dump(mode="json")
                db.execute(f"INSERT OR REPLACE INTO {table} VALUES (?,?)",(item["id"],json.dumps(item)))
                return item
            if role=="host" and name=="create":
                require(not room or room["phase"]=="complete","Delete or finish the current room first")
                revision = room["revision"]+1 if room else 0
                room = create(data,base_maps|store.entries(db,"scenarios"),base_events|store.entries(db,"events"))
                room["revision"] = revision
                store.save(db,room)
                notify()
                return {"state":current(room,role)}
            require(room,"No active room")
            receipt = payload.get("id")
            require(isinstance(receipt,str) and 12<=len(receipt)<=80,"Missing action ID")
            receipt = digest([role,pid,receipt])
            if receipt in room.get("receipts",{}):
                require(room["receipts"][receipt]==digest([name,data]),"Action ID already used")
                return {"state":current(room,role,pid)}
            if type(payload.get("revision")) is not int or payload["revision"]!=room["revision"]:
                return JSONResponse({"detail":"State changed. Review the latest state and try again.",
                                     "state":current(room,role,pid)},409)
            if role=="host" and name=="preview":
                return apply_event(deepcopy(room),data,preview=True)
            if role=="host" and name=="delete_room":
                db.execute("DELETE FROM room")
                notify()
                return {"state":current(None,role)}
            extra = host(room,name,data) if role=="host" else student(room,pid,name,data)
            if extra and "archive" in extra:
                for entry in extra["archive"]:
                    db.execute("INSERT INTO hall VALUES (?,?)",(entry["id"],json.dumps(entry)))
                room = {k:room[k] for k in ("revision","phase","round","pin","remaining","deadline",
                                            "difficulty","settings","budget","display","winners","results")}
                room.update(phase="complete", bulletin=None, challenge="", players={}, teams={}, receipts={},
                            results=[row for row in room["results"] if row["team"] in room["winners"]])
                extra = {}
            room["revision"] += 1
            room["receipts"][receipt] = digest([name,data])
            if len(room["receipts"])>300:
                room["receipts"].pop(next(iter(room["receipts"])))
            store.save(db,room)
        notify()
        return {"state":current(room,role,pid), **(extra or {})}

    @app.get("/api/hall")
    def hall(request: Request, format: str="json", map_id: str="", difficulty: str="",
             budget: int | None=None, funding: int | None=None, since: str="", until: str=""):
        authorize(request,"host",None)
        with store.connection() as db:
            rows = list(store.entries(db,"hall").values())
        rows = [r for r in rows if (not map_id or r["scenario"]["id"]==map_id)
                and (not difficulty or r["difficulty"]==difficulty)
                and (budget is None or r["budget"]==budget)
                and (funding is None or r["score"]["funds"]-r["budget"]==funding)
                and (not since or r["date"]>=since) and (not until or r["date"]<=until)]
        if format=="csv":
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(["Date","Company","Participants","Map","Difficulty","Budget","Total funds","Energy","Reserve"])
            def spreadsheet(value):
                return "'" + value if isinstance(value,str) and value.lstrip().startswith(("=","+","-","@")) else value
            for r in rows:
                writer.writerow(map(spreadsheet,[r["date"],r["company"],", ".join(r["participants"]),
                                                r["scenario"]["name"],r["difficulty"],r["budget"],r["score"]["funds"],
                                                r["score"]["net"],r["score"]["reserve"]]))
            return Response(output.getvalue(),media_type="text/csv",
                            headers={"Content-Disposition":'attachment; filename="wind-hall.csv"'})
        if format=="download":
            return JSONResponse(rows,headers={"Content-Disposition":'attachment; filename="wind-hall.json"'})
        return rows

    @app.delete("/api/hall")
    def clear_hall(request: Request):
        authorize(request,"host",None)
        with store.connection(write=True) as db:
            deleted = db.execute("DELETE FROM hall").rowcount
        return {"deleted": deleted}

    @app.delete("/api/hall/{entry}")
    def delete_hall(entry: str, request: Request):
        authorize(request,"host",None)
        with store.connection(write=True) as db:
            db.execute("DELETE FROM hall WHERE id=?",(entry,))
        return {"ok":True}

    @app.websocket("/ws/{role}")
    async def websocket(ws: WebSocket, role: str):
        if not same_origin(ws) or role not in {"student","host","display"} or role=="host" and not is_host(ws):
            await ws.close(code=1008)
            return
        with store.connection() as db:
            room = store.load(db)
            pid = authorize(ws,role,room)
        if role=="student" and not pid:
            await ws.close(code=1008)
            return
        await ws.accept()
        signal = asyncio.Event()
        signals[ws] = signal,pid
        notify()
        receive = asyncio.create_task(ws.receive())
        try:
            while True:
                changed = asyncio.create_task(signal.wait())
                done,_ = await asyncio.wait({receive,changed},return_when=asyncio.FIRST_COMPLETED,timeout=25)
                if not changed.done():
                    changed.cancel()
                if receive in done:
                    return
                signal.clear()
                with store.connection() as db:
                    room = store.load(db)
                    if pid and (not room or authorize(ws,role,room)!=pid):
                        await ws.send_json({"phase":"join","finished":bool(room and room["phase"]=="complete")})
                        await ws.close()
                        return
                await ws.send_json(current(room,role,pid))
        except (RuntimeError, WebSocketDisconnect):
            pass
        finally:
            receive.cancel()
            signals.pop(ws,None)
            notify()

    @app.exception_handler(ValueError)
    @app.exception_handler(TypeError)
    @app.exception_handler(AttributeError)
    @app.exception_handler(ValidationError)
    async def invalid(request, error):
        message = "Invalid content fields or references" if isinstance(error,ValidationError) else str(error)
        if isinstance(error,(TypeError,AttributeError)):
            message = "Malformed action data"
        return JSONResponse({"detail":message},400)

    return app


def lan_address():
    for address in ("1.1.1.1","8.8.8.8"):
        try:
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as probe:
                probe.connect((address,80))
                return probe.getsockname()[0]
        except OSError:
            pass
    return "127.0.0.1"


def main():
    import uvicorn

    parser = argparse.ArgumentParser(description="Host Wind Farm Challenge")
    parser.add_argument("--port",type=int,default=8001)
    parser.add_argument("--local",action="store_true",help="Only listen on this device")
    parser.add_argument("--address",help="Advertised Wi-Fi IP when multiple adapters are available")
    parser.add_argument("--data",type=Path,default=ROOT/"data"/"wind.sqlite3")
    args = parser.parse_args()
    if not 1<=args.port<=65535:
        parser.error("Choose a port from 1 to 65535")
    password = os.environ.get("WIND_HOST_PASSWORD") or getpass.getpass("Host password (8 or more characters): ")
    if len(password)<8:
        parser.error("Use at least eight characters")
    bind = "127.0.0.1" if args.local else "0.0.0.0"
    url = f"http://{args.address or ('127.0.0.1' if args.local else lan_address())}:{args.port}"
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
        try:
            listener.bind((bind,args.port))
        except OSError:
            parser.error(f"Port {args.port} is unavailable. Try --port {args.port+1}.")
        print(f"Host: http://localhost:{args.port}/host\nStudents: {url}\nDisplay: {url}/display",flush=True)
        server = uvicorn.Server(uvicorn.Config(make_app(args.data,password,url),access_log=False,
                                               ws_max_size=4096,log_level="warning"))
        server.run(sockets=[listener])


if __name__=="__main__":
    main()
