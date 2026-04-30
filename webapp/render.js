import { eventIcons, profiles } from "./profiles.js";

export function formatNumber(value) {
  return new Intl.NumberFormat("en-US").format(value || 0);
}

function bar(label, value) {
  const bounded = Math.max(0, Math.min(100, Number(value || 0)));
  return `
    <div class="bar-row">
      <span>${label}</span>
      <strong>${bounded}</strong>
      <div class="bar-track"><div class="bar-fill" style="width:${bounded}%"></div></div>
    </div>
  `;
}

function threatPills(stats) {
  const threats = stats?.activeThreats || [];
  if (!threats.length) {
    return '<span class="threat calm">stable</span>';
  }
  return threats.map((threat) => `<span class="threat">${threat}</span>`).join("");
}

function ruleLine(stats) {
  if (!stats?.ruler || stats.ruler === stats.name) {
    return '<span class="rule-pill sovereign">Sovereign</span>';
  }
  const since = stats.ruledSince ? ` since turn ${stats.ruledSince}` : "";
  return `<span class="rule-pill occupied">Ruled by ${stats.ruler}${since}</span>`;
}

function eventKindLabel(kind) {
  const labels = {
    world_update: "World Update",
    gamemaster_dilemma: "Dilemma",
    civilization_reaction: "Reaction",
    autonomous_faction_action: "Faction Move",
    adjudication: "Adjudication",
  };
  return labels[kind] || "Event";
}

export function renderCivilizations(container, civilizations, query) {
  const filter = query.trim().toLowerCase();
  container.innerHTML = "";
  for (const civilization of civilizations) {
    const stats = civilization.stats || {};
    const profile = profiles[civilization.civilization] || { motto: "", icon: "/assets/sword.svg", accent: "#e7613d" };
    const searchable = `${civilization.civilization} ${profile.motto} ${(stats.activeThreats || []).join(" ")}`.toLowerCase();
    if (filter && !searchable.includes(filter)) {
      continue;
    }

    const actionStream = [...(civilization.reactions || []), ...(civilization.autonomousActions || [])]
      .sort((left, right) => (left.timestamp || left.seq || 0) - (right.timestamp || right.seq || 0));
    const latestAction = actionStream.at(-1);
    const latestTurn = latestAction?.payload?.turn;
    const card = document.createElement("article");
    card.className = "civ-card";
    if (stats.ruler && stats.ruler !== stats.name) {
      card.classList.add("occupied");
    }
    if (stats.food <= 0 || stats.stability <= 0) {
      card.classList.add("collapsed");
    }
    card.style.setProperty("--accent", profile.accent);
    card.innerHTML = `
      <div class="civ-head">
        <div class="emblem"><img src="${profile.icon}" alt=""></div>
        <div>
          <h3>${civilization.civilization}</h3>
          <p>${profile.motto}</p>
        </div>
      </div>
      <div class="stat-strip">
        <div><span>GDP</span><strong>&#8367;${formatNumber(stats.gdp)}k</strong></div>
        <div><span>Army</span><strong>${formatNumber(stats.military)}</strong></div>
        <div><span>Pop.</span><strong>${formatNumber(stats.population)}</strong></div>
      </div>
      <div class="rule-state">${ruleLine(stats)}</div>
      <div class="bars">
        ${bar("Food", stats.food)}
        ${bar("Stability", stats.stability)}
        ${bar("Resilience", stats.resilience)}
      </div>
      <div class="threats">${threatPills(stats)}</div>
      <p class="latest-turn"></p>
      <p class="last-event"></p>
      <p class="reaction-count">${actionStream.length} faction events posted</p>
    `;
    card.querySelector(".latest-turn").textContent = latestTurn ? `Latest move: Turn ${latestTurn}` : "Latest move: pending";
    card.querySelector(".last-event").textContent = latestAction?.content || stats.lastEvent || "Awaiting first shock.";
    container.append(card);
  }
}

export function renderActivity(container, activity) {
  container.innerHTML = "";
  if (!activity.length) {
    container.innerHTML = '<p class="empty">No world events posted yet.</p>';
    return;
  }
  for (const event of [...activity].reverse().slice(0, 18)) {
    const severity = event.payload?.severity || "medium";
    const turn = event.payload?.turn ? `Turn ${event.payload.turn}` : "Follow-up";
    const actorName = event.label || event.activityKind || "Event";
    const icon = profiles[event.label]?.icon || eventIcons[event.label] || "/assets/spear.svg";
    const target = event.payload?.targetFaction ? ` Targets ${event.payload.targetFaction}.` : "";
    const harm = event.payload?.rivalImpact?.summary ? ` ${event.payload.rivalImpact.summary}` : "";
    const item = document.createElement("article");
    item.className = `event-card severity-${severity} kind-${event.activityKind}`;
    item.innerHTML = `
      <div>
        <span class="event-title"><img src="${icon}" alt=""><strong></strong></span>
        <span class="event-label"></span>
      </div>
      <span class="turn-badge"></span>
      <p></p>
    `;
    item.querySelector("strong").textContent = actorName;
    item.querySelector(".turn-badge").textContent = turn;
    item.querySelector(".event-label").textContent = eventKindLabel(event.activityKind);
    item.querySelector("p").textContent = `${event.content}${target}${harm}`;
    container.append(item);
  }
}

export function renderMetrics(elements, data) {
  const threats = new Set();
  for (const civilization of data.civilizations || []) {
    for (const threat of civilization.stats?.activeThreats || []) {
      threats.add(threat);
    }
  }
  elements.turnMetric.textContent = `Turn ${data.simulation?.turn || 0}`;
  elements.eventMetric.textContent = String(data.activity?.length || data.worldUpdates?.length || 0);
  elements.threatMetric.textContent = String(threats.size);
}
