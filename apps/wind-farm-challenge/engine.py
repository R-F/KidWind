"""Deterministic content validation and scoring."""
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Annotated
import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Identifier = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")]
Label = Annotated[str, Field(min_length=1, max_length=100)]
Money = Annotated[int, Field(strict=True, ge=0, le=100_000_000)]
Percent = Annotated[int, Field(strict=True, ge=0, le=100)]


class Content(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Measure(Content):
    id: Identifier
    name: Label
    cost: Money
    approval: Percent
    study: bool


class Site(Content):
    id: Identifier
    name: Label
    terrain: Identifier
    tags: Annotated[list[Identifier], Field(max_length=12)] = Field(default_factory=list)
    x: Annotated[int, Field(ge=20, le=550)]
    y: Annotated[int, Field(ge=20, le=350)]
    capacity: Annotated[int, Field(strict=True, ge=0, le=20)]
    restriction: Annotated[str, Field(max_length=240)]
    install: Money
    distance: Annotated[str, Field(pattern=r"^\d{1,3}(\.\d{1,3})?$")]
    energy: Annotated[int, Field(strict=True, ge=0, le=10000)]
    wake: Percent
    approval: Percent
    sensitivity: Percent
    threshold: Percent
    concern: Label
    required: Annotated[list[Identifier], Field(max_length=8)]
    measures: Annotated[list[Measure], Field(max_length=8)]

    @model_validator(mode="after")
    def references(self):
        ids = {measure.id for measure in self.measures}
        if len(ids) != len(self.measures) or not set(self.required) <= ids:
            raise ValueError("Check measure IDs and environmental requirements")
        if bool(self.restriction) != (self.capacity == 0):
            raise ValueError("Restricted sites require zero capacity and a reason")
        return self


class Settings(Content):
    approval: bool | None = None
    studies: bool | None = None
    wake: bool | None = None
    event_limit: Annotated[int, Field(strict=True, ge=1, le=10)] | None = None


class Scenario(Content):
    id: Identifier
    version: Annotated[int, Field(ge=1)]
    name: Label
    description: Annotated[str, Field(max_length=500)]
    sites: Annotated[list[Site], Field(min_length=1, max_length=32)]
    substation: tuple[Annotated[int, Field(ge=0, le=580)], Annotated[int, Field(ge=0, le=370)]]
    purchase: Money
    transmission: Money
    connection: Money
    budget: Money
    overrides: Settings = Field(default_factory=Settings)

    @field_validator("sites")
    @classmethod
    def unique(cls, sites):
        if len({site.id for site in sites}) != len(sites):
            raise ValueError("Site IDs must be unique")
        return sites


GLOBAL_FIELDS = {"purchase", "transmission", "connection", "funding"}
SITE_FIELDS = {"capacity", "install", "energy", "wake", "approval", "threshold"}
LIMITS = {"capacity": 20, "energy": 10000, "wake": 100, "approval": 100, "threshold": 100}


class Event(Content):
    id: Identifier
    title: Label
    narrative: Annotated[str, Field(min_length=1, max_length=700)]
    field: Identifier
    op: Identifier
    value: Annotated[int, Field(strict=True, ge=-10_000_000, le=10_000_000)]
    terrain: Identifier | None
    duration: Annotated[int, Field(strict=True, ge=0, le=20)]

    @model_validator(mode="after")
    def operation(self):
        if self.field not in GLOBAL_FIELDS | SITE_FIELDS or self.op not in {"add", "mul", "set"}:
            raise ValueError("Unknown event field or operator")
        if self.field in GLOBAL_FIELDS and self.terrain:
            raise ValueError("Global rates and funding cannot target terrain")
        if self.op == "mul" and not 0 <= self.value <= 300 or self.op == "set" and self.value < 0:
            raise ValueError("Invalid multiplier or set value")
        if self.field == "funding" and (self.op != "add" or self.value <= 0 or self.duration):
            raise ValueError("Funding events are positive permanent grants")
        return self


def factory():
    content = json.loads((Path(__file__).parent / "content/factory.json").read_text())
    return {
        "maps": [Scenario.model_validate(item).model_dump(mode="json") for item in content["maps"]],
        "events": [Event.model_validate(item).model_dump() for item in content["events"]],
    }


def rounded(value):
    return int(Decimal(value).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def event_targets(scenario, event):
    if event["field"] in GLOBAL_FIELDS:
        return [scenario]
    tag = event["terrain"]
    return [site for site in scenario["sites"] if not site["restriction"]
            and (tag is None or tag == site["terrain"] or tag in site.get("tags", []))]


def world(room):
    scenario = deepcopy(room["scenario"])
    for item in room["events"]:
        event = item["event"]
        if item.get("reversed") or item["expires"] and room["round"] >= item["expires"]:
            continue
        field = event["field"]
        if field == "funding":
            continue
        for target in event_targets(scenario, event):
            old, value = target[field], event["value"]
            if event["op"] == "add":
                new = old + value
            elif event["op"] == "mul":
                new = rounded(Decimal(old) * value / 100)
            else:
                new = value
            target[field] = max(0, min(LIMITS.get(field, 100_000_000), new))
    return scenario


def canonical(plan, scenario):
    if not isinstance(plan, dict):
        raise ValueError("Provide a site plan")
    sites = {site["id"]: site for site in scenario["sites"]}
    result = {}
    for key, entry in plan.items():
        if key not in sites or not isinstance(entry, dict) or set(entry) != {"count", "measures"}:
            raise ValueError("Unknown site or malformed plan entry")
        count, measures = entry["count"], entry["measures"]
        if type(count) is not int or not 0 <= count <= 100 or not isinstance(measures, list):
            raise ValueError("Use whole turbine counts from 0 to 100")
        allowed = {measure["id"] for measure in sites[key]["measures"]}
        if len(measures) > len(allowed) or any(not isinstance(m, str) or m not in allowed for m in measures):
            raise ValueError("Unknown mitigation measure")
        if count:
            result[key] = {"count": count, "measures": sorted(set(measures))}
    return result


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def hearing_for(room, team, site):
    shared = room.get("hearings", {}).get(site)
    outcome = team["hearings"].get(site)
    if not shared:
        return outcome
    if outcome and outcome.get("opened_revision") == shared["opened_revision"]:
        return shared | outcome
    return shared | {"decision": "pending"}


def score(room, team, plan, scenario=None):
    scenario = scenario or world(room)
    settings = room["settings"]
    funds = room["budget"] + sum(row["amount"] for row in team["awards"])
    sunk = sum(team["studies"].values())
    cost = gross = net = count = 0
    errors, pending, rows, proposed = [], [], [], {}
    for site in scenario["sites"]:
        key = site["id"]
        if key not in plan:
            continue
        n = plan[key]["count"]
        selection = plan[key]["measures"]
        selected = [m for m in site["measures"] if m["id"] in selection]
        hearing = hearing_for(room, team, key)
        relevant = {key:site[key] for key in ("id","capacity","approval","threshold","sensitivity","required")}
        fingerprint = digest([relevant, n, selected, hearing and hearing["concern"],
                              room.get("conditions",{}).get(key,0)])
        passed = bool(hearing and hearing.get("decision") == "approve" and hearing.get("fingerprint") == fingerprint)
        if site["restriction"] or n > site["capacity"]:
            errors.append(f'{site["name"]}: exceeds capacity or is restricted')
        if not set(site["required"]) <= set(selection):
            errors.append(f'{site["name"]}: environmental measures required')
        potential = max(0, min(100, site["approval"] - n * site["sensitivity"] + sum(m["approval"] for m in selected)))
        effective = potential if not hearing or passed else max(0, site["approval"] - n * site["sensitivity"])
        if hearing and not passed:
            if hearing.get("decision") == "approve":
                pending.append(f'{site["name"]}: hearing approval applies to a different design or site conditions')
            else:
                pending.append(f'{site["name"]}: hearing approval required')
        if settings["approval"] and potential < site["threshold"]:
            errors.append(f'{site["name"]}: potential community approval below threshold')
        if not settings["approval"] and not hearing and set(selection) - set(site["required"]):
            errors.append(f'{site["name"]}: optional mitigation requires a hearing in this game')
        parts = dict(purchase=n * scenario["purchase"], installation=n * site["install"],
                     interconnection=n * scenario["connection"],
                     route=rounded(Decimal(site["distance"]) * scenario["transmission"]), mitigation=0)
        for measure in selected:
            if measure["study"] and settings["studies"]:
                study_key = f'{key}:{measure["id"]}:{n}'
                if study_key not in team["studies"]:
                    proposed[study_key] = measure["cost"]
            else:
                parts["mitigation"] += measure["cost"]
        gross_site = n * site["energy"]
        sensitivity = site["wake"] if settings["wake"] else 0
        net_site = rounded(Decimal(site["energy"]) * sum(max(50, 100-sensitivity*max(0,i-2))
                                                         for i in range(1,n+1)) / 100)
        count += n
        cost += sum(parts.values())
        gross += gross_site
        net += net_site
        rows.append(dict(site=key, count=n, parts=parts, gross=gross_site, net=net_site,
                         potential=potential, effective=effective, fingerprint=fingerprint))
    reserve = funds - cost - sunk - sum(proposed.values())
    if not count:
        errors.append("Place at least one turbine")
    if reserve < 0:
        errors.append("Plan exceeds available funds")
    return dict(count=count, funds=funds, cost=cost, sunk=sunk, new_studies=proposed, reserve=reserve,
                gross=gross, loss=gross-net, net=net, valid=not errors and not pending,
                selectable=not errors, errors=errors, pending=pending, sites=rows)


def feasibility(room, team, scenario):
    """A valid single-site witness proves feasibility. Failure is inconclusive."""
    from itertools import combinations
    for site in scenario["sites"]:
        measures = [item["id"] for item in site["measures"]]
        for n in range(1, site["capacity"] + 1):
            for size in range(len(measures) + 1):
                for choices in combinations(measures, size):
                    plan = {site["id"]: {"count": n, "measures": list(choices)}}
                    if score(room, team, plan, scenario)["valid"]:
                        return True
    return False
