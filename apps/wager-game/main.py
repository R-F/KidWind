import asyncio
import io
import json
import os
import sys
import random
import secrets
import socket
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urlparse

from fastapi import FastAPI, Form, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app_core.config import BASE_DIR, CONFIG_DIR, load_config_bundle
from app_core.question_bank import QuestionBank
from app_core.storage import SnapshotStore

config = load_config_bundle()
settings = config["settings"]
branding = config["branding"]
ui_text = config["ui_text"]
QUESTION_PACK_DIR = CONFIG_DIR / "question_packs"
QUESTION_PACK_DIR.mkdir(exist_ok=True)
question_bank = QuestionBank(CONFIG_DIR / settings.get("questions_file", "questions.json"))

POWERUP_CONFIG_PATH = CONFIG_DIR / "powerups.json"
DEFAULT_POWERUPS: Dict[str, Dict[str, Any]] = {
    "shield": {
        "name": "Shield",
        "description": "If you are wrong, lose only half of your wager.",
        "price": 50,
        "enabled": True,
        "max_owned": 2,
        "timing": "wager",
    },
    "double_down": {
        "name": "Double Down",
        "description": "If you are correct, double this question's winnings.",
        "price": 100,
        "enabled": True,
        "max_owned": 1,
        "timing": "wager",
    },
    "fifty_fifty": {
        "name": "Fifty-Fifty",
        "description": "During a choice question, remove two incorrect choices.",
        "price": 60,
        "enabled": True,
        "max_owned": 1,
        "timing": "answering",
    },
    "sneak_peek": {
        "name": "Sneak Peek",
        "description": "Before wagering, reveal the question category, difficulty, and type.",
        "price": 25,
        "enabled": True,
        "max_owned": 2,
        "timing": "wager",
    },
    "steal": {
        "name": "Steal",
        "description": "If you are correct, steal a fixed amount from the top-ranked opponent.",
        "price": 120,
        "enabled": True,
        "max_owned": 1,
        "timing": "wager",
        "effect_amount": 100,
    },
}


def load_powerup_config() -> Dict[str, Dict[str, Any]]:
    data: Dict[str, Any] = {}
    if POWERUP_CONFIG_PATH.exists():
        try:
            with open(POWERUP_CONFIG_PATH, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}

    merged: Dict[str, Dict[str, Any]] = {}
    for key, defaults in DEFAULT_POWERUPS.items():
        raw = data.get(key, {}) if isinstance(data.get(key, {}), dict) else {}
        item = dict(defaults)
        item.update({k: raw[k] for k in raw if k in {"name", "description", "price", "enabled", "max_owned", "timing", "effect_amount"}})
        try:
            item["price"] = max(0, int(float(item.get("price", defaults["price"]))))
        except Exception:
            item["price"] = int(defaults["price"])
        try:
            item["max_owned"] = max(0, int(float(item.get("max_owned", defaults["max_owned"]))))
        except Exception:
            item["max_owned"] = int(defaults["max_owned"])
        if "effect_amount" in defaults:
            try:
                item["effect_amount"] = max(0, int(float(item.get("effect_amount", defaults["effect_amount"]))))
            except Exception:
                item["effect_amount"] = int(defaults["effect_amount"])
        item["enabled"] = bool(item.get("enabled", defaults["enabled"]))
        merged[key] = item
    return merged


