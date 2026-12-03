"""Authoritative transitions. The caller persists each successful action atomically."""
import random
import re
import secrets
import time
import unicodedata

from engine import hearing_for, Event, Scenario, canonical, digest, feasibility, score, world

PRESETS = {
    "Beginner": dict(approval=False, studies=False, wake=True, event_limit=1),
    "Standard": dict(approval=True, studies=False, wake=True, event_limit=1),
    "Advanced": dict(approval=True, studies=True, wake=True, event_limit=5),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def integer(value, lower, upper):
    require(type(value) is int and lower <= value <= upper, f"Use a whole number from {lower} to {upper}")
    return value


def label(value, limit=60):
    require(isinstance(value, str), "Enter text")
    value = " ".join(unicodedata.normalize("NFKC", value).split())
    require(0 < len(value) <= limit and all(c.isprintable() and c not in "<>" for c in value), "Invalid label")
    return value


def token():
    return secrets.token_urlsafe(24)


def create(data, scenarios, events):
    scenario = scenarios.get(data.get("scenario"))
    difficulty = data.get("difficulty", "Beginner")
    require(scenario and difficulty in PRESETS, "Choose a map and difficulty")
    settings = dict(PRESETS[difficulty])
    settings.update({key:value for key,value in scenario.get("overrides",{}).items() if value is not None})
    for key, value in data.get("settings", {}).items():
        require(key in settings, "Unknown mechanic")
        if key == "event_limit":
            integer(value, 1, 10)
        else:
            require(type(value) is bool, "Mechanic override must be true or false")
        settings[key] = value
    return dict(pin=f"{secrets.randbelow(1000000):06}", revision=0, phase="lobby",
                scenario=scenario, difficulty=difficulty, settings=settings, event_library=events,
                budget=integer(data.get("budget", scenario["budget"]), 1, 100_000_000),
                class_label=label(data["class_label"]) if data.get("class_label") else "",
                team_count=integer(data.get("team_count", 2), 1, 12),
                seconds=integer(data.get("seconds", 300), 0, 7200),
                remaining=0, deadline=None, round=0, players={}, teams={}, events=[], hearings={},
                show_standings=False, show_designs=False, bulletin=None, challenge="", conditions={},
                display="overview", results=[], receipts={})


def join(room, name):
    require(room["phase"] == "lobby", "Joining is closed. Ask the host for recovery.")
    require(len(room["players"]) < 120, "The room is full")
    name = label(name, 32)
    taken = {p["name"].casefold() for p in room["players"].values()}
    display = name
    suffix = 2
    while display.casefold() in taken:
        display = f"{name} ({suffix})"
        suffix += 1
    key, secret = token(), token()
    room["players"][key] = dict(name=display, secret=digest(secret), active=True, team=None, draft={})
    return secret


def player_id(room, secret):
    if secret and len(secret) <= 80:
        hashed = digest(secret)
        return next((key for key,p in room["players"].items() if secrets.compare_digest(p["secret"], hashed)), None)
    return None


def roster(room, key):
    return {pid for pid,p in room["players"].items() if p["team"] == key and p["active"]}


def totals(room, key, ballot, candidates):
    return {candidate: sum(ballot.get(pid) == candidate for pid in roster(room, key))
            for candidate in candidates}


def assign(room):
    ids = [pid for pid,p in room["players"].items() if p["active"]]
    require(len(ids) >= room["team_count"], "Each team needs an active student")
    random.SystemRandom().shuffle(ids)
    room["teams"] = {
        str(index): dict(name=f"Company {index}", names={}, name_votes={}, name_runoff=None,
                         proposals={}, votes={}, runoff=None, official=None, awards=[],
                         studies={}, hearings={})
        for index in range(1, room["team_count"]+1)
    }
    for player in room["players"].values():
        player["team"] = None
    for index, pid in enumerate(ids):
        room["players"][pid]["team"] = str(index % room["team_count"] + 1)


def proposal_choices(room, team):
    return {key: score(room, team, item["plan"]) for key,item in team["proposals"].items()
            if room["players"][item["author"]]["active"]}


def standings(room):
    rows = []
    for key,team in room["teams"].items():
        result = score(room, team, team["official"] or {})
        rows.append(dict(team=key, name=team["name"], net=result["net"], reserve=result["reserve"],
                         valid=result["valid"], status="Valid" if result["valid"] else
                         "Hearing pending" if result["pending"] else "No valid official plan"))
    return sorted(rows, key=lambda row: (row["valid"], row["net"], row["reserve"]), reverse=True)


def set_official(room, team, plan):
    result = score(room, team, plan)
    require(result["selectable"], "This proposal has blocking errors")
    team["official"] = plan
    if result["valid"]:
        team["studies"].update(result["new_studies"])


def pause(room):
    if room["deadline"] is not None:
        room["remaining"] = max(0, room["deadline"] - time.time())
        room["deadline"] = None


def start_clock(room):
    room["deadline"] = time.time() + room["remaining"] if room["remaining"] else None


def advance(room):
    previous = world(room)
    room.update(phase="round", round=room["round"]+1, remaining=room["seconds"], show_standings=False)
    update_conditions(room, previous, world(room))
    for team in room["teams"].values():
        team.update(proposals={}, votes={}, runoff=None)
    for p in room["players"].values():
        p["draft"] = room["teams"][p["team"]]["official"] or {} if p["team"] else {}
    start_clock(room)


def student(room, pid, action, data):
    p = room["players"][pid]
    team = room["teams"].get(p["team"])
    require(p["active"] and team, "Wait for the host to activate your team membership")
    phase = room["phase"]
    if action == "name":
        require(phase == "naming" and not team.get("named") and team["name_runoff"] is None, "Name submissions are closed")
        name = label(data.get("name"), 38)
        if team["names"].get(pid) != name:
            team["names"][pid] = name
            team["name_votes"] = {v:c for v,c in team["name_votes"].items() if c != pid}
    elif action == "name_vote":
        require(phase == "naming" and not team.get("named"), "Naming is closed")
        choice = data.get("choice")
        require(choice in (team["name_runoff"] if team["name_runoff"] is not None else team["names"]),
                "Choose a company name on the ballot")
        team["name_votes"][pid] = choice
    elif action == "draft":
        require(phase == "round", "Drafting is closed")
        p["draft"] = canonical(data.get("plan"), room["scenario"])
    elif action == "copy":
        require(phase == "round", "Copying is closed")
        choice = data.get("choice")
        plan = team["official"] if choice == "official" else team["proposals"].get(choice, {}).get("plan")
        require(plan is not None, "Proposal is no longer available")
        p["draft"] = plan
    elif action == "publish":
        require(phase == "round", "Publishing is closed")
        plan = canonical(data.get("plan", p["draft"]), room["scenario"])
        require(score(room, team, plan)["selectable"], "Fix blocking errors before publishing")
        old = next((key for key,v in team["proposals"].items() if v["author"] == pid), None)
        p["draft"] = plan
        if old and team["proposals"][old]["plan"] == plan:
            return
        if old:
            del team["proposals"][old]
            team["votes"] = {v:c for v,c in team["votes"].items() if c != old}
        team["proposals"][token()] = dict(author=pid, plan=plan)
    elif action == "vote":
        require(phase == "round" or phase == "review" and team["runoff"] is not None and not team.get("resolved"),
                "Voting is closed")
        choice = data.get("choice")
        if choice is None:
            team["votes"].pop(pid, None)
            return
        eligible = proposal_choices(room, team)
        require(choice in eligible and eligible[choice]["selectable"], "Choose an eligible proposal")
        require(phase != "review" or choice in team["runoff"], "Choose a runoff finalist")
        team["votes"][pid] = choice
    else:
        raise ValueError("Unknown student action")


def name_result(room, key, choice=None, fallback=None):
    team = room["teams"][key]
    require(not team.get("named"), "Company already named")
    candidates = [pid for pid in (team["name_runoff"] if team["name_runoff"] is not None else team["names"])
                  if pid in roster(room,key)]
    counts = totals(room, key, team["name_votes"], candidates)
    high = max(counts.values(), default=0)
    leaders = [pid for pid,count in counts.items() if count == high]
    if high and len(leaders) == 1:
        choice = leaders[0]
    elif team["name_runoff"] is None and len(leaders) > 1:
        team.update(name_runoff=leaders, name_votes={})
        return
    else:
        require(choice in leaders or not leaders and fallback, "Name unresolved. Choose a finalist or enter a fallback if no names were proposed.")
    name = team["names"][choice] if choice in team["names"] else label(fallback, 38)
    if any(other.get("named") and other["name"].casefold() == name.casefold() for other in room["teams"].values()):
        name = f"{name} (Company {key})"
    team.update(name=name, named=True)


def resolve(room, key, choice=None, provisional=False):
    team = room["teams"][key]
    eligible = {p:s for p,s in proposal_choices(room, team).items() if s["selectable"]}
    runoff = team["runoff"]
    if runoff is not None:
        eligible = {p:s for p,s in eligible.items() if p in runoff}
    counts = totals(room, key, team["votes"], eligible)
    high = max(counts.values(), default=0)
    leaders = [p for p,n in counts.items() if n == high]
    if high > len(roster(room, key)) / 2 or runoff is not None and high and len(leaders) == 1:
        choice = leaders[0]
    elif runoff is None and high and len(counts) > 1:
        second = max((n for n in counts.values() if n < high), default=0)
        team.update(runoff=[p for p,n in counts.items() if n == high or len(leaders) == 1 and n == second], votes={})
        return
    elif runoff is not None and high:
        valid = [p for p in leaders if eligible[p]["valid"]]
        if valid:
            best = max((eligible[p]["net"], eligible[p]["reserve"]) for p in valid)
            leaders = [p for p in valid if (eligible[p]["net"], eligible[p]["reserve"]) == best]
            if len(leaders) == 1:
                choice = leaders[0]
        require(choice in leaders or provisional, "Choose a tied finalist or retain the previous plan")
    else:
        require(provisional or high == 0 and choice in eligible or high and choice in leaders,
                "No automatic selection. Choose an eligible proposal or retain the prior plan.")
    if not provisional:
        require(choice in eligible, "Choose an eligible proposal")
        set_official(room, team, team["proposals"][choice]["plan"])
    team["resolved"] = True


def apply_event(room, data, preview=False):
    event = room["event_library"].get(data.get("event"))
    require(event, "Unknown event")
    require(room["phase"] in {"checkpoint", "round"}, "Events require a round or checkpoint")
    blockers = []
    if len(room["events"]) >= 100:
        blockers.append("Event history limit reached")
    if sum(e["round"] == room["round"] for e in room["events"]) >= room["settings"]["event_limit"]:
        blockers.append("Event limit reached for this round")
    if not data.get("repeat") and any(e["event"]["id"] == event["id"] for e in room["events"]):
        blockers.append("Select intentional repeat to apply this event again")
    if blockers and not preview:
        raise ValueError(blockers[0])
    before = world(room)
    previous = capture_scores(room)
    item = dict(id=token(), event=event, round=room["round"],
                expires=room["round"]+event["duration"]+(room["phase"]=="checkpoint") if event["duration"] else None)
    room["events"].append(item)
    if event["field"] == "funding":
        for team in room["teams"].values():
            team["awards"].append(dict(id=item["id"], amount=event["value"], reason=event["title"]))
    after = world(room)
    update_conditions(room, before, after)
    uncertain = [team["name"] for team in room["teams"].values() if not feasibility(room, team, after)]
    if preview:
        field = event["field"]
        changes = [{"site":a["name"], "before":b[field], "after":a[field]}
                   for a,b in zip(after["sites"], before["sites"]) if field in a and a[field]!=b[field]]
        if field in before and before[field] != after[field]:
            changes.append(dict(site="Global", before=before[field], after=after[field]))
        if field == "funding":
            changes.append(dict(site="Award per company", before=0, after=event["value"]))
        no_effect = None
        if not changes:
            no_effect = ("No eligible sites on this map match the event’s target (" + event["terrain"] + ")."
                         if event["terrain"] and not event_targets(before,event)
                         else "This event leaves the current values unchanged.")
        return dict(changes=changes, uncertain=uncertain, blockers=blockers, no_effect=no_effect)
    require(not uncertain or data.get("override") is True,
            "Feasibility uncertain for " + ", ".join(uncertain) + ". Explicit override required.")
    room["bulletin"] = event
    invalidate(room, previous)


def update_conditions(room, before, after):
    conditions = room.setdefault("conditions",{})
    for old,new in zip(before["sites"],after["sites"]):
        if any(old[key]!=new[key] for key in ("capacity","approval","threshold")):
            conditions[new["id"]] = conditions.get(new["id"],0)+1


def capture_scores(room):
    return {key: proposal_choices(room, team) for key,team in room["teams"].items()}


def invalidate(room, previous):
    for key,team in room["teams"].items():
        current = proposal_choices(room, team)
        team["votes"] = {pid:choice for pid,choice in team["votes"].items()
                         if previous[key].get(choice) == current.get(choice)}


def rank(room):
    eligible = [row for row in standings(room) if row["valid"]]
    if not eligible:
        return []
    best = eligible[0]
    return [row["team"] for row in eligible if (row["net"],row["reserve"]) == (best["net"],best["reserve"])]


def archive(room):
    winners = set(room["winners"])
    return [
        dict(id=token(), date=time.strftime("%Y-%m-%d", time.localtime()), company=team["name"],
             participants=[p["name"] for p in room["players"].values() if p["team"] == key],
             class_label=room["class_label"], scenario=room["scenario"], difficulty=room["difficulty"],
             settings=room["settings"], budget=room["budget"], awards=team["awards"],
             events=room["events"], world=world(room), plan=team["official"], hearings={site: hearing_for(room,team,site) for site in team["official"]
                       if hearing_for(room,team,site)},
             score=score(room, team, team["official"]))
        for key,team in room["teams"].items() if key in winners
    ]


def host(room, action, data):
    phase = room["phase"]
    key = data.get("team")
    team = room["teams"].get(key)
    pid = data.get("player")
    p = room["players"].get(pid)
    if phase in {"final", "complete"}:
        require(action in {"display", "reopen", "finalize"}, "Final results are frozen")
    if action == "assign":
        require(phase == "lobby", "Team assignment is closed")
        room["team_count"] = integer(data.get("count", room["team_count"]), 1, 12)
        assign(room)
    elif action == "move":
        require(phase == "lobby" and p and team, "Select a lobby student and team")
        p["team"] = key
    elif action == "active":
        require(p and type(data.get("active")) is bool, "Select a student and attendance status")
        p["active"] = data["active"]
        if not p["active"] and p["team"]:
            room["teams"][p["team"]]["votes"].pop(pid, None)
            room["teams"][p["team"]]["name_votes"].pop(pid, None)
    elif action == "recover":
        require(p, "Select a student")
        secret = token()
        p["secret"] = digest(secret)
        return {"recovery": secret}
    elif action == "naming":
        require(phase == "lobby" and room["teams"] and all(roster(room,k) for k in room["teams"])
                and all(p["team"] for p in room["players"].values() if p["active"]),
                "Confirm attendance and fill every team first")
        room["phase"] = "naming"
    elif action == "resolve_name":
        require(phase == "naming" and team, "Select a naming ballot")
        name_result(room, key, data.get("choice"), data.get("name"))
    elif action == "tutorial":
        require(phase == "naming" and all(t.get("named") for t in room["teams"].values()),
                "Resolve each company name first")
        room["phase"] = "tutorial"
    elif action == "open":
        require(phase in {"tutorial", "checkpoint"}, "Open from tutorial or checkpoint")
        advance(room)
    elif action == "pause":
        require(phase == "round", "Timer requires an open round")
        pause(room)
    elif action == "resume":
        require(phase == "round" and room["deadline"] is None, "Pause the timer before resuming")
        start_clock(room)
    elif action == "extend":
        require(phase in {"round", "review"}, "No active round timer")
        running = room["deadline"] is not None
        pause(room)
        room["remaining"] += integer(data.get("seconds"), 1, 7200)
        if running:
            start_clock(room)
    elif action == "close":
        require(phase == "round", "Round is not open")
        pause(room)
        room["phase"] = "review"
        for key,team in room["teams"].items():
            team.update(resolved=False, runoff=None)
            eligible = {p for p,s in proposal_choices(room,team).items() if s["selectable"]}
            if any(c in eligible for v,c in team["votes"].items() if v in roster(room,key)):
                counts = totals(room,key,team["votes"],eligible)
                if max(counts.values()) > len(roster(room,key))/2 or len(eligible)>1:
                    resolve(room,key)
    elif action == "resolve":
        require(phase == "review" and team and not team.get("resolved"), "Team does not need resolution")
        resolve(room, key, data.get("choice"), data.get("provisional") is True)
    elif action == "checkpoint":
        require(phase == "review" and all(t.get("resolved") for t in room["teams"].values()), "Resolve all teams first")
        room["phase"] = "checkpoint"
    elif action == "reopen":
        require(phase in {"review", "checkpoint", "final"}, "Reopen from review, checkpoint or debrief")
        room.update(phase="round", show_standings=False, show_designs=False, results=[])
        for t in room["teams"].values():
            t.update(resolved=False, runoff=None, votes={})
        start_clock(room)
    elif action == "event":
        apply_event(room, data)
    elif action == "reverse":
        require(phase in {"round","checkpoint"}, "Reverse during a round or at a checkpoint")
        entry = next((e for e in room["events"] if e["id"]==data.get("instance")), None)
        require(entry and not entry.get("reversed") and entry["event"]["field"]!="funding", "Choose an unreversed modifier")
        previous = capture_scores(room)
        prior_world = world(room)
        entry["reversed"] = True
        update_conditions(room, prior_world, world(room))
        room["bulletin"] = dict(title=f'Reversal: {entry["event"]["title"]}', narrative="This modifier was withdrawn.")
        invalidate(room, previous)
    elif action == "fund":
        require(phase in {"round","review","checkpoint"}, "Funding requires an active round")
        recipients = data.get("teams")
        require(isinstance(recipients,list) and recipients and all(k in room["teams"] for k in recipients), "Choose funding recipients")
        award = dict(amount=integer(data.get("amount"), 1, 100_000_000), reason=label(data.get("reason"), 150), id=token())
        for k in set(recipients):
            room["teams"][k]["awards"].append(award)
    elif action == "hearing":
        require(phase in {"round","checkpoint","review"}, "Activate a hearing during an active round")
        site = next((s for s in room["scenario"]["sites"] if s["id"] == data.get("site")), None)
        require(site and not site["restriction"], "Choose a developable site")
        concern = label(data.get("concern") or site["concern"], 150)
        scenario = label(data["scenario"], 800) if data.get("scenario") else ""
        room["hearings"][site["id"]] = dict(concern=concern, scenario=scenario,
                                            opened_revision=room["revision"] + 1)
    elif action == "hearing_decision":
        require(phase in {"round","checkpoint","review"} and team, "Choose a team in an active round")
        site = data.get("site")
        decision = data.get("decision")
        require(site in room["hearings"] and decision in {"approve","revise","reject"}, "Select a hearing and outcome")
        plans = team["proposals"]
        choice = data.get("choice")
        plan = team["official"] if choice == "official" else plans.get(choice, {}).get("plan")
        require(plan and site in plan, "Choose a proposal that develops this site")
        result = score(room, team, plan)
        row = next(row for row in result["sites"] if row["site"]==site)
        team["hearings"][site] = dict(decision=decision, fingerprint=row["fingerprint"],
                                     opened_revision=room["hearings"][site]["opened_revision"])
        if team["official"]:
            result = score(room, team, team["official"])
            if result["valid"]:
                team["studies"].update(result["new_studies"])
    elif action == "challenge":
        room["challenge"] = label(data["text"], 350) if data.get("text") else ""
    elif action == "display":
        view = data.get("view","overview")
        require(view in {"overview","news","hearings","challenge","standings","results"}, "Choose display content")
        room.update(display=view, show_standings=data.get("standings") is True,
                    show_designs=phase=="final" and data.get("designs") is True)
    elif action == "end":
        require(phase == "checkpoint", "Finish from a checkpoint")
        for candidate in room["teams"].values():
            result = score(room, candidate, candidate["official"] or {})
            if result["valid"]:
                candidate["studies"].update(result["new_studies"])
        winners = rank(room)
        room.update(phase="final", winners=winners, results=standings(room), display="results")
    elif action == "finalize":
        require(phase == "final" and room["winners"], "No eligible winner. Reopen to recover.")
        return {"archive": archive(room)}
    else:
        raise ValueError("Unknown host action")
    return {}
