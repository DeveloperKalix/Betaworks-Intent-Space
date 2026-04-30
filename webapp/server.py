import argparse
import json
import threading
import time
import traceback
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse

from config import AUTONOMY_INTERVAL_SECONDS, DASHBOARD_CACHE_PATH, GAMEMASTER_INTERVAL_SECONDS, WEB_ROOT
from simulation_engine import (
    autonomy_status,
    build_autonomous_action,
    build_gamemaster_dilemma,
    build_pending_actions,
    gamemaster_status,
    read_manifest,
    sync_stats_from_updates,
)
from spacebase_client import compact_message, create_session, post_intent, read_enrollment, refresh_token


SPACEBASE_POST_LOCK = threading.Lock()


def scan_compact(space_session, space_id):
    return [compact_message(message) for message in space_session.scan_full(space_id).get("messages", [])]


def is_network_permission_error(error):
    text = str(error)
    if "WinError 10013" in text or "forbidden by its access permissions" in text:
        return True
    return isinstance(error, URLError) and "WinError 10013" in str(error.reason)


def api_error_payload(error):
    if is_network_permission_error(error):
        return 503, {
            "error": (
                "The local dashboard server is running without permission to reach Spacebase1. "
                "Restart it from Codex with network approval, or run it directly from a normal terminal."
            ),
            "code": "network_permission",
        }
    if isinstance(error, HTTPError) and error.code == 401:
        return 401, {
            "error": "Spacebase1 rejected the current token. Use Refresh Token, then reload.",
            "code": "token_expired",
        }
    return 500, {"error": str(error), "code": "server_error"}


def build_state():
    manifest = read_manifest()
    space_session = create_session()
    binding = space_session.verify_space_binding()
    enrollment = read_enrollment()

    campaign_messages = scan_compact(space_session, manifest["campaign"])
    updates = scan_compact(space_session, manifest["world_updates"])
    adjudication_messages = scan_compact(space_session, manifest["adjudication"])
    sim_state = sync_stats_from_updates(updates)

    civilizations = []
    activity = []
    for update in updates:
        if update.get("payload", {}).get("kind") == "gamemaster_dilemma":
            activity.append({**update, "activityKind": "gamemaster_dilemma", "label": "Gamemaster"})
        else:
            activity.append({**update, "activityKind": "world_update", "label": "World Update"})
    for message in adjudication_messages:
        if message.get("payload", {}).get("kind") == "adjudication_note":
            activity.append({**message, "activityKind": "adjudication", "label": "Adjudication"})

    for civilization in manifest["civilizations"]:
        messages = scan_compact(space_session, civilization["space"])
        reactions = [message for message in messages if message.get("payload", {}).get("kind") == "civilization_reaction"]
        autonomous_actions = [message for message in messages if message.get("payload", {}).get("kind") == "autonomous_faction_action"]
        for reaction in reactions:
            activity.append({
                **reaction,
                "activityKind": "civilization_reaction",
                "label": civilization["civilization"],
            })
        for action in autonomous_actions:
            activity.append({
                **action,
                "activityKind": "autonomous_faction_action",
                "label": civilization["civilization"],
            })
        civilizations.append({
            **civilization,
            "messages": messages,
            "reactions": reactions,
            "autonomousActions": autonomous_actions,
            "stats": sim_state["civilizations"].get(civilization["space"], {}),
        })

    activity.sort(key=lambda message: message.get("timestamp") or message.get("seq") or 0)
    state = {
        "manifest": manifest,
        "binding": {
            "declaredSpaceId": binding.get("declaredSpaceId"),
            "currentSpaceId": binding.get("currentSpaceId"),
            "visibleTopLevelIntents": binding.get("visibleTopLevelIntents", []),
        },
        "observatoryUrl": enrollment.get("observatory_url"),
        "campaignMessages": campaign_messages,
        "worldUpdates": updates,
        "adjudicationMessages": adjudication_messages,
        "activity": activity,
        "civilizations": civilizations,
        "simulation": {
            "turn": sim_state.get("turn", 0),
            "eventLog": sim_state.get("eventLog", []),
            "autonomy": autonomy_status(),
            "gamemaster": gamemaster_status(),
        },
    }
    DASHBOARD_CACHE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return state


def cached_state():
    if DASHBOARD_CACHE_PATH.exists():
        return json.loads(DASHBOARD_CACHE_PATH.read_text(encoding="utf-8"))
    return build_state()


