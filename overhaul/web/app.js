"use strict";
const $ = (selector) => document.querySelector(selector);
function bookLabel(market) {
  return market.source === "FanLine Wire (FanDuel NJ)" ? "FanDuel NJ" : market.book;
}
const labels = {
  points: "Points",
  rebounds: "Rebounds",
  assists: "Assists",
  threes: "Threes",
  minutes: "Minutes",
  two_attempts: "Two-point attempts",
  three_attempts: "Three-point attempts",
  ft_attempts: "Free-throw attempts",
  touches: "Touches",
  potential_assists: "Potential assists",
  rebound_chances: "Rebound chances",
};
let state,
  selectedMinutes = null,
  activeRequest = 0,
  scenarioTimer,
  currentMatchup;
const escapeHtml = (value) =>
  String(value).replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const num = (value) => (value === null || value === undefined ? "—" : Number(value).toFixed(1));
const sampleMean = (m) => (m.games ? `${num(m.per_game)} <small>(${m.games}g)</small>` : "—");
const pct = (value) => (value === null || value === undefined ? "—" : `${(value * 100).toFixed(1)}%`);
async function loadEvidence() {
  try {
    const report = await request("/api/evidence");
    const replay = report.replay;
    $("#replay").innerHTML = replay?.graded
      ? table(
          [
            "Stat",
            "Model mean error (absolute)",
            ...(replay.unadjusted_model_mae ? ["Without opponent defense"] : []),
            "Last-ten mean error (absolute)",
            "80% interval coverage",
          ],
          Object.entries(replay.metrics).map(([stat, v]) => [
            labels[stat],
            num(v.model_mae),
            ...(replay.unadjusted_model_mae ? [num(replay.unadjusted_model_mae[stat])] : []),
            num(v.last10_mae),
            pct(v.interval80_coverage),
          ]),
        )
      : "No chronological review saved.";
    $("#replay-note").textContent = replay
      ? `${replay.from} through ${replay.through} · ${replay.graded} player appearances in ${replay.games} games. ${replay.basis}`
      : "";
    if (replay?.spatial_trial?.graded) {
      const trial = replay.spatial_trial;
      $("#replay").insertAdjacentHTML(
        "beforeend",
        table(
          ["Opponent adjustment", "Last-ten MAE", "With shot zones MAE"],
          Object.entries(trial.metrics).map(([stat, v]) => [
            labels[stat],
            v.baseline_mae.toFixed(3),
            v.matchup_mae.toFixed(3),
          ]),
        ),
      );
      $("#replay-note").textContent +=
        ` The shot-zone comparison fits opponent effects on ${trial.trained_appearances} earlier appearances and scores ${trial.graded} later appearances at the same volume.`;
    }
    const attempts = replay?.spatial_trial?.attempt_volume;
    if (attempts?.graded) {
      $("#replay").insertAdjacentHTML(
        "beforeend",
        table(
          ["Attempt volume", "Last-ten MAE", "Full adjustment MAE", "Fitted adjustment MAE", "Fitted weight"],
          [[
            "Three-point attempts",
            attempts.baseline_mae.toFixed(3),
            attempts.full_adjustment_mae.toFixed(3),
            attempts.matchup_mae.toFixed(3),
            pct(attempts.coefficient),
          ]],
        ),
      );
      $("#replay-note").textContent +=
        ` The attempts test covers ${attempts.graded} appearances in ${attempts.games} games. ` +
        `${attempts.fallback_appearances} used the baseline because matchup data was unavailable.`;
    }
    const rows = ["singles", "slices"].flatMap((kind) =>
      (report[kind] || []).map((x) => [
        kind,
        escapeHtml(x.model_version),
        x.predictions,
        x.games,
        num(x.multiclass_brier),
        pct(x.actual_quote_roi),
      ]),
    );
    $("#paper-evidence").innerHTML = rows.length
      ? table(["Picks", "Model", "Graded", "Games", "Brier score", "Paper ROI at quote"], rows)
      : escapeHtml(
          `${report.cards} saved cards · ${report.pending_or_ungraded} picks awaiting a final result.`,
        );
  } catch (e) {
    $("#paper-evidence").textContent = e.message;
  }
}
function showView(name) {
  if (name === "validation") loadEvidence();
  document.querySelectorAll(".view").forEach((view) => {
    view.hidden = view.id !== name;
  });
  document.querySelectorAll("[data-view]").forEach((button) => {
    const active = button.dataset.view === name;
    button.classList.toggle("active", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  document.body.classList.toggle("examining-player", name === "research");
  if (name === "research" && state) PropView.open();
  else PropView.leave();
}
document
  .querySelectorAll("[data-view]")
  .forEach((button) => button.addEventListener("click", () => showView(button.dataset.view)));
async function request(path, options, timeoutMs = 15000) {
  const controller = new AbortController(),
    timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(path, { ...options, signal: controller.signal });
    if (!response.ok) {
      const payload = await response.json().catch(() => null);
      const error = new Error(payload?.error || "The request could not be completed.");
      error.status = response.status;
      throw error;
    }
    return await response.json();
  } catch (error) {
    if (controller.signal.aborted) {
      throw new DOMException("Courtside took too long to respond.", "TimeoutError");
    }
    throw error;
  } finally {
    clearTimeout(timer);
  }
}
function table(headers, rows) {
  return `<table><thead><tr>${headers.map((h) => `<th scope="col">${escapeHtml(h)}</th>`).join("")}</tr></thead><tbody>${rows.map((row) => `<tr>${row.map((cell) => `<td>${cell}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
}
function post(path, payload) {
  return request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}
function fillPlayers() {
  const query = $("#player-query").value.trim().toLocaleLowerCase();
  const options = state.players.flatMap((p, i) => {
    const text =
      [p.name, p.team].filter(Boolean).join(" · ") +
      (p.historical ? " (history)" : p.pregame_closed ? " · Pregame closed" : p.status ? " · " + p.status : "");
    return text.toLocaleLowerCase().includes(query) ? [new Option(text, i)] : [];
  });
  $("#player").replaceChildren(...options);
}
function currentPlayer() {
  const value = $("#player").value;
  return value === "" ? null : state.players[Number(value)];
}
$("#player-query").addEventListener("input", () => {
  if (state) {
    fillPlayers();
    updatePlayer();
  }
});
function updatePlayer() {
  activeRequest++;
  clearTimeout(scenarioTimer);
  selectedMinutes = null;
  $("#shot-type").value = "all";
  $("#minutes-label").textContent = "Use historical role";
  const player = currentPlayer();
  PropView.playerChanged(player);
  const role = /^(G|PG|SG|Guard)(-|$)/i.test(player?.position || "")
    ? "guard"
    : /^(F|PF|SF|Forward)(-|$)/i.test(player?.position || "")
      ? "forward"
      : /^(C|Center)(-|$)/i.test(player?.position || "")
        ? "center"
        : "all";
  $("#three-role").value = role;
  $("#shooter-group").value = role === "all" ? "all" : role + "s";
  $("#teammates").replaceChildren();
  $("#run-research").disabled = !player;
  if (!player) {
    $("#price-panel").hidden = true;
    $("#research-result").hidden = true;
    $("#research-status").textContent = "No matching player.";
    return;
  }
  $("#price-panel").hidden = state.data_kind !== "observed" || player.historical || player.pregame_closed;
  $("#entry-message").textContent = "";
  const menus = Array.from(document.querySelectorAll("#pair-entry select"));
  menus.forEach((menu) => menu.replaceChildren());
  for (const market of state.markets.filter(
    (m) => m.game_id === player.game_id && m.player_id === player.id,
  )) {
    for (const side of ["over", "under"]) {
      const key = market.leg_keys?.[side];
      menus.forEach((menu) =>
        menu.add(new Option(`${bookLabel(market)} · ${side} ${market.line} ${labels[market.stat]}`, key)),
      );
    }
  }
  if (menus[1].options.length > 2) menus[1].selectedIndex = 2;
  $("#pair-entry").hidden = menus[0].options.length < 4;
  for (const id of player.teammates) {
    const label = document.createElement("label"),
      input = document.createElement("input");
    input.type = "checkbox";
    input.value = id;
    input.name = "absent";
    input.checked = player.inactive?.includes(id) || false;
    label.append(input, document.createTextNode(player.teammate_names?.[id] || id.replaceAll("-", " ")));
    $("#teammates").append(label);
  }
  if (!player.teammates.length) $("#teammates").textContent = "No verified availability history loaded.";
  $("#research-result").hidden = true;
  $("#research-status").textContent = "Choose an absence scenario, or examine the current baseline.";
}
function renderState() {
  const synthetic = state.data_kind === "synthetic";
  $("#workspace-label").textContent = synthetic ? "Synthetic demo" : "Local research";
  $("#notice-text").textContent = synthetic
    ? "Invented demonstration data. The interactions work; these players, prices and results are not real betting evidence."
    : state.recommendation_status;
  $("#refresh").hidden = synthetic;
  $("#refresh-fanduel").hidden = !state.fanline_enabled;
  const report = state.injury_report;
  $("#injury-note").textContent = report
    ? `Official injury report: ${new Date(report.published).toLocaleString("en-CA", { timeZone: "America/Toronto" })} ET. ${Date.parse(state.as_of) - Date.parse(report.published) >= 7200000 ? "Expired. Refresh before using lineup assumptions." : "Confirmed outs are preselected in player research."}`
    : "";
  $("#games").replaceChildren(
    ...state.games.map((g) => {
      const member = state.players.find((p) => p.game_id === g.id);
      const item = document.createElement(member ? "button" : "div"),
        title = document.createElement("strong"),
        time = document.createElement("span");
      title.textContent = `${g.away} @ ${g.home}`;
      time.textContent =
        g.status === 3
          ? "Final"
          : g.status === 2
            ? "In progress"
            : new Date(g.starts_at).toLocaleTimeString("en-CA", {
                hour: "numeric",
                minute: "2-digit",
                timeZone: "America/Toronto",
              }) + " ET";
      item.append(title, time);
      if (member) {
        item.type = "button";
        item.addEventListener("click", () => PropView.choose(member));
      }
      return item;
    }),
  );
  $("#slate-date").textContent = `${state.slate_date} · ${state.card.timezone}`;
  $("#singles").innerHTML = [0, 1, 2]
    .map((index) => {
      const pick = state.card.singles[index];
      if (!pick)
        return `<article class="selection-slot"><p class="slot-label">Single ${index + 1}</p><h3>Awaiting qualified evidence</h3><p>Fresh two-sided prices and a validated forecast are required.</p></article>`;
      return `<article class="selection-slot"><p class="slot-label">Single ${index + 1}</p><h3>${escapeHtml(pick.market.player_name)}</h3><p>${escapeHtml(pick.side)} ${escapeHtml(pick.market.line)} ${escapeHtml(labels[pick.market.stat])} · ${Number(pick.decimal_odds).toFixed(2)}<br>${escapeHtml(bookLabel(pick.market))} · Estimated EV ${pct(pick.expected_return_per_unit)}</p></article>`;
    })
    .join("");
  if (state.card.slices.length)
    $("#slices").innerHTML = table(
      ["Player", "Anchor", "Paired prop", "Quote", "Stake"],
      state.card.slices.map((slice) => [
        escapeHtml(slice.anchor.market.player_name),
        `${escapeHtml(slice.anchor.side)} ${escapeHtml(slice.anchor.market.line)} ${escapeHtml(labels[slice.anchor.market.stat])}`,
        `${escapeHtml(slice.secondary.side)} ${escapeHtml(slice.secondary.market.line)} ${escapeHtml(labels[slice.secondary.market.stat])}`,
        Number(slice.decimal_odds).toFixed(2),
        `${slice.stake_units}u`,
      ]),
    );
  $("#market-count").textContent = `${state.markets.length} two-sided markets`;
  $("#market-table").innerHTML = state.markets.length
    ? table(
        ["Player", "Market", "Over", "Under", "Sportsbook", "Observed (ET)"],
        state.markets.map((m) => [
          `<button class="research-link" data-player="${escapeHtml(m.player_id)}" data-game="${escapeHtml(m.game_id)}">${escapeHtml(m.player_name)}</button>`,
          `${escapeHtml(labels[m.stat])} ${escapeHtml(m.line)}`,
          Number(m.over_odds).toFixed(2),
          Number(m.under_odds).toFixed(2),
          escapeHtml(bookLabel(m)),
          escapeHtml(
            new Date(m.observed_at).toLocaleTimeString("en-CA", {
              timeZone: "America/Toronto",
              hour: "numeric",
              minute: "2-digit",
            }),
          ),
        ]),
      )
    : '<p class="empty-table">No live markets have been imported. Open Player research to record both sides at your book.</p>';
  document.querySelectorAll(".research-link").forEach((button) =>
    button.addEventListener("click", () => {
      $("#player-query").value = "";
      fillPlayers();
      $("#player").value = state.players.findIndex(
        (p) => p.id === button.dataset.player && p.game_id === button.dataset.game,
      );
      updatePlayer();
      showView("research");
      $("#player").focus();
    }),
  );
  fillPlayers();
  $("#run-research").disabled = !state.players.length;
  $("#data-kind").textContent = synthetic ? "Synthetic fixtures only" : state.data_kind;
  $("#data-counts").innerHTML = Object.entries(state.counts)
    .map(
      ([name, value]) =>
        `<div class="metric"><span>${escapeHtml(name)}</span><strong>${escapeHtml(value)}</strong></div>`,
    )
    .join("");
  updatePlayer();
}
function scenarioChanged() {
  activeRequest++;
  clearTimeout(scenarioTimer);
  $("#run-research").disabled = false;
  $("#research-status").textContent = "Scenario changed; updating the comparison…";
  $("#research-result").hidden = true;
  scenarioTimer = setTimeout(() => {
    if (state?.players.length) $("#research-form").requestSubmit();
  }, 350);
}
$("#shot-type").addEventListener("change", scenarioChanged);
$("#shooter-group").addEventListener("change", scenarioChanged);
$("#focus-zone").addEventListener("change", renderShotFocus);

const positionNames = { all: "All players", guard: "Guards", forward: "Forwards", center: "Centers" };
const threeLabels = {
  all: "All threes",
  left_corner_three: "Left corner",
  right_corner_three: "Right corner",
  above_break_three: "Above the break",
  backcourt: "Backcourt",
  catch: "Catch and shoot",
  pull: "Pull-up",
  other: "Other / unclassified",
  very_tight: "Very tight (0–2 ft)",
  tight: "Tight (2–4 ft)",
  open: "Open (4–6 ft)",
  wide_open: "Wide open (6+ ft)",
  unknown: "Unclassified",
};

function renderThrees() {
  const report = currentMatchup?.threes;
  $("#three-panel").hidden = !report;
  if (!report) return;
  const player = currentPlayer(),
    role = $("#three-role").value,
    dim = $("#three-dimension").value;
  const unit = $("#three-unit").value,
    box = report.player.box;
  const split = document.querySelector('[name="absent"]:checked') ? " with the selected teammates out" : "";
  $("#three-summary").textContent = box.appearances
    ? `${player.name} made ${box.made} of ${box.attempts} threes (${pct(box.rows.all.pct)}) across ${box.appearances} games${split}. That’s ${num(box.made / box.appearances)} makes on ${num(box.attempts / box.appearances)} attempts per game. Threes accounted for ${pct(box.three_attempt_rate)} of field-goal attempts.`
    : `No verified shooting appearances for ${player.name}${split}.`;
  const samples = [
    [player.name, report.player, false],
    ["Other shooters", report.peers[role], false],
  ];
  if (report.opponent)
    samples.push(
      [report.opponent + " allowed", report.opponent_samples[role], true],
      ["Other defenses", report.league[role], true],
    );
  const keys = ["all", ...Object.keys(report.player[dim].rows)];
  const sampleFor = (group, key) => group[key === "all" ? "box" : dim];
  $("#three-table").innerHTML = table(
    ["Three-point shots", ...samples.map(([label]) => label)],
    keys.map((key) => [
      threeLabels[key],
      ...samples.map(([, group]) => {
        const s = sampleFor(group, key),
          r = s.rows[key];
        if (!s.appearances) return "—";
        const mix = key === "all" ? pct(s.three_attempt_rate) + " of FGA" : pct(r.share) + " of 3PA";
        return `${r.made}/${r.attempts} · ${pct(r.pct)}<br><small>${mix}</small>`;
      }),
    ]),
  );
  $("#three-coverage").textContent =
    "Cells show makes / attempts, shooting percentage and attempt share. " +
    samples
      .map(
        ([label, group]) =>
          `${label}: ${group[dim].classified}/${group.box.attempts} attempts assigned to named categories`,
      )
      .join(" · ") +
    ".";
  $("#three-unit").parentElement.hidden = !report.opponent;
  const rateLabel = unit === "100" ? "100 possessions" : unit === "36" ? "36 min" : "team game";
  $("#three-rates").innerHTML = table(
    [
      "3PM / 3PA",
      ...samples.map(([label, , defensive]) => label + " / " + (defensive ? rateLabel : "36 min")),
    ],
    keys.map((key) => [
      threeLabels[key],
      ...samples.map(([, group, defensive]) => {
        const row = sampleFor(group, key).rows[key];
        const suffix = defensive ? (unit === "team_game" ? "_team_game" : unit) : "36";
        return row["a" + suffix] == null ? "—" : num(row["m" + suffix]) + " / " + num(row["a" + suffix]);
      }),
    ]),
  );
  $("#three-evidence").textContent =
    samples
      .map(([name, group, defensive]) => {
        const s = group[dim];
        const pace = defensive
          ? `, ${s.possessions} offensive possessions in ${s.team_games} complete team-games`
          : "";
        return `${name}: ${s.appearances}/${group.box.appearances} appearances, ${num(s.minutes)} shooter minutes${pace}`;
      })
      .join(" · ") +
    ". Shooter comparisons use the selected position. The player follows the teammate filter. Each breakdown uses its own measured sample.";
  const style = $("#three-overlap-style").value;
  const range = ([lo, hi]) => (lo === hi ? String(lo) : lo + "–" + hi);
  $("#three-overlap").innerHTML = table(
    ["3PM / 3PA", ...samples.map(([label]) => label)],
    Object.keys(report.player.overlap.rows[style]).map((zone) => [
      threeLabels[zone],
      ...samples.map(([, group]) => {
        const joint = group.overlap;
        if (!joint.appearances) return "—";
        const cell = joint.rows[style][zone];
        return range(cell.made) + " / " + range(cell.attempts);
      }),
    ]),
  );
  $("#three-overlap-sample").textContent =
    samples
      .map(
        ([label, group]) =>
          `${label}: ${group.overlap.attempts}/${group.box.attempts} attempts in games with both complete sources`,
      )
      .join(" · ") + ".";
}
for (const id of ["#three-dimension", "#three-role", "#three-unit", "#three-overlap-style"])
  $(id).addEventListener("change", renderThrees);
const teamGameRate = (s) =>
  s.per_game_min === s.per_game_max
    ? num(s.per_game_min)
    : `${num(s.per_game_min)}–${num(s.per_game_max)}`;

function positionRateTable(report, positionLabel, unit) {
  return table(
    [
      positionLabel,
      `${report.opponent} ${unit} / game`,
      "Other defenses / game",
      `${report.opponent} ${unit} / 36`,
      "Other defenses / 36",
    ],
    report.rows.map((r) => [
      positionNames[r.position],
      teamGameRate(r.opponent),
      teamGameRate(r.league),
      num(r.opponent.per_36),
      num(r.league.per_36),
    ]),
  );
}

function renderScoring(matchup, player, hasAbsences) {
  const scoring = matchup?.scoring;
  $("#scoring-panel").hidden = !scoring;
  if (!scoring) return;
  const { opponent, player: sample, coverage } = scoring;
  $("#scoring-context").textContent =
    `${opponent} · ${matchup.season} · ${coverage.opponent.games} verified games`;
  const split = hasAbsences ? " with the selected teammates out" : "";
  let summary = sample.games
    ? `${player.name} averaged ${num(sample.per_game)} points per game and ${num(sample.per_36)} per 36 in ${sample.games} appearances${split} (${num(sample.minutes)} minutes).`
    : `No scoring appearances for ${player.name}${split} in this season’s sample.`;
  const role = scoring.rows.find((row) => row.position === sample.position);
  if (role && role.opponent.per_36 != null && role.league.per_36 != null) {
    const delta = role.opponent.per_36 - role.league.per_36;
    summary += ` ${positionNames[role.position]} scored ${num(role.opponent.per_36)} per 36 against ${opponent}, versus ${num(role.league.per_36)} against other defenses (${delta > 0 ? "+" : ""}${num(delta)}).`;
  }
  $("#scoring-player").textContent = summary;
  $("#scoring-table").innerHTML = positionRateTable(scoring, "Scoring position", "PTS");
  const evidence = (s) => `${s.points} pts / ${num(s.minutes)} min`;
  $("#scoring-samples").innerHTML = table(
    ["Scoring position", opponent + " sample", "Other defenses sample"],
    scoring.rows.map((r) => [positionNames[r.position], evidence(r.opponent), evidence(r.league)]),
  );
  const coverageText = (name, c) =>
    `${name} had full positions in ${c.fully_positioned_games}/${c.games} verified team-games. Unassigned players accounted for ${c.unassigned_points} points in ${num(c.unassigned_minutes)} minutes. ${c.unavailable_games} team-games lacked a reconciled scoring box.`;
  $("#scoring-coverage").textContent =
    coverageText(opponent, coverage.opponent) + " " + coverageText("Other defenses", coverage.league);
}

function renderRebounding(matchup, player, hasAbsences) {
  const report = matchup?.rebounding;
  $("#rebounding-panel").hidden = !report;
  if (!report) return;
  const { rebounds, rebound_chances: chances } = report;
  const opponent = rebounds.opponent;
  const boards = rebounds.player,
    tracked = chances.player;
  const split = hasAbsences ? " with the selected teammates out" : "";
  $("#rebounding-context").textContent =
    `${opponent} · ${matchup.season} · ${rebounds.coverage.opponent.games} opponent games`;
  $("#rebounding-player").textContent = boards.games
    ? `${player.name} averaged ${num(boards.per_game)} rebounds in ${boards.games} appearances${split} (${num(boards.minutes)} minutes). ` +
      (tracked.games
        ? `Tracking recorded ${num(tracked.per_game)} rebound chances per game across ${tracked.games} appearances.`
        : "Rebound chances are unavailable for those appearances.")
    : `No rebounding appearances for ${player.name}${split} in this season’s sample.`;
  const role = (metric) => metric.rows.find((r) => r.position === boards.position);
  const summaries = [
    [role(rebounds), "rebounds"],
    [role(chances), "chances"],
  ].flatMap(([r, label]) =>
    r?.opponent.per_36 == null || r?.league.per_36 == null
      ? []
      : [`${num(r.opponent.per_36)} vs ${num(r.league.per_36)} ${label}`],
  );
  $("#rebounding-role").textContent = summaries.length
    ? `${positionNames[boards.position]} averaged ${summaries.join(" and ")} per 36 player-minutes (${opponent} vs other opponents).`
    : "";
  const coverage = (name, side) => {
    const b = rebounds.coverage[side],
      c = chances.coverage[side];
    return `${name} had complete chance tracking in ${c.games}/${b.games} verified team-games (${c.partial_games} partial, ${c.missing_games} missing). Unassigned positions account for ${b.unassigned_rebounds} rebounds and ${num(c.unassigned_rebound_chances)} recorded chances. ${b.unavailable_games} team-games lacked a usable box.`;
  };
  $("#rebounding-coverage").textContent =
    coverage(opponent, "opponent") + " " + coverage("Other opponents", "league");
  const sample = (s, stat) => (s.minutes ? `${num(s[stat])} / ${num(s.minutes)} min` : "—");
  $("#rebounding-samples").innerHTML = table(
    [
      "Position",
      opponent + " REB / min",
      "Other REB / min",
      opponent + " chances / tracked min",
      "Other chances / tracked min",
    ],
    rebounds.rows.map((r, i) => {
      const c = chances.rows[i];
      return [
        positionNames[r.position],
        sample(r.opponent, "rebounds"),
        sample(r.league, "rebounds"),
        sample(c.opponent, "rebound_chances"),
        sample(c.league, "rebound_chances"),
      ];
    }),
  );
  renderReboundRates();
}

function renderReboundRates() {
  const report = currentMatchup?.rebounding;
  if (!report) return;
  const { rebounds, rebound_chances: chances } = report;
  const perGame = $("#rebounding-unit").value === "per_game";
  const rate = perGame ? teamGameRate : (s) => num(s.per_36);
  $("#rebounding-table").innerHTML = table(
    [
      "Position",
      rebounds.opponent + " REB",
      "Other opponents REB",
      rebounds.opponent + " chances",
      "Other opponents chances",
    ],
    rebounds.rows.map((r, i) => {
      const c = chances.rows[i];
      return [
        positionNames[r.position],
        rate(r.opponent),
        rate(r.league),
        rate(c.opponent),
        rate(c.league),
      ];
    }),
  );
  $("#rebounding-note").textContent = perGame
    ? "Each figure combines all players at that position on one team. Ranges show where totals could fall when a position is unknown. Chance averages use team-games with every participant tracked."
    : "Rates use pooled player-minutes at each position. Chance rates use only minutes from players with recorded chances.";
}
$("#rebounding-unit").addEventListener("change", renderReboundRates);

function renderAssists(matchup, player, hasAbsences) {
  const report = matchup?.assists;
  $("#assists-panel").hidden = !report;
  if (!report) return;
  const { player: sample, opponent, coverage } = report;
  $("#assists-context").textContent =
    `${opponent} · ${matchup.season} · ${coverage.opponent.games} opponent games`;
  const split = hasAbsences ? " with the selected teammates out" : "";
  const role = report.rows.find((row) => row.position === sample.position);
  let summary = sample.games
    ? `${player.name} averaged ${num(sample.per_game)} assists per game and ${num(sample.per_36)} per 36 across ${sample.games} appearances${split} (${num(sample.minutes)} minutes).`
    : `No assist sample for ${player.name}${split} in the loaded season games.`;
  if (role?.opponent.per_36 != null && role.league.per_36 != null) {
    summary += ` ${positionNames[role.position]} recorded ${num(role.opponent.per_36)} assists per 36 against ${opponent} and ${num(role.league.per_36)} against other defenses.`;
  }
  $("#assists-player").textContent = summary;
  $("#assists-table").innerHTML = positionRateTable(report, "Passer position", "AST");
  const describe = (name, c) =>
    `${name} had full positions in ${c.fully_positioned_games}/${c.games} verified team-games. ${c.unassigned_assists} assists had no assigned position. ${c.unavailable_games} team-games lacked a usable box.`;
  $("#assists-samples").textContent =
    describe(opponent, coverage.opponent) + " " + describe("Other defenses", coverage.league);
  const evidence = (s) => (s.minutes ? `${s.assists} AST / ${num(s.minutes)} min` : "—");
  $("#assists-minutes").innerHTML = table(
    ["Passer position", opponent + " sample", "Other defenses sample"],
    report.rows.map((r) => [positionNames[r.position], evidence(r.opponent), evidence(r.league)]),
  );
  const picker = $("#assist-passer-role");
  const identity = player.game_id + "/" + player.id;
  if (picker.dataset.player !== identity) {
    picker.dataset.player = identity;
    picker.value = sample.position || "all";
  }
  renderAssistLocations();
}

function renderAssistLocations() {
  const report = currentMatchup?.assists;
  if (!report) return;
  const row = report.rows.find((r) => r.position === $("#assist-passer-role").value);
  const columns = [report.player, row.opponent, row.league];
  const zones = {
    restricted_area: "Restricted area",
    paint: "Paint outside restricted area",
    mid_range: "Midrange",
    left_corner_three: "Left corner three",
    right_corner_three: "Right corner three",
    above_break_three: "Above-the-break three",
    backcourt: "Backcourt",
    unresolved: "Unresolved destination",
  };
  const cell = (sample, zone) => {
    if (!sample.minutes) return "—";
    const loc = sample.locations;
    if (zone !== "unresolved" && sample.assists && !loc.located) return "—";
    const n = zone === "unresolved" ? loc.unresolved : loc.zones[zone];
    return sample.assists ? `${n} (${pct(n / sample.assists)})` : "0";
  };
  const names = [currentPlayer().name, report.opponent + " allowed", "Other defenses"];
  $("#assist-locations").innerHTML = table(
    ["Basket zone", ...names],
    Object.entries(zones).map(([zone, name]) => [name, ...columns.map((sample) => cell(sample, zone))]),
  );
  const samples = columns.map(
    (sample, i) => `${names[i]} ${sample.locations.located}/${sample.assists}`,
  );
  $("#assist-location-sample").textContent =
    `Located / credited assists · ${samples.join(" · ")}. Each percentage uses all credited assists in its column. Zones describe the receiver’s made basket. The passer filter applies to the two defensive columns.`;
}
$("#assist-passer-role").addEventListener("change", renderAssistLocations);

function renderShotFocus() {
  const panel = $("#zone-summary");
  panel.replaceChildren();
  const m = currentMatchup;
  if (!m) return;
  const zone = m.zones.find((z) => z.zone === $("#focus-zone").value);
  const cohort = m.shooters === "all" ? "shooters" : m.shooters;
  const groups = [["player", currentPlayer().name, `other ${cohort}`]];
  if (m.opponent)
    groups.push(["defense", `${m.opponent} against ${cohort}`, `${cohort} against other defenses`]);
  for (const [key, name, comparison] of groups) {
    const measured = zone[key],
      peer = measured.reference,
      sample = m.samples[key];
    const line = document.createElement("p");
    const title = document.createElement("strong");
    title.textContent = name;
    line.append(title);
    if (sample.located) {
      line.append(
        ` · ${measured.attempts}/${sample.located} located attempts (${pct(measured.share)}).`,
      );
      if (measured.attempts) {
        const games = measured.games_with_attempt;
        line.append(
          ` Made ${measured.made}/${measured.attempts} (${pct(measured.fg_pct)}) across ${games} ${games === 1 ? "game" : "games"}.`,
        );
      }
      if (peer.share != null) {
        const finish = peer.attempts
          ? `, with ${peer.made}/${peer.attempts} made (${pct(peer.fg_pct)})`
          : "";
        line.append(
          ` For ${comparison}, the share was ${pct(peer.share)}${finish}. Above that share in ${measured.games_above_reference} of ${sample.games} measured games.`,
        );
      } else line.append(" League comparison unavailable.");
    } else line.append(" · No located attempts with the selected coverage.");
    panel.append(line);
  }
  const all = zone.all_types_allowed;
  if (all?.share != null) {
    const line = document.createElement("p");
    const comparison =
      all.reference.share == null
        ? ""
        : `, compared with ${pct(all.reference.share)} against other defenses`;
    line.textContent = `Across all shot types in this zone, ${cohort} took ${all.attempts}/${m.samples.all_allowed.located} located shots (${pct(all.share)}) against ${m.opponent}${comparison}.`;
    panel.append(line);
  }
}
$("#player").addEventListener("change", updatePlayer);
$("#teammates").addEventListener("change", scenarioChanged);
$("#minutes").addEventListener("input", (event) => {
  selectedMinutes = Number(event.target.value);
  $("#minutes-label").textContent = `${selectedMinutes} minutes`;
  scenarioChanged();
});
$("#reset-minutes").addEventListener("click", () => {
  selectedMinutes = null;
  $("#minutes-label").textContent = "Use historical role";
  scenarioChanged();
});
$("#research-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  clearTimeout(scenarioTimer);
  const player = currentPlayer();
  if (!player) return;
  const id = ++activeRequest;
  $("#run-research").disabled = true;
  $("#research-status").textContent = "Comparing the scenario and simulating connected outcomes…";
  try {
    const result = await request("/api/research", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        player_id: player.id,
        game_id: player.game_id,
        team_id: player.team_id,
        absent_teammates: [...document.querySelectorAll('[name="absent"]:checked')].map(
          (input) => input.value,
        ),
        projected_minutes: selectedMinutes,
        shot_type: $("#shot-type").value,
        shooters: $("#shooter-group").value,
      }),
    });
    if (id !== activeRequest) return;
    const groups = result.comparison.groups,
      hasAbsences = result.scenario.absent_teammates.length > 0;
    const left = hasAbsences ? groups.with : groups.all,
      right = hasAbsences ? groups.without : null;
    $("#comparison-sample").textContent = hasAbsences
      ? `${left.games} with (${num(left.minutes)} min) · ${right.games} without (${num(right.minutes)} min) · ${groups.other_or_unknown.games} other/unknown`
      : `${left.games} appearances · ${num(left.minutes)} total minutes`;
    const metrics = [
      "minutes",
      "points",
      "rebounds",
      "assists",
      "threes",
      "two_attempts",
      "three_attempts",
      "ft_attempts",
      "potential_assists",
      "rebound_chances",
      "touches",
    ];
    $("#scenario-table").innerHTML = table(
      [
        "Metric",
        hasAbsences ? "With / game" : "All / game",
        hasAbsences ? "Without / game" : "Scenario",
        hasAbsences ? "With / 36" : "All / 36",
        "Without / 36",
      ],
      metrics.map((metric) => [
        escapeHtml(labels[metric]),
        sampleMean(left.metrics[metric]),
        right ? sampleMean(right.metrics[metric]) : "—",
        num(left.metrics[metric].per_36),
        right ? num(right.metrics[metric].per_36) : "—",
      ]),
    );
    $("#projection-summary").innerHTML = Object.entries(result.projection?.mean || {})
      .map(
        ([metric, value]) =>
          `<div class="metric"><span>${escapeHtml(labels[metric])}</span><strong>${num(value)}</strong></div>`,
      )
      .join("");
    $("#projection-table").innerHTML = table(
      ["Market", "Model over", "Model under", "Push", "Over price", "Under price", "Market over*"],
      result.markets.map((item) => [
        `${escapeHtml(labels[item.market.stat])} ${escapeHtml(item.market.line)}`,
        pct(item.over.win_probability),
        pct(item.under.win_probability),
        pct(item.over.push_probability),
        Number(item.market.over_odds).toFixed(2),
        Number(item.market.under_odds).toFixed(2),
        pct(item.reference.over),
      ]),
    );
    const defense = result.projection?.opponent_defense;
    const defenseNote = Object.keys(defense?.inputs || {}).length
      ? `Adjusted for ${defense.opponent} defense.`
      : "Opponent data unavailable for this forecast.";
    $("#model-sample").textContent = !result.projection
      ? player.historical
        ? "Historical teammate comparison."
        : "At least three completed games are needed for a projection."
      : `${result.projection.games} games; ${num(result.projection.effective_games)} effective games after weighting. ${result.projection.matching_absence_games} exact absence matches. Projected minutes: ${num(result.projection.projected_minutes)}. ${defenseNote} Research only. *Market reference uses proportional margin removal and is conditional on no push for whole-number lines.`;
    renderScoring(result.matchup, player, hasAbsences);
    renderCorrelations(result.correlations);
    const matchup = result.matchup,
      zoneName = (value) => (value || "Unknown zone").replaceAll("_", " ");
    currentMatchup = matchup;
    $("#three-scenario").hidden = !hasAbsences;
    if (hasAbsences) {
      $("#three-scenario").textContent = [
        [left, "With"],
        [right, "Without"],
      ]
        .map(([group, label]) => {
          const s = group.three_point_shooting;
          return s?.attempts
            ? `${label}: ${s.made}/${s.attempts} (${pct(s.made / s.attempts)}) over ${group.games} games`
            : `${label}: ${group.games} games, no recorded three-point attempts`;
        })
        .join(" · ");
    }
    renderThrees();
    renderRebounding(matchup, player, hasAbsences);
    renderAssists(matchup, player, hasAbsences);
    renderShotFocus();
    $("#shot-sample").textContent = matchup
      ? [
          matchup.season,
          hasAbsences ? "Player with selected teammates out" : "All lineups",
          matchup.player_games + " measured player games",
          matchup.opponent ? matchup.opponent_games + " measured defense games" : null,
        ]
          .filter(Boolean)
          .join(" · ")
      : "";
    $("#shot-profile").innerHTML = matchup
      ? table(
          [
            "Zone",
            "Player share",
            "Player makes / attempts",
            ...(matchup.opponent
              ? [matchup.opponent + " allowed share", "Allowed makes / attempts"]
              : []),
          ],
          matchup.zones.map((z) => [
            zoneName(z.zone),
            pct(z.player.share),
            matchup.samples.player.located ? z.made + " / " + z.attempts : "—",
            ...(matchup.opponent
              ? [
                  pct(z.defense.share),
                  matchup.samples.defense.located ? z.allowed_made + " / " + z.allowed : "—",
                ]
              : []),
          ]),
        )
      : "Shot locations unavailable.";
    const passer = matchup?.player_assists;
    if (passer) {
      const identified = matchup.destinations.reduce((sum, d) => sum + d.assists, 0);
      $("#assist-recipient-coverage").textContent =
        `${identified} of ${passer.assists} credited assists have an identified recipient. ${passer.locations.located} also have a basket zone across ${passer.games} appearances.`;
    } else $("#assist-recipient-coverage").textContent = "";
    $("#assist-profile").innerHTML = matchup?.destinations.length
      ? table(
          ["Recipient", "Basket zone", "Assists"],
          matchup.destinations.map((d) => [escapeHtml(d.recipient), zoneName(d.zone), d.assists]),
        )
      : "No identified assisted baskets in this sample.";
    if (matchup) {
      const entries = [
        ["Player", matchup.samples.player],
        ["League peers", matchup.samples.player_peers],
      ];
      if (matchup.opponent)
        entries.push(
          [matchup.opponent + " defense", matchup.samples.defense],
          ["Other defenses", matchup.samples.other_defenses],
        );
      const coverage = entries.map(([name, s]) => name + " " + s.located + "/" + s.attempts).join(" · ");
      $("#coverage").textContent =
        "Share uses all located attempts with the selected source coverage. " +
        coverage +
        ". " +
        (matchup.shot_type === "pbp_pull_up"
          ? "Pull-ups require an explicit NBA play-by-play subtype. "
          : "") +
        (["catch_and_shoot", "pull_up"].includes(matchup.shot_type)
          ? "This view uses individual shot tags. The Three-point shooting section also covers NBA game totals and type-by-zone ranges. "
          : "") +
        (matchup.shooters !== "all"
          ? "Position uses the roster or game box. Attempts with unknown position are excluded from comparisons (" +
            (matchup.unknown_position_attempts.defense || 0) +
            " against this opponent, " +
            (matchup.unknown_position_attempts.league || 0) +
            " league-wide). "
          : "") +
        "The player comparison excludes the selected player. Defensive comparisons use shots against other teams. Assist destinations include all shot types.";
    } else $("#coverage").textContent = "";
    $("#research-result").hidden = false;
    $("#research-status").textContent =
      "Scenario updated. These estimates are experimental and do not populate the betting card.";
  } catch (error) {
    if (id === activeRequest) $("#research-status").textContent = error.message;
  } finally {
    if (id === activeRequest) $("#run-research").disabled = false;
  }
});
async function openWorkspace() {
  const retry = $("#retry-workspace"), notice = $("#notice"), message = $("#notice-text");
  retry.hidden = true;
  notice.classList.remove("error");
  message.textContent = "Loading the workspace…";
  try {
    let initial;
    try {
      initial = await request("/api/state");
    } catch (error) {
      const interrupted = error instanceof TypeError || ["TimeoutError", "AbortError"].includes(error.name);
      if (!interrupted && ![408, 502, 503, 504].includes(error.status)) throw error;
      message.textContent = "Reconnecting to Courtside…";
      await new Promise(resolve => setTimeout(resolve, 750));
      initial = await request("/api/state", undefined, 30000);
    }
    state = initial;
    renderState();
    $("#slate").hidden = false;
    PropView.start();
    $("nav").inert = false;
  } catch (error) {
    state = undefined;
    $("#slate").hidden = true;
    notice.classList.add("error");
    message.textContent = error.name === "TimeoutError" ? error.message :
      error.name === "AbortError" || error instanceof TypeError ? "The connection to Courtside was interrupted." :
      "Courtside couldn’t load the workspace.";
    retry.hidden = false;
  }
}
$("#retry-workspace").addEventListener("click", openWorkspace);
openWorkspace();

for (const [id, kind] of [
  ["market-entry", "market"],
  ["pair-entry", "pair"],
]) {
  document.getElementById(id).addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget,
      p = currentPlayer(),
      button = form.querySelector("button");
    button.disabled = true;
    const entry = Object.fromEntries(new FormData(form));
    const payload =
      kind === "market"
        ? { ...entry, kind, game_id: p.game_id, team_id: p.team_id, player_id: p.id }
        : {
            kind,
            legs: [entry.first, entry.second],
            price: entry.price,
            remaining: { [entry.first]: entry.firstRemaining, [entry.second]: entry.secondRemaining },
          };
    try {
      await post("/api/price", payload);
      let message = "Saved both prices.";
      if (kind === "pair") {
        $("#entry-message").textContent = "Quote saved. Checking the paper card…";
        try {
          const card = await post("/api/paper-card", {});
          const selected = card.slices.some((slice) =>
            payload.legs.every((key) => slice.quote.leg_keys.includes(key)),
          );
          message = selected
            ? "Quote saved and this pair qualified for the paper card."
            : "Quote saved. This pair did not qualify for the current paper card.";
        } catch (error) {
          message = `Quote saved. Paper card check unavailable. ${error.message}`;
        }
      }
      $("#entry-message").textContent = message;
      state = await request("/api/state");
      renderState();
      $("#player").value = state.players.findIndex(
        (item) => item.id === p.id && item.game_id === p.game_id,
      );
      updatePlayer();
      $("#paper-result").replaceChildren();
      $("#entry-message").textContent = message;
    } catch (e) {
      $("#entry-message").textContent = e.message;
    } finally {
      button.disabled = false;
    }
  });
}
$("#paper").addEventListener("click", async () => {
  $("#paper").disabled = true;
  $("#paper-result").textContent = "Checking prices and simulating the slate…";
  try {
    const card = await post("/api/paper-card", {});
    const leg = (p) => escapeHtml(`${p.side} ${p.market.line} ${labels[p.market.stat]}`);
    const rows = card.singles.map((p) => {
      const slice = card.slices.find((s) => s.anchor.key === p.key);
      return [
        escapeHtml(p.market.player_name),
        leg(p),
        escapeHtml(bookLabel(p.market)),
        Number(p.decimal_odds).toFixed(2),
        pct(p.expected_return_per_unit),
        p.evidence.games + " / " + num(p.evidence.effective_games),
        slice
          ? `${leg(slice.secondary)} · ${slice.decimal_odds.toFixed(2)} · 0.25u`
          : p.research_partner
            ? `${leg(p.research_partner.secondary)} · both hit ${pct(p.research_partner.joint_win_probability)} · model floor ${(Math.ceil(100 * p.research_partner.minimum_decimal_odds) / 100).toFixed(2)} · ${p.research_partner.secondary_price_fresh ? "unpriced" : "recheck line"}`
            : "No qualifying quote",
      ];
    });
    const reasons = [...new Set(card.exclusions.map((x) => x.reason.replaceAll("_", " ")))];
    $("#paper-result").innerHTML = rows.length
      ? table(
          [
            "Player",
            "Single",
            "Book",
            "Decimal price",
            "Model EV",
            "Games / effective",
            "Same-player slice",
          ],
          rows,
        )
      : escapeHtml(
          "No qualifying paper picks. " +
            (reasons.join(", ") || "Check price coverage and minimum edge."),
        );
  } catch (e) {
    $("#paper-result").textContent = e.message;
  } finally {
    $("#paper").disabled = false;
  }
});

$("#refresh-fanduel").addEventListener("click", async () => {
  const button = $("#refresh-fanduel"), message = $("#odds-status");
  button.disabled = true;
  message.textContent = "Checking FanDuel’s pregame board…";
  try {
    const result = await post("/api/refresh-fanduel", {});
    message.textContent = result.upcoming
      ? `FanDuel NJ · ${result.markets} two-sided lines across ${result.games} of ${result.upcoming} upcoming games.`
      : "No upcoming NBA games on the loaded slate.";
    state = await request("/api/state");
    renderState();
    $("#paper-result").replaceChildren();
  } catch (error) {
    message.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

$("#refresh").addEventListener("click", async () => {
  const button = $("#refresh"),
    message = $("#refresh-status");
  button.disabled = true;
  message.textContent = "Refreshing the NBA schedule, box scores and availability…";
  try {
    let refresh = await post("/api/refresh", {});
    while (refresh.status === "running") {
      await new Promise((resolve) => setTimeout(resolve, 2000));
      refresh = await request("/api/refresh");
    }
    message.textContent = [`Checked ${refresh.games_seen || 0} games.`, ...refresh.warnings].join(" ");
    state = await request("/api/state");
    renderState();
    $("#paper-result").replaceChildren();
  } catch (e) {
    message.textContent = e.message;
  } finally {
    button.disabled = false;
  }
});

function renderCorrelations(grids) {
  const usable = grids.filter((g) => g.cells.some((row) => row.some(Boolean)));
  $("#correlation-panel").hidden = !usable.length;
  $("#pair-detail").textContent = "Choose two lines to see how often both hit in the simulation.";
  $("#correlations").innerHTML = usable
    .map(
      (g, k) =>
        `<p>${escapeHtml(g.book)}</p><div class="table-wrap">${table(
          ["Leg", ...g.labels],
          g.cells.map((row, i) => [
            escapeHtml(g.labels[i]),
            ...row.map((cell, j) => {
              if (!cell || cell.phi === null) return "—";
              return `<button class="corr ${cell.phi >= 0 ? "pos" : "neg"}" type="button" data-grid="${k}" data-i="${i}" data-j="${j}" aria-label="${escapeHtml(g.labels[i] + " and " + g.labels[j])}">${cell.phi.toFixed(2)}</button>`;
            }),
          ]),
        )}</div>`,
    )
    .join("");
  const inspect = (e) => {
    const button = e.target.closest(".corr");
    if (!button) return;
    const g = usable[button.dataset.grid],
      i = Number(button.dataset.i),
      j = Number(button.dataset.j),
      cell = g.cells[i][j];
    $("#pair-detail").textContent =
      `${g.labels[i]} and ${g.labels[j]} both hit in ${pct(cell.cohit)} of simulated games. When the first hit, the second hit ${pct(cell.conditional)} of the time.`;
  };
  const panel = $("#correlations");
  panel.onclick = inspect;
  panel.onmouseover = inspect;
  panel.onfocusin = inspect;
}
