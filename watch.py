#!/usr/bin/env python3
"""
OVH VPS stock watcher.

Asks OVHcloud's public API (with the website configurator's own endpoint as
a fallback) which VPS plans can be ordered with Linux in which
datacenters, and sends a push notification via ntfy.sh when a plan becomes
available in a datacenter you care about.

Only Python's standard library is used, so there is nothing to install.

Configuration (environment variables, all optional except NTFY_TOPIC):
  NTFY_TOPIC        secret topic name for ntfy.sh (required to send pushes)
  NTFY_SERVER       ntfy server, default https://ntfy.sh
  OVH_SUBSIDIARY    OVH country shop, default PL
  PLANS             comma-separated plan codes, default
                    vps-2027-model2,vps-2027-model3,vps-2027-model4
  DATACENTERS       comma-separated datacenter names to watch, default
                    WAW,DE,GRA,RBX,SBG,UK,EU-SOUTH-MIL (EU + London)
  INCLUDE_LOCAL_ZONES  "1" to also watch Local Zone plans (fewer features)
  STATE_FILE        where to remember what was already available,
                    default state.json
  ALWAYS_NOTIFY     "1" to notify on every run while something is
                    available (default: only when something NEW appears)
  DRY_RUN           "1" to print instead of sending a notification
"""

from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from typing import Iterable

OFFICIAL_API = "https://eu.api.ovh.com/v1/vps/order/rule/datacenter"
API = "https://www.ovhcloud.com/eu/engine/api/v1/vps/order/rule/datacenter/aggregated"

DEFAULT_PLANS = "vps-2027-model2,vps-2027-model3,vps-2027-model4"
DEFAULT_DATACENTERS = "WAW,DE,GRA,RBX,SBG,UK,EU-SOUTH-MIL"

DC_NAMES = {
    "WAW": "Warszawa",
    "DE": "Limburg (DE)",
    "GRA": "Gravelines (FR)",
    "RBX": "Roubaix (FR)",
    "EU-WEST-RBX": "Roubaix (FR)",
    "SBG": "Strasbourg (FR)",
    "UK": "London / Erith (UK)",
    "EU-SOUTH-MIL": "Milano (IT)",
    "BHS": "Beauharnois (CA)",
    "SGP": "Singapore",
    "SYD": "Sydney",
    "YNM": "Mumbai",
}

PLAN_NAMES = {
    "vps-2027-model1": "VPS-1 (2 vCore, 4 GB)",
    "vps-2027-model2": "VPS-2 (4 vCore, 8 GB)",
    "vps-2027-model3": "VPS-3 (6 vCore, 12 GB)",
    "vps-2027-model4": "VPS-4 (8 vCore, 24 GB)",
}


def env_list(name: str, default: str) -> list[str]:
    raw = os.environ.get(name, "").strip() or default
    return [item.strip() for item in raw.split(",") if item.strip()]


HEADERS = {
    "Accept": "application/json",
    "User-Agent": "ovh-vps-watch/1.0 (personal stock notifier)",
}


def _get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_availability(subsidiary: str, plans: Iterable[str]) -> dict:
    """Ask OVH's public API (no account needed) for each plan.

    Primary source: the documented API, one call per plan.
    Fallback: the aggregated endpoint the website's configurator uses.
    Both return the same {"models": [{"planCode", "datacenters": [...]}]} shape.
    """
    plans = list(plans)
    try:
        models = []
        for plan in plans:
            query = urllib.parse.urlencode({"ovhSubsidiary": subsidiary, "planCode": plan})
            data = _get_json(f"{OFFICIAL_API}?{query}")
            models.append({"planCode": plan, "datacenters": data.get("datacenters", [])})
        return {"models": models}
    except Exception as exc:
        print(f"Official API failed ({exc}), trying website endpoint", file=sys.stderr)
        query = urllib.parse.urlencode({"ovhSubsidiary": subsidiary, "planCodes": ",".join(plans)})
        return _get_json(f"{API}?{query}")