def post_world_update(content, turn, severity):
    if not isinstance(content, str) or not content.strip():
        raise ValueError("World update content is required.")
    if severity not in {"low", "medium", "high", "critical"}:
        raise ValueError("Severity must be low, medium, high, or critical.")

    manifest = read_manifest()
    with SPACEBASE_POST_LOCK:
        space_session = create_session()
        update = post_intent(
            space_session,
            parent_id=manifest["world_updates"],
            content=content.strip(),
            payload={
                "kind": "user_world_update",
                "turn": turn,
                "severity": severity,
                "must_react": True,
                "reaction_instruction": (
                    "Each civilization should post an adaptation response in its own civilization space, "
                    "then the adjudication space should reconcile consequences."
                ),
            },
            step="webapp.user-world-update",
        )
        generated = advance_update(space_session, update)
    return {"update": update, "generated": generated}


def advance_update(space_session, update):
    generated = []
    posted_keys = []
    for action in build_pending_actions(update):
        generated.append(post_intent(
            space_session,
            parent_id=action["parent_id"],
            content=action["content"],
            payload=action["payload"],
            step=action["step"],
        ))
        posted_keys.append(action["key"])
    if posted_keys:
        from simulation_engine import mark_actions_posted

        mark_actions_posted(posted_keys)
    return generated


def advance_pending_updates():
    manifest = read_manifest()
    with SPACEBASE_POST_LOCK:
        space_session = create_session()
        generated = []
        for update in scan_compact(space_session, manifest["world_updates"]):
            generated.extend(advance_update(space_session, update))
    return {"generated": generated}


def post_autonomous_action(force=False):
    action = build_autonomous_action(force=force)
    if action is None:
        return {"generated": None, "status": autonomy_status()}
    with SPACEBASE_POST_LOCK:
        space_session = create_session()
        generated = post_intent(
            space_session,
            parent_id=action["parent_id"],
            content=action["content"],
            payload=action["payload"],
            step=action["step"],
        )
    return {"generated": generated, "status": autonomy_status()}


def post_gamemaster_dilemma(force=False):
    action = build_gamemaster_dilemma(force=force)
    if action is None:
        return {"generated": None, "status": gamemaster_status()}
    with SPACEBASE_POST_LOCK:
        space_session = create_session()
        dilemma = post_intent(
            space_session,
            parent_id=action["parent_id"],
            content=action["content"],
            payload=action["payload"],
            step=action["step"],
        )
        generated = advance_update(space_session, dilemma)
    return {"generated": dilemma, "followups": generated, "status": gamemaster_status()}


def autonomy_loop():
    time.sleep(6)
    while True:
        try:
            post_autonomous_action()
        except Exception:
            traceback.print_exc()
        time.sleep(max(5, AUTONOMY_INTERVAL_SECONDS // 3))


def gamemaster_loop():
    time.sleep(12)
    while True:
        try:
            post_gamemaster_dilemma()
        except Exception:
            traceback.print_exc()
        time.sleep(max(10, GAMEMASTER_INTERVAL_SECONDS // 3))


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_ROOT), **kwargs)

    def send_json(self, status, data):
        encoded = json.dumps(data, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def read_json(self):
        length = int(self.headers.get("content-length", "0"))
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def handle_error(self, error):
        traceback.print_exc()
        status, payload = api_error_payload(error)
        self.send_json(status, payload)

    def do_GET(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/state":
                self.send_json(200, build_state())
                return
            if path == "/api/cache":
                self.send_json(200, cached_state())
                return
            if path == "/api/health":
                self.send_json(200, {"ok": True})
                return
            if path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
        except Exception as error:
            self.handle_error(error)
            return
        return super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/world-update":
                body = self.read_json()
                self.send_json(200, post_world_update(body.get("content"), body.get("turn"), body.get("severity", "medium")))
                return
            if path == "/api/advance":
                self.send_json(200, advance_pending_updates())
                return
            if path == "/api/autonomy/tick":
                self.send_json(200, post_autonomous_action(force=True))
                return
            if path == "/api/gamemaster/tick":
                self.send_json(200, post_gamemaster_dilemma(force=True))
                return
            if path == "/api/refresh-token":
                self.send_json(200, refresh_token())
                return
        except Exception as error:
            self.handle_error(error)
            return
        self.send_json(404, {"error": "Not found"})


def main():
    parser = argparse.ArgumentParser(description="Run the Agentic Anthropology local dashboard.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    threading.Thread(target=autonomy_loop, daemon=True).start()
    threading.Thread(target=gamemaster_loop, daemon=True).start()
    print(f"Agentic Anthropology dashboard: http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
