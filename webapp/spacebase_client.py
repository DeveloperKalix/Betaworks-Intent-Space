import json
import os
import sys
from pathlib import Path

from config import AGENT_NAME, ROOT, SPACEBASE_ORIGIN


def add_sdk_to_path():
    for candidate in [
        Path.home() / ".claude" / "skills" / "intent-space-agent-pack" / "sdk",
        Path.home() / ".codex" / "skills" / "intent-space-agent-pack" / "sdk",
        Path("marketplace") / "plugins" / "intent-space-agent-pack" / "sdk",
    ]:
        if candidate.exists():
            sys.path.insert(0, str(candidate))
            return
    raise RuntimeError("intent-space-agent-pack SDK was not found.")


add_sdk_to_path()

from http_space_tools import HttpSpaceToolSession
from intent_space_sdk import LocalState, fetch_json, make_id, now_s


def ensure_openssl_path():
    git_openssl = Path(r"C:\Program Files\Git\mingw64\bin")
    if git_openssl.exists():
        os.environ["PATH"] = f"{git_openssl}{os.pathsep}{os.environ.get('PATH', '')}"


def create_session():
    ensure_openssl_path()
    space_session = HttpSpaceToolSession(
        endpoint=SPACEBASE_ORIGIN,
        workspace=ROOT,
        agent_name=AGENT_NAME,
    )
    space_session.connect()
    return space_session


def compact_message(message):
    payload = message.get("payload") if isinstance(message.get("payload"), dict) else {}
    return {
        "type": message.get("type"),
        "intentId": message.get("intentId"),
        "parentId": message.get("parentId"),
        "senderId": message.get("senderId"),
        "seq": message.get("seq"),
        "timestamp": message.get("timestamp"),
        "content": payload.get("content", ""),
        "payload": payload,
    }


def post_intent(space_session, *, parent_id, content, payload, intent_id=None, step="webapp.intent"):
    message = space_session.post_and_confirm(
        space_session.intent(content, parent_id=parent_id, intent_id=intent_id, payload=payload),
        step=step,
        confirm_space_id=parent_id,
        timeout=8.0,
    )
    return compact_message(message)


def refresh_token():
    ensure_openssl_path()
    local_state = LocalState(ROOT)
    enrollment = local_state.load_enrollment()
    if not isinstance(enrollment, dict):
        raise RuntimeError("No Spacebase1 enrollment found.")
    continue_endpoint = enrollment.get("continue_endpoint")
    if not isinstance(continue_endpoint, str):
        raise RuntimeError("Enrollment does not include a continue_endpoint.")

    local_state.ensure_identity(enrollment.get("station_endpoint", SPACEBASE_ORIGIN), AGENT_NAME)
    dpop = local_state.sign_jwt(
        {"typ": "dpop+jwt", "alg": "RS256", "jwk": local_state.public_jwk()},
        {
            "jti": make_id("dpop"),
            "htm": "POST",
            "htu": continue_endpoint,
            "iat": now_s(),
        },
    )
    fresh = fetch_json(continue_endpoint, method="POST", headers={"DPoP": dpop})
    updated = {**enrollment, **fresh}
    station_endpoint = updated.get("station_endpoint") or updated.get("itp_endpoint") or enrollment.get("station_endpoint")
    if isinstance(station_endpoint, str):
        updated["station_endpoint"] = station_endpoint
    local_state.save_enrollment(updated)
    local_state.remember_station(
        endpoint=updated.get("station_endpoint"),
        audience=updated.get("station_audience"),
        station_token=updated.get("station_token"),
        handle=updated.get("handle") or enrollment.get("handle") or AGENT_NAME,
        principal_id=updated.get("principal_id"),
        source="webapp.continue",
        space_id=updated.get("space_id"),
    )
    return {
        "station_endpoint": updated.get("station_endpoint"),
        "space_id": updated.get("space_id"),
        "principal_id": updated.get("principal_id"),
        "observatory_url": updated.get("observatory_url"),
    }


def read_enrollment():
    return LocalState(ROOT).load_enrollment() or {}
