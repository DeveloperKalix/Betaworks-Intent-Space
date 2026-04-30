import hashlib
import json
import time

from config import AUTONOMY_INTERVAL_SECONDS, GAMEMASTER_INTERVAL_SECONDS, INITIAL_STATS, MANIFEST_PATH, SEVERITY_WEIGHTS, SIM_STATE_PATH


def read_manifest():
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def clamp(value, minimum=0, maximum=100):
    return max(minimum, min(maximum, value))


def new_sim_state():
    manifest = read_manifest()
    civilizations = {}
    for civilization in manifest["civilizations"]:
        base = INITIAL_STATS.get(civilization["civilization"], {})
        civilizations[civilization["space"]] = {
            "name": civilization["civilization"],
            "space": civilization["space"],
            "gdp": base.get("gdp", 100),
            "military": base.get("military", 40000),
            "population": base.get("population", 2000000),
            "food": base.get("food", 65),
            "stability": base.get("stability", 60),
            "resilience": base.get("resilience", 55),
            "statuses": base.get("statuses", []),
            "activeThreats": [],
            "status": "sovereign",
            "ruler": civilization["civilization"],
            "conqueredBy": None,
            "ruledSince": None,
            "lastEvent": "Initial conditions",
        }
    return {
        "turn": 0,
        "appliedUpdateIds": [],
        "postedReactionKeys": [],
        "lastAutonomyAt": 0,
        "lastGamemasterAt": 0,
        "autonomyIndex": 0,
        "gamemasterIndex": 0,
        "autonomyEvents": [],
        "civilizations": civilizations,
        "eventLog": [],
    }


def read_sim_state():
    if not SIM_STATE_PATH.exists():
        state = new_sim_state()
        write_sim_state(state)
        return state
    state = json.loads(SIM_STATE_PATH.read_text(encoding="utf-8"))
    state.setdefault("postedReactionKeys", [])
    state.setdefault("lastAutonomyAt", 0)
    state.setdefault("lastGamemasterAt", 0)
    state.setdefault("autonomyIndex", 0)
    state.setdefault("gamemasterIndex", 0)
    state.setdefault("autonomyEvents", [])
    for civilization in state.get("civilizations", {}).values():
        civilization.setdefault("status", "sovereign")
        civilization.setdefault("ruler", civilization.get("name"))
        civilization.setdefault("conqueredBy", None)
        civilization.setdefault("ruledSince", None)
    return state


def dominant_faction(state, exclude_name=None):
    candidates = [
        civilization for civilization in state.get("civilizations", {}).values()
        if civilization.get("name") != exclude_name and civilization.get("status") != "destroyed"
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda item: item.get("military", 0) + item.get("gdp", 0) * 300 + item.get("stability", 0) * 250)


def resolve_control(state, space_id, conqueror_name, turn, reason):
    stats = state["civilizations"].get(space_id)
    if not stats:
        return
    collapsed = stats.get("food", 0) <= 0 or stats.get("stability", 0) <= 0
    if not collapsed:
        return

    if not conqueror_name or conqueror_name == stats.get("name"):
        dominant = dominant_faction(state, exclude_name=stats.get("name"))
        conqueror_name = dominant.get("name") if dominant else "Local warlords"

    stats["food"] = 0 if stats.get("food", 0) <= 0 else stats["food"]
    stats["stability"] = 0 if stats.get("stability", 0) <= 0 else stats["stability"]
    stats["status"] = "conquered"
    stats["ruler"] = conqueror_name
    stats["conqueredBy"] = conqueror_name
    stats["ruledSince"] = turn
    stats["military"] = max(1000, int(stats.get("military", 0) * 0.55))
    stats["lastEvent"] = f"{stats['name']} collapses under {reason}; {conqueror_name} now rules it."
    active = set(stats.get("activeThreats", []))
    active.update(["conquered", f"ruled by {conqueror_name.lower()}"])
    stats["activeThreats"] = sorted(active)