def save_powerup_config() -> None:
    with open(POWERUP_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(powerup_config, f, indent=2, ensure_ascii=False)
        f.write("\n")


powerup_config = load_powerup_config()
if not POWERUP_CONFIG_PATH.exists():
    save_powerup_config()

HOST_COOKIE_NAME = "wager_game_host_session"
HOST_SESSION_TOKEN = secrets.token_urlsafe(32)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global current_timer_task
    if game_state["phase"] == "answering":
        remaining = float(game_state.get("question_deadline_at") or 0) - now()
        expiration = timer_lock_question(game_state["game_id"], game_state["current_question_id"], remaining)
        if remaining > 0:
            current_timer_task = asyncio.create_task(expiration)
        else:
            await expiration
    try:
        yield
    finally:
        task = current_timer_task
        cancel_timer_task()
        if task is not None:
            try:
                await task
            except asyncio.CancelledError:
                pass


app = FastAPI(title=branding.get("game_title", "Wager Game"), lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")

store = SnapshotStore(
    BASE_DIR / settings.get("database_path", "data/game_state.db"),
    enabled=bool(settings.get("save_state_to_sqlite", True)),
)
state_lock = asyncio.Lock()
student_connections: Dict[str, List[WebSocket]] = {}
host_connections: List[WebSocket] = []
current_timer_task: Optional[asyncio.Task] = None


def now() -> float:
    return time.time()


def make_question_order() -> List[str]:
    ids = question_bank.ids()
    if settings.get("shuffle_questions", True):
        random.shuffle(ids)
    return ids[: int(settings.get("question_count", len(ids)))]


def empty_powerup_inventory() -> Dict[str, int]:
    return {key: 0 for key in DEFAULT_POWERUPS}


def normalize_player_powerups(player: Dict[str, Any], reset: bool = False) -> None:
    if reset or not isinstance(player.get("powerups"), dict):
        player["powerups"] = empty_powerup_inventory()
    else:
        for key in DEFAULT_POWERUPS:
            try:
                player["powerups"][key] = max(0, int(float(player["powerups"].get(key, 0))))
            except Exception:
                player["powerups"][key] = 0
        for key in list(player["powerups"].keys()):
            if key not in DEFAULT_POWERUPS:
                player["powerups"].pop(key, None)
    if reset or not isinstance(player.get("active_powerups"), dict):
        player["active_powerups"] = {}


def active_powerups_for_player(player: Dict[str, Any], qid: Optional[str] = None) -> Dict[str, Any]:
    if not qid:
        qid = game_state.get("current_question_id")
    if not qid:
        return {}
    player.setdefault("active_powerups", {})
    active = player["active_powerups"].setdefault(qid, {})
    return active if isinstance(active, dict) else {}


def public_powerup_catalog() -> List[Dict[str, Any]]:
    rows = []
    for key, item in powerup_config.items():
        row = {
            "key": key,
            "name": item.get("name", key),
            "description": item.get("description", ""),
            "price": int(item.get("price", 0)),
            "price_display": format_money(item.get("price", 0)),
            "enabled": bool(item.get("enabled", True)),
            "max_owned": int(item.get("max_owned", 0)),
            "timing": item.get("timing", "wager"),
        }
        if key == "steal":
            row["effect_amount"] = int(item.get("effect_amount", 0))
            row["effect_amount_display"] = format_money(item.get("effect_amount", 0))
        rows.append(row)
    return rows


def new_game_state(keep_players: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    players = keep_players or {}
    for player in players.values():
        player.update(
            {
                "balance": float(settings.get("starting_money", 100.0)),
                "status": "active",
                "current_wager": None,
                "answers": {},
                "choice_orders": {},
                "last_result": None,
                "rescue_question": None,
                "joined_at": player.get("joined_at", now()),
            }
        )
        normalize_player_powerups(player, reset=True)
    return {
        "game_id": str(uuid.uuid4()),
        "phase": "lobby",
        "question_pack_file": settings.get("questions_file", "questions.json"),
        "question_order": make_question_order(),
        "round_number": 0,
        "current_question_id": None,
        "question_started_at": None,
        "question_deadline_at": None,
        "question_locked_at": None,
        "last_host_message": "Game ready.",
        "players": players,
        "reconnect_requests": {},
        "shop_return_phase": "lobby",
        "created_at": now(),
        "updated_at": now(),
    }


def valid_loaded_state(candidate: Optional[Dict[str, Any]]) -> bool:
    if not candidate:
        return False
    if "players" not in candidate or "question_order" not in candidate:
        return False
    return all(question_bank.has(qid) for qid in candidate.get("question_order", []))


loaded = store.load_latest()
game_state: Dict[str, Any] = loaded if valid_loaded_state(loaded) else new_game_state()
game_state.setdefault("reconnect_requests", {})
game_state.setdefault("question_pack_file", settings.get("questions_file", "questions.json"))
game_state.setdefault("shop_return_phase", "lobby")
for _player in game_state.get("players", {}).values():
    normalize_player_powerups(_player)


def public_settings() -> Dict[str, Any]:
    safe = dict(settings)
    safe.pop("host_pin", None)
    return safe


def is_host_cookie_valid(request: Request) -> bool:
    return request.cookies.get(HOST_COOKIE_NAME) == HOST_SESSION_TOKEN


def is_host_ws_cookie_valid(ws: WebSocket) -> bool:
    return ws.cookies.get(HOST_COOKIE_NAME) == HOST_SESSION_TOKEN


def get_lan_ips() -> List[str]:
    ips = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ips.add(s.getsockname()[0])
    except Exception:
        pass
    try:
        host = socket.gethostname()
        for ip in socket.gethostbyname_ex(host)[2]:
            if not ip.startswith("127."):
                ips.add(ip)
    except Exception:
        pass
    return sorted(ips)


def build_base_url(host: str, port: int = 8000, scheme: str = "http") -> str:
    """Build a browser-friendly base URL for a host/port pair."""
    default_port = 443 if scheme == "https" else 80
    if port == default_port:
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


def get_request_port(request: Request) -> int:
    return int(request.url.port or (443 if request.url.scheme == "https" else 80))


def get_localhost_urls(request: Request) -> List[str]:
    port = get_request_port(request)
    scheme = request.url.scheme
    return [build_base_url("localhost", port, scheme), build_base_url("127.0.0.1", port, scheme)]


def get_participant_urls(request: Request) -> List[str]:
    """Return LAN URLs participants can open from devices on the same network."""
    port = get_request_port(request)
    scheme = request.url.scheme
    urls = [build_base_url(ip, port, scheme) for ip in get_lan_ips()]
    if not urls:
        urls.append(str(request.base_url).rstrip("/"))
    return urls


def get_connection_urls(request: Request) -> List[str]:
    """Backward-compatible alias used by older host JavaScript."""
    return get_participant_urls(request)


def make_qr_page_url(target_url: str) -> str:
    return f"/join-qr?url={quote(target_url, safe='')}"


def make_qr_image_url(target_url: str) -> str:
    return f"/join-qr.png?url={quote(target_url, safe='')}"


def qr_link_payload(urls: List[str]) -> List[Dict[str, str]]:
    return [
        {
            "url": url,
            "qr_page": make_qr_page_url(url),
            "qr_image": make_qr_image_url(url),
        }
        for url in urls
    ]


def qr_dependency_status() -> Dict[str, Any]:
    """Return whether QR image generation is available in the current Python environment."""
    try:
        import qrcode  # noqa: F401
        try:
            from PIL import Image  # noqa: F401
        except Exception:
            # qrcode can also create SVG, but this app serves PNG previews by default.
            return {
                "ok": False,
                "message": "QR package is installed, but Pillow is missing. Run: python -m pip install -r requirements.txt",
            }
        return {"ok": True, "message": "QR generation is available."}
    except Exception:
        return {
            "ok": False,
            "message": "QR support is not installed. Run: python -m pip install -r requirements.txt",
        }


def safe_join_url(candidate: Optional[str], request: Request) -> str:
    """Accept only http(s) join URLs; otherwise fall back to the best LAN URL."""
    fallback = (get_participant_urls(request) or [str(request.base_url).rstrip("/")])[0]
    if not candidate:
        return fallback
    parsed = urlparse(candidate)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return fallback
    return candidate.rstrip("/")


def normalize_question_pack_filename(filename: str) -> str:
    """Return a safe config-relative JSON path such as questions.json or question_packs/name.json."""
    candidate = Path(str(filename or "").replace("\\", "/"))
    if candidate.is_absolute() or ".." in candidate.parts or candidate.suffix.lower() != ".json":
        raise HTTPException(status_code=400, detail="Invalid question pack filename")
    if len(candidate.parts) == 1:
        rel = candidate
    elif len(candidate.parts) == 2 and candidate.parts[0] == "question_packs":
        rel = candidate
    else:
        raise HTTPException(status_code=400, detail="Question packs must be in config/ or config/question_packs/")
    full_path = (CONFIG_DIR / rel).resolve()
    if not str(full_path).startswith(str(CONFIG_DIR.resolve())) or not full_path.exists():
        raise HTTPException(status_code=404, detail="Question pack not found")
    return rel.as_posix()


def display_name_from_filename(filename: str) -> str:
    stem = Path(filename).stem
    for prefix in ("questions-", "question-", "questions_", "question_", "questions", "question"):
        if stem.lower().startswith(prefix):
            stem = stem[len(prefix):] or stem
            break
    return stem.replace("-", " ").replace("_", " ").strip().title() or filename


def try_load_question_pack(filename: str) -> Tuple[Optional[QuestionBank], Optional[str]]:
    try:
        rel = normalize_question_pack_filename(filename)
        return QuestionBank(CONFIG_DIR / rel), None
    except HTTPException as exc:
        return None, str(exc.detail)
    except Exception as exc:
        return None, str(exc)


def question_pack_info(filename: str, bank: Optional[QuestionBank] = None, error: Optional[str] = None) -> Dict[str, Any]:
    rel = normalize_question_pack_filename(filename)
    loaded_bank = bank
    loaded_error = error
    if loaded_bank is None and loaded_error is None:
        loaded_bank, loaded_error = try_load_question_pack(rel)
    metadata = getattr(loaded_bank, "metadata", {}) if loaded_bank else {}
    return {
        "file": rel,
        "name": metadata.get("name") or display_name_from_filename(rel),
        "description": metadata.get("description") or "",
        "question_count": len(loaded_bank.questions) if loaded_bank else 0,
        "valid": loaded_bank is not None,
        "error": loaded_error or "",
        "current": rel == settings.get("questions_file", "questions.json"),
    }


def discover_question_packs() -> List[Dict[str, Any]]:
    excluded = {
        "branding.json",
        "branding-kidwind.json",
        "game_settings.json",
        "ui_text.json",
        "question_schema_examples.json",
    }
    candidates: List[Path] = []
    candidates.extend(sorted(p for p in CONFIG_DIR.glob("*.json") if p.name not in excluded))
    candidates.extend(sorted(QUESTION_PACK_DIR.glob("*.json")))

    seen = set()
    packs = []
    for path in candidates:
        rel = path.relative_to(CONFIG_DIR).as_posix()
        if rel in seen:
            continue
        seen.add(rel)
        bank, error = try_load_question_pack(rel)
        # Outside question_packs, only display files that are valid question packs.
        if bank is None and path.parent != QUESTION_PACK_DIR:
            continue
        try:
            packs.append(question_pack_info(rel, bank=bank, error=error))
        except HTTPException:
            continue
    packs.sort(key=lambda item: (not item["current"], not item["valid"], item["name"].lower()))
    return packs


def save_settings_to_disk() -> None:
    settings_path = CONFIG_DIR / "game_settings.json"
    with open(settings_path, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)
        f.write("\n")


def reload_question_pack(filename: str) -> Dict[str, Any]:
    global question_bank
    rel = normalize_question_pack_filename(filename)
    new_bank = QuestionBank(CONFIG_DIR / rel)
    question_bank = new_bank
    settings["questions_file"] = rel
    save_settings_to_disk()
    return question_pack_info(rel, bank=new_bank)


def cleanup_reconnect_requests(max_age_seconds: int = 900) -> None:
    requests = game_state.setdefault("reconnect_requests", {})
    cutoff = now() - max_age_seconds
    for token, item in list(requests.items()):
        if item.get("status") != "pending" and float(item.get("updated_at") or item.get("created_at") or 0) < cutoff:
            requests.pop(token, None)
        elif item.get("status") == "pending" and float(item.get("created_at") or 0) < cutoff:
            item["status"] = "expired"
            item["updated_at"] = now()


def create_reconnect_request(player: Dict[str, Any], request: Request) -> str:
    cleanup_reconnect_requests()
    existing = [
        (token, item)
        for token, item in game_state.setdefault("reconnect_requests", {}).items()
        if item.get("player_id") == player["id"] and item.get("status") == "pending"
    ]
    if existing:
        return existing[-1][0]
    token = secrets.token_urlsafe(18)
    game_state["reconnect_requests"][token] = {
        "token": token,
        "player_id": player["id"],
        "name": player["name"],
        "status": "pending",
        "requested_ip": request.client.host if request.client else "",
        "created_at": now(),
        "updated_at": now(),
    }
    return token


def pending_reconnect_payloads() -> List[Dict[str, Any]]:
    cleanup_reconnect_requests()
    rows = []
    for token, item in game_state.setdefault("reconnect_requests", {}).items():
        if item.get("status") != "pending":
            continue
        player_id = item.get("player_id")
        player = game_state.get("players", {}).get(player_id)
        connected_count = len(student_connections.get(player_id, [])) if player_id else 0
        rows.append(
            {
                "token": token,
                "player_id": player_id,
                "name": item.get("name", ""),
                "requested_ip": item.get("requested_ip", ""),
                "requested_at": item.get("created_at"),
                "age_seconds": int(max(0, now() - float(item.get("created_at") or now()))),
                "seat_status": player.get("status", "missing") if player else "missing",
                "connected": connected_count > 0,
                "connection_count": connected_count,
            }
        )
    rows.sort(key=lambda item: item.get("requested_at") or 0)
    return rows


def print_startup_links(port: int = 8000, scheme: str = "http") -> None:
    local_admin = f"{build_base_url('localhost', port, scheme)}/host"
    local_backup = f"{build_base_url('127.0.0.1', port, scheme)}/host"
    participant_urls = [build_base_url(ip, port, scheme) for ip in get_lan_ips()]
    if not participant_urls:
        participant_urls = [build_base_url('localhost', port, scheme)]

    print("\n" + "=" * 64)
    print("Reusable Wager Game is starting")
    print(f"Host/admin on this computer: {local_admin}")
    print(f"Backup local address:        {local_backup}")
    print("Give participants one of these join addresses:")
    for url in participant_urls:
        print(f"  {url}")
    print("The admin screen also shows dynamic QR codes for participants.")
    print("=" * 64 + "\n")
    sys.stdout.flush()


def format_money(value: Any) -> str:
    symbol = settings.get("currency_symbol", "$")
    try:
        return f"{symbol}{float(value):,.2f}"
    except Exception:
        return f"{symbol}0.00"


def player_rankings() -> List[Dict[str, Any]]:
    visible = [p for p in game_state["players"].values() if p.get("status") != "removed"]
    visible.sort(key=lambda p: (-float(p.get("balance", 0)), p.get("name", "").lower()))
    ranked = []
    for index, player in enumerate(visible, start=1):
        ranked.append(
            {
                "rank": index,
                "id": player["id"],
                "name": player["name"],
                "balance": round(float(player.get("balance", 0)), 2),
                "balance_display": format_money(player.get("balance", 0)),
                "status": player.get("status", "active"),
            }
        )
    return ranked


def top_three() -> List[Dict[str, Any]]:
    activeish = [r for r in player_rankings() if r["status"] != "eliminated"]
    return activeish[:3]


def generate_rescue_question() -> Dict[str, int]:
    lo = int(settings.get("rescue_multiplication_min", 2))
    hi = int(settings.get("rescue_multiplication_max", 12))
    a = random.randint(lo, hi)
    b = random.randint(lo, hi)
    return {"a": a, "b": b, "answer": a * b}


def current_question() -> Optional[Dict[str, Any]]:
    qid = game_state.get("current_question_id")
    return question_bank.get(qid) if qid else None


def ensure_choice_order(player: Dict[str, Any], qid: str) -> List[str]:
    """Return the per-player shuffled choice order for choice-based questions."""
    q = question_bank.get(qid)
    if not q or not question_bank.uses_choices(q):
        return []
    player.setdefault("choice_orders", {})
    if qid not in player["choice_orders"]:
        player["choice_orders"][qid] = question_bank.choice_ids(
            q, shuffle=bool(settings.get("shuffle_answers_per_student", True))
        )
    return player["choice_orders"][qid]


def question_payload_for_player(player: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    q = current_question()
    if not q:
        return None
    order = ensure_choice_order(player, q["id"]) if question_bank.uses_choices(q) else None
    if order is not None:
        active = active_powerups_for_player(player, q["id"])
        fifty = active.get("fifty_fifty") if isinstance(active.get("fifty_fifty"), dict) else {}
        removed = set(fifty.get("removed_choices", [])) if isinstance(fifty, dict) else set()
        order = [cid for cid in order if cid not in removed]
    return question_bank.player_payload(q, order)




def sneak_peek_payload() -> Optional[Dict[str, Any]]:
    q = current_question()
    if not q:
        return None
    return {
        "category": q.get("category", "") or "Uncategorized",
        "difficulty": q.get("difficulty", "") or "Not specified",
        "input_mode": q.get("input_mode", "choice"),
        "type": q.get("type", "question"),
    }


def can_open_shop_from_phase(phase: Optional[str]) -> bool:
    return phase in {"lobby", "revealed", "finished"}


def buyable_powerups_for_player(player: Dict[str, Any]) -> List[Dict[str, Any]]:
    normalize_player_powerups(player)
    inventory = player.get("powerups", {})
    balance = float(player.get("balance", 0) or 0)
    rows = []
    for item in public_powerup_catalog():
        owned = int(inventory.get(item["key"], 0))
        row = dict(item)
        row["owned"] = owned
        row["can_buy"] = bool(item["enabled"]) and owned < int(item["max_owned"]) and balance >= float(item["price"])
        if not item["enabled"]:
            row["blocked_reason"] = "Disabled by host"
        elif owned >= int(item["max_owned"]):
            row["blocked_reason"] = "Inventory full"
        elif balance < float(item["price"]):
            row["blocked_reason"] = "Not enough money"
        else:
            row["blocked_reason"] = ""
        rows.append(row)
    return rows


def current_powerup_state_for_player(player: Dict[str, Any]) -> Dict[str, Any]:
    normalize_player_powerups(player)
    qid = game_state.get("current_question_id")
    active = active_powerups_for_player(player, qid) if qid else {}
    active_keys = list(active.keys())
    sneak = sneak_peek_payload() if active.get("sneak_peek") else None
    return {
        "inventory": dict(player.get("powerups", {})),
        "active": active,
        "active_keys": active_keys,
        "sneak_peek": sneak,
        "catalog": public_powerup_catalog(),
        "shop_items": buyable_powerups_for_player(player),
    }


def use_powerup_for_player(player: Dict[str, Any], key: str) -> Dict[str, Any]:
    normalize_player_powerups(player)
    key = str(key or "").strip()
    if key not in powerup_config:
        raise HTTPException(status_code=404, detail="Power-up not found")
    item = powerup_config[key]
    if not item.get("enabled", True):
        raise HTTPException(status_code=400, detail="This power-up is disabled")
    if int(player.get("powerups", {}).get(key, 0)) <= 0:
        raise HTTPException(status_code=400, detail="You do not own this power-up")
    if player.get("status") != "active":
        raise HTTPException(status_code=400, detail="Only active players can use power-ups")

    q = current_question()
    if not q:
        raise HTTPException(status_code=400, detail="No active question")
    qid = q["id"]
    active = active_powerups_for_player(player, qid)
    if key in active:
        raise HTTPException(status_code=400, detail="This power-up is already active for this question")

    if key in {"shield", "double_down", "sneak_peek", "steal"}:
        if game_state.get("phase") != "wager":
            raise HTTPException(status_code=400, detail="This power-up can only be used during wagering")
        active[key] = {"used_at": now()}
    elif key == "fifty_fifty":
        if game_state.get("phase") != "answering":
            raise HTTPException(status_code=400, detail="Fifty-Fifty can only be used while answering")
        if not player.get("current_wager"):
            raise HTTPException(status_code=400, detail="Submit a wager before using Fifty-Fifty")
        if qid in player.get("answers", {}):
            raise HTTPException(status_code=400, detail="You already answered this question")
        if not question_bank.uses_choices(q):
            raise HTTPException(status_code=400, detail="Fifty-Fifty only works on choice questions")
        incorrect = [c["id"] for c in q.get("choices", []) if c["id"] != q.get("correct_choice_id")]
        if len(incorrect) < 2:
            raise HTTPException(status_code=400, detail="This question does not have enough incorrect choices for Fifty-Fifty")
        random.shuffle(incorrect)
        active[key] = {"used_at": now(), "removed_choices": incorrect[:2]}
    else:
        raise HTTPException(status_code=400, detail="Unsupported power-up")

    player["powerups"][key] = max(0, int(player["powerups"].get(key, 0)) - 1)
    return {"key": key, "active": active[key]}

def multiplier_for_elapsed(elapsed: float) -> float:
    timer = float(settings.get("question_timer_seconds", 30))
    max_m = float(settings.get("speed_multiplier_max", 2.0))
    min_m = float(settings.get("speed_multiplier_min", 1.0))
    ratio = min(max(elapsed / max(timer, 0.001), 0.0), 1.0)
    return round(max_m - ((max_m - min_m) * ratio), 2)


def should_send_to_bankrupt_rescue(player: Dict[str, Any]) -> bool:
    """Any active player with less than $1 cannot place a whole-dollar wager.

    Rather than trapping that player on the wager screen, move them to the
    rescue question flow so they can earn restart funds.
    """
    return player.get("status") == "active" and float(player.get("balance", 0) or 0) < 1.0


def normalize_active_balances_for_wagering() -> None:
    for player in game_state.get("players", {}).values():
        if should_send_to_bankrupt_rescue(player):
            player["status"] = "bankrupt_pending"
            player["current_wager"] = None
            player["rescue_question"] = generate_rescue_question()


def serialize_student_view(player_id: str) -> Dict[str, Any]:
    player = game_state["players"].get(player_id)
    if not player:
        return {"error": "Unknown player"}

    rankings = player_rankings()
    own_rank = next((r["rank"] for r in rankings if r["id"] == player_id), None)
    phase = game_state["phase"]
    q = current_question()
    qid = q["id"] if q else None
    answer = player.get("answers", {}).get(qid) if qid else None
    time_left = None
    if phase == "answering" and game_state.get("question_deadline_at"):
        time_left = max(0, int(round(game_state["question_deadline_at"] - now())))

    view = {
        "type": "student_state",
        "branding": branding,
        "ui_text": ui_text,
        "settings": public_settings(),
        "phase": phase,
        "phase_label": ui_text.get("phase_labels", {}).get(phase, phase.title()),
        "round_number": game_state.get("round_number", 0),
        "question_total": len(game_state.get("question_order", [])),
        "timer_seconds": settings.get("question_timer_seconds", 30),
        "time_left": time_left,
        "server_time_ms": int(now() * 1000),
        "question_deadline_at_ms": int(float(game_state.get("question_deadline_at") or 0) * 1000) if game_state.get("question_deadline_at") else None,
        "top_three": top_three(),
        "own_rank": own_rank,
        "shop_open": phase == "shop",
        "powerups": current_powerup_state_for_player(player),
        "player": {
            "id": player["id"],
            "name": player["name"],
            "balance": round(float(player.get("balance", 0)), 2),
            "balance_display": format_money(player.get("balance", 0)),
            "status": player.get("status", "active"),
            "current_wager": player.get("current_wager"),
            "current_wager_display": format_money(player.get("current_wager") or 0),
            "has_answered": bool(answer),
            "last_result": player.get("last_result"),
            "rescue_question": None,
            "powerups": dict(player.get("powerups", {})),
            "active_powerups": active_powerups_for_player(player, qid) if qid else {},
        },
        "question": None,
    }

    if player.get("status") == "bankrupt_pending":
        rq = player.get("rescue_question") or generate_rescue_question()
        player["rescue_question"] = rq
        view["player"]["rescue_question"] = {"a": rq["a"], "b": rq["b"]}
    elif phase == "answering" and player.get("current_wager") and player.get("status") == "active":
        view["question"] = question_payload_for_player(player)
    return view


def serialize_host_view(request: Optional[Request] = None) -> Dict[str, Any]:
    q = current_question()
    rankings = player_rankings()
    players = []
    qid = game_state.get("current_question_id")
    for r in rankings:
        p = game_state["players"][r["id"]]
        ans = p.get("answers", {}).get(qid) if qid else None
        players.append(
            {
                **r,
                "current_wager": p.get("current_wager"),
                "current_wager_display": format_money(p.get("current_wager") or 0),
                "has_answered": bool(ans),
                "connected": len(student_connections.get(r["id"], [])) > 0,
                "connection_count": len(student_connections.get(r["id"], [])),
                "last_delta": (p.get("last_result") or {}).get("delta"),
                "last_delta_display": format_money((p.get("last_result") or {}).get("delta", 0)),
                "powerups": dict(p.get("powerups", {})),
                "active_powerups": active_powerups_for_player(p, qid) if qid else {},
            }
        )

    time_left = None
    if game_state.get("phase") == "answering" and game_state.get("question_deadline_at"):
        time_left = max(0, int(round(game_state["question_deadline_at"] - now())))

    return {
        "type": "host_state",
        "branding": branding,
        "ui_text": ui_text,
        "settings": public_settings(),
        "phase": game_state.get("phase"),
        "phase_label": ui_text.get("phase_labels", {}).get(game_state.get("phase"), game_state.get("phase")),
        "round_number": game_state.get("round_number", 0),
        "question_total": len(game_state.get("question_order", [])),
        "time_left": time_left,
        "server_time_ms": int(now() * 1000),
        "question_deadline_at_ms": int(float(game_state.get("question_deadline_at") or 0) * 1000) if game_state.get("question_deadline_at") else None,
        "last_host_message": game_state.get("last_host_message", ""),
        "current_question": question_bank.host_payload(q),
        "current_question_pack": question_pack_info(settings.get("questions_file", "questions.json"), bank=question_bank),
        "question_packs": discover_question_packs(),
        "reconnect_requests": pending_reconnect_payloads(),
        "powerups": public_powerup_catalog(),
        "shop_open": game_state.get("phase") == "shop",
        "can_open_shop": can_open_shop_from_phase(game_state.get("phase")),
        "shop_return_phase": game_state.get("shop_return_phase", "lobby"),
        "top_three": top_three(),
        "players": players,
        "local_urls": get_localhost_urls(request) if request else [],
        "host_admin_urls": [f"{url}/host" for url in get_localhost_urls(request)] if request else [],
        "participant_urls": get_participant_urls(request) if request else [],
        "participant_qr_links": qr_link_payload(get_participant_urls(request)) if request else [],
        "lan_urls": get_connection_urls(request) if request else [],
        "qr_status": qr_dependency_status(),
    }


async def save_and_broadcast(event_type: str, payload: Optional[Dict[str, Any]] = None) -> None:
    game_state["updated_at"] = now()
    store.save_latest(game_state)
    store.log_event(event_type, payload or {})
    await broadcast_all()


async def broadcast_all() -> None:
    await broadcast_hosts()
    await broadcast_students()


async def broadcast_hosts() -> None:
    if not host_connections:
        return
    data = json.dumps(serialize_host_view())
    dead = []
    for ws in list(host_connections):
        try:
            await ws.send_text(data)
        except Exception:
            dead.append(ws)
    for ws in dead:
        if ws in host_connections:
            host_connections.remove(ws)


async def broadcast_students() -> None:
    dead_by_player = []
    for player_id, sockets in list(student_connections.items()):
        data = json.dumps(serialize_student_view(player_id))
        dead = []
        for ws in list(sockets):
            try:
                await ws.send_text(data)
            except Exception:
                dead.append(ws)
        if dead:
            dead_by_player.append((player_id, dead))
    for player_id, dead in dead_by_player:
        for ws in dead:
            if ws in student_connections.get(player_id, []):
                student_connections[player_id].remove(ws)


async def timer_lock_question(game_id: str, qid: str, seconds: float) -> None:
    if seconds > 0:
        await asyncio.sleep(seconds)
    async with state_lock:
        if (
            game_state.get("game_id") == game_id
            and game_state.get("current_question_id") == qid
            and game_state.get("phase") == "answering"
        ):
            game_state["phase"] = "locked"
            game_state["question_locked_at"] = now()
            game_state["last_host_message"] = "Timer ended. Answers are locked."
            await save_and_broadcast("question_locked", {"question_id": qid})


def cancel_timer_task() -> None:
    global current_timer_task
    if current_timer_task and not current_timer_task.done():
        current_timer_task.cancel()
    current_timer_task = None


def require_player(player_id: str) -> Dict[str, Any]:
    player = game_state["players"].get(player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found")
    return player


@app.get("/", response_class=HTMLResponse)
async def index(request: Request, error: Optional[str] = None):
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "branding": branding,
            "ui_text": ui_text,
            "settings": public_settings(),
            "error": error,
        },
    )


@app.post("/join")
async def join(request: Request, name: str = Form(...)):
    cleaned = " ".join(name.strip().split())
    if not cleaned:
        return RedirectResponse("/?error=Name%20is%20required", status_code=303)
    async with state_lock:
        for player in game_state["players"].values():
            if player.get("status") != "removed" and player["name"].lower() == cleaned.lower():
                token = create_reconnect_request(player, request)
                await save_and_broadcast("reconnect_requested", {"player_id": player["id"], "name": cleaned})
                return RedirectResponse(f"/reconnect/{token}", status_code=303)
        player_id = str(uuid.uuid4())
        game_state["players"][player_id] = {
            "id": player_id,
            "name": cleaned,
            "balance": float(settings.get("starting_money", 100.0)),
            "status": "active",
            "current_wager": None,
            "answers": {},
            "choice_orders": {},
            "last_result": None,
            "rescue_question": None,
            "powerups": empty_powerup_inventory(),
            "active_powerups": {},
            "joined_at": now(),
        }
        await save_and_broadcast("player_joined", {"player_id": player_id, "name": cleaned})
    return RedirectResponse(f"/student/{player_id}", status_code=303)


@app.get("/student/{player_id}", response_class=HTMLResponse)
async def student_screen(request: Request, player_id: str):
    if player_id not in game_state["players"]:
        raise HTTPException(status_code=404, detail="Player not found")
    return templates.TemplateResponse(
        "student.html",
        {
            "request": request,
            "player_id": player_id,
            "branding": branding,
            "ui_text": ui_text,
            "settings": public_settings(),
        },
    )


@app.get("/reconnect/{token}", response_class=HTMLResponse)
async def reconnect_screen(request: Request, token: str):
    item = game_state.setdefault("reconnect_requests", {}).get(token)
    if not item:
        raise HTTPException(status_code=404, detail="Reconnect request not found")
    return templates.TemplateResponse(
        "reconnect.html",
        {
            "request": request,
            "token": token,
            "name": item.get("name", ""),
            "branding": branding,
            "ui_text": ui_text,
            "settings": public_settings(),
        },
    )


@app.get("/api/reconnect/{token}")
async def reconnect_status(token: str):
    cleanup_reconnect_requests()
    item = game_state.setdefault("reconnect_requests", {}).get(token)
    if not item:
        raise HTTPException(status_code=404, detail="Reconnect request not found")
    status = item.get("status", "pending")
    payload = {
        "status": status,
        "name": item.get("name", ""),
        "message": "Waiting for host approval.",
    }
    if status == "approved":
        payload["student_url"] = f"/student/{item.get('player_id')}"
        payload["message"] = "Approved. Reconnecting now."
    elif status == "denied":
        payload["message"] = "The host denied this reconnect request. Ask the host before joining again."
    elif status == "expired":
        payload["message"] = "This reconnect request expired. Submit your name again if you still need to reconnect."
    return payload


@app.get("/host", response_class=HTMLResponse)
async def host_screen(request: Request):
    if not is_host_cookie_valid(request):
        return templates.TemplateResponse(
            "host_login.html",
            {"request": request, "branding": branding, "ui_text": ui_text, "error": None},
        )
    return templates.TemplateResponse(
        "host.html",
        {
            "request": request,
            "branding": branding,
            "ui_text": ui_text,
            "settings": public_settings(),
            "initial_state": serialize_host_view(request),
        },
    )


@app.post("/host-login")
async def host_login(request: Request, pin: str = Form(...)):
    if pin.strip() != os.environ.get("KIDWIND_WAGER_PIN", str(settings.get("host_pin", "2468"))):
        return templates.TemplateResponse(
            "host_login.html",
            {"request": request, "branding": branding, "ui_text": ui_text, "error": "Incorrect PIN"},
            status_code=401,
        )
    response = RedirectResponse("/host", status_code=303)
    response.set_cookie(HOST_COOKIE_NAME, HOST_SESSION_TOKEN, httponly=True, samesite="lax")
    return response


@app.post("/api/student/wager")
async def submit_wager(payload: Dict[str, Any]):
    player_id = payload.get("player_id")
    amount = payload.get("amount")
    async with state_lock:
        player = require_player(player_id)
        if player.get("status") != "active":
            raise HTTPException(status_code=400, detail="Player is not active")
        if game_state.get("phase") != "wager":
            raise HTTPException(status_code=400, detail="Wagering is not open")
        try:
            if str(amount).strip() != str(int(float(amount))):
                raise ValueError
            wager = int(float(amount))
        except Exception:
            raise HTTPException(status_code=400, detail="Wager must be a whole dollar amount")
        balance = round(float(player.get("balance", 0) or 0), 2)
        max_wager = int(balance)
        if max_wager < 1:
            player["status"] = "bankrupt_pending"
            player["current_wager"] = None
            player["rescue_question"] = generate_rescue_question()
            await save_and_broadcast("player_bankrupt_rescue_needed", {"player_id": player_id})
            raise HTTPException(status_code=400, detail="Balance is below $1. Complete the rescue question to continue.")
        if wager < 1 or wager > max_wager:
            raise HTTPException(status_code=400, detail=f"Wager must be a whole dollar amount between 1 and {max_wager}")
        player["current_wager"] = wager
        await save_and_broadcast("wager_submitted", {"player_id": player_id, "wager": wager})
    return {"ok": True}


@app.post("/api/student/answer")
async def submit_answer(payload: Dict[str, Any]):
    player_id = payload.get("player_id")
    submitted_answer = payload.get("answer", payload.get("option_id"))
    async with state_lock:
        player = require_player(player_id)
        if player.get("status") != "active":
            raise HTTPException(status_code=400, detail="Player is not active")
        if game_state.get("phase") != "answering":
            raise HTTPException(status_code=400, detail="Answering is not open")
        if not player.get("current_wager"):
            raise HTTPException(status_code=400, detail="No wager was submitted")
        q = current_question()
        if not q:
            raise HTTPException(status_code=400, detail="No active question")
        if now() > float(game_state.get("question_deadline_at") or 0):
            raise HTTPException(status_code=400, detail="Timer has ended")
        qid = q["id"]
        if qid in player.get("answers", {}):
            raise HTTPException(status_code=400, detail="Answer already submitted")
        if not question_bank.is_valid_submission(q, submitted_answer):
            detail = "Invalid answer choice" if question_bank.uses_choices(q) else "Answer is required"
            raise HTTPException(status_code=400, detail=detail)
        elapsed = now() - float(game_state.get("question_started_at") or now())
        multiplier = multiplier_for_elapsed(elapsed)
        player.setdefault("answers", {})[qid] = {
            "answer": str(submitted_answer).strip(),
            "option_id": str(submitted_answer).strip() if question_bank.uses_choices(q) else None,
            "submitted_at": now(),
            "elapsed_seconds": round(elapsed, 2),
            "multiplier": multiplier,
        }
        await save_and_broadcast("answer_submitted", {"player_id": player_id, "question_id": qid})
    return {"ok": True, "multiplier": multiplier}


@app.post("/api/student/buy_powerup")
async def buy_powerup(payload: Dict[str, Any]):
    player_id = payload.get("player_id")
    key = str(payload.get("key") or "").strip()
    async with state_lock:
        player = require_player(player_id)
        normalize_player_powerups(player)
        if game_state.get("phase") != "shop":
            raise HTTPException(status_code=400, detail="The shop is not open")
        if player.get("status") != "active":
            raise HTTPException(status_code=400, detail="Only active players can buy power-ups")
        if key not in powerup_config:
            raise HTTPException(status_code=404, detail="Power-up not found")
        item = powerup_config[key]
        if not item.get("enabled", True):
            raise HTTPException(status_code=400, detail="This power-up is disabled")
        owned = int(player["powerups"].get(key, 0))
        max_owned = int(item.get("max_owned", 0))
        if owned >= max_owned:
            raise HTTPException(status_code=400, detail="You already own the maximum allowed")
        price = int(item.get("price", 0))
        balance = float(player.get("balance", 0) or 0)
        if balance < price:
            raise HTTPException(status_code=400, detail="Not enough money")
        player["balance"] = round(balance - price, 2)
        player["powerups"][key] = owned + 1
        await save_and_broadcast("powerup_purchased", {"player_id": player_id, "key": key, "price": price})
    return {"ok": True}


@app.post("/api/student/use_powerup")
async def use_powerup(payload: Dict[str, Any]):
    player_id = payload.get("player_id")
    key = str(payload.get("key") or "").strip()
    async with state_lock:
        player = require_player(player_id)
        used = use_powerup_for_player(player, key)
        await save_and_broadcast("powerup_used", {"player_id": player_id, "key": key})
    return {"ok": True, **used}


@app.post("/api/student/rescue")
async def submit_rescue(payload: Dict[str, Any]):
    player_id = payload.get("player_id")
    answer_value = payload.get("answer")
    async with state_lock:
        player = require_player(player_id)
        if player.get("status") != "bankrupt_pending":
            raise HTTPException(status_code=400, detail="Player is not awaiting a rescue question")
        rq = player.get("rescue_question")
        if not rq:
            rq = generate_rescue_question()
            player["rescue_question"] = rq
        try:
            submitted = int(answer_value)
        except Exception:
            raise HTTPException(status_code=400, detail="Answer must be a number")
        if submitted == int(rq["answer"]):
            player["balance"] = float(settings.get("bankrupt_rescue_amount", 10.0))
            player["status"] = "active"
            player["rescue_question"] = None
            player["last_result"] = {
                "rescued": True,
                "message": ui_text.get("student", {}).get("rescued_title", "You are back in the game."),
                "delta": float(settings.get("bankrupt_rescue_amount", 10.0)),
                "balance": player["balance"],
                "balance_display": format_money(player["balance"]),
            }
            event = "player_rescued"
        else:
            player["status"] = "eliminated"
            player["rescue_question"] = None
            player["current_wager"] = None
            player["last_result"] = {
                "rescued": False,
                "message": ui_text.get("student", {}).get("eliminated_body", "Eliminated."),
                "delta": 0,
                "balance": player.get("balance", 0),
                "balance_display": format_money(player.get("balance", 0)),
            }
            event = "player_eliminated"
        await save_and_broadcast(event, {"player_id": player_id})
    return {"ok": True, "status": player["status"]}


@app.post("/api/host/action")
async def host_action(request: Request, payload: Dict[str, Any]):
    if not is_host_cookie_valid(request):
        raise HTTPException(status_code=401, detail="Host PIN required")
    action = payload.get("action")
    async with state_lock:
        global game_state, current_timer_task
        if action == "open_shop":
            phase = game_state.get("phase")
            if not can_open_shop_from_phase(phase):
                raise HTTPException(status_code=400, detail="Shop can only open before wagering or after a scored/revealed question")
            game_state["shop_return_phase"] = phase or "lobby"
            game_state["phase"] = "shop"
            game_state["last_host_message"] = "Shop is open. Students may buy power-ups."
            await save_and_broadcast("shop_opened", {"return_phase": game_state["shop_return_phase"]})

        elif action == "close_shop":
            if game_state.get("phase") != "shop":
                raise HTTPException(status_code=400, detail="Shop is not open")
            return_phase = game_state.get("shop_return_phase") if can_open_shop_from_phase(game_state.get("shop_return_phase")) else "lobby"
            game_state["phase"] = return_phase
            game_state["last_host_message"] = "Shop closed."
            await save_and_broadcast("shop_closed", {"return_phase": return_phase})

        elif action == "update_powerup":
            key = str(payload.get("key") or "").strip()
            if key not in powerup_config:
                raise HTTPException(status_code=404, detail="Power-up not found")
            item = powerup_config[key]
            try:
                item["price"] = max(0, int(float(payload.get("price", item.get("price", 0)))))
                item["max_owned"] = max(0, int(float(payload.get("max_owned", item.get("max_owned", 0)))))
                item["enabled"] = bool(payload.get("enabled", item.get("enabled", True)))
                if key == "steal":
                    item["effect_amount"] = max(0, int(float(payload.get("effect_amount", item.get("effect_amount", 0)))))
            except Exception:
                raise HTTPException(status_code=400, detail="Invalid power-up setting")
            save_powerup_config()
            game_state["last_host_message"] = f"Power-up settings updated: {item.get('name', key)}."
            await save_and_broadcast("powerup_updated", {"key": key})

        elif action == "start_wager":
            cancel_timer_task()
            if game_state.get("phase") not in ["lobby", "revealed", "finished"]:
                raise HTTPException(status_code=400, detail="Cannot start wagering from the current phase")
            if game_state.get("round_number", 0) >= len(game_state.get("question_order", [])):
                game_state["phase"] = "finished"
                game_state["last_host_message"] = "All questions are complete."
                await save_and_broadcast("game_finished", {})
                return {"ok": True}
            normalize_active_balances_for_wagering()
            qid = game_state["question_order"][game_state["round_number"]]
            game_state["current_question_id"] = qid
            game_state["round_number"] += 1
            game_state["phase"] = "wager"
            game_state["question_started_at"] = None
            game_state["question_deadline_at"] = None
            game_state["question_locked_at"] = None
            for player in game_state["players"].values():
                normalize_player_powerups(player)
                player["active_powerups"] = {}
                if player.get("status") == "active":
                    player["current_wager"] = None
            game_state["last_host_message"] = "Wagering is open."
            await save_and_broadcast("wager_opened", {"question_id": qid})

        elif action == "open_question":
            if game_state.get("phase") != "wager":
                raise HTTPException(status_code=400, detail="Wagering must be open before the question starts")
            q = current_question()
            if not q:
                raise HTTPException(status_code=400, detail="No question selected")
            qid = q["id"]
            start_time = now()
            timer_seconds = float(settings.get("question_timer_seconds", 30))
            game_state["phase"] = "answering"
            game_state["question_started_at"] = start_time
            game_state["question_deadline_at"] = start_time + timer_seconds
            game_state["question_locked_at"] = None
            for player in game_state["players"].values():
                if player.get("status") == "active" and player.get("current_wager"):
                    ensure_choice_order(player, qid)
            game_state["last_host_message"] = "Question open. Timer started."
            cancel_timer_task()
            current_timer_task = asyncio.create_task(
                timer_lock_question(game_state["game_id"], qid, timer_seconds)
            )
            await save_and_broadcast("question_opened", {"question_id": qid})

        elif action == "reveal_score":
            if game_state.get("phase") not in ["answering", "locked"]:
                raise HTTPException(status_code=400, detail="Question must be open or locked before scoring")
            cancel_timer_task()
            score_current_question()
            await save_and_broadcast("question_scored", {"question_id": game_state.get("current_question_id")})

        elif action == "skip_question":
            cancel_timer_task()
            if not game_state.get("current_question_id"):
                raise HTTPException(status_code=400, detail="No current question to skip")
            for player in game_state["players"].values():
                if player.get("status") == "active":
                    player["current_wager"] = None
            game_state["phase"] = "revealed"
            game_state["last_host_message"] = "Question skipped. No scores changed."
            await save_and_broadcast("question_skipped", {"question_id": game_state.get("current_question_id")})

        elif action == "reset_game":
            cancel_timer_task()
            # Reset should clear the roster by default so old player names do not
            # carry into a new standalone game session. A caller may still pass
            # keep_players=true intentionally, but the admin reset button sends false.
            keep_names = bool(payload.get("keep_players", False))
            players = game_state.get("players", {}) if keep_names else {}
            game_state = new_game_state(players if keep_names else {})
            await save_and_broadcast("game_reset", {"keep_players": keep_names})

        elif action == "adjust_money":
            player_id = payload.get("player_id")
            amount = float(payload.get("amount", 0))
            player = require_player(player_id)
            player["balance"] = max(0.0, round(float(player.get("balance", 0)) + amount, 2))
            if player.get("status") == "bankrupt_pending" and player["balance"] > 0:
                player["status"] = "active"
                player["rescue_question"] = None
            player["last_result"] = {
                "manual_adjustment": True,
                "message": "Host adjustment",
                "delta": amount,
                "delta_display": format_money(amount),
                "balance": player["balance"],
                "balance_display": format_money(player["balance"]),
            }
            await save_and_broadcast("money_adjusted", {"player_id": player_id, "amount": amount})

        elif action == "remove_player":
            player_id = payload.get("player_id")
            player = require_player(player_id)
            player["status"] = "removed"
            player["current_wager"] = None
            await save_and_broadcast("player_removed", {"player_id": player_id})

        elif action == "approve_reconnect":
            token = str(payload.get("token") or "")
            item = game_state.setdefault("reconnect_requests", {}).get(token)
            if not item or item.get("status") != "pending":
                raise HTTPException(status_code=404, detail="Pending reconnect request not found")
            player = require_player(item.get("player_id"))
            if player.get("status") == "removed":
                raise HTTPException(status_code=400, detail="Cannot reconnect a removed player")
            item["status"] = "approved"
            item["updated_at"] = now()
            game_state["last_host_message"] = f"Reconnect approved for {player['name']}."
            await save_and_broadcast("reconnect_approved", {"player_id": player["id"], "name": player["name"]})

        elif action == "deny_reconnect":
            token = str(payload.get("token") or "")
            item = game_state.setdefault("reconnect_requests", {}).get(token)
            if not item or item.get("status") != "pending":
                raise HTTPException(status_code=404, detail="Pending reconnect request not found")
            item["status"] = "denied"
            item["updated_at"] = now()
            game_state["last_host_message"] = f"Reconnect denied for {item.get('name', 'player')}."
            await save_and_broadcast("reconnect_denied", {"player_id": item.get("player_id"), "name": item.get("name")})

        elif action == "select_question_pack":
            cancel_timer_task()
            selected = reload_question_pack(str(payload.get("filename") or ""))
            game_state = new_game_state()
            game_state["last_host_message"] = f"Question pack loaded: {selected['name']}. Game reset."
            await save_and_broadcast("question_pack_selected", {"file": selected["file"], "name": selected["name"]})

        else:
            raise HTTPException(status_code=400, detail="Unknown host action")
    return {"ok": True}


def score_current_question() -> None:
    q = current_question()
    if not q:
        return
    qid = q["id"]
    correct_display = question_bank.correct_answer_display(q)

    eligible_players = [
        player for player in game_state["players"].values()
        if player.get("status") == "active"
    ]
    pre_round_balances = {p["id"]: float(p.get("balance", 0) or 0) for p in eligible_players}
    pre_round_ranked = sorted(
        eligible_players,
        key=lambda p: (-pre_round_balances.get(p["id"], 0), p.get("name", "").lower()),
    )
    steal_candidates_by_player: Dict[str, Optional[Dict[str, Any]]] = {}
    for player in eligible_players:
        steal_candidates_by_player[player["id"]] = next(
            (candidate for candidate in pre_round_ranked if candidate["id"] != player["id"] and candidate.get("status") == "active"),
            None,
        )

    pending_steals: List[Dict[str, Any]] = []

    for player in game_state["players"].values():
        normalize_player_powerups(player)
        if player.get("status") != "active":
            continue
        wager = player.get("current_wager")
        active = active_powerups_for_player(player, qid)
        used_names = [powerup_config.get(key, {}).get("name", key) for key in active.keys()]

        if not wager:
            player["last_result"] = {
                "question_id": qid,
                "submitted": False,
                "timed_out": False,
                "correct": False,
                "message": "No wager submitted; no money changed.",
                "delta": 0,
                "delta_display": format_money(0),
                "balance": player.get("balance", 0),
                "balance_display": format_money(player.get("balance", 0)),
                "correct_answer": correct_display,
                "explanation": q.get("explanation", ""),
                "powerups_used": used_names,
            }
            continue

        answer = player.get("answers", {}).get(qid)
        if answer:
            submitted_value = answer.get("answer", answer.get("option_id"))
            is_correct = question_bank.is_correct(q, submitted_value)
            multiplier = float(answer.get("multiplier", 1.0))
            timed_out = False
            submitted_text = question_bank.selected_answer_display(q, submitted_value)
        else:
            is_correct = False
            multiplier = 0.0
            timed_out = True
            submitted_text = None

        base_wager = float(wager)
        if is_correct:
            delta = round(base_wager * multiplier, 2)
            if "double_down" in active:
                delta = round(delta * 2, 2)
        else:
            loss = base_wager
            if "shield" in active:
                loss = round(base_wager / 2, 2)
            delta = -round(loss, 2)

        new_balance = round(float(player.get("balance", 0)) + delta, 2)
        if new_balance <= 0:
            new_balance = 0.0
        player["balance"] = new_balance

        if is_correct and "steal" in active:
            target = steal_candidates_by_player.get(player["id"])
            steal_amount = int(powerup_config.get("steal", {}).get("effect_amount", 0))
            if target and steal_amount > 0:
                pending_steals.append({"from_id": target["id"], "to_id": player["id"], "amount": steal_amount})

        player["last_result"] = {
            "question_id": qid,
            "submitted": bool(answer),
            "timed_out": timed_out,
            "correct": is_correct,
            "selected_answer": submitted_text,
            "correct_answer": correct_display,
            "explanation": q.get("explanation", ""),
            "wager": wager,
            "wager_display": format_money(wager),
            "multiplier": multiplier,
            "double_down_applied": bool(is_correct and "double_down" in active),
            "shield_applied": bool((not is_correct) and "shield" in active),
            "delta": delta,
            "delta_display": format_money(delta),
            "balance": new_balance,
            "balance_display": format_money(new_balance),
            "powerups_used": used_names,
            "steal_bonus": 0,
            "steal_penalty": 0,
        }
        player["current_wager"] = None

    for steal in pending_steals:
        thief = game_state["players"].get(steal["to_id"])
        target = game_state["players"].get(steal["from_id"])
        if not thief or not target:
            continue
        available = max(0.0, float(target.get("balance", 0) or 0))
        amount = round(min(float(steal["amount"]), available), 2)
        if amount <= 0:
            continue
        target["balance"] = round(available - amount, 2)
        thief["balance"] = round(float(thief.get("balance", 0) or 0) + amount, 2)
        thief_result = thief.setdefault("last_result", {})
        target_result = target.setdefault("last_result", {})
        thief_result["steal_bonus"] = round(float(thief_result.get("steal_bonus", 0) or 0) + amount, 2)
        thief_result["steal_bonus_display"] = format_money(thief_result["steal_bonus"])
        thief_result["steal_target"] = target.get("name", "top player")
        thief_result["delta"] = round(float(thief_result.get("delta", 0) or 0) + amount, 2)
        thief_result["delta_display"] = format_money(thief_result["delta"])
        thief_result["balance"] = thief["balance"]
        thief_result["balance_display"] = format_money(thief["balance"])

        penalties = target_result.setdefault("stolen_by", [])
        penalties.append({"name": thief.get("name", "player"), "amount": amount, "amount_display": format_money(amount)})
        target_result["steal_penalty"] = round(float(target_result.get("steal_penalty", 0) or 0) + amount, 2)
        target_result["steal_penalty_display"] = format_money(target_result["steal_penalty"])
        target_result["delta"] = round(float(target_result.get("delta", 0) or 0) - amount, 2)
        target_result["delta_display"] = format_money(target_result["delta"])
        target_result["balance"] = target["balance"]
        target_result["balance_display"] = format_money(target["balance"])

    for player in game_state["players"].values():
        if player.get("status") == "active" and float(player.get("balance", 0) or 0) < 1.0:
            player["status"] = "bankrupt_pending"
            player["rescue_question"] = generate_rescue_question()

    game_state["phase"] = "revealed"
    game_state["question_locked_at"] = now()
    game_state["last_host_message"] = "Answer revealed and scores updated."


@app.websocket("/ws/student/{player_id}")
async def ws_student(websocket: WebSocket, player_id: str):
    await websocket.accept()
    if player_id not in game_state["players"]:
        await websocket.send_text(json.dumps({"error": "Unknown player"}))
        await websocket.close()
        return
    student_connections.setdefault(player_id, []).append(websocket)
    await broadcast_hosts()
    try:
        await websocket.send_text(json.dumps(serialize_student_view(player_id)))
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        if websocket in student_connections.get(player_id, []):
            student_connections[player_id].remove(websocket)
        await broadcast_hosts()


@app.websocket("/ws/host")
async def ws_host(websocket: WebSocket):
    if not is_host_ws_cookie_valid(websocket):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    host_connections.append(websocket)
    try:
        await websocket.send_text(json.dumps(serialize_host_view()))
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        if websocket in host_connections:
            host_connections.remove(websocket)


@app.get("/join-qr", response_class=HTMLResponse)
async def join_qr_page(request: Request, url: Optional[str] = None):
    target_url = safe_join_url(url, request)
    return templates.TemplateResponse(
        "join_qr.html",
        {
            "request": request,
            "branding": branding,
            "ui_text": ui_text,
            "settings": public_settings(),
            "target_url": target_url,
            "qr_image_url": make_qr_image_url(target_url),
        },
    )


@app.get("/join-qr.png")
async def join_qr_png(request: Request, url: Optional[str] = None):
    target_url = safe_join_url(url, request)
    try:
        import qrcode
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="QR support requires qrcode/Pillow. Run: python -m pip install -r requirements.txt",
        ) from exc

    try:
        image = qrcode.make(target_url)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return Response(buffer.getvalue(), media_type="image/png")
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="QR image generation failed. Run: python -m pip install -r requirements.txt",
        ) from exc


@app.get("/api/qr-status")
async def qr_status():
    return qr_dependency_status()


@app.get("/api/health")
async def health():
    return {"ok": True, "game_title": branding.get("game_title")}


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    print_startup_links(port=port)
    uvicorn.run(app, host="0.0.0.0", port=port, reload=False, log_level="warning")
