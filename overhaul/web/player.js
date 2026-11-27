"use strict";

const PropView = (() => {
  const get = (id) => document.getElementById(id);
  const props = {
    points: "Points",
    assists: "Assists",
    rebounds: "Rebounds",
    threes: "Threes",
    points_assists: "Pts+Ast", points_rebounds: "Pts+Reb", rebounds_assists: "Reb+Ast",
    points_rebounds_assists: "Pts+Reb+Ast", double_double: "Double Double", triple_double: "Triple Double",
    fantasy: "Fantasy Score",
  };
  const short = { points: "PTS", assists: "AST", rebounds: "REB", threes: "3PM", points_assists: "P+A", points_rebounds: "P+R", rebounds_assists: "R+A", points_rebounds_assists: "PRA",
    double_double: "DD", triple_double: "TD", fantasy: "FP" };
  const desktop = matchMedia("(min-width: 1000px)");
  let peerPage = 0, filterTab = "Suggested", detailFilter = "", split = "", minMinutes = 0;
  const trackedFields = {"Potential assists":"potential_assists","Rebound chances":"chances","Three-point attempts":"three_attempts","Points":"points"};
  let minimums = {};
  const observedMetric = (g, label) => label === "Points" ? g.values.points : g[trackedFields[label]];
  let savedMarkers = true, seasonChoice = "";
  const zoneNames = {
    left_corner_three: "Left corner",
    right_corner_three: "Right corner",
    restricted_area: "At the rim",
    paint: "Paint",
    mid_range: "Midrange", two_point: "Other two-point baskets",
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
    peerLines = "fanduel";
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
  const offers = (p, marketStat = stat) =>
    roster().priced.get([p.game_id, p.team_id, p.id, marketStat].join("/")) || [];
  function selection(p = player) {
    const options = offers(p);
    const pref = prefs.get(playerKey(p) + "/" + stat) || {};
    const market =
      pref.source === "custom" ? null : options.find((o) => o.id === pref.source) || options[0];
    return {
      line: market?.line ?? (pref.source === "custom" ? pref.line : null),
      market,
      side: market?.threshold ? "over" : pref.side || "over",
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
    const rotation = report ? report.rotation : player?.pregame;
    const role = rotation?.role && rotation.certainty + " " + rotation.role;
    const status = rotation ? [rotation.status || "Availability unreported", role || "lineup unconfirmed"] : [];
    const availability = get("pv-availability");
    availability.textContent = status.join(" · ");
    availability.hidden = !status.length;
    const stamp = rotation?.lineup_checked || rotation?.injury_received;
    availability.title = stamp ? "NBA checked " + new Date(stamp).toLocaleTimeString() : "";
    const history = rotation?.minutes_by_role;
    const samples = history ? Object.entries(history).filter(([, v]) => v.games).map(([r, v]) => {
      const unit = r === "starter" ? "start" : "bench game";
      return v.mean.toFixed(1) + " min in last " + v.games + " " + unit + (v.games === 1 ? "" : "s");
    }) : [];
    const missed = rotation?.prior_inactive_games;
    if (missed) samples.push("Inactive for previous " + missed + " team game" + (missed === 1 ? "" : "s"));
    if (role && rotation.last_known_role && rotation.role !== rotation.last_known_role) samples.push("Previously " + rotation.last_known_role);
    get("role-history").textContent = samples.join(" · ");
    get("teammate-status").textContent = (rotation?.teammate_availability || [])
      .map(p => p.name + " (" + p.status.toLowerCase() + ")").join(" · ");
    const roleMinutes = history?.[rotation?.role]?.mean;
    const useRole = get("role-minutes");
    useRole.hidden = !Number.isFinite(roleMinutes) || roleMinutes <= 0 || roleMinutes > 48;
    if (!useRole.hidden) {
      useRole.textContent = "Try " + roleMinutes.toFixed(1) + " " + rotation.role + " minutes";
      useRole.dataset.minutes = roleMinutes.toFixed(1);
    }
    get("pv-name").title = [player?.team, report?.opponent && "vs " + report.opponent.abbr].filter(Boolean).join(" ");
    get("pv-quote-note").textContent = "";
    if (!player) {
      delete get("pv-portrait").dataset.id;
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
      const book = bookLabel(market), over = odds(market.over_odds);
      const under = market.under_odds == null ? null : odds(market.under_odds);
      const bookMark = market.book.toLowerCase() === "fanduel"
        ? '<img class="pv-book-icon" src="/fanduel.png" width="16" height="16" alt="">'
        : `<span class="pv-book-text">${esc(book)}</span>`;
      content = `${bookMark}<span class="pv-line">${line} <span>${short[stat]}</span></span>
        <span class="pv-prices"><span>O <b class="pv-over">${over}</b></span>${under ? `<span>U <b class="pv-under">${under}</b></span>` : `<span>${market.threshold}+ milestone</span>`}</span>`;
      description = `${book}, ${line} ${props[stat]}, Over ${over}` +
        (under ? `, Under ${under}` : ` (${market.threshold}+ ${props[stat]})`);
      const saved = player.pregame_closed || Date.now() - Date.parse(market.confirmed_at || market.observed_at) > 900000;
      if (saved) {
        const time = new Date(market.confirmed_at || market.observed_at).toLocaleTimeString("en-US", {
          timeZone: "America/Toronto", hour: "numeric", minute: "2-digit",
        });
        get("pv-quote-note").textContent = `${player.pregame_closed ? "Saved pregame" : "Saved"} · ${time} ET`;
      }
    } else {
      description = line != null
        ? `Reference · ${side === "under" ? "U" : "O"} ${line} ${short[stat]}`
        : player.historical ? "History only" : player.pregame_closed ? "No saved pregame line" : "No book line";
      content = `<span>${esc(description)}</span>`;
    }
    get("pv-quote").innerHTML = `<button type="button" data-edit-line aria-haspopup="dialog"
      title="${esc(description)}" aria-label="Edit comparison line. ${esc(description)}"
      aria-describedby="pv-quote-note">${content}<span class="pv-edit" aria-hidden="true">+</span></button>`;
  }
  function chartRows() {
    let games = report.games.filter(g => g.matched && Number.isFinite(g.values[stat]));
    if (desktop.matches) games = games.filter(g =>
      (!split || (split === "H2H" ? !!report.opponent && g.opponent_id === report.opponent.id :
      split === "Home" ? g.home === true : g.home === false)) && g.minutes >= minMinutes && Object.entries(minimums).every(([label, n]) => Number.isFinite(observedMetric(g,label)) && observedMetric(g,label) >= n));
    const n = Number(get("pv-window").value);
    return n ? games.slice(-n) : games;
  }
  function graph() {
    const { line, side, market } = selection(),
      all = report.games;
    const rows = chartRows();
    const values = rows.map((g) => g.values[stat]),
      graphAvg = avg(values);
    const hit = winSummary(line == null ? [] : values.map((v) => v - line), side);
    const measure = desktop.matches ? "" : metrics([
      ["Season avg", fmt(avg(all.map((g) => g.values[stat]).filter(Number.isFinite)))],
      ["Graph avg", fmt(graphAvg)],
      [
        side === "over" ? "Over hit rate" : "Under hit rate",
        hit.label,
        hit.rate != null && hit.rate >= 0.5 ? "pv-green" : "",
      ],
    ]);
    if (!rows.length)
      return measure + '<p class="pv-empty">No completed appearances match these filters.</p>';
    const wide = desktop.matches, next = !!report.opponent && (!player.pregame_closed || (wide && !report.opponent.final)),
      n = rows.length + Number(next),
      w = wide ? Math.max(730, 45 + n * 27) : Math.max(348, 36 + n * 25);
    const top = wide ? 34 : 27,
      base = wide ? 235 : 183,
      left = 32,
      stride = Math.min(wide ? 32 : Infinity, (w - left - 8) / n),
      offset = wide ? left + (w - left - 8 - stride * n) / 2 : left,
      bar = Math.min(30, stride * 0.83);
    const archived = rows.map(g => {
      const prices = g.lines?.[stat] || [], book = market?.book;
      return (prices.find(q => q.book === book) || prices[0])?.line;
    });
    const max = Math.max(2, ...values, line || 0, ...(wide && savedMarkers ? archived.filter(Number.isFinite) : []));
    const step = max > 28 ? 10 : max > 12 ? 5 : max > 5 ? 2 : 1;
    const cap = wide ? Math.ceil((max * 1.06) / (step / 2)) * (step / 2) : Math.ceil((max + step) / step) * step;
    const y = (v) => base - ((base - top) * v) / cap;
    const ref = line ?? graphAvg,
      lineY = y(ref);
    let svg = (wide ? [0, Math.round(cap/3), Math.round(2*cap/3), cap] : [0, Math.round(cap / 2), cap])
      .map(
        (v) =>
          `<line class="pv-gridline" x1="${left}" x2="${w - 5}" y1="${y(v)}" y2="${y(v)}"/><text class="pv-axis" x="3" y="${y(v) + 4}">${v}</text>`,
      )
      .join("");
    rows.forEach((g, i) => {
      const v = values[i],
        x = offset + (i + 0.5) * stride;
      const outcome =
        line == null
          ? "neutral"
          : v === line
            ? "push"
            : (side === "over" ? v > line : v < line)
              ? "win"
              : "loss";
      svg += `<g data-bar="${i}" class="pv-bar" role="button" tabindex="0" aria-label="${esc(date(g.date))}, ${esc(g.opponent || "opponent unknown")}, ${v} ${props[stat]}"><title>${esc(g.date)} · ${esc(g.opponent || "—")} · ${v} ${props[stat]}</title><rect x="${x - stride / 2}" y="${top}" width="${stride}" height="${base - top + 38}" fill="transparent"/><rect class="pv-${outcome}" x="${x - bar / 2}" y="${Math.min(base - 2, y(v))}" width="${bar}" height="${Math.max(2, base - y(v))}" rx="3"/><text class="pv-result" x="${x}" y="${base - y(v) > 16 ? base - 5 : y(v) - 5}">${v}</text><text class="pv-tick" x="${x}" y="${base + 23}">${esc(g.opponent || "—")}</text>${/^\d+$/.test(g.opponent_id || "") ? `<image href="/nba-media/teams/${g.opponent_id}" x="${x - 9}" y="${base + 1}" width="18" height="16" class="pv-opponent-logo"/>` : ""}<text class="pv-date" x="${x}" y="${base + 36}">${Number(g.date.slice(5, 7))}/${Number(g.date.slice(-2))}</text></g>`;
      if (wide && savedMarkers && Number.isFinite(archived[i])) {
        const h = y(archived[i]);
        svg += `<path class="desk-saved-marker" d="M${x-4} ${h}h8m-4 0v6"><title>Saved pregame line ${archived[i]}</title></path>`;
      }
    });
    if (next) {
      const x = offset + (n - 0.5) * stride,
        h = Math.max(25, base - lineY);
      svg += `<rect class="pv-future" x="${x - bar / 2}" y="${base - h}" width="${bar}" height="${h}" rx="3"/><text class="pv-result" x="${x}" y="${base - 5}">?</text><text class="pv-tick" x="${x}" y="${base + 23}">${esc(report.opponent.abbr)}</text>${/^\d+$/.test(report.opponent.id) ? `<image href="/nba-media/teams/${report.opponent.id}" x="${x - 9}" y="${base + 1}" width="18" height="16" class="pv-opponent-logo"/>` : ""}<text class="pv-date" x="${x}" y="${base + 36}">${wide ? esc(date(report.opponent.date)) : "Next"}</text>`;
    }
    svg += `<g class="pv-marker ${line == null ? "average" : ""}"><line x1="${left}" x2="${w - 4}" y1="${lineY}" y2="${lineY}"/><rect x="0" y="${lineY - 10}" width="32" height="20" rx="5"/><text x="16" y="${lineY + 4}">${Number(ref.toFixed(1))}</text></g>`;
    const detail = selectedGame != null && rows[selectedGame];
    return (
      measure +
      `<div class="pv-chart-scroll"><svg class="pv-chart ${w > (wide ? 730 : 348) ? "wide" : ""}" viewBox="0 0 ${w} ${wide ? 286 : 225}" width="${w}" role="group" aria-label="${props[stat]} by game">${svg}</svg></div>
      <div class="pv-chart-foot"><span>${detail ? esc(date(detail.date) + " · " + (detail.opponent || "—") + " · " + detail.values[stat] + " " + short[stat]) : rows.length + " games"}${hit.pushes ? " · " + hit.pushes + " push" : ""}</span>
      <button data-edit-line class="pv-key">${line == null ? "Graph average" : "Comparison line"} ⌄</button>${wide && archived.some(Number.isFinite) ? `<button data-saved-lines aria-pressed="${savedMarkers}">Saved lines</button>` : ""}</div>`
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
    const kind = stat === "assists" || stat === "rebounds_assists" ? "assists" : stat === "threes" && !desktop.matches ? "threes" : "points",
      assistAreas = desktop.matches && kind === "assists",
      data = report.court[assistAreas ? "assist_areas" : kind];
    const scoring = kind === "points";
    const title = {
      points: desktop.matches ? "Shooting zones" : "Scoring zones",
      assists: "Assisting zones",
      shots: "Shot locations",
      threes: "Three-point locations",
    }[kind];
    const zones = data.zones;
    const paths = assistAreas ? regions.filter(([key]) => key !== "paint")
      .map(region => region[0] === "mid_range" ? ["two_point", region[1], 160, 115] : region) : regions;
    let svg = "";
    for (const [key, path] of paths) {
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
      if (desktop.matches && scoring && courtMode !== "player" && z?.rank != null)
        tone = "rank-" + rankBand(z.rank);
      svg += `<path class="zone-${tone}" d="${path}"/>`;
    }
    if (!desktop.matches) svg +=
      '<path class="court-lines" d="M10 82h20m260 0h20M113 81a47 47 0 0 0 94 0M148 19h24m-17 5a5 5 0 1 0 10 0a5 5 0 1 0 -10 0"/>';
    for (const [key, , x, y] of paths) {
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
      <p>${desktop.matches ? note + " " : ""}${coverage}</p>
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
        ? report.peers.filter((r) => Number.isFinite(r.values[stat]) && report.position && r.position === report.position)
        : report.peers
            .filter((r) => r.distance != null && Number.isFinite(r.values[stat]))
            .sort((a, b) => a.distance - b.distance)
            .slice(0, 12);
    rows = rows
      .slice()
      .sort((a, b) => b.date.localeCompare(a.date))
      .map((r) => {
        const lines = r.lines[stat] || [];
        const quote = peerLines === "fanduel" ? lines.find(m => m.book === "fanduel") :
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
          quote,
        };
      });
    const pages = Math.ceil(rows.length / 8);
    peerPage = Math.max(0, Math.min(peerPage, pages - 1));
    const visibleRows = desktop.matches ? rows.slice(peerPage * 8, peerPage * 8 + 8) : rows;
    const grades = rows.filter((r) => r.diff != null),
      hits = winSummary(
        grades.map((r) => r.diff),
        side,
      );
    const resultsOnly = rows.length > 0 && !grades.length;
    const values = rows.map(r => r.value);
    const summary = resultsOnly ? [
      ["Avg " + short[stat], fmt(avg(values))],
      ["Range", Math.min(...values) + "–" + Math.max(...values)],
      ["Appearances", rows.length],
    ] : [
      ["Avg diff", signed(avg(grades.map(r => r.diff)))],
      ["Avg diff %", percent(avg(grades.map(r => r.pct).filter(Number.isFinite)))],
      [side === "under" ? "Under hit rate" : "Over hit rate", hits.label],
    ];
    const statHeaders = resultsOnly ? "<th>Result</th>" : "<th>Line</th><th>Result</th><th>Diff %</th>";
    const peerRows = visibleRows.map(r => {
      const result = `<td>${r.value}</td>`;
      const title = peerLines === "reference" ? "Chart reference" : r.quote ? r.quote.book + " · " + r.quote.at + (r.quote.source?.includes("github.com/") ? " · Archived pregame snapshot" : "") : "No saved line";
      const tone = r.pct > 0 ? "plus" : r.pct < 0 ? "minus" : "";
      const cells = resultsOnly ? result : `<td title="${esc(title)}">${r.threshold ?? "—"}</td>${result}<td><span class="pv-diff ${tone}">${r.pct > 0 ? "+" : ""}${percent(r.pct)}</span></td>`;
      return `<tr><td>${date(r.date)}</td><td>${esc(r.team)}</td><td>${desktop.matches ? face(r.id) : ""}${esc(r.player)}</td>${cells}</tr>`;
    }).join("");
    return (
      `<div class="pv-section-title"><h2>Similar players ${esc(short[stat])}${report.opponent ? " vs " + esc(report.opponent.abbr) : ""}</h2><span>${esc(desktop.matches ? (seasonChoice === "all" ? "All imported seasons" : report.season || "") : short[stat])}</span></div>` +
      switcher({ role: "By role", position: "By position" }, peerMode, "peers", "Comparable players") +
      metrics(summary) +
      `<div class="pv-peer-source"><label>Compare to <select id="pv-peer-lines"><option value="fanduel" ${peerLines === "fanduel" ? "selected" : ""}>FanDuel pregame line</option><option value="archive" ${peerLines === "archive" ? "selected" : ""}>Any saved book</option><option value="reference" ${peerLines === "reference" ? "selected" : ""}>Selected chart line</option></select></label></div>
      <p class="pv-note">${peerMode === "role" ? "Up to 12 appearances matched on prior minutes and per-36 scoring, assists, rebounds and three-point attempts." : "Opposing players with the same recorded primary position."} ${peerLines !== "reference" ? grades.length + " of " + rows.length + " appearances have a saved " + (peerLines === "fanduel" ? "FanDuel " : "") + "pregame line." : "All rows use the selected player’s comparison line."}${hits.pushes ? " Pushes excluded from hit rate: " + hits.pushes + "." : ""}</p>
      ${rows.length ? `<div class="pv-table-scroll"><table class="pv-peers"><thead><tr><th>Date</th><th>Team</th><th>Player</th>${statHeaders}</tr></thead><tbody>${peerRows}</tbody></table></div>${desktop.matches && pages > 1 ? `<div class="desk-pages"><button data-page="-1" aria-label="Previous page" ${!peerPage ? "disabled" : ""}>‹</button>${peerPage + 1} / ${pages}<button data-page="1" aria-label="Next page" ${peerPage + 1 >= pages ? "disabled" : ""}>›</button></div>` : ""}` : '<p class="pv-empty">No matching opponent appearances in this sample.</p>'}`
    );
  }
  function face(id) {
    return /^\d+$/.test(id || "") ? '<img class="desk-face" alt="" loading="lazy" src="/nba-media/headshots/' + id + '">' : "";
  }
  const historyScope = "history";
  let expandedGame = "", indexedState, rosterIndex;
  const fold = value => String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
  const shortPosition = value => ({guard:"G", forward:"F", center:"C"}[fold(value)] || value || "");
  const teamLabel = (id, fallback) => state.teams?.[id]?.nickname || fallback || "Team";

  function roster() {
    if (state === indexedState) return rosterIndex;
    const games = new Map(state.games.map(g => [g.id, {...g, teams: new Map()}]));
    const archive = new Map(), priced = new Map();
    for (const m of [...state.saved_pregame_markets, ...state.markets, ...(state.combo_markets || []), ...(state.milestone_quotes || [])]) {
      const key = [m.game_id, m.team_id, m.player_id, m.stat].join("/");
      if (!priced.has(key)) priced.set(key, []);
      priced.get(key).push(m);
    }
    for (const quotes of priced.values()) {
      quotes.sort((a, b) => {
        if (!!a.threshold !== !!b.threshold) return a.threshold ? 1 : -1;
        if (a.threshold && b.threshold) {
          const distance = Math.abs(1 / a.over_odds - 0.5) - Math.abs(1 / b.over_odds - 0.5);
          if (distance) return distance;
        }
        return Date.parse(b.observed_at) - Date.parse(a.observed_at) || a.line - b.line;
      });
    }
    state.players.forEach((p, index) => {
      let teams = archive;
      if (!p.historical) {
        if (!games.has(p.game_id)) games.set(p.game_id, {id:p.game_id, teams:new Map()});
        teams = games.get(p.game_id).teams;
      }
      if (!teams.has(p.team_id)) teams.set(p.team_id, []);
      teams.get(p.team_id).push({p, index});
    });
    indexedState = state;
    return rosterIndex = {games, archive, priced};
  }
  function rosterPrice(p) {
    return offers(p)[0];
  }
  function defaultPlayer(gameId) {
    const schedule = [...roster().games.values()];
    const game = gameId ? roster().games.get(gameId)
      : schedule.find(g => g.status === 1 && g.teams.size) || schedule.find(g => g.teams.size);
    if (!game) return null;
    const rows = [...game.teams.values()].flat();
    rows.sort((a,b) => (rosterPrice(b.p)?.line ?? -1) - (rosterPrice(a.p)?.line ?? -1));
    return rows[0]?.p || null;
  }
  function matchupName(g) {
    return g.away && g.home ? g.away + " @ " + g.home : "Listed matchup";
  }
  function playerRows(rows) {
    return rows.map(({p,index}) => {
      const m = rosterPrice(p);
      const book = m?.book.toLowerCase() === "fanduel"
        ? '<img src="/fanduel.png" width="15" height="15" alt="FanDuel">' : esc(m ? bookLabel(m) : "");
      const quote = m ? book + " " + esc(m.threshold ? m.threshold + "+" : m.line) + '<span class="desk-price">O <b>' + odds(m.over_odds) + '</b>' +
        (m.under_odds == null ? "" : ' U <b>' + odds(m.under_odds) + '</b>') + '</span>'
        : '<span class="desk-no-line">' + (p.historical ? "Player history" : "No posted line") + '</span>';
      return '<button type="button" data-person="' + index + '" class="desk-player" aria-pressed="' + (playerKey(p) === playerKey(player)) + '">' + face(p.id) +
        '<span class="desk-roster-name">' + esc(p.name) + ' <small>' + esc(shortPosition(p.position)) + '</small></span><span class="desk-roster-line">' + quote + '</span></button>';
    }).join("");
  }
  function teamRows(tid, rows, query, history = false) {
    if (!rows?.length) return "";
    const abbr = rows[0].p.team, label = teamLabel(tid, abbr);
    const teamSearch = fold([abbr, label, state.teams?.[tid]?.name].join(" "));
    const matches = rows.filter(({p}) => !query || teamSearch.includes(query) || fold(p.name).includes(query))
      .sort((a,b) => (rosterPrice(b.p)?.line ?? -1) - (rosterPrice(a.p)?.line ?? -1) || a.p.name.localeCompare(b.p.name));
    if (!matches.length) return "";
    const priced = matches.filter(({p}) => rosterPrice(p));
    const unpriced = matches.filter(({p}) => !rosterPrice(p));
    const selectedUnpriced = unpriced.some(({p}) => playerKey(p) === playerKey(player));
    return '<div class="desk-team">' + logo(tid) + esc(label) + '</div>' + playerRows(priced) +
      (unpriced.length && priced.length && !query && !history
        ? '<details class="desk-unpriced"' + (selectedUnpriced ? ' open' : '') + '><summary>Players without a line (' + unpriced.length + ')</summary>' + playerRows(unpriced) + '</details>'
        : playerRows(unpriced));
  }
  function gameCard(g, query) {
    const open = Boolean(query) || expandedGame === g.id;
    const sameGame = fold(matchupName(g)).includes(query);
    const ids = [...new Set([g.away_id, g.home_id, ...g.teams.keys()].filter(Boolean))];
    const content = open ? ids.map(id => teamRows(id, g.teams.get(id), sameGame ? "" : query)).join("") : "";
    if (query && !content) return "";
    const side = (id, label) => '<span class="desk-match-team">' + logo(id) + '<span>' + esc(teamLabel(id,label)) + '</span></span>';
    const tip = g.starts_at ? new Date(g.starts_at) : null;
    const day = tip?.toLocaleDateString("en-US",{weekday:"short",timeZone:"America/Toronto"}) || "";
    const time = g.status === 3 ? "Final" : g.status === 2 ? "In progress" : tip?.toLocaleTimeString("en-US",{hour:"numeric",minute:"2-digit",timeZone:"America/Toronto"}) || "";
    const name = esc(matchupName(g)), gid = esc(g.id);
    const matchup = g.away && g.home ? logo(g.away_id) + esc(g.away) + ' @ ' + logo(g.home_id) + esc(g.home) : name;
    const back = open && !query ? '<span class="desk-back-games" aria-hidden="true">‹ Games</span>' : '';
    const heading = open ? back + '<span class="desk-match-title">' + matchup + ' <small>' + esc(time) + '</small></span>'
      : side(g.away_id, g.away || name) + '<span class="desk-tip"><span>' + esc(day) + '</span><strong>' + esc(time) + '</strong></span>' + side(g.home_id,g.home || "");
    return '<section class="desk-match"><button type="button" class="desk-match-button" data-matchup="' + gid +
      '" aria-label="' + name + '" title="' + (back ? "Back to all games" : "Browse team rosters") + '" aria-expanded="' + open + '" aria-controls="roster-' + gid + '">' + heading +
      '<span class="desk-chevron" aria-hidden="true"></span></button><div id="roster-' + gid + '"' + (open ? "" : " hidden") + '>' +
      (open && !content ? '<p class="pv-empty">No roster loaded for this game.</p>' : content) + '</div></section>';
  }
  function renderExplorer() {
    const market = get("desk-market"), scope = get("desk-game"), list = get("desk-list");
    if (!market.options.length) market.replaceChildren(...Object.entries(props).map(([k,v]) => new Option(v,k)));
    market.value = stat;
    const {games,archive} = roster();
    if (scope._state !== state) {
      const previous = scope.value;
      scope.replaceChildren(new Option("All games",""), ...[...games.values()].map(g => new Option(matchupName(g),g.id)),
        ...(archive.size ? [new Option("Player history",historyScope)] : []));
      scope.value = [...scope.options].some(opt => opt.value === previous) ? previous : "";
      scope._state = state;
      get("explorer-date").textContent = date(state.slate_date);
    }
    const query = fold(get("desk-search").value);
    if (expandedGame && !games.has(expandedGame)) expandedGame = "";
    const visibleGame = scope.value || (query ? "" : expandedGame);
    const html = scope.value === historyScope
      ? [...archive].map(([id,rows]) => teamRows(id,rows,query,true)).join("")
      : [...games.values()].filter(g => !visibleGame || g.id === visibleGame).map(g => gameCard(g,query)).join("");
    const empty = '<p class="pv-empty">' + (query ? "No matching players or teams." : "No games loaded for this slate.") + '</p>';
    const historyLink = !html && scope.value !== historyScope && archive.size ? '<button type="button" class="desk-history-link" data-history>Browse player history</button>' : "";
    const markup = html || empty + historyLink;
    if (list._lastMarkup !== markup) {
      list.innerHTML = markup;
      list._lastMarkup = markup;
    }
  }
  function placeExplorer() {
    const explorer = get("player-explorer");
    if (desktop.matches) get("prop-workspace").prepend(explorer);
    else get("pv-picker").append(explorer);
  }
  function focusRosterRow(row) {
    if (!row) return;
    row.focus({preventScroll:true});
    const list = get("desk-list"), bounds = list.getBoundingClientRect(), item = row.getBoundingClientRect();
    if (item.top < bounds.top) list.scrollTop += item.top - bounds.top;
    else if (item.bottom > bounds.bottom) list.scrollTop += item.bottom - bounds.bottom;
  }
  const rankBand = rank => rank == null ? "unknown" : rank <= 5 ? "strong" : rank <= 10 ? "above" :
    rank <= 20 ? "middle" : rank <= 25 ? "below" : "weak";
  function sectionTitle(name, note) {
    return '<div class="pv-section-title"><h2>' + esc(name) + '</h2><span>' + esc(note || report.season || "") + "</span></div>";
  }
  function scoringPanels() {
    const data = report.dashboard, note = [report.season, data?.phase].filter(Boolean).join(" · ");
    const styles = ["C&S", "< 10 ft", "Pull up"].map(label => data?.styles.find(row => row.label === label)).filter(Boolean), plays = (data?.plays || []).slice().sort((a,b) => b.points - a.points);
    const empty = '<p class="pv-empty">No published NBA breakdown for this player and competition.</p>';
    const title = (r) => esc(r.label + " · " + r.points + " field-goal points · opponent rank " + (r.rank ?? "unavailable"));
    const segment = r => '<div class="desk-style" title="' + title(r) + '" data-share="' + (r.share || 0) + '"><span>' + esc(r.label) +
      '</span><div class="rank-' + rankBand(r.rank) + '"><b>' + percent(r.share) + ' | ' + (r.rank == null ? "—" : "#" + r.rank) + '</b></div></div>';
    const stamp = "Season scoring distribution. Opponent rank #1 allows the fewest points per game in this category.";
    const shot = '<article class="desk-box desk-shots" title="' + stamp + '">' + sectionTitle("Shot type analysis", note) +
      (styles.some(r => r.points > 0) ? '<div class="desk-styles">' + styles.map(segment).join("") + "</div>" : empty) + '</article>';
    const play = '<article class="desk-box desk-plays" title="Share of season points. Free throws can also be counted in NBA play types. #1 allows the fewest points per game.">' + sectionTitle("Play type analysis", note) +
      (plays.length ? '<table><thead><tr><th>Play type</th><th>Player points</th><th>Opp def rank</th></tr></thead><tbody>' +
      plays.map(r => '<tr><td>' + esc(r.label) + '</td><td>' + fmt(r.per_game) + ' <small>(' + percent(r.share) +
        ')</small></td><td><b class="desk-rank rank-' + rankBand(r.rank) + '">' + (r.rank == null ? "N/A" : "#" + r.rank) + '</b></td></tr>').join("") + '</tbody></table>' : empty) + '</article>';
    return {shot, play};
  }
  function desktopPanels() {
    const analysis = get("desk-analysis"), stats = get("desk-stats");
    analysis.replaceChildren();
    stats.replaceChildren();
    if (!desktop.matches) return;
    if (!report || !player) {
      for (const id of ["desk-chips","desk-mates","desk-filter-detail"]) get(id).replaceChildren();
      return;
    }
    const rows = chartRows(), {line, side, market} = selection();
    const delta = line == null ? [] : rows.map(g => g.values[stat] - line);
    const hit = winSummary(delta, side);
    const hitLabel = hit.rate == null ? "—" : (hit.rate * 100).toFixed(1) + "% (" +
      delta.filter(v => side === "over" ? v > 0 : v < 0).length + "/" + delta.filter(v => v !== 0).length + ")";
    const keys = ["points","assists","rebounds","threes"];
    if (!keys.includes(stat)) keys.splice(0, 4, stat, "points", "assists", "rebounds");
    stats.innerHTML = '<div class="desk-hit"><small>Hit rate</small><strong class="' + (hit.rate == null ? "" : hit.rate >= 0.5 ? "desk-up" : "desk-down") + '">' + hitLabel +
      '</strong><span>' + (market ? (market.threshold ? "Break-even " : "Odds imply ") + (100 / market[side + "_odds"]).toFixed(1) + "% " + side : line == null ? "No book line" : "Reference line") + '</span></div>' +
      keys.map(k => '<div><small>' + short[k] + '</small><strong>' + fmt(avg(rows.map(g => g.values[k]).filter(Number.isFinite))) + '</strong></div>').join("");
    const peers = '<article class="desk-box desk-peers">' + similar() + "</article>";
    const court = '<article class="desk-box desk-court">' + shooting() + "</article>";
    const scoring = ["points","threes","points_assists","points_rebounds","points_rebounds_assists"].includes(stat);
    if (scoring) {
      const {shot, play} = scoringPanels();
      analysis.innerHTML = "<div>" + court + play + "</div><div>" + shot + peers + "</div>";
    } else if (stat === "assists" || stat === "rebounds_assists")
      analysis.innerHTML = "<div>" + court + "</div><div>" + peers + "</div>";
    else analysis.innerHTML = '<div class="desk-single">' + peers + "</div>";
    for (const segment of analysis.querySelectorAll("[data-share]")) segment.style.flexGrow = segment.dataset.share;
    desktopFilters();
  }
  function setWindow(n) {
    const select = get("pv-window");
    if (![...select.options].some(o => o.value === String(n))) select.add(new Option("Last " + n + " games", n));
    select.value = String(n);
    selectedGame = null;
    render();
  }
  function desktopFilters() {
    const season = get("desk-season");
    const available = report.seasons || [], year = Number((available[0] || "").slice(0,4));
    const years = year ? [year-2,year-1,year].map(y => y + "-" + String(y+1).slice(-2)) : [];
    const choices = [...new Set([...years,...available])].sort().concat("all");
    season.innerHTML = choices.map(k => {
      const loaded = k === "all" || available.includes(k);
      const text = k === "all" ? "All" : k.slice(2).replace("-", "/");
      return '<button data-season="' + esc(k) + '" aria-pressed="' + (k === (seasonChoice || report.season)) +
        '" title="' + (k === "all" ? "All imported seasons" : loaded ? k : k + " not imported") + '"' +
        (loaded ? "" : " disabled") + ">" + esc(text) + "</button>";
    }).join("");
    const count = Number(get("pv-window").value), total = report.games.length, sample = count ? Math.min(total, count) : total;
    get("desk-windows").innerHTML = [10,20,0].map(n => '<button data-count="' + n + '" aria-pressed="' + (n === count) + '">' + (n || "Max") + '</button>').join("") +
      '<span class="desk-step"><button aria-label="Fewer games" data-count="' + Math.max(1, sample-1) + '">−</button>' + sample +
      '<button aria-label="More games" data-count="' + Math.min(total || 1, sample+1) + '">+</button></span>';
    get("desk-filter-tabs").innerHTML = ["Suggested","Opp rankings","Splits","Stats"].map(k =>
      '<button data-filter-tab="' + k + '" aria-pressed="' + (filterTab === k) + '">' + k + '</button>').join("");
    const area = "Restricted area";
    const metric = stat === "assists" || stat === "rebounds_assists" ? "Potential assists" : stat === "rebounds" ? "Rebound chances" : stat === "threes" ? "Three-point attempts" : "Points";
    const pos = "Def vs position (" + short[stat] + ")", oppStat = stat === "threes" ? "three_attempts" : stat;
    const team = "Opp " + (stat === "threes" ? "3PT attempts" : props[stat].toLowerCase());
    const info = new Map([[area,{rank:report.court.points.zones.restricted_area?.rank}]]);
    const positionData = report.ranks?.position?.[stat], teamData = report.ranks?.team?.[oppStat];
    if (positionData) info.set(pos, positionData);
    if (teamData) info.set(team, teamData);
    for (const r of [...(report.dashboard?.styles || []), ...(report.dashboard?.plays || [])]) info.set(r.label, {rank:r.rank});
    const ranks = [...info.keys()];
    const splits = ["H2H", "Home", "Away"];
    const metrics = ["Minutes","Points","Potential assists","Rebound chances","Three-point attempts"];
    const search = get("desk-filter-search").value.trim().toLowerCase();
    const chips = search ? [...new Set([...metrics,...ranks,...splits])].filter(k => k.toLowerCase().includes(search)) :
      filterTab === "Splits" ? splits : filterTab === "Stats" ? metrics : filterTab === "Opp rankings" ? ranks :
      ["Minutes",(["assists","rebounds","threes"].includes(stat) ? teamData && team : positionData && pos), "H2H",
        metric === "Points" && info.has("Transition") ? "Transition" : metric, metric === "Points" ? area : positionData && pos].filter(Boolean);
    get("desk-chips").innerHTML = chips.map(k => {
      const ranking = info.get(k)?.rank;
      const badge = ranking ? ' <b class="desk-rank-fg rank-' + rankBand(ranking) + '">#' + ranking + "</b>" : "";
      return '<button data-filter-key="' + esc(k) + '" aria-pressed="' + (detailFilter === k || split === k) + '">' + esc(k) + badge + '</button>';
    }).join("") || '<small>No matching filters.</small>';
    const key = detailFilter;
    let detail = "";
    if (key === "Minutes") detail = '<label>Minimum minutes <input id="desk-minutes" type="number" min="0" max="80" value="' + minMinutes + '"></label>';
    else if (ranks.includes(key)) {
      const r = info.get(key);
      detail = esc(report.opponent?.abbr || "Opponent") + (r.rank ? " ranks #" + r.rank +
        (r.games ? " of " + r.teams + " defenses · " + fmt(r.per_game) + " allowed per game across " + r.games + " verified games." :
          " by points allowed per game.") + " #1 allows the fewest." : " has no verified rank for this category.");
    } else if (trackedFields[key]) {
      const values = chartRows().map(g => observedMetric(g,key)).filter(Number.isFinite);
      detail = esc(key) + " per game · " + fmt(avg(values)) + " (" + values.length + " measured games)";
      detail += '<label>Minimum <input id="desk-tracked-min" type="number" min="0" step="1" value="' + (minimums[key] || 0) + '"></label>';
    }
    if (split || minMinutes || Object.keys(minimums).length) detail += '<button data-clear-splits>Clear graph filters</button>';
    get("desk-filter-detail").innerHTML = detail;
    const mates = (player.teammates || []).map(id => {
      const sample = status => report.games.filter(g => g.teammates?.[id] === status).map(g => g.values[stat]).filter(Number.isFinite);
      const out = sample("out"), played = sample("played"), delta = out.length && played.length ? avg(out) - avg(played) : null;
      return {id, delta, out:out.length, played:played.length};
    }).sort((a,b) => Number(outs.has(b.id)) - Number(outs.has(a.id)) || Number(player.inactive?.includes(b.id) || false) - Number(player.inactive?.includes(a.id) || false) ||
      Number(b.delta != null) - Number(a.delta != null) || (b.out+b.played) - (a.out+a.played));
    get("desk-mates").innerHTML = mates.map(m => {
      const name = player.teammate_names?.[m.id] || m.id;
      const title = name + " out · " + m.out + " games out, " + m.played + " played · difference in " + short[stat] + " per game";
      return '<button data-mate="' + esc(m.id) + '" aria-pressed="' + outs.has(m.id) + '" title="' + esc(title) + '">' + face(m.id) +
        '<span>' + esc(name.replace(/^(\S)\S* /, "$1. ")) + '</span><b class="' + (m.delta == null ? "" : m.delta < 0 ? "desk-down" : "desk-up") + '">' +
        signed(m.delta) + '</b></button>';
    }).join("") || '<small>No teammates in this roster.</small>';
  }
  get("desk-market").onchange = () => setStat(get("desk-market").value);
  get("desk-game").onchange = () => {
    expandedGame = get("desk-game").value;
    get("desk-list").scrollTop = 0;
    renderExplorer();
  };
  get("desk-search").oninput = () => { get("desk-list").scrollTop = 0; renderExplorer(); };
  get("desk-list").addEventListener("click", e => {
    const button = e.target.closest("button");
    if (button?.hasAttribute("data-history")) {
      get("desk-game").value = historyScope;
      renderExplorer();
      get("desk-search").focus();
    } else if (button?.dataset.matchup) {
      const id = button.dataset.matchup;
      expandedGame = get("desk-search").value || expandedGame !== id ? id : "";
      if (!expandedGame) get("desk-game").value = "";
      get("desk-search").value = "";
      renderExplorer();
      if (expandedGame) get("desk-list").scrollTop = 0;
      focusRosterRow(get("desk-list").querySelector('[data-matchup="' + CSS.escape(id) + '"]'));
    }
  });
  placeExplorer();
  get("desk-share").onclick = () => get("pv-share").click();
  get("desk-filter-search").oninput = () => {if (report) desktopFilters();};
  get("desk-filter-detail").addEventListener("change", e => {
    if (e.target.id === "desk-tracked-min") {
      const n = e.target.valueAsNumber;
      if (n > 0) minimums[detailFilter] = n;
      else delete minimums[detailFilter];
      selectedGame = null; render(); return;
    }
    if (e.target.id !== "desk-minutes") return;
    minMinutes = Math.max(0, Math.min(80, e.target.valueAsNumber || 0)); selectedGame = null; render();
  });
  get("prop-workspace").addEventListener("click", e => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.classList.contains("desk-filter-toggle")) {
      const closed = get("prop-workspace").classList.toggle("desk-filter-closed");
      document.querySelector("[aria-controls='desk-filters']").setAttribute("aria-expanded", !closed);
    } else if (b.id === "desk-next") {
      const strip = document.querySelector(".pv-stats");
      strip.scrollBy({left: strip.scrollLeft + strip.clientWidth >= strip.scrollWidth - 2 ? -strip.scrollWidth : strip.clientWidth * 0.7, behavior:"smooth"});
    } else if (b.dataset.season) {seasonChoice = b.dataset.season; load();}
    else if (b.hasAttribute("data-count")) setWindow(Number(b.dataset.count));
    else if (b.dataset.page) {peerPage += Number(b.dataset.page); desktopPanels();}
    else if (b.dataset.filterTab) {filterTab = b.dataset.filterTab; detailFilter = ""; desktopFilters();}
    else if (b.dataset.filterKey) {
      const k = b.dataset.filterKey;
      if (["H2H","Home","Away"].includes(k)) {split = split === k ? "" : k; detailFilter = ""; selectedGame = null;}
      else detailFilter = detailFilter === k ? "" : k;
      render();
    } else if (b.hasAttribute("data-clear-splits")) {split = ""; minMinutes = 0; minimums = {}; selectedGame = null; render();}
    else if (b.hasAttribute("data-saved-lines")) {savedMarkers = !savedMarkers; render();}
    else if (b.dataset.mate) {
      const checkbox = [...get("pv-out-list").querySelectorAll("input")].find(input => input.value === b.dataset.mate);
      checkbox?.click();
    }
  });
  desktop.addEventListener("change", () => {placeExplorer(); if (state && visible()) render();});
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
        <span>${m.line == null ? short[stat] + " · No line" : esc((m.market ? (p.pregame_closed ? "Pregame · " : "") + bookLabel(m.market) : "Ref") + " · " + (m.market?.threshold ? m.market.threshold + "+" : m.line) + " " + short[stat])}</span></button>`;
    };
    rail.innerHTML = `<button id="pv-match" type="button" aria-label="Choose player or matchup"><span>${esc(game ? game.away + " @ " + game.home : player.team || "Players")}</span><small>Change player ⌄</small></button><div id="pv-track">${others.map(makeCard).join("")}</div>`;
    const track = get("pv-track"),
      active = track.querySelector('[aria-pressed="true"]');
    if (active) track.scrollLeft = active.offsetLeft;
  }
  function render() {
    header();
    if (!desktop.matches) rail();
    if (state) renderExplorer();
    const body = get("pv-body");
    if (!player) body.innerHTML = '<p class="pv-empty">Choose a player to view their game log.</p>';
    else if (failed)
      body.innerHTML =
        '<p class="pv-empty">Player data could not be loaded. <button data-retry>Retry</button></p>';
    else if (!report) body.innerHTML = '<p class="pv-empty" role="status">Loading player history…</p>';
    else body.innerHTML = desktop.matches || pane === "graph" ? graph() : pane === "shooting" ? shooting() : similar();
    desktopPanels();
    if (player && visible()) {
      const url = new URL(location.href);
      url.searchParams.set("player", player.id);
      url.searchParams.set("team", player.team_id);
      url.searchParams.set("stat", stat);
      url.searchParams.set("view", pane);
      const pref = preference();
      if (pref.source === "custom" && Number.isFinite(pref.line)) url.searchParams.set("ref", pref.line);
      else url.searchParams.delete("ref");
      const selected = selection();
      if (selected.market?.threshold) url.searchParams.set("milestone", selected.market.threshold);
      else url.searchParams.delete("milestone");
      if (selected.side === "under") url.searchParams.set("side", "under");
      else url.searchParams.delete("side");
      history.replaceState(null, "", url);
    }
  }
  function load() {
    if (!visible() || !player) return;
    const key = JSON.stringify([playerKey(player), get("pv-phase").value, seasonChoice, player.pregame?.lineup_checked, player.pregame?.injury_received, player.pregame_closed, Array.from(outs).sort()]);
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
      phase: get("pv-phase").value, season: seasonChoice || null,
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
  function setStat(value) {
    stat = value; peerPage = 0; detailFilter = ""; selectedGame = null;
    render();
  }
  function choose(p, marketStat, {browseSlate = false, side} = {}) {
    if (!p) return;
    if (Object.hasOwn(props, marketStat)) stat = marketStat;
    if (side === "over" || side === "under") prefs.set(playerKey(p) + "/" + stat, {side});
    const pickerOpen = get("pv-picker").open;
    get("pv-picker").open = false;
    expandedGame = browseSlate ? "" : p.game_id;
    get("desk-search").value = "";
    if (p.historical) get("desk-game").value = historyScope;
    else if (get("desk-game").value !== p.game_id) get("desk-game").value = "";
    updatePlayer(p);
    showView("research");
    if (pickerOpen) get("pv-picker").querySelector("summary").focus({preventScroll:true});
  }
  function playerChanged(p) {
    if (playerKey(p) !== playerKey(player)) {
      clearTimeout(timer);
      controller?.abort();
      activeKey = "";
      report = null;
      failed = false;
      outs = new Set();
      seasonChoice = ""; split = ""; minMinutes = 0; minimums = {}; peerPage = 0; detailFilter = "";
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
    if (player !== p) activeKey = "";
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
      for (const k of ["player", "team", "stat", "view", "ref", "side", "milestone"]) url.searchParams.delete(k);
      history.replaceState(null, "", url);
    }
  }
  function start() {
    if (state) renderExplorer();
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
      let pref = valid ? {source: "custom", line: ref, side} : {side};
      const threshold = Number(params.get("milestone"));
      if (!valid && Number.isInteger(threshold) && threshold >= 1 && threshold <= 999) {
        const quote = offers(p).find(m => m.threshold === threshold);
        pref = quote ? {source: quote.id, side: "over"} : {source: "custom", line: threshold - 0.5, side: "over"};
      }
      prefs.set(playerKey(p) + "/" + stat, pref);
    }
    if (p) choose(p, stat, {browseSlate:true});
    else showView(params.get("view")==="tracker" ? "tracker" : "screener");
  }
  function editLine() {
    if (!player) return;
    const s = selection(),
      options = offers(player);
    get("pv-source").replaceChildren(
      ...options.map((m) => new Option((player.pregame_closed ? "Pregame · " : "") + bookLabel(m) + " · " +
        (m.threshold ? `${m.threshold}+ ${short[stat]} (O${m.line}) · ${odds(m.over_odds)}` : m.line + " " + short[stat]), m.id)),
      new Option("My reference line", "custom"),
    );
    get("pv-source").value = s.market?.id || "custom";
    get("pv-side").value = s.side;
    get("pv-custom").value = preference().line ?? "";
    updateLineFields();
    get("pv-line-dialog").showModal();
  }
  function updateLineFields() {
    const market = offers(player).find(m => m.id === get("pv-source").value);
    const side = get("pv-side");
    side.querySelector('option[value="under"]').disabled = !!market?.threshold;
    if (market?.threshold) side.value = "over";
    get("pv-custom").disabled = get("pv-custom-label").hidden = get("pv-source").value !== "custom";
    get("pv-log-ticket").hidden = state.data_kind !== "observed" || player.pregame_closed || !market || !["fanduel","bet365"].includes(market.book);
  }
  get("pv-source").onchange = updateLineFields;
  get("pv-log-ticket").onclick = () => {
    const market = offers(player).find(m => m.id===get("pv-source").value);
    if (market) {
      get("pv-line-dialog").close();
      Tracker.draft([{market,side:get("pv-side").value,entry:"player",scenarioOut:[...outs]}]);
    }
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
  get("prop-workspace").onchange = (e) => {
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
      b.scrollIntoView({block:"nearest", inline:"nearest"});
      setStat(b.dataset.stat);
    } else if (b.dataset.pane) {
      pane = b.dataset.pane;
      render();
    } else if (b.dataset.court) {
      courtMode = b.dataset.court;
      render();
    } else if (b.dataset.peers) {
      peerMode = b.dataset.peers; peerPage = 0;
      render();
    } else if (b.hasAttribute("data-bar")) {
      selectedGame = Number(b.dataset.bar);
      const node = get("pv-body").querySelector(".pv-chart-foot span");
      const g = chartRows()[selectedGame];
      node.textContent =
        date(g.date) + " · " + (g.opponent || "—") + " · " + g.values[stat] + " " + short[stat];
    } else if (b.hasAttribute("data-edit-line")) editLine();
    else if (b.hasAttribute("data-retry")) load();
    else if (b.hasAttribute("data-person")) {
      const fromRoster = desktop.matches && get("desk-list").contains(b);
      choose(state.players[Number(b.dataset.person)]);
      if (fromRoster) focusRosterRow(get("desk-list").querySelector('[data-person][aria-pressed="true"]'));
    }
    else if (b.id === "pv-match") {
      get("pv-picker").open = true;
      get("desk-search").focus();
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
  return { open, leave, start, choose, playerChanged, defaultPlayer, selected: () => player };
})();