def find_available(
    data: dict, plans: Iterable[str], datacenters: Iterable[str]
) -> list[dict]:
    """Return one entry per (plan, datacenter) that can be ordered with Linux."""
    wanted_plans = set(plans)
    wanted_dcs = {dc.upper() for dc in datacenters}
    found: dict[tuple[str, str], dict] = {}

    for model in data.get("models", []):
        plan = model.get("planCode", "")
        if plan not in wanted_plans:
            continue
        for dc in model.get("datacenters", []):
            name = str(dc.get("datacenter", "")).upper()
            is_local_zone = "-LZ-" in name or plan.endswith(".LZ")
            short = name.rsplit("-", 1)[-1]  # "EU-WEST-RBX" -> "RBX"
            if not is_local_zone and name not in wanted_dcs and short not in wanted_dcs:
                continue
            if dc.get("linuxStatus") != "available":
                continue
            key = (plan, name)
            entry = found.setdefault(
                key,
                {
                    "plan": plan,
                    "datacenter": name,
                    "storage": set(),
                    "daysBeforeDelivery": dc.get("daysBeforeDelivery", 0),
                },
            )
            entry["storage"].add("remote" if dc.get("remoteStorage") else "local")

    result = []
    for entry in found.values():
        entry["storage"] = sorted(entry["storage"])
        result.append(entry)
    result.sort(key=lambda e: (e["plan"], e["datacenter"]))
    return result


def key_of(entry: dict) -> str:
    return f"{entry['plan']}@{entry['datacenter']}"


def load_state(path: str) -> set[str]:
    try:
        with open(path, encoding="utf-8") as fh:
            return set(json.load(fh).get("available", []))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def save_state(path: str, keys: Iterable[str]) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"available": sorted(keys)}, fh, indent=2)


def describe(entry: dict) -> str:
    plan = PLAN_NAMES.get(entry["plan"].removesuffix(".LZ"), entry["plan"])
    if entry["plan"].endswith(".LZ"):
        plan += " [Local Zone]"
    dc = DC_NAMES.get(entry["datacenter"], entry["datacenter"])
    storage = "/".join(entry["storage"])
    return f"{plan} — {dc} (storage: {storage})"


def configurator_url(subsidiary: str, plan: str) -> str:
    country = subsidiary.lower()
    return f"https://www.ovhcloud.com/{country}/vps/configurator/?planCode={plan.removesuffix('.LZ')}"


def notify(entries: list[dict], subsidiary: str) -> None:
    lines = [describe(e) for e in entries]
    body = "Available now with Linux:\n" + "\n".join(f"• {line}" for line in lines)
    title = f"OVH VPS in stock: {len(entries)} option(s)"
    click = configurator_url(subsidiary, entries[0]["plan"])

    if os.environ.get("DRY_RUN") == "1":
        print(f"[dry run] {title}\n{body}\nopen: {click}")
        return

    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        print("NTFY_TOPIC is not set, printing instead:\n" + body)
        return

    server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    request = urllib.request.Request(
        f"{server}/{urllib.parse.quote(topic)}",
        data=body.encode("utf-8"),
        method="POST",
        headers={
            "Title": title,
            "Priority": "urgent",
            "Tags": "rotating_light,computer",
            "Click": click,
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        print(f"Notification sent ({response.status}).")


def send_test_push() -> None:
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        print("TEST_PUSH requested but NTFY_TOPIC is not set.")
        return
    server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    request = urllib.request.Request(
        f"{server}/{urllib.parse.quote(topic)}",
        data="Test: the OVH VPS watcher is set up and can reach your phone.".encode("utf-8"),
        method="POST",
        headers={"Title": "OVH VPS watcher: test", "Tags": "white_check_mark"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        print(f"Test notification sent ({response.status}).")


def main() -> int:
    if os.environ.get("TEST_PUSH") == "1":
        send_test_push()

    subsidiary = os.environ.get("OVH_SUBSIDIARY", "PL").strip() or "PL"
    plans = env_list("PLANS", DEFAULT_PLANS)
    if os.environ.get("INCLUDE_LOCAL_ZONES") == "1":
        plans += [f"{p}.LZ" for p in plans if not p.endswith(".LZ")]
    datacenters = env_list("DATACENTERS", DEFAULT_DATACENTERS)
    state_file = os.environ.get("STATE_FILE", "state.json")

    try:
        data = fetch_availability(subsidiary, plans)
    except Exception as exc:  # network hiccups should not spam or crash loudly
        print(f"Could not fetch availability: {exc}", file=sys.stderr)
        return 0

    available = find_available(data, plans, datacenters)
    current = {key_of(e) for e in available}
    previous = load_state(state_file)
    new_keys = current - previous

    print(f"Watching {', '.join(plans)} in {', '.join(datacenters)}")
    if available:
        print("Available:\n" + "\n".join(f"  {describe(e)}" for e in available))
    else:
        print("Nothing available right now.")

    always = os.environ.get("ALWAYS_NOTIFY") == "1"
    to_notify = available if always else [e for e in available if key_of(e) in new_keys]
    if to_notify:
        notify(to_notify, subsidiary)

    save_state(state_file, current)
    return 0


if __name__ == "__main__":
    sys.exit(main())
