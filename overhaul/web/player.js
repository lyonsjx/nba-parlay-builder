"use strict";

const PropView = (() => {
  const get = (id) => document.getElementById(id);
  const props = {
    points: "Points",
    assists: "Assists",
    rebounds: "Rebounds",
    threes: "Threes",
    points_assists: "Pts + Ast",
  };
  const short = { points: "PTS", assists: "AST", rebounds: "REB", threes: "3PM", points_assists: "P+A" };
  const zoneNames = {
    left_corner_three: "Left corner",
    right_corner_three: "Right corner",
    restricted_area: "At the rim",
    paint: "Paint",
    mid_range: "Midrange",
    above_break_three: "Above break",
    backcourt: "Backcourt",
  };
  const prefs = new Map();
  let player,
    report,
    stat = "points",
    pane = "graph",
    courtMode = "vs",
    peerMode = "role",
    peerLines = "archive";
  let activeKey = "",
    controller,
    timer,
    failed = false,
    selectedGame = null,
    outs = new Set();
  const esc = (v) => escapeHtml(v);
  const fmt = (v) => (Number.isFinite(v) ? v.toFixed(1) : "—");
  const percent = (v) => (Number.isFinite(v) ? Math.round(v * 100) + "%" : "—");
  const date = (v) =>
    new Date(v.slice(0, 10) + "T12:00:00Z").toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      timeZone: "UTC",
    });
  const avg = (list) => (list.length ? list.reduce((a, b) => a + b, 0) / list.length : null);
  const signed = (v) => (Number.isFinite(v) ? (v > 0 ? "+" : "") + fmt(v) : "—");
  const odds = (v) => (v >= 2 ? "+" + Math.round((v - 1) * 100) : String(Math.round(-100 / (v - 1))));
  const visible = () => !get("research").hidden;
  const playerKey = (p) => (p ? p.game_id + "/" + p.id : "");
  const preference = () => prefs.get(playerKey(player) + "/" + stat) || {};
  const offers = (p) =>
    (p.pregame_closed ? state.saved_pregame_markets : state.markets)
      .filter(
        (m) =>
          m.player_id === p.id && m.team_id === p.team_id && m.game_id === p.game_id && m.stat === stat,
      )
      .sort((a, b) => Date.parse(b.observed_at) - Date.parse(a.observed_at));
  function selection(p = player) {
    const options = offers(p);
    const pref = prefs.get(playerKey(p) + "/" + stat) || {};
    const market =
      pref.source === "custom" ? null : options.find((o) => o.id === pref.source) || options[0];
    return {
      line: market?.line ?? (pref.source === "custom" ? pref.line : null),
      market,
      side: pref.side || "over",
    };
  }
  function logo(id, cls = "") {
    return /^\d+$/.test(id || "")
      ? `<img class="${cls}" alt="" loading="lazy" referrerpolicy="no-referrer" src="/nba-media/teams/${id}">`
      : "";
  }
  const switcher = (items, value, attr, name) =>
    `<div class="pv-switch" role="group" aria-label="${name}">${Object.entries(items)
      .map(
        ([key, label]) =>
          `<button type="button" data-${attr}="${key}" aria-pressed="${key === value}">${label}</button>`,
      )
      .join("")}</div>`;
  const metrics = (items) =>
    `<div class="pv-metrics">${items
      .map(
        ([label, value, tone = ""]) =>
          `<div><small>${label}</small><strong class="${tone}">${value}</strong></div>`,
      )
      .join("")}</div>`;
  function winSummary(values, side) {
    const pushes = values.filter((v) => v === 0).length,
      n = values.length - pushes;
    const wins = values.filter((v) => (side === "under" ? v < 0 : v > 0)).length;
    return {
      rate: n ? wins / n : null,
      label: n ? `${percent(wins / n)} <em>(${wins}/${n})</em>` : "—",
      pushes,
    };
  }
  function header() {
    document
      .querySelectorAll("[data-stat]")
      .forEach((b) => b.setAttribute("aria-pressed", b.dataset.stat === stat));
    document
      .querySelectorAll("[data-pane]")
      .forEach((b) => b.setAttribute("aria-pressed", b.dataset.pane === pane));
    get("pv-name").textContent = player?.name || "Player research";
    get("pv-position").textContent = player?.position || report?.position || "";
    get("pv-name").title = [player?.team, report?.opponent && "vs " + report.opponent.abbr].filter(Boolean).join(" ");
    get("pv-quote-note").textContent = "";
    if (!player) {
      get("pv-portrait").replaceChildren();
      get("pv-quote").replaceChildren();
      return;
    }
    const id = player.id;
    if (get("pv-portrait").dataset.id !== playerKey(player)) {
      get("pv-portrait").dataset.id = playerKey(player);
      get("pv-portrait").innerHTML =
        `<span>${esc(
          player.name
            .split(" ")
            .map((n) => n[0])
            .slice(0, 2)
            .join(""),
        )}</span>` +
        (/^\d+$/.test(id)
          ? `<img class="pv-headshot" alt="" referrerpolicy="no-referrer" src="/nba-media/headshots/${id}">`
          : "") +
        logo(player.team_id, "pv-team-mark");
    }
    const { market, line, side } = selection();
    let content, description;
    if (market) {
      const book = bookLabel(market), over = odds(market.over_odds), under = odds(market.under_odds);
      const bookMark = market.book.toLowerCase() === "fanduel"
        ? '<img class="pv-book-icon" src="/fanduel.png" width="16" height="16" alt="">'
        : `<span class="pv-book-text">${esc(book)}</span>`;
      content = `${bookMark}<span class="pv-line">${line} <span>${short[stat]}</span></span>
        <span class="pv-prices"><span>O <b class="pv-over">${over}</b></span><span>U <b class="pv-under">${under}</b></span></span>`;
      description = `${book}, ${line} ${props[stat]}, Over ${over}, Under ${under}`;
      const saved = player.pregame_closed || Date.now() - Date.parse(market.observed_at) > 900000;
      if (saved) {
        const time = new Date(market.observed_at).toLocaleTimeString("en-US", {
          timeZone: "America/Toronto", hour: "numeric", minute: "2-digit",
        });
        get("pv-quote-note").textContent = `${player.pregame_closed ? "Saved pregame" : "Saved"} · ${time} ET`;
      }
    } else {
      description = line != null
        ? `Reference · ${side === "under" ? "U" : "O"} ${line} ${short[stat]}`
        : player.pregame_closed ? "No saved pregame line" : "No book line";
      content = `<span>${esc(description)}</span>`;
    }
    get("pv-quote").innerHTML = `<button type="button" data-edit-line aria-haspopup="dialog"
      title="${esc(description)}" aria-label="Edit comparison line. ${esc(description)}"
      aria-describedby="pv-quote-note">${content}<span class="pv-edit" aria-hidden="true">+</span></button>`;
  }
  function graph() {
    const { line, side } = selection(),
      all = report.games;
    const filtered = all.filter((g) => g.matched),
      count = Number(get("pv-window").value);
    const rows = count ? filtered.slice(-count) : filtered;
    const values = rows.map((g) => g.values[stat]),
      graphAvg = avg(values);
    const hit = winSummary(line == null ? [] : values.map((v) => v - line), side);
    const measure = metrics([
      ["Season avg", fmt(avg(all.map((g) => g.values[stat])))],
      ["Graph avg", fmt(graphAvg)],
      [
        side === "over" ? "Over hit rate" : "Under hit rate",
        hit.label,
        hit.rate != null && hit.rate >= 0.5 ? "pv-green" : "",
      ],
    ]);
    if (!rows.length)
      return measure + '<p class="pv-empty">No completed appearances match these filters.</p>';
    const next = !!report.opponent && !player.pregame_closed,
      n = rows.length + Number(next),
      w = Math.max(348, 36 + n * 25);
    const top = 27,
      base = 183,
      left = 32,
      stride = (w - left - 8) / n,
      bar = Math.min(30, stride * 0.83);
    const max = Math.max(2, ...values, line || 0);
    const step = max > 28 ? 10 : max > 12 ? 5 : max > 5 ? 2 : 1;
    const cap = Math.ceil((max + step) / step) * step;
    const y = (v) => base - ((base - top) * v) / cap;
    const ref = line ?? graphAvg,
      lineY = y(ref);
    let svg = [0, Math.round(cap / 2), cap]
      .map(
        (v) =>
          `<line class="pv-gridline" x1="${left}" x2="${w - 5}" y1="${y(v)}" y2="${y(v)}"/><text class="pv-axis" x="3" y="${y(v) + 4}">${v}</text>`,
      )
      .join("");
    rows.forEach((g, i) => {
      const v = values[i],
        x = left + (i + 0.5) * stride;
      const outcome =
        line == null
          ? "neutral"
          : v === line
            ? "push"
            : (side === "over" ? v > line : v < line)
              ? "win"
              : "loss";
      svg += `<g data-bar="${i}" class="pv-bar" role="button" tabindex="0" aria-label="${esc(date(g.date))}, ${esc(g.opponent || "opponent unknown")}, ${v} ${props[stat]}"><title>${esc(g.date)} · ${esc(g.opponent || "—")} · ${v} ${props[stat]}</title><rect x="${x - stride / 2}" y="${top}" width="${stride}" height="${base - top + 38}" fill="transparent"/><rect class="pv-${outcome}" x="${x - bar / 2}" y="${Math.min(base - 2, y(v))}" width="${bar}" height="${Math.max(2, base - y(v))}" rx="3"/><text class="pv-result" x="${x}" y="${base - y(v) > 16 ? base - 5 : y(v) - 5}">${v}</text><text class="pv-tick" x="${x}" y="${base + 23}">${esc(g.opponent || "—")}</text>${/^\d+$/.test(g.opponent_id || "") ? `<image href="/nba-media/teams/${g.opponent_id}" x="${x - 9}" y="${base + 1}" width="18" height="16" class="pv-opponent-logo"/>` : ""}<text class="pv-date" x="${x}" y="${base + 36}">${Number(g.date.slice(5, 7))}/${Number(g.date.slice(-2))}</text></g>`;
    });
    if (next) {
      const x = left + (n - 0.5) * stride,
        h = Math.max(25, base - lineY);
      svg += `<rect class="pv-future" x="${x - bar / 2}" y="${base - h}" width="${bar}" height="${h}" rx="3"/><text class="pv-result" x="${x}" y="${base - 5}">?</text><text class="pv-tick" x="${x}" y="${base + 23}">${esc(report.opponent.abbr)}</text>${/^\d+$/.test(report.opponent.id) ? `<image href="/nba-media/teams/${report.opponent.id}" x="${x - 9}" y="${base + 1}" width="18" height="16" class="pv-opponent-logo"/>` : ""}<text class="pv-date" x="${x}" y="${base + 36}">Next</text>`;
    }
    svg += `<g class="pv-marker ${line == null ? "average" : ""}"><line x1="${left}" x2="${w - 4}" y1="${lineY}" y2="${lineY}"/><rect x="0" y="${lineY - 10}" width="32" height="20" rx="5"/><text x="16" y="${lineY + 4}">${Number(ref.toFixed(1))}</text></g>`;
    const detail = selectedGame != null && rows[selectedGame];
    return (
      measure +
      `<div class="pv-chart-scroll"><svg class="pv-chart ${n > 13 ? "wide" : ""}" viewBox="0 0 ${w} 225" width="${w}" role="group" aria-label="${props[stat]} by game">${svg}</svg></div>
      <div class="pv-chart-foot"><span>${detail ? esc(date(detail.date) + " · " + (detail.opponent || "—") + " · " + detail.values[stat] + " " + short[stat]) : rows.length + " games"}${hit.pushes ? " · " + hit.pushes + " push" : ""}</span>
      <button data-edit-line class="pv-key">${line == null ? "Graph average" : "Comparison line"} ⌄</button></div>`
    );
  }
  const regions = [
    ["above_break_three", "M10 12H310V233H10Z", 160, 209],
    ["mid_range", "M30 12H290V82C260 197 60 197 30 82Z", 160, 146],
    ["left_corner_three", "M10 12H30V82H10Z", 26, 55],
    ["right_corner_three", "M290 12H310V82H290Z", 294, 55],
    ["paint", "M113 12H207V81H113Z", 160, 78],
    ["restricted_area", "M133 12H187V32A27 27 0 0 1 133 32Z", 160, 37],
  ];
  function shooting() {
    if (stat === "rebounds") {
      const a = report.rebounds.player,
        b = report.rebounds.defense;
      return (
        `<div class="pv-section-title"><h2>Rebound opportunities</h2><span>${esc(report.season || "History")}</span></div>` +
        metrics([
          ["Player REB / game", fmt(a.rebounds)],
          ["Chances / game", fmt(a.chances)],
          ["Tracked games", a.tracked],
        ]) +
        `<p class="pv-note">${report.opponent ? esc(report.opponent.abbr) + " allowed " + fmt(b.rebounds) + " rebounds and " + fmt(b.chances) + " tracked chances per opposing " + esc(report.position || "player") + " appearance." : "Choose an upcoming matchup to compare the defense."} Rebound locations are unavailable.</p>`
      );
    }
    const kind = stat === "points_assists" ? "shots" : stat,
      data = report.court[kind];
    const scoring = kind === "points";
    const title = {
      points: "Scoring zones",
      assists: "Assisting zones",
      shots: "Shot locations",
      threes: "Three-point locations",
    }[kind];
    const zones = data.zones;
    let svg = "";
    for (const [key, path] of regions) {
      const z = zones[key],
        v = courtMode === "defense" ? z?.defense : z?.player;
      let tone = "missing";
      if (scoring && courtMode !== "player" && z?.rank != null) {
        // Weak defenses allow more points per game (higher numerical rank).
        tone = z.rank > (2 * data.teams) / 3 ? "high" : z.rank > data.teams / 3 ? "low" : "mid";
      } else if (v != null) {
        if (courtMode === "vs" && z.rank != null)
          tone = z.rank <= data.teams / 3 ? "high" : z.rank <= (2 * data.teams) / 3 ? "mid" : "low";
        else tone = v >= 0.3 ? "high" : v >= 0.12 ? "mid" : "low";
      }
      svg += `<path class="zone-${tone}" d="${path}"/>`;
    }
    svg +=
      '<path class="court-lines" d="M10 82h20m260 0h20M113 81a47 47 0 0 0 94 0M148 19h24m-17 5a5 5 0 1 0 10 0a5 5 0 1 0 -10 0"/>';
    for (const [key, , x, y] of regions) {
      const z = zones[key];
      if (!z) continue;
      const label =
        courtMode === "vs"
          ? percent(z.player) + "  /  " + (z.rank == null ? "—" : "#" + z.rank)
          : scoring && courtMode === "defense" ? fmt(z.per_game) : percent(z[courtMode]);
      const width = courtMode === "vs" ? 62 : 36,
        cx = Math.max(10 + width / 2, Math.min(310 - width / 2, x));
      svg += `<g><title>${zoneNames[key]} · ${label}</title><rect class="pv-court-tag" x="${cx - width / 2}" y="${y - 8}" rx="3" width="${width}" height="16"/><text x="${cx}" y="${y + 3}">${label}</text></g>`;
    }
    const who = esc(report.opponent?.abbr || "Opponent");
    const note = scoring
      ? (courtMode === "defense" ? who + " field-goal points allowed per game." : "Player share of field-goal points. Free throws excluded.") +
        (courtMode === "player" || !data.defense_games ? "" : " " + who + " ranks by points allowed per game in each zone. #1 allows the fewest among " + data.teams + " measured teams.")
      : (kind === "assists" ? "Share of located assisted baskets, by the receiver’s shot location." : "Share of located " + (kind === "threes" ? "three-point attempts." : "field-goal attempts.")) +
        (courtMode === "vs" ? " Player share / " + who + " rank. #1 allows the highest share among " + data.teams + " measured teams." : courtMode === "defense" ? " " + who + " defensive distribution." : " Player distribution.");
    const coverage = scoring
      ? data.player_count + " field-goal points in " + data.player_games + "/" + data.eligible_player_games + " player games. " +
        who + " allowed " + data.defense_count + " field-goal points in " + data.defense_games + "/" + data.eligible_defense_games + " verified games."
      : data.player_count + " player · " + data.defense_count + " opponent observations";
    return (
      `<div class="pv-section-title"><h2>${title}</h2><span>${esc(report.season || "History")}</span></div>` +
      switcher(
        { player: "Player", vs: "vs", defense: "Opp defense" },
        courtMode,
        "court",
        "Court comparison",
      ) +
      `<svg class="pv-court" viewBox="0 0 320 243" role="img" aria-label="${title} by court zone">${svg}</svg>
      <p class="pv-note">${note}</p>
      <details class="pv-zone-table"><summary>Zone values &amp; coverage</summary>
      <p>${coverage}</p>
      <table><thead><tr><th>Zone</th><th>${scoring ? "Player pts (%)" : "Player"}</th><th>${scoring ? "Opp pts/g" : "Defense"}</th><th>Rank</th></tr></thead><tbody>${Object.entries(
        zones,
      )
        .map(
          ([z, v]) =>
            `<tr><td>${zoneNames[z]}</td><td>${scoring ? (v.player_points ?? "—") + (v.player == null ? "" : " (" + (100 * v.player).toFixed(2) + "%)") : percent(v.player)}</td><td>${scoring ? fmt(v.per_game) : percent(v.defense)}</td><td>${v.rank ?? "—"}</td></tr>`,
        )
        .join("")}</tbody></table></details>`
    );
  }
  function similar() {
    const { line, market, side } = selection();
    let rows =
      peerMode === "position"
        ? report.peers.filter((r) => report.position && r.position === report.position)
        : report.peers
            .filter((r) => r.distance != null)
            .sort((a, b) => a.distance - b.distance)
            .slice(0, 12);
    rows = rows
      .slice()
      .sort((a, b) => b.date.localeCompare(a.date))
      .map((r) => {
        const lines = r.lines[stat] || [];
        const quote =
          lines.find((m) => m.book === market?.book) ||
          lines.slice().sort((a, b) => b.at.localeCompare(a.at))[0];
        const threshold = peerLines === "reference" ? line : quote?.line;
        const value = r.values[stat],
          diff = threshold == null ? null : value - threshold;
        return {
          ...r,
          value,
          threshold,
          diff,
          pct: threshold > 0 ? diff / threshold : null,
          book: quote?.book,
        };
      });
    const grades = rows.filter((r) => r.diff != null),
      hits = winSummary(
        grades.map((r) => r.diff),
        side,
      );
    return (
      `<div class="pv-section-title"><h2>Similar players${report.opponent ? " vs " + esc(report.opponent.abbr) : ""}</h2><span>${short[stat]}</span></div>` +
      switcher({ role: "By role", position: "By position" }, peerMode, "peers", "Comparable players") +
      metrics([
        ["Avg diff", signed(avg(grades.map((r) => r.diff)))],
        ["Avg diff %", percent(avg(grades.map((r) => r.pct).filter(Number.isFinite)))],
        [side === "under" ? "Under hit rate" : "Over hit rate", hits.label],
      ]) +
      `<div class="pv-peer-source"><label>Compare to <select id="pv-peer-lines"><option value="archive" ${peerLines === "archive" ? "selected" : ""}>Each player’s saved line</option><option value="reference" ${peerLines === "reference" ? "selected" : ""}>Selected chart line</option></select></label></div>
      <p class="pv-note">${peerMode === "role" ? "Up to 12 appearances matched on prior minutes and per-36 scoring, assists, rebounds and three-point attempts." : "Opposing players with the same recorded primary position."} ${peerLines === "archive" ? grades.length + " of " + rows.length + " rows have a saved pregame line." : "All rows use the selected player’s comparison line."}${hits.pushes ? " Pushes excluded from hit rate: " + hits.pushes + "." : ""}</p>
      ${rows.length ? `<div class="pv-table-scroll"><table class="pv-peers"><thead><tr><th>Date</th><th>Team</th><th>Player</th><th>Line</th><th>Result</th><th>Diff %</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${date(r.date)}</td><td>${esc(r.team)}</td><td>${esc(r.player)}</td><td title="${esc(peerLines === "archive" ? r.book || "Unpriced" : "Chart reference")}">${r.threshold ?? "—"}</td><td>${r.value}</td><td><span class="pv-diff ${r.pct == null ? "" : r.pct > 0 ? "plus" : r.pct < 0 ? "minus" : ""}">${r.pct > 0 ? "+" : ""}${percent(r.pct)}</span></td></tr>`).join("")}</tbody></table></div>` : '<p class="pv-empty">No matching opponent appearances in this sample.</p>'}`
    );
  }
  function rail() {
    const rail = get("pv-rail");
    if (!player) {
      rail.replaceChildren();
      return;
    }
    const others = state.players.filter((p) => p.game_id === player.game_id);
    const game = state.games.find((g) => g.id === player.game_id);
    const makeCard = (p) => {
      const m = selection(p),
        i = state.players.indexOf(p);
      return `<button type="button" data-person="${i}" aria-pressed="${playerKey(p) === playerKey(player)}">
        <b>${esc(p.name)}</b> <small>${esc(p.team || "")}</small>
        <span>${m.line == null ? short[stat] + " · No line" : esc((m.market ? (p.pregame_closed ? "Pregame · " : "") + bookLabel(m.market) : "Ref") + " · " + m.line + " " + short[stat])}</span></button>`;
    };
    rail.innerHTML = `<button id="pv-match" type="button" aria-label="Choose player or matchup"><span>${esc(game ? game.away + " @ " + game.home : player.team || "Players")}</span><small>Change player ⌄</small></button><div id="pv-track">${others.map(makeCard).join("")}</div>`;
    const track = get("pv-track"),
      active = track.querySelector('[aria-pressed="true"]');
    if (active) track.scrollLeft = active.offsetLeft;
  }
  function render() {
    header();
    rail();
    const body = get("pv-body");
    if (!player) body.innerHTML = '<p class="pv-empty">Choose a player to view their game log.</p>';
    else if (failed)
      body.innerHTML =
        '<p class="pv-empty">Player data could not be loaded. <button data-retry>Retry</button></p>';
    else if (!report) body.innerHTML = '<p class="pv-empty" role="status">Loading player history…</p>';
    else body.innerHTML = pane === "graph" ? graph() : pane === "shooting" ? shooting() : similar();
    if (player && visible()) {
      const url = new URL(location.href);
      url.searchParams.set("player", player.id);
      url.searchParams.set("team", player.team_id);
      url.searchParams.set("stat", stat);
      url.searchParams.set("view", pane);
      const pref = preference();
      if (pref.source === "custom" && Number.isFinite(pref.line)) url.searchParams.set("ref", pref.line);
      else url.searchParams.delete("ref");
      if (pref.side === "under") url.searchParams.set("side", "under");
      else url.searchParams.delete("side");
      history.replaceState(null, "", url);
    }
  }
  function load() {
    if (!visible() || !player) return;
    const key = JSON.stringify([playerKey(player), get("pv-phase").value, Array.from(outs).sort()]);
    if (activeKey === key && !failed) return;
    clearTimeout(timer);
    controller?.abort();
    activeKey = key;
    failed = false;
    report = null;
    selectedGame = null;
    render();
    const payload = {
      view: "prop",
      game_id: player.game_id,
      team_id: player.team_id,
      player_id: player.id,
      phase: get("pv-phase").value,
      absent_teammates: [...outs],
    };
    const current = new AbortController();
    controller = current;
    timer = setTimeout(async () => {
      try {
        const response = await fetch("/api/research", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
          signal: current.signal,
        });
        if (!response.ok) throw new Error("Player data unavailable");
        const data = await response.json();
        if (current.signal.aborted) return;
        report = data;
      } catch {
        if (current.signal.aborted) return;
        failed = true;
      }
      render();
    }, 140);
  }
  function choose(p) {
    if (!p) return;
    get("player-query").value = "";
    fillPlayers();
    get("player").value = state.players.indexOf(p);
    get("pv-picker").open = false;
    updatePlayer();
    showView("research");
  }
  function playerChanged(p) {
    if (playerKey(p) !== playerKey(player)) {
      clearTimeout(timer);
      controller?.abort();
      activeKey = "";
      report = null;
      failed = false;
      outs = new Set();
      selectedGame = null;
      get("pv-absence").open = false;
      get("pv-absence-count").textContent = "";
      get("pv-out-list").replaceChildren(
        ...(p?.teammates || []).map((id) => {
          const label = document.createElement("label"),
            input = document.createElement("input");
          input.type = "checkbox";
          input.value = id;
          label.append(input, document.createTextNode(p.teammate_names?.[id] || id));
          return label;
        }),
      );
    }
    player = p;
    if (visible()) {
      render();
      load();
    }
  }
  function open() {
    render();
    load();
  }
  function leave() {
    if (!state) return;
    const url = new URL(location.href);
    if (url.searchParams.has("player")) {
      for (const k of ["player", "team", "stat", "view", "ref", "side"]) url.searchParams.delete(k);
      history.replaceState(null, "", url);
    }
  }
  function start() {
    const params = new URLSearchParams(location.search);
    const p = state.players.find(
      (x) => x.id === params.get("player") && (!params.get("team") || x.team_id === params.get("team")),
    );
    if (Object.hasOwn(props, params.get("stat"))) stat = params.get("stat");
    if (["graph", "shooting", "similar"].includes(params.get("view"))) pane = params.get("view");
    if (p) {
      const raw = params.get("ref"),
        ref = Number(raw),
        side = params.get("side") === "under" ? "under" : "over";
      const valid = raw != null && raw.trim() !== "" && Number.isSafeInteger(ref * 2) && ref >= 0;
      prefs.set(playerKey(p) + "/" + stat, valid ? { source: "custom", line: ref, side } : { side });
    }
    if (p) choose(p);
    else if (matchMedia("(max-width: 700px)").matches) showView("research");
  }
  function editLine() {
    if (!player) return;
    const s = selection(),
      options = offers(player);
    get("pv-source").replaceChildren(
      ...options.map((m) => new Option((player.pregame_closed ? "Pregame · " : "") + bookLabel(m) + " · " + m.line + " " + short[stat], m.id)),
      new Option("My reference line", "custom"),
    );
    get("pv-source").value = s.market?.id || "custom";
    get("pv-side").value = s.side;
    get("pv-custom").value = preference().line ?? "";
    get("pv-custom").disabled = get("pv-custom-label").hidden = get("pv-source").value !== "custom";
    get("pv-line-dialog").showModal();
  }
  get("pv-source").onchange = () => {
    get("pv-custom").disabled = get("pv-custom-label").hidden = get("pv-source").value !== "custom";
  };
  get("pv-cancel").onclick = () => get("pv-line-dialog").close();
  get("pv-line-form").onsubmit = (e) => {
    e.preventDefault();
    const source = get("pv-source").value;
    const custom = get("pv-custom").valueAsNumber;
    prefs.set(playerKey(player) + "/" + stat, {
      source,
      side: get("pv-side").value,
      line: Number.isFinite(custom) ? custom : null,
    });
    get("pv-line-dialog").close();
    render();
  };
  get("pv-out-list").onchange = (e) => {
    if (e.target.checked) outs.add(e.target.value);
    else outs.delete(e.target.value);
    get("pv-absence-count").textContent = outs.size ? String(outs.size) : "";
    load();
  };
  get("pv-phase").onchange = load;
  get("pv-window").onchange = () => {
    selectedGame = null;
    render();
  };
  get("pv-body").onchange = (e) => {
    if (e.target.id === "pv-peer-lines") {
      peerLines = e.target.value;
      render();
    }
  };
  get("pv-back").onclick = () => showView("slate");
  get("pv-share").onclick = async () => {
    try {
      if (navigator.share)
        await navigator.share({ title: player?.name + " · Courtside", url: location.href });
      else {
        await navigator.clipboard.writeText(location.href);
        get("pv-share").setAttribute("aria-label", "Player link copied");
        get("pv-share").title = "Player link copied";
      }
    } catch (e) {
      if (e.name !== "AbortError") window.prompt("Copy player link", location.href);
    }
  };
  get("prop-workspace").addEventListener("click", (e) => {
    const b = e.target.closest("button,[data-bar]");
    if (!b) return;
    if (b.dataset.stat) {
      stat = b.dataset.stat;
      selectedGame = null;
      render();
    } else if (b.dataset.pane) {
      pane = b.dataset.pane;
      render();
    } else if (b.dataset.court) {
      courtMode = b.dataset.court;
      render();
    } else if (b.dataset.peers) {
      peerMode = b.dataset.peers;
      render();
    } else if (b.hasAttribute("data-bar")) {
      selectedGame = Number(b.dataset.bar);
      const node = get("pv-body").querySelector(".pv-chart-foot span");
      const matches = report.games.filter((g) => g.matched),
        n = Number(get("pv-window").value);
      const g = (n ? matches.slice(-n) : matches)[selectedGame];
      node.textContent =
        date(g.date) + " · " + (g.opponent || "—") + " · " + g.values[stat] + " " + short[stat];
    } else if (b.hasAttribute("data-edit-line")) editLine();
    else if (b.hasAttribute("data-retry")) load();
    else if (b.hasAttribute("data-person")) choose(state.players[Number(b.dataset.person)]);
    else if (b.id === "pv-match") {
      get("pv-picker").open = true;
      get("player-query").focus();
      get("pv-picker").scrollIntoView({ block: "center" });
    }
  });
  get("pv-body").addEventListener("keydown", (e) => {
    if (e.target.hasAttribute("data-bar") && ["Enter", " "].includes(e.key)) {
      e.preventDefault();
      e.target.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    }
  });
  get("pv-portrait").addEventListener(
    "error",
    (e) => {
      if (e.target.tagName === "IMG") e.target.hidden = true;
    },
    true,
  );
  return { open, leave, start, choose, playerChanged };
})();
