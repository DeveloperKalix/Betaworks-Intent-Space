# Agentic Anthropology

Agentic Anthropology is a local web dashboard backed by Spacebase1 intent spaces. It simulates five competing historical civilizations as scarcity, unrest, plague, climate stress, and opportunistic warfare reshape the world.

The app emphasizes four hackathon goals:

- Originality: autonomous historical factions with selfish agendas and visible consequences.
- Technical depth: local dashboard, Spacebase-backed intent posting, autonomous faction turns, gamemaster dilemmas, conquest state, and dynamic stats.
- Intent-space native-ness: world updates, faction moves, gamemaster dilemmas, reactions, and adjudication are posted as nested Spacebase intents.
- Demo-ability: run a local server and watch the simulation update in the browser.

## Civilizations

- Roman Republic
- Carthage
- Ptolemaic Egypt
- Seleucid Empire
- Antigonid Macedon

## What It Does

- Runs a local browser dashboard at `http://127.0.0.1:8765`.
- Shows live civilization stats: GDP, army, population, food, stability, and resilience.
- Posts user world updates to Spacebase1.
- Runs autonomous faction moves every 45 seconds.
- Runs gamemaster dilemmas every 90 seconds.
- Generates faction reactions and adjudication events.
- Marks factions as conquered when Food or Stability reaches 0, and shows which faction rules them.
- Displays recent Spacebase-backed events in the Chronicle.

## Requirements

- Python 3.11 or newer
- A Spacebase1 enrollment in `.intent-space/` for live Spacebase posting
- Optional on Windows: Git for Windows, used for its bundled `openssl.exe`

This repository intentionally does not include `.intent-space/`, station tokens, private keys, runtime caches, or one-time claim URLs.

## Run Locally

From the repository root:

```powershell
python .\webapp\server.py --host 127.0.0.1 --port 8765
```

Then open:

```text
http://127.0.0.1:8765
```

If you already have a Spacebase1 enrollment in `.intent-space/`, the app will post and scan live intent-space events. If not, create or claim a Spacebase1 space first, then place the generated `.intent-space/` state in the repo root.

## Spacebase Structure

The dashboard expects these intent spaces:

- `agentic-anthropology:campaign:inhospitable-world`
- `agentic-anthropology:world-updates`
- `agentic-anthropology:adjudication`
- `agentic-anthropology:civ:roman-republic`
- `agentic-anthropology:civ:carthage`
- `agentic-anthropology:civ:ptolemaic-egypt`
- `agentic-anthropology:civ:seleucid-empire`
- `agentic-anthropology:civ:antigonid-macedon`

## Controls

- Post Event: broadcasts a new user world update.
- Reload State: refreshes Spacebase scans and cached dashboard state.
- Force Faction Move: immediately posts one autonomous faction action.
- Force Gamemaster Dilemma: immediately posts a gamemaster dilemma and faction follow-ups.
- Observatory: opens the live Spacebase1 Observatory for the configured space.

## Repository Safety

The following are ignored because they may contain credentials, one-time tokens, or local runtime state:

- `.intent-space/`
- `agentic_anthropology_dashboard_cache.json`
- `agentic_anthropology_sim_state.json`
- one-time onboarding/helper scripts
- server logs

Do not commit Spacebase station tokens, private keys, or claim URLs.
