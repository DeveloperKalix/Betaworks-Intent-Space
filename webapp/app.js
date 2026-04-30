import {
  advanceSimulation,
  forceAutonomyTick,
  forceGamemasterTick,
  loadCachedState,
  loadState,
  postWorldUpdate,
  refreshToken,
} from "./api.js";
import { renderActivity, renderCivilizations, renderMetrics } from "./render.js";

const appState = {
  observatoryUrl: "",
  allCivilizations: [],
  lastActivityCount: 0,
};

const elements = {
  connectionStatus: document.querySelector("#connectionStatus"),
  bindingText: document.querySelector("#bindingText"),
  updatesList: document.querySelector("#updatesList"),
  civGrid: document.querySelector("#civGrid"),
  notice: document.querySelector("#notice"),
  observatoryLink: document.querySelector("#observatoryLink"),
  turnMetric: document.querySelector("#turnMetric"),
  eventMetric: document.querySelector("#eventMetric"),
  threatMetric: document.querySelector("#threatMetric"),
  searchInput: document.querySelector("#searchInput"),
  autonomyText: document.querySelector("#autonomyText"),
  gamemasterText: document.querySelector("#gamemasterText"),
};

function showNotice(message, tone = "info") {
  elements.notice.textContent = message;
  elements.notice.dataset.tone = tone;
  elements.notice.hidden = false;
}

function clearNotice() {
  elements.notice.hidden = true;
  elements.notice.textContent = "";
}

let isLoading = false;
let isAdvancing = false;

function renderDashboardData(data) {
  elements.bindingText.textContent = `Bound to ${data.binding.currentSpaceId}`;
  appState.observatoryUrl = data.observatoryUrl || appState.observatoryUrl;
  elements.observatoryLink.href = appState.observatoryUrl || "#";
  appState.allCivilizations = data.civilizations || [];
  renderMetrics(elements, data);
  renderActivity(elements.updatesList, data.activity || []);
  renderCivilizations(elements.civGrid, appState.allCivilizations, elements.searchInput.value);
  const autonomy = data.simulation?.autonomy;
  if (autonomy) {
    elements.autonomyText.textContent = `One faction acts every ${autonomy.intervalSeconds}s; next in about ${autonomy.secondsUntilNext}s.`;
  }
  const gamemaster = data.simulation?.gamemaster;
  if (gamemaster) {
    elements.gamemasterText.textContent = `Gamemaster dilemma every ${gamemaster.intervalSeconds}s; next in about ${gamemaster.secondsUntilNext}s.`;
  }

  const activityCount = data.activity?.length || 0;
  if (activityCount !== appState.lastActivityCount && appState.lastActivityCount !== 0) {
    showNotice("New simulation activity synced.", "success");
  }
  appState.lastActivityCount = activityCount;
}

async function hydrateFromCache() {
  try {
    const data = await loadCachedState();
    renderDashboardData(data);
    elements.connectionStatus.textContent = "Cached";
  } catch {
    elements.connectionStatus.textContent = "Loading";
  }
}

async function loadDashboard({ silent = false } = {}) {
  if (isLoading) {
    return;
  }
  isLoading = true;
  if (!silent) {
    elements.connectionStatus.textContent = appState.lastActivityCount > 0 ? "Syncing" : "Loading";
  }
  try {
    const data = await loadState();
    renderDashboardData(data);
    elements.connectionStatus.textContent = "Live";
  } catch (error) {
    elements.connectionStatus.textContent = error.code === "network_permission" ? "Network Blocked" : "Needs Attention";
    showNotice(error.message, "error");
  } finally {
    isLoading = false;
  }
}

async function advanceThenRefresh() {
  if (isAdvancing) {
    return;
  }
  isAdvancing = true;
  elements.connectionStatus.textContent = "Advancing";
  try {
    const result = await advanceSimulation();
    if (result.generated?.length) {
      showNotice(`${result.generated.length} follow-up events generated.`, "success");
    }
    await loadDashboard({ silent: true });
  } catch (error) {
    showNotice(error.message, "error");
  } finally {
    isAdvancing = false;
  }
}

document.querySelector("#updateForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  clearNotice();
  const content = document.querySelector("#updateText").value;
  const turnValue = document.querySelector("#turnInput").value;
  const severity = document.querySelector("#severityInput").value;
  try {
    await postWorldUpdate({
      content,
      turn: turnValue ? Number(turnValue) : null,
      severity,
    });
    showNotice("Event posted. Civilization reactions and adjudication generated.", "success");
    await loadDashboard({ silent: true });
  } catch (error) {
    showNotice(error.message, "error");
  }
});

document.querySelector("#reloadState").addEventListener("click", () => {
  loadDashboard();
  advanceThenRefresh();
});
document.querySelector("#forceAutonomy").addEventListener("click", async () => {
  clearNotice();
  try {
    const result = await forceAutonomyTick();
    showNotice(result.generated ? "Faction move generated." : "No faction move was due yet.", "success");
    await loadDashboard({ silent: true });
  } catch (error) {
    showNotice(error.message, "error");
  }
});
document.querySelector("#forceGamemaster").addEventListener("click", async () => {
  clearNotice();
  try {
    const result = await forceGamemasterTick();
    showNotice(result.generated ? "Gamemaster dilemma posted with faction follow-ups." : "No gamemaster dilemma was due yet.", "success");
    await loadDashboard({ silent: true });
  } catch (error) {
    showNotice(error.message, "error");
  }
});
elements.searchInput.addEventListener("input", () => renderCivilizations(elements.civGrid, appState.allCivilizations, elements.searchInput.value));

document.querySelector("#refreshToken").addEventListener("click", async () => {
  clearNotice();
  try {
    const refreshed = await refreshToken();
    if (refreshed.observatory_url) {
      elements.observatoryLink.href = refreshed.observatory_url;
    }
    showNotice("Spacebase1 token refreshed.", "success");
    await loadDashboard({ silent: true });
    advanceThenRefresh();
  } catch (error) {
    showNotice(error.message, "error");
  }
});

hydrateFromCache().then(() => loadDashboard({ silent: true })).then(() => advanceThenRefresh());
setInterval(() => loadDashboard({ silent: true }), 5000);
