from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
WEB_ROOT = Path(__file__).resolve().parent
MANIFEST_PATH = ROOT / "agentic_anthropology_space_manifest.json"
SIM_STATE_PATH = ROOT / "agentic_anthropology_sim_state.json"
DASHBOARD_CACHE_PATH = ROOT / "agentic_anthropology_dashboard_cache.json"
AGENT_NAME = "Agentic Anthropology"
SPACEBASE_ORIGIN = "https://spacebase1.differ.ac"
AUTONOMY_INTERVAL_SECONDS = 45
GAMEMASTER_INTERVAL_SECONDS = 90

SEVERITY_WEIGHTS = {"low": 1, "medium": 2, "high": 3, "critical": 4}

INITIAL_STATS = {
    "Roman Republic": {
        "gdp": 118,
        "military": 76000,
        "population": 3900000,
        "food": 72,
        "stability": 66,
        "resilience": 61,
        "statuses": ["grain pressure"],
    },
    "Carthage": {
        "gdp": 134,
        "military": 52000,
        "population": 2600000,
        "food": 68,
        "stability": 63,
        "resilience": 67,
        "statuses": ["trade dependent"],
    },
    "Ptolemaic Egypt": {
        "gdp": 156,
        "military": 64000,
        "population": 7200000,
        "food": 88,
        "stability": 58,
        "resilience": 74,
        "statuses": ["nile watch"],
    },
    "Seleucid Empire": {
        "gdp": 148,
        "military": 83000,
        "population": 9400000,
        "food": 70,
        "stability": 49,
        "resilience": 55,
        "statuses": ["overextended"],
    },
    "Antigonid Macedon": {
        "gdp": 84,
        "military": 41000,
        "population": 1300000,
        "food": 63,
        "stability": 69,
        "resilience": 58,
        "statuses": ["manpower thin"],
    },
}