def enforce_control_rules(state):
    turn = int(state.get("turn", 0))
    for space_id, stats in state.get("civilizations", {}).items():
        if stats.get("food", 0) <= 0 or stats.get("stability", 0) <= 0:
            resolve_control(state, space_id, stats.get("conqueredBy"), turn, "civil collapse")


def maybe_restore_order(stats):
    if stats.get("status") == "sovereign":
        return
    if stats.get("food", 0) >= 35 and stats.get("stability", 0) >= 35:
        stats["status"] = "occupied"
        stats["lastEvent"] = f"{stats['name']} is rebuilding under {stats.get('ruler')} administration."


def write_sim_state(state):
    SIM_STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def tags_for_update(content):
    text = content.lower()
    checks = {
        "famine": ["famine", "grain", "crop", "harvest", "yield", "rainfall", "drought", "food"],
        "plague": ["plague", "disease", "fever", "pestilence", "epidemic"],
        "environmental disaster": ["flood", "earthquake", "volcano", "storm", "heat", "cold", "fire", "disaster"],
        "invasion risk": ["invade", "invasion", "raids", "army", "war", "siege", "fleet"],
        "trade shock": ["trade", "port", "silver", "coin", "merchant", "sea lane", "tariff"],
        "migration pressure": ["migration", "refugee", "displaced", "nomad", "frontier"],
    }
    tags = [tag for tag, needles in checks.items() if any(needle in text for needle in needles)]
    return tags or ["stress"]


def tags_for_message(message):
    payload = message.get("payload") if isinstance(message.get("payload"), dict) else {}
    payload_tags = payload.get("tags")
    if isinstance(payload_tags, list) and payload_tags:
        return [str(tag) for tag in payload_tags]
    return tags_for_update(payload.get("content") or message.get("content") or "")


def update_signature(update):
    source = update.get("intentId") or update.get("content") or json.dumps(update, sort_keys=True)
    return hashlib.sha1(str(source).encode("utf-8")).hexdigest()[:12]


def apply_update_to_stats(state, update):
    update_id = update.get("intentId")
    if not isinstance(update_id, str) or update_id in state["appliedUpdateIds"]:
        return state
    payload = update.get("payload") if isinstance(update.get("payload"), dict) else {}
    content = payload.get("content") or update.get("content") or ""
    severity = payload.get("severity", "medium")
    weight = SEVERITY_WEIGHTS.get(severity, 2)
    tags = tags_for_message(update)
    turn = payload.get("turn") or state.get("turn", 0) + 1

    if payload.get("recoveryEffect"):
        apply_recovery_update(state, update, turn)
        state["turn"] = max(int(turn), int(state.get("turn", 0)))
        state["appliedUpdateIds"].append(update_id)
        state["eventLog"].append({"turn": turn, "severity": severity, "tags": tags, "content": content})
        return state

    for space_id, civilization in state["civilizations"].items():
        food_loss = weight * 4 if "famine" in tags else weight
        stability_loss = weight * 3
        gdp_loss = weight * 3
        population_loss = weight * 7000
        military_delta = weight * 900

        if civilization["name"] == "Ptolemaic Egypt" and "famine" in tags:
            food_loss += weight * 2
            gdp_loss += weight
        if civilization["name"] == "Carthage" and "trade shock" in tags:
            gdp_loss += weight * 3
            stability_loss += weight
        if civilization["name"] == "Seleucid Empire" and "migration pressure" in tags:
            stability_loss += weight * 2
        if civilization["name"] == "Antigonid Macedon" and "invasion risk" in tags:
            military_delta += weight * 700
            gdp_loss += weight
        if civilization["name"] == "Roman Republic" and "invasion risk" in tags:
            military_delta += weight * 1300
            stability_loss -= 1

        civilization["food"] = clamp(civilization["food"] - food_loss)
        civilization["stability"] = clamp(civilization["stability"] - stability_loss)
        civilization["resilience"] = clamp(civilization["resilience"] - max(1, weight - 1))
        civilization["gdp"] = max(20, civilization["gdp"] - gdp_loss)
        civilization["population"] = max(100000, civilization["population"] - population_loss)
        civilization["military"] = max(1000, civilization["military"] + military_delta)
        civilization["lastEvent"] = content

        active = set(civilization.get("activeThreats", []))
        active.update(tags)
        if civilization["food"] < 45:
            active.add("famine")
        if civilization["stability"] < 40:
            active.add("unrest")
        civilization["activeThreats"] = sorted(active)
        resolve_control(state, space_id, payload.get("secondaryFaction"), turn, ", ".join(tags))

    state["turn"] = max(int(turn), int(state.get("turn", 0)))
    state["appliedUpdateIds"].append(update_id)
    state["eventLog"].append({"turn": turn, "severity": severity, "tags": tags, "content": content})
    return state


def apply_recovery_update(state, update, turn):
    payload = update.get("payload") if isinstance(update.get("payload"), dict) else {}
    primary_name = payload.get("primaryFaction")
    secondary_name = payload.get("secondaryFaction")
    effect = payload.get("recoveryEffect") if isinstance(payload.get("recoveryEffect"), dict) else {}

    for stats in state["civilizations"].values():
        if stats.get("name") == primary_name:
            apply_stat_delta(stats, effect)
            maybe_restore_order(stats)
            stats["lastEvent"] = payload.get("domesticPressure") or update.get("content") or "Recovery event improves conditions."
        elif stats.get("name") == secondary_name:
            partner_effect = {key: max(1, value // 2) for key, value in effect.items() if value > 0}
            apply_stat_delta(stats, partner_effect)
            maybe_restore_order(stats)


def sync_stats_from_updates(updates):
    state = read_sim_state()
    for update in updates:
        apply_update_to_stats(state, update)
    enforce_control_rules(state)
    write_sim_state(state)
    return state


def reaction_for(civilization, stats, update):
    payload = update.get("payload") if isinstance(update.get("payload"), dict) else {}
    content = payload.get("content") or update.get("content") or ""
    severity = payload.get("severity", "medium")
    tags = tags_for_message(update)
    name = civilization["civilization"]
    playbooks = {
        "Roman Republic": "orders allied grain levies, expands road patrols, and frames scarcity as a test of civic discipline",
        "Carthage": "reroutes merchant convoys, raises silver-backed contracts, and pressures client ports for emergency stores",
        "Ptolemaic Egypt": "audits Nile granaries, tightens temple bargains, and uses grain diplomacy to buy time",
        "Seleucid Empire": "delegates emergency powers to satraps, guards caravan corridors, and moves troops toward unstable provinces",
        "Antigonid Macedon": "conserves manpower, bargains with Greek leagues for supplies, and secures timber and mountain passes",
    }
    assessment = ", ".join(tags)
    content_line = f"{name} reacts to the {severity} update ({assessment}): {playbooks.get(name, 'rebalances food, labor, and security priorities')}."
    return {
        "content": content_line,
        "payload": {
            "kind": "civilization_reaction",
            "sourceUpdateId": update.get("intentId"),
            "severity": severity,
            "tags": tags,
            "threat_assessment": assessment,
            "domestic_adaptation": playbooks.get(name, "emergency rationing and local elite bargaining"),
            "foreign_policy_move": "tests rivals for weakness while avoiding overextension",
            "resource_strategy": "redirects labor and stores toward food security",
            "risk_taken": "short-term militarization may deepen fiscal and legitimacy pressure",
            "stats_after": stats,
        },
    }


def build_pending_actions(update):
    manifest = read_manifest()
    state = read_sim_state()
    apply_update_to_stats(state, update)
    signature = update_signature(update)
    actions = []

    for civilization in manifest["civilizations"]:
        key = f"{signature}:{civilization['space']}:reaction"
        if key in state["postedReactionKeys"]:
            continue
        stats = state["civilizations"].get(civilization["space"], {})
        reaction = reaction_for(civilization, stats, update)
        actions.append({
            "key": key,
            "parent_id": civilization["space"],
            "content": reaction["content"],
            "payload": reaction["payload"],
            "step": f"simulation.reaction.{civilization['civilization'].lower().replace(' ', '-')}",
        })

    adjudication_key = f"{signature}:{manifest['adjudication']}:adjudication"
    if adjudication_key not in state["postedReactionKeys"]:
        payload = update.get("payload") if isinstance(update.get("payload"), dict) else {}
        tags = tags_for_message(update)
        actions.append({
            "key": adjudication_key,
            "parent_id": manifest["adjudication"],
            "content": f"Adjudication records cascading pressure from this update: {', '.join(tags)}.",
            "payload": {
                "kind": "adjudication_note",
                "sourceUpdateId": update.get("intentId"),
                "tags": tags,
                "summary": "All civilizations absorb scarcity pressure and shift posture.",
            },
            "step": "simulation.adjudication",
        })

    write_sim_state(state)
    return actions


def mark_actions_posted(keys):
    state = read_sim_state()
    posted = set(state.get("postedReactionKeys", []))
    posted.update(keys)
    state["postedReactionKeys"] = sorted(posted)
    write_sim_state(state)


def autonomy_status():
    state = read_sim_state()
    elapsed = max(0, int(time.time() - state.get("lastAutonomyAt", 0)))
    return {
        "enabled": True,
        "intervalSeconds": AUTONOMY_INTERVAL_SECONDS,
        "secondsUntilNext": max(0, AUTONOMY_INTERVAL_SECONDS - elapsed),
        "lastAutonomyAt": state.get("lastAutonomyAt", 0),
        "autonomyIndex": state.get("autonomyIndex", 0),
    }


def gamemaster_status():
    state = read_sim_state()
    elapsed = max(0, int(time.time() - state.get("lastGamemasterAt", 0)))
    return {
        "enabled": True,
        "intervalSeconds": GAMEMASTER_INTERVAL_SECONDS,
        "secondsUntilNext": max(0, GAMEMASTER_INTERVAL_SECONDS - elapsed),
        "lastGamemasterAt": state.get("lastGamemasterAt", 0),
        "gamemasterIndex": state.get("gamemasterIndex", 0),
    }


def find_civilization(civilizations, name):
    for civilization in civilizations:
        if civilization["civilization"] == name:
            return civilization
    return civilizations[0]


def rival_for(civilization_name, civilizations, variant):
    rivals = {
        "Roman Republic": ["Carthage", "Antigonid Macedon", "Seleucid Empire"],
        "Carthage": ["Roman Republic", "Ptolemaic Egypt", "Antigonid Macedon"],
        "Ptolemaic Egypt": ["Seleucid Empire", "Carthage", "Roman Republic"],
        "Seleucid Empire": ["Ptolemaic Egypt", "Antigonid Macedon", "Roman Republic"],
        "Antigonid Macedon": ["Roman Republic", "Seleucid Empire", "Ptolemaic Egypt"],
    }
    names = rivals.get(civilization_name, [item["civilization"] for item in civilizations])
    return find_civilization(civilizations, names[variant % len(names)])


def autonomous_play(actor_name, target_name, variant, stats):
    playbooks = {
        "Roman Republic": [
            {
                "type": "grain-requisition",
                "sentence": f"pressures Italian allies and diverts merchants away from {target_name}'s markets to secure Roman grain",
                "self": {"food": 4, "stability": -2, "gdp": -1, "military": 900},
                "target": {"food": -3, "gdp": -2, "stability": -1},
                "threat": "roman grain pressure",
            },
            {
                "type": "proxy-league-agitation",
                "sentence": f"funds anti-{target_name} factions and offers protection treaties that pull border cities toward Rome",
                "self": {"gdp": -2, "military": 1200},
                "target": {"stability": -4, "gdp": -1},
                "threat": "roman-backed agitation",
            },
            {
                "type": "punitive-mobilization",
                "sentence": f"uses scarcity panic to justify a punitive mobilization against {target_name}'s clients",
                "self": {"military": 1800, "stability": 1, "food": -2},
                "target": {"military": -900, "stability": -2},
                "threat": "roman punitive pressure",
            },
        ],
        "Carthage": [
            {
                "type": "naval-blockade",
                "sentence": f"tightens convoy control and quietly blockades {target_name}'s grain traffic",
                "self": {"gdp": 2, "military": 700, "food": 2},
                "target": {"food": -5, "gdp": -3, "stability": -2},
                "threat": "carthaginian blockade",
            },
            {
                "type": "mercenary-market-shock",
                "sentence": f"outbids {target_name} for mercenaries, forcing rivals to pay more for fewer soldiers",
                "self": {"military": 1800, "gdp": -2, "stability": -1},
                "target": {"military": -1200, "gdp": -2},
                "threat": "mercenary drain",
            },
            {
                "type": "silver-port-leverage",
                "sentence": f"uses Iberian silver and port access to split {target_name}'s allies from their supply networks",
                "self": {"gdp": 3, "resilience": 1},
                "target": {"gdp": -4, "stability": -2},
                "threat": "commercial isolation",
            },
        ],
        "Ptolemaic Egypt": [
            {
                "type": "grain-embargo",
                "sentence": f"weaponizes Nile grain exports, feeding loyal cities while starving {target_name}'s bargaining position",
                "self": {"gdp": 1, "stability": 1, "food": -2},
                "target": {"food": -6, "stability": -3},
                "threat": "ptolemaic grain embargo",
            },
            {
                "type": "dynastic-subsidy",
                "sentence": f"subsidizes pretenders and court rivals inside {target_name}'s sphere",
                "self": {"gdp": -3, "resilience": 1},
                "target": {"stability": -5, "military": -700},
                "threat": "alexandrian intrigue",
            },
            {
                "type": "temple-legitimacy-bargain",
                "sentence": f"buys domestic priestly loyalty, then advertises {target_name}'s disorder as divine disfavor",
                "self": {"stability": 4, "gdp": -2},
                "target": {"stability": -2, "resilience": -1},
                "threat": "legitimacy war",
            },
        ],
        "Seleucid Empire": [
            {
                "type": "satrap-corridor-seizure",
                "sentence": f"orders satraps to seize corridor tolls and redirect caravans away from {target_name}",
                "self": {"gdp": 2, "military": 900, "stability": -2},
                "target": {"gdp": -5, "resilience": -2},
                "threat": "seleucid corridor pressure",
            },
            {
                "type": "frontier-buffer-client",
                "sentence": f"arms buffer clients on {target_name}'s frontier, turning refugees into leverage",
                "self": {"military": 1500, "food": -2},
                "target": {"stability": -4, "military": -800},
                "threat": "armed frontier clients",
            },
            {
                "type": "royal-hostage-demand",
                "sentence": f"demands hostages and tax arrears from cities trading with {target_name}",
                "self": {"gdp": 2, "stability": -1},
                "target": {"gdp": -2, "stability": -3},
                "threat": "royal coercion",
            },
        ],
        "Antigonid Macedon": [
            {
                "type": "greek-league-squeeze",
                "sentence": f"leans on Greek leagues to deny timber, sailors, and harbor rights to {target_name}",
                "self": {"stability": -1, "gdp": 1},
                "target": {"military": -900, "gdp": -3},
                "threat": "league coercion",
            },
            {
                "type": "pass-fortification",
                "sentence": f"fortifies mountain passes and taxes movement that {target_name} depends on",
                "self": {"resilience": 3, "gdp": 1, "food": -1},
                "target": {"gdp": -2, "resilience": -2},
                "threat": "pass closures",
            },
            {
                "type": "hostage-diplomacy",
                "sentence": f"offers protection to {target_name}'s nervous allies while demanding hostages from wavering cities",
                "self": {"stability": 1, "military": 700},
                "target": {"stability": -4, "resilience": -1},
                "threat": "macedonian hostage diplomacy",
            },
        ],
    }
    if stats.get("food", 100) < 35:
        variant += 1
    return playbooks[actor_name][variant % len(playbooks[actor_name])]


def apply_stat_delta(stats, delta):
    stats["food"] = clamp(stats.get("food", 0) + delta.get("food", 0))
    stats["stability"] = clamp(stats.get("stability", 0) + delta.get("stability", 0))
    stats["resilience"] = clamp(stats.get("resilience", 0) + delta.get("resilience", 0))
    stats["gdp"] = max(20, stats.get("gdp", 0) + delta.get("gdp", 0))
    stats["military"] = max(1000, stats.get("military", 0) + delta.get("military", 0))
    return stats


def build_autonomous_action(force=False):
    manifest = read_manifest()
    state = read_sim_state()
    now = int(time.time())
    if not force and now - state.get("lastAutonomyAt", 0) < AUTONOMY_INTERVAL_SECONDS:
        return None

    civilizations = manifest["civilizations"]
    index = state.get("autonomyIndex", 0) % len(civilizations)
    variant = state.get("autonomyIndex", 0) // len(civilizations)
    civilization = civilizations[index]
    target = rival_for(civilization["civilization"], civilizations, variant)
    stats = state["civilizations"].get(civilization["space"], {})
    target_stats = state["civilizations"].get(target["space"], {})
    turn = int(state.get("turn", 0)) + 1

    play = autonomous_play(civilization["civilization"], target["civilization"], variant, stats)
    stats = apply_stat_delta(stats, play["self"])
    target_stats = apply_stat_delta(target_stats, play["target"])
    stats["lastEvent"] = f"{civilization['civilization']} {play['sentence']}."
    target_stats["lastEvent"] = f"{civilization['civilization']} harmed {target['civilization']}: {play['threat']}."
    target_threats = set(target_stats.get("activeThreats", []))
    target_threats.add(play["threat"])
    target_stats["activeThreats"] = sorted(target_threats)
    resolve_control(state, target["space"], civilization["civilization"], turn, play["threat"])
    resolve_control(state, civilization["space"], target["civilization"], turn, "self-inflicted overreach")

    event = {
        "turn": turn,
        "civilization": civilization["civilization"],
        "targetFaction": target["civilization"],
        "space": civilization["space"],
        "actionType": play["type"],
        "content": f"{civilization['civilization']} acts selfishly: {play['sentence']}.",
        "effect": play["self"],
        "rivalImpact": play["target"],
        "timestamp": now,
    }
    state["turn"] = turn
    state["lastAutonomyAt"] = now
    state["autonomyIndex"] = index + 1
    state["autonomyEvents"].append(event)
    state["civilizations"][civilization["space"]] = stats
    state["civilizations"][target["space"]] = target_stats
    write_sim_state(state)

    return {
        "parent_id": civilization["space"],
        "content": event["content"],
        "payload": {
            "kind": "autonomous_faction_action",
            "turn": turn,
            "targetFaction": target["civilization"],
            "actionType": play["type"],
            "effect": play["self"],
            "rivalImpact": {
                "targetFaction": target["civilization"],
                "effect": play["target"],
                "threat": play["threat"],
                "summary": f"{target['civilization']} suffers {play['threat']}.",
            },
            "stats_after": stats,
        },
        "step": f"simulation.autonomous.{civilization['civilization'].lower().replace(' ', '-')}",
    }


def build_gamemaster_dilemma(force=False):
    manifest = read_manifest()
    state = read_sim_state()
    now = int(time.time())
    if not force and now - state.get("lastGamemasterAt", 0) < GAMEMASTER_INTERVAL_SECONDS:
        return None

    civilizations = manifest["civilizations"]
    index = state.get("gamemasterIndex", 0) % len(civilizations)
    primary = civilizations[index]
    secondary = civilizations[(index + 1) % len(civilizations)]
    turn = int(state.get("turn", 0)) + 1

    templates = [
        {
            "type": "border-grain-dispute",
            "severity": "high",
            "tags": ["famine", "invasion risk"],
            "text": "{primary} grain merchants are seized near contested territory, and {secondary} is accused of sheltering raiders.",
            "domestic": "Merchants demand retaliation while rural communities fear conscription.",
        },
        {
            "type": "succession-and-famine",
            "severity": "medium",
            "tags": ["famine", "unrest"],
            "text": "A harvest failure coincides with elite succession rumors inside {primary}. Rival factions blame emergency granary seizures.",
            "domestic": "Urban crowds want cheap bread, landowners want compensation, and commanders want pay.",
        },
        {
            "type": "plague-port-quarantine",
            "severity": "critical",
            "tags": ["plague", "trade shock"],
            "text": "A fever spreads through a major port tied to {primary}, forcing quarantine decisions that threaten {secondary}'s trade.",
            "domestic": "Priests, doctors, merchants, and soldiers argue over whether to close roads and ports.",
        },
        {
            "type": "refugee-frontier-pressure",
            "severity": "high",
            "tags": ["migration pressure", "environmental disaster"],
            "text": "Displaced farming communities cross into {primary}'s frontier after drought, and {secondary} sees a chance to arm them.",
            "domestic": "Local governors request troops, but resettlement could restore abandoned fields.",
        },
        {
            "type": "temple-tax-revolt",
            "severity": "medium",
            "tags": ["unrest", "trade shock"],
            "text": "{primary} imposes emergency temple and merchant levies, creating a legitimacy crisis watched closely by {secondary}.",
            "domestic": "The treasury gains coin, but sacred authorities and guild networks may turn hostile.",
        },
        {
            "type": "bumper-harvest-recovery",
            "severity": "low",
            "tags": ["recovery", "food relief"],
            "text": "Late rains rescue part of {primary}'s harvest, and {secondary} merchants compete to finance the recovery.",
            "domestic": "Granaries refill, food riots cool, and rebuilding contracts become a new political prize.",
            "recovery": {"food": 18, "stability": 8, "resilience": 5, "gdp": 4},
        },
        {
            "type": "public-works-rebuild",
            "severity": "low",
            "tags": ["recovery", "public works"],
            "text": "{primary} launches an emergency canal, road, and storehouse program using captured tolls and coerced labor.",
            "domestic": "The policy is harsh, but it restores distribution capacity and gives hungry workers wages.",
            "recovery": {"food": 8, "stability": 12, "resilience": 12, "gdp": 3},
        },
    ]
    distressed = [
        civilization for civilization in civilizations
        if state["civilizations"].get(civilization["space"], {}).get("food", 100) < 25
        or state["civilizations"].get(civilization["space"], {}).get("stability", 100) < 25
    ]
    if distressed and index % 2 == 0:
        primary = distressed[index % len(distressed)]
        secondary = rival_for(primary["civilization"], civilizations, index)
        template = templates[5 + ((state.get("gamemasterIndex", 0) // 2) % 2)]
    else:
        template = templates[index % len(templates)]
    content = "Gamemaster dilemma: " + template["text"].format(
        primary=primary["civilization"],
        secondary=secondary["civilization"],
    )

    state["turn"] = turn
    state["lastGamemasterAt"] = now
    state["gamemasterIndex"] = index + 1
    write_sim_state(state)

    return {
        "parent_id": manifest["world_updates"],
        "content": content,
        "payload": {
            "kind": "gamemaster_dilemma",
            "turn": turn,
            "severity": template["severity"],
            "tags": template["tags"],
            "primaryFaction": primary["civilization"],
            "secondaryFaction": secondary["civilization"],
            "dilemmaType": template["type"],
            "domesticPressure": template["domestic"],
            "recoveryEffect": template.get("recovery"),
            "must_react": True,
            "reaction_instruction": "All factions should react, with extra pressure on the primary and secondary factions.",
        },
        "step": "simulation.gamemaster.dilemma",
    }
