"use strict";
const Tracker = (() => {
  const el = (id) => document.getElementById("track-" + id);
  const statNames = {
    points: "Points",
    rebounds: "Rebounds",
    assists: "Assists",
    threes: "Threes",
    points_rebounds: "Pts + Reb",
    points_assists: "Pts + Ast",
    rebounds_assists: "Reb + Ast",
    points_rebounds_assists: "Pts + Reb + Ast",
  };
  const statusNames = {
    open: "Open",
    won: "Won",
    lost: "Lost",
    void: "Void",
    push: "Push",
    cashout: "Cashed out",
    review: "Needs review",
    excluded: "Excluded",
  };
  const angles = {
    matchup: "Matchup",
    minutes: "Minutes / role",
    absence: "Teammate out",
    price: "Price / boost",
    personal: "Personal read",
  };
  const share = (v) => (v * 100).toFixed(1) + "%";
  const bookName = (book) =>
    book === "fanduel" ? "FanDuel NJ" : book === "fanduel ontario" ? "FanDuel Ontario" : book;
  const safe = (v) => escapeHtml(String(v ?? ""));
  const sign = (v) => (v > 0 ? "+" : "");
  const pct = (v) => (v == null ? "—" : sign(v) + (v * 100).toFixed(1) + "%");
  const units = (v) => (v == null ? "—" : Number(v.toFixed(4)) + "u");
  const ticketDate = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Toronto",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  const monthName = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", month: "short", year: "2-digit" });
  function dayOf(ticket) {
    if (ticket.receipt?.game_date) return ticket.receipt.game_date;
    const parts = Object.fromEntries(
      ticketDate.formatToParts(new Date(ticket.placed)).map((p) => [p.type, p.value]),
    );
    return `${parts.year}-${parts.month}-${parts.day}`;
  }
  const monthOf = (t) => dayOf(t).slice(0, 7);
  const monthLabel = (month) => monthName.format(new Date(month + "-01T12:00:00Z"));
  const cashNet = (t) => (t.returned == null ? null : t.returned - (t.cash_stake ?? t.stake));
  const tone = (v) => (v > 0 ? "track-positive" : v < 0 ? "track-negative" : "");
  const netText = (v) => (v == null ? "—" : sign(v) + v.toFixed(2));
  const legSummary = (l) =>
    `${l.name} ${l.side === "over" ? "Over" : "Under"} ${l.line} ${statNames[l.stat]}`;
  function playSummary(ticket) {
    if (ticket.legs.length === 1) return legSummary(ticket.legs[0]);
    const players = new Map();
    for (const leg of ticket.legs) {
      if (!players.has(leg.name)) players.set(leg.name, []);
      players.get(leg.name).push(`${leg.side === "over" ? "O" : "U"}${leg.line} ${statNames[leg.stat]}`);
    }
    const plays = [...players].map(([name, props]) => name + " " + props.join(" / "));
    return (ticket.receipt?.doubles ? "Round robin · " : "") + plays.join(" + ");
  }
  const odds = (v) => (v >= 2 ? "+" + Math.round((v - 1) * 100) : String(Math.round(-100 / (v - 1))));
  const stamp = (v) =>
    new Date(v).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  const localInput = (d) => new Date(+d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  const legText = (l) => `${l.name} ${l.side} ${l.line} ${statNames[l.stat]}`;
  const choice = (value, label) => `<option value="${safe(value)}">${safe(label)}</option>`;
  const label = (name, html) => `<label>${name}${html}</label>`;
  const numberInput = (name, extra = "") => `<input name="${name}" type="number" required ${extra}>`;
  let data,
    mode = "actual",
    visibleTickets = [],
    month = "",
    limit = 100,
    editing,
    options = [],
    loadNumber = 0,
    optionNumber = 0;
  let boards = {}, feedFailed = false, liveTimer, polling = false, lastGradeRefresh = 0;
  const timeLabel = (at) => new Date(at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  const hasOpen = (t) => t.id && t.status === "open";
  const delayedBoard = (g) => feedFailed || g?.stale || (g?.checked && Date.now() - Date.parse(g.checked) > 90000);
  function legStanding(leg) {
    if (leg.result !== "open") return { value: leg.actual, label: statusNames[leg.result], state: leg.result };
    const board = boards[leg.game_id];
    const delayed = delayedBoard(board);
    if (!board?.checked || board.phase === "scheduled") {
      const ahead = Date.parse(leg.starts_at) > Date.now();
      const label = delayed ? "Feed delayed" : ahead ? "Tips " + timeLabel(leg.starts_at)
        : board?.phase === "scheduled" ? "Pregame" : "Awaiting live stats";
      return { label, state: "pending" };
    }
    const player = board.players?.[leg.team_id]?.[leg.player_id];
    if (!player?.played) return { label: player?.inactive ? "Inactive" : !player ? "No player stats"
      : board.phase === "final" ? "Did not play" : "Yet to play", state: "pending" };
    const parts = leg.stat.split("_").map((stat) => player[stat]);
    if (!parts.every(Number.isInteger)) return { label: "Stat unavailable", state: "pending" };
    const value = parts.reduce((sum, n) => sum + n, 0);
    const covering = leg.side === "over" ? value > leg.line : value < leg.line;
    const label = value === leg.line ? "At line" : covering ? "Covering"
      : leg.side === "under" ? "Above line" : board.phase === "final" ? "Below line" : "Needs " + (Math.floor(leg.line) + 1 - value);
    return { value, label, state: covering ? "covering" : value === leg.line ? "level" : "short" };
  }
  function legMeter(leg, standing) {
    const { value, label } = standing;
    if (!Number.isInteger(value)) return '';
    const scale = Math.max(1, value, leg.line) * 1.16;
    const x = (n) => (4 + 92 * n / scale).toFixed(2) + "%";
    const point = x(value), target = x(leg.line);
    return `<svg class="slip-meter" role="img" aria-label="${safe(leg.name)}: ${value} on ${safe(leg.side)} ${safe(leg.line)} ${safe(statNames[leg.stat])}. ${safe(label)}.">
      <line class="meter-rail" x1="4%" x2="96%" y1="23" y2="23"/>
      <line class="meter-fill" x1="4%" x2="${point}" y1="23" y2="23"/>
      <line class="meter-mark" x1="${target}" x2="${target}" y1="15" y2="32"/>
      <text class="meter-target" x="${target}" y="11" text-anchor="middle">${safe(leg.line)}</text>
      <rect class="meter-badge" x="${point}" y="16" transform="translate(-13 0)" width="26" height="15" rx="5"/>
      <text class="meter-value" x="${point}" y="27" text-anchor="middle">${value}</text></svg>`;
  }
  function scoreCard(gameId) {
    const g = boards[gameId];
    if (!g) return "";
    const stale = delayedBoard(g);
    const started = ["live","final"].includes(g.phase);
    const status = started ? g.clock || (g.phase === "final" ? "Final" : "In game")
      : g.phase === "scheduled" ? "Pregame · " + timeLabel(g.starts_at) : "Awaiting live score";
    const checked = g.checked ? (stale ? "Last received " : "Checked ") + timeLabel(g.checked) : "";
    const score = (side) => `<b>${safe(g[side].team)}${started ? " " + safe(g[side].score ?? "—") : ""}</b>`;
    return `<div class="slip-game"><div>${score("away")} <span>@</span> ${score("home")}
      <strong>${safe(status)}</strong></div><small>${[stale && "Feed delayed",checked].filter(Boolean).map(safe).join(" · ")}</small>
      ${started && g.play?.text ? `<p>Last play${g.play.at ? " · " + safe(timeLabel(g.play.at)) : ""} · ${safe(g.play.text)}</p>` : ""}</div>`;
  }
  function ticketMeter(rows, legs) {
    return rows.map((r, i) => {
      const leg = legs[i];
      let fraction = 0;
      if (r.state === "covering" || r.state === "won") fraction = 1;
      else if (leg.side === "over" && leg.result === "open" && Number.isInteger(r.value)) {
        fraction = Math.min(1, r.value / (Math.floor(leg.line) + 1));
      }
      return `<progress data-result="${safe(r.state)}" max="1" value="${fraction}"></progress>`;
    }).join("");
  }
  function paintLive() {
    for (const [index,t] of visibleTickets.entries()) {
      if (!hasOpen(t)) continue;
      const detail = document.getElementById("track-detail-" + index);
      if (!detail) continue;
      const rows = t.legs.map(legStanding);
      const current = rows.filter(r => ["won","covering"].includes(r.state)).length;
      const games = [...new Set(t.legs.map(l => l.game_id))];
      const started = games.some(id => ["live","final"].includes(boards[id]?.phase));
      const delayed = games.some(id => delayedBoard(boards[id]));
      const known = rows.some(r => Number.isInteger(r.value));
      const caption = known ? `${current}/${rows.length} ${rows.length === 1 ? "leg" : "legs"} covering` : rows[0].label;
      const phase = delayed ? "Delayed" : games.some(id => boards[id]?.phase === "live") ? "Live"
        : started ? "Final box" : "";
      const summary = `<strong>${safe([phase,caption].filter(Boolean).join(" · "))}</strong>
        <span aria-hidden="true">${ticketMeter(rows,t.legs)}</span>`;
      const inline = detail.previousElementSibling.querySelector(".track-live-inline");
      if (inline) inline.innerHTML = summary;
      if (detail.hidden) continue;
      detail.querySelector(".slip-progress").innerHTML = summary;
      detail.querySelector(".slip-games").innerHTML = games.map(scoreCard).join("");
      const closeNote = detail.querySelector(".slip-notes span:last-child");
      if (started && closeNote?.textContent === "Awaiting tipoff") closeNote.textContent = "No qualifying leg closes";
      for (const [i, item] of detail.querySelectorAll(".slip-double-live").entries()) {
        const legIds = t.receipt.doubles[i].flatMap(group => t.receipt.groups[group].legs);
        const count = legIds.filter(j => ["covering", "won"].includes(rows[j].state)).length;
        item.textContent = legIds.some(j => rows[j].state === "lost") ? "Lost" : `${count}/${legIds.length} legs covering`;
      }
      for (const li of detail.querySelectorAll("[data-leg-index]")) {
        const j = Number(li.dataset.legIndex), r = rows[j];
        if (t.legs[j].result === "open") {
          li.querySelector(".slip-actual").textContent = r.value ?? "—";
          li.querySelector(".slip-grade").textContent = r.label;
        }
        li.dataset.standing = r.state;
        li.querySelector(".slip-leg-live").innerHTML = legMeter(t.legs[j], r);
      }
    }
  }
  function watching() {
    return !document.hidden && !document.getElementById("tracker").hidden && mode === "actual"
      && visibleTickets.some(hasOpen);
  }
  function scheduleLive(delay = 0) {
    clearTimeout(liveTimer);
    if (watching() && !polling) liveTimer = setTimeout(updateLive, delay);
  }
  async function updateLive() {
    if (!watching() || polling) return;
    polling = true;
    let delay = 20000;
    try {
      const legs = visibleTickets.filter(hasOpen).flatMap(t => t.legs);
      const ids = [...new Set(legs.map(l => l.game_id).filter(id => /^\d{10}$/.test(id)))];
      const next = {};
      // Usually one slate. All-tickets view can also include open bets on later dates.
      for (let start = 0; start < ids.length; start += 30) {
        const query = new URLSearchParams(ids.slice(start,start+30).map(id => ["game",id]));
        Object.assign(next, await request("/api/tracker-live?" + query));
      }
      boards = next;
      feedFailed = false;
      if (Object.values(next).some(g => g.loading && !g.checked)) delay = 2500;
      if (legs.some(l => l.result === "open" && next[l.game_id]?.graded) && Date.now()-lastGradeRefresh > 60000) {
        lastGradeRefresh = Date.now();
        await open();
      }
    } catch {
      feedFailed = true;
    } finally {
      polling = false;
      if (watching()) paintLive();
      scheduleLive(delay);
    }
  }
  document.addEventListener("visibilitychange", () => scheduleLive());
  window.addEventListener("online", () => scheduleLive());

  function render() {
    if (!data) return;
    const s = data.summary;
    const metric = (title, value, caption) =>
      `<article><span>${title}</span><strong>${value}</strong><small>${caption}</small></article>`;
    const paper = mode === "paper",
      filter = el("filter").value;
    if (paper) {
      const singles = data.paper.filter((t) => t.legs.length === 1 && !t.opportunity);
      const pairs = data.paper.filter((t) => t.legs.length > 1);
      const covered = singles.filter((t) => t.clv != null);
      const priced = pairs.filter((t) => t.raw_clv != null);
      const mean = (rows, key) =>
        rows.length ? rows.reduce((sum, t) => sum + t[key], 0) / rows.length : null;
      const o = data.opportunity_results;
      const results = o.outcomes;
      el("metrics").innerHTML =
        metric("Unique opportunity picks", o.count, (results.won || 0) + "W / " + (results.lost || 0) + "L / " + (results.push || 0) + "P · " + (results.void || 0) + " void · " + ((results.open || 0) + (results.review || 0)) + " pending") +
        metric("Flat 1u ROI", pct(o.roi), units(o.net) + " net on " + units(o.risked)) +
        metric("Opportunity fair CLV", pct(o.avg_fair_clv), o.fair_covered + " / " + o.close_eligible + " started") +
        metric("Opportunity raw CLV", pct(o.avg_raw_clv), o.raw_covered + " / " + o.close_eligible + " started") +
        metric("Manual paper singles", singles.length, "Paper selections") +
        metric("Saved pairs", pairs.length, "Quoted paper slices") +
        metric(
          "Average fair CLV",
          pct(mean(covered, "clv")),
          covered.length + " / " + singles.filter((t) => t.started).length + " started singles",
        ) +
        metric(
          "Average raw pair CLV",
          pct(mean(priced, "raw_clv")),
          priced.length + " / " + pairs.filter((t) => t.started).length + " started pairs",
        );
    } else {
      el("metrics").innerHTML =
        metric("Net units", units(s.net), s.count + " tickets · " + s.won + "W / " + s.lost + "L") +
        metric("Settled ROI", pct(s.roi), units(s.risked) + " settled risk") +
        metric(
          "Open cash stake",
          units(s.open_stake),
          s.open_bonus ? units(s.open_bonus) + " bonus also open" : "Open or under review",
        ) +
        metric("Average fair CLV", pct(s.avg_clv), s.covered + " / " + s.eligible + " started singles");
    }
    const exposure = data.open_exposure || [];
    el("exposure").hidden = paper;
    el("exposure-rows").innerHTML = exposure.length
      ? table(["Exact leg", "Tickets", "Open stake"], exposure.map(row => [
          safe(legText(row) + " · " + row.game_id), row.tickets,
          units(row.cash_stake) + (row.bonus_stake ? " + " + units(row.bonus_stake) + " bonus" : ""),
        ]))
      : "<p>No unresolved legs on open tickets.</p>";
    el("actual").setAttribute("aria-pressed", String(!paper));
    el("paper").setAttribute("aria-pressed", String(paper));
    el("filter").hidden = paper;
    el("monthly").hidden = paper;
    const balances = data.balance_snapshots ?? [];
    el("balances").hidden = paper || !balances.length;
    if (!el("balances").hidden) renderBalances(balances);
    const included = data.tickets.filter((t) => t.status !== "excluded");
    const settled = included.filter((t) => t.returned != null);
    if (!paper) renderMonths(settled);
    el("filter").querySelector('[value="open"]').textContent =
      `Open (${included.filter((t) => t.status === "open").length})`;
    const rows = paper
      ? data.paper.slice().reverse()
      : filter === "settled"
        ? settled.filter((t) => !month || monthOf(t) === month)
        : filter
          ? data.tickets.filter((t) => t.status === filter)
          : included;
    const title = paper
      ? "Paper picks"
      : {
          settled: "Graded plays",
          open: "Open plays",
          review: "Needs review",
          excluded: "Excluded plays",
          "": "All plays",
        }[filter];
    el("list-title").textContent = title;
    const count = rows.length + (paper ? " paper pick" : " ticket") + (rows.length === 1 ? "" : "s");
    el("count").textContent =
      (rows.length > limit ? `Most recent ${limit} of ` : "") +
      count +
      (!paper && filter === "settled" ? (month ? " · " + monthLabel(month) : " · Settled only") : "");
    visibleTickets = rows.slice(0, limit);
    el("list").innerHTML = rows.length
      ? `<table class="track-table" aria-labelledby="track-list-title">
      <thead><tr><th class="track-date-col" scope="col">Date</th><th scope="col">Play</th>
      <th class="track-odds-col" scope="col" title="Decimal odds">Odds</th><th class="track-stake-col" scope="col">Stake</th>
      <th class="track-result-col" scope="col">Result</th><th class="track-pl-col" scope="col">${paper ? "CLV" : "P/L"}</th></tr></thead>
      <tbody>${visibleTickets.map(ticketView).join("")}</tbody></table>`
      : `<p class="track-empty">${paper ? "No saved paper picks yet." : "No tickets in this view."}</p>`;
    el("more").hidden = rows.length <= limit;
    const availability = data.monitor.availability;
    el("status").textContent = data.monitor.running
      ? [data.monitor.capture, data.monitor.finals, availability?.checked && ("NBA availability checked " + stamp(availability.checked) + (availability.warnings?.length ? " · partial coverage" : ""))].filter(Boolean).join(" · ")
      : data.monitor.capture === "Waiting for tracked games"
        ? "Automatic capture is offline."
        : data.monitor.capture;
    paintLive();
    scheduleLive();
  }
  const money = (cents) => "$" + (cents / 100).toLocaleString("en-CA", {
    minimumFractionDigits: 2, maximumFractionDigits: 2,
  });
  const balanceTime = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Toronto", year: "numeric", month: "short", day: "numeric",
    hour: "numeric", minute: "2-digit", timeZoneName: "short",
  });
  function renderBalances(rows) {
    el("balance-total").textContent =
      money(rows.reduce((sum, row) => sum + row.available_cents, 0)) + " available across books";
    el("balance-books").innerHTML = rows.map((row) => `<article>
      <div class="track-book-line"><h3>${safe(bookName(row.book))}</h3><strong>${money(row.available_cents)}</strong></div>
      <small>As of ${safe(balanceTime.format(new Date(row.reported_at)))}</small>
      <dl><div><dt>Initial deposit</dt><dd>${money(row.initial_deposit_cents)}</dd></div>
      <div><dt>Pending cash</dt><dd>${money(row.pending_cash_cents)}</dd></div>
      <div><dt>Pending bonus</dt><dd>${money(row.pending_bonus_cents)}</dd></div></dl>
    </article>`).join("");
  }
  function renderMonths(settled) {
    const totals = new Map();
    for (const t of settled) {
      const key = monthOf(t);
      totals.set(key, (totals.get(key) || 0) + cashNet(t));
    }
    if (!totals.has(month)) month = "";
    el("all-months").hidden = !month;
    el("months").innerHTML =
      [...totals.keys()]
        .sort()
        .map((key) => {
          const value = totals.get(key);
          return `<button class="track-month" data-month="${key}" aria-pressed="${month === key}"
        title="${monthLabel(key)} · ${sign(value)}${units(value)}"><span>${monthLabel(key)}</span>
        <strong class="${tone(value)}">${netText(value)}u</strong></button>`;
        })
        .join("") || '<p class="track-empty">Monthly totals appear after the first graded ticket.</p>';
  }
  function ticketOdds(t) {
    if (t.price == null) return t.receipt?.doubles ? "By double" : "Odds unlisted";
    return t.receipt?.boost_pct && t.price >= 2
      ? "+" + Number(((t.price - 1) * 100).toFixed(2))
      : odds(t.price);
  }

  function decisionText(read, leg) {
    if (read.source === "unavailable") return read.detail;
    const label = read.source === "saved_paper" ? "Paper forecast saved " + stamp(read.as_of) : "Pregame estimate";
    const details = [];
    if (read.mean != null) details.push(read.mean.toFixed(1) + " " + statNames[leg.stat].toLowerCase());
    if (read.minutes != null) details.push(read.minutes.toFixed(1) + " minutes");
    const projection = details.length ? details.join(" in ") + ". " : "";
    let text = label + " · " + projection + share(read.win) + " to go " + leg.side + " " + leg.line + ".";
    const rotation = read.rotation;
    if (rotation) {
      const context = [rotation.status, rotation.role && rotation.certainty + " " + rotation.role].filter(Boolean);
      if (context.length) text += " " + context.join(" · ") + ".";
    }
    if (read.absence_games > 0 && read.absent?.length) {
      text +=
        " Includes " +
        read.absence_games +
        (read.absence_games === 1 ? " game" : " games") +
        " with " +
        (read.absent.length <= 2 ? read.absent.join(" and ") : "all " + read.absent.length + " selected teammates") +
        " out.";
    } else {
      const factors = Object.entries(read.matchup_volume || {}).sort(
        (a, b) => Math.abs(b[1] - 1) - Math.abs(a[1] - 1),
      );
      const [field, factor] = factors[0] || [];
      if (field && Math.abs(factor - 1) >= 0.01) {
        const names = {
          two_attempts: "two-point attempts",
          three_attempts: "three-point attempts",
          ft_attempts: "free-throw attempts",
          rebounds: "rebounds",
          assists: "assists",
        };
        text +=
          " The " +
          read.opponent +
          " matchup adjusts projected " +
          names[field] +
          " by " +
          pct(factor - 1) +
          ".";
      }
    }
    if (read.expected_net_per_unit != null)
      text += " Estimated net return " + pct(read.expected_net_per_unit) + " at your price.";
    return text;
  }
  function slipLeg(leg) {
    const side = leg.side === "over" ? "Over" : "Under";
    const close = leg.close;
    const closeNote = close
      ? `<small class="slip-close-line">Close ${safe(close.line)} · O ${odds(close.over)} / U ${odds(close.under)} · Move ${sign(close.movement)}${safe(close.movement)} · ${safe(close.source)}${close.at ? " · " + safe(stamp(close.at)) : ""}</small>`
      : "";
    return `<li class="slip-leg" data-leg-index="${leg.index}" data-result="${safe(leg.result)}">
      <span class="slip-contract">${side} <b>${safe(leg.line)}</b> ${safe(statNames[leg.stat])}</span>
      <span class="slip-actual"><span class="slip-sr">Box score </span>${safe(leg.actual ?? "—")}</span>
      <span class="slip-grade">${safe(statusNames[leg.result])}</span>
      <span class="slip-leg-live"></span>
      ${leg.read ? `<small class="slip-close-line">${safe(decisionText(leg.read, leg))}</small>` : ""}
      ${leg.tag ? `<small class="slip-close-line">Your angle · ${safe(angles[leg.tag])}</small>` : ""}${closeNote}</li>`;
  }

  function slipPlayers(legs) {
    // Keep receipt order and give consecutive props for the same player one portrait.
    const players = [];
    for (const leg of legs) {
      const last = players.at(-1);
      if (last && last[0].player_id === leg.player_id && last[0].game_id === leg.game_id) last.push(leg);
      else players.push([leg]);
    }
    return players
      .map((props) => {
        const first = props[0];
        const words = first.name.trim().split(/\s+/);
        const initials = words[0].charAt(0) + (words.length > 1 ? words.at(-1).charAt(0) : "");
        const photo = /^\d{1,10}$/.test(first.player_id)
          ? `<img alt="" src="/nba-media/headshots/${first.player_id}" decoding="async">`
          : "";
        return `<div class="slip-player"><div class="slip-identity">
        <span class="slip-portrait" aria-hidden="true"><span>${safe(initials)}</span>${photo}</span>
        <strong>${safe(first.name)}</strong></div>
        <ul class="slip-props" aria-label="${safe(first.name)} props">${props.map(slipLeg).join("")}</ul></div>`;
      })
      .join("");
  }

  function expandedTicket(t) {
    const receipt = t.receipt,
      doubles = receipt?.doubles,
      single = t.legs.length === 1;
    const kind = doubles ? "Round robin" : single ? "Single" : t.legs.length + "-leg parlay";
    const date = receipt?.game_date ? receipt.game_date + " · game date" : stamp(t.placed);
    const fd = ["fanduel", "fanduel ontario"].includes(t.book);
    const won = t.legs.filter((l) => l.result === "won").length;
    const pending = t.legs.filter((l) => l.result === "open").length;
    const progress =
      pending === t.legs.length
        ? pending + (single ? " leg open" : " legs open")
        : `${won} of ${t.legs.length} ${single ? "leg" : "legs"} won`;
    const track = t.legs.map((l) => `<i data-result="${safe(l.result)}"></i>`).join("");
    const decision = hasOpen(t) ? null : t.decision;
    const legs = t.legs.map((leg, i) => ({ ...leg, index: i, read: decision?.legs?.[i] }));
    const pair = decision?.pair;
    const pairReason = pair
      ? `<p class="slip-pair-read"><b>Pairing</b> · Both hit in ${share(pair.joint)} of simulations.
      Independent estimate ${share(pair.independent)}.${pair.break_even == null ? "" : " Your price needs " + share(pair.break_even) + " to break even."}</p>`
      : decision && legs.length === 2 && legs[0].player_id === legs[1].player_id && legs[0].game_id === legs[1].game_id
        ? '<p class="slip-pair-read">No matching joint forecast was available for these two legs.</p>'
        : "";
    const selections = receipt?.groups
      ? receipt.groups
          .map((g, i) => {
            const label = doubles || receipt.groups.length > 1 ? "Selection " + (i + 1) : "";
            const heading =
              label || g.american != null
                ? `<div class="slip-group-head"><span>${label || "Selection odds"}</span>${g.american != null ? `<b>${sign(g.american)}${safe(g.american)}</b>` : ""}</div>`
                : "";
            return heading + slipPlayers(g.legs.map((j) => legs[j]));
          })
          .join("")
      : slipPlayers(legs);
    const pairs = doubles
      ? `<ul class="slip-doubles">${doubles
          .map(
            (d) =>
              `<li>Double ${d.map((i) => i + 1).join(" + ")}<b>${units(t.stake / doubles.length)}</b>${hasOpen(t) ? '<small class="slip-double-live"></small>' : ""}</li>`,
          )
          .join("")}</ul>`
      : "";
    return `<div class="track-detail"><div class="slip-main"><header class="slip-head">
      <div><div class="slip-book">${fd ? '<img src="/fanduel.png" width="17" height="17" alt="">' : ""}${safe(bookName(t.book))}</div>
      <h3>${kind}</h3><small>${safe(date)}</small></div>
      <div class="slip-progress"><strong>${progress}</strong><span aria-hidden="true">${track}</span></div></header>
      ${hasOpen(t) ? '<div class="slip-games"></div>' : ""}
      <div class="slip-columns" aria-hidden="true"><span>Player / prop</span><span>Box score</span><span>Result</span></div>
      ${selections}${pairReason}${pairs}</div>
      ${slipSummary(t)}</div>`;
  }

  function slipSummary(t) {
    const receipt = t.receipt,
      single = t.legs.length === 1;
    const net = cashNet(t);
    const value = single ? t.clv : t.raw_clv;
    const metric = (name, text) => `<div><dt>${name}</dt><dd>${safe(text)}</dd></div>`;
    let terms = "";
    const bonus = receipt?.bonus_stake || 0;
    if (t.id && (!bonus || t.cash_stake > 0))
      terms += metric(bonus ? "Cash stake" : "Stake", units(t.cash_stake ?? t.stake));
    if (t.opportunity) {
      terms += metric("Frozen quote", stamp(t.legs[0].observed_at));
      for (const update of t.quote_updates) {
        terms += metric("Quote update", stamp(update.observed_at) + " · " +
          odds(update[t.legs[0].side + "_odds"]));
      }
    }
    if (bonus) terms += metric("Bonus stake", units(bonus));
    if (t.returned != null) terms += metric("Returned", units(t.returned));
    if (receipt?.boost_pct)
      terms += metric(
        "Profit boost",
        `${receipt.boost_pct}% on ${sign(receipt.base_american)}${receipt.base_american}`,
      );
    if (t.id) terms += metric(single ? "Fair CLV" : "Raw ticket CLV", pct(value));
    if (single && t.raw_clv != null) terms += metric("Raw price CLV", pct(t.raw_clv));
    if (t.combined_close)
      terms += metric(
        "Combined close",
        odds(t.combined_close) + (t.combined_source ? " · " + t.combined_source : ""),
      );
    const knownReturn = receipt?.full_return;
    const potential =
      knownReturn != null && t.status === "open" && t.legs.every((l) => ["won", "open"].includes(l.result));
    let heroLabel = "Ticket odds",
      heroValue = ticketOdds(t);
    if (net != null) {
      heroLabel = "Net result";
      heroValue = sign(net) + units(net);
    } else if (potential) {
      heroLabel = "Return if all win";
      heroValue = units(knownReturn);
    } else if (!t.id && value != null) {
      heroLabel = single ? "Fair CLV" : "Raw ticket CLV";
      heroValue = pct(value);
    }
    if (heroLabel !== "Ticket odds") terms += metric("Ticket odds", ticketOdds(t));
    if (!t.id && value == null) terms += metric(single ? "Fair CLV" : "Raw ticket CLV", "—");
    if (!potential && knownReturn != null) terms += metric("Original all-win return", units(knownReturn));
    const available = t.legs.filter((l) => l.close).length;
    const coverage = available
      ? `Closing lines on ${available} of ${t.legs.length} legs`
      : (t.started || t.legs.some(l => Date.parse(l.starts_at) <= Date.now()))
        ? "No qualifying leg closes"
        : "Awaiting tipoff";
    const actions = t.id
      ? `<div class="track-actions"><button data-settle="${safe(t.id)}">Update result</button>${t.started && t.price != null && !receipt?.bonus_stake ? `<button data-close="${safe(t.id)}">Enter book close</button>` : ""}</div>`
      : "";
    return `<aside class="slip-summary" aria-label="Ticket summary"><div class="slip-summary-head">
      <span class="slip-caption">${heroLabel}</span><span class="track-pill track-pill-${safe(t.status || "paper")}">${safe(statusNames[t.status] || "Research")}</span></div>
      <strong class="slip-net ${tone(net ?? (!t.id ? value : null))}">${safe(heroValue)}</strong>
      <dl class="slip-terms">${terms}</dl>
      <div class="slip-notes">${t.returned != null ? `<span>${t.book_settled ? "Book result entered" : "Final box score"}</span>` : ""}<span>${coverage}</span></div>
      ${actions}</aside>`;
  }

  function ticketView(t, index) {
    const receipt = t.receipt,
      single = t.legs.length === 1;
    const value = single ? t.clv : t.raw_clv;
    const clvText = single ? "Fair CLV" : "Raw ticket CLV";
    const title = playSummary(t);
    const priceText = ticketOdds(t);
    const day = dayOf(t),
      net = cashNet(t),
      paper = !t.id;
    const decimal = t.price == null ? "—" : t.price.toFixed(2);
    const stake = paper ? "—" : t.stake.toFixed(2) + "u";
    const result = t.opportunity ? statusNames[t.legs[0].result] : paper ? "Research" : statusNames[t.status];
    const detailId = "track-detail-" + index;
    const mobileTerms = [
      day,
      t.price != null && decimal + "×",
      !paper && stake + (receipt?.bonus_stake ? " bonus" : ""),
    ]
      .filter(Boolean)
      .join(" · ");
    return `<tr class="track-row"><td class="track-date-col">${safe(day)}</td>
      <td class="track-play"><button type="button" data-expand="${index}" aria-expanded="false" aria-controls="${detailId}">
      <span class="track-play-name">${safe(title)}</span><small class="track-mobile-terms">${safe(mobileTerms)}</small>
      ${hasOpen(t) ? '<span class="slip-progress track-live-inline"></span>' : ""}</button></td>
      <td class="track-odds-col" title="${safe(priceText)}">${decimal}</td>
      <td class="track-stake-col">${stake}${receipt?.bonus_stake ? '<small class="track-bonus">Bonus</small>' : ""}</td>
      <td class="track-result-col"><span class="track-pill track-pill-${safe(t.status || "paper")}">${safe(result)}</span></td>
      <td class="track-pl-col ${tone(paper ? value : net)}" title="${paper ? clvText : net == null ? "Pending" : units(net)}">${paper ? pct(value) : netText(net)}</td></tr>
      <tr class="track-expanded" id="${detailId}" hidden><td colspan="6"></td></tr>`;
  }
  async function open() {
    el("new").disabled = state.data_kind !== "observed";
    const token = ++loadNumber;
    try {
      const next = await request("/api/tracker");
      if (token === loadNumber) {
        const expanded = new Set(Array.from(el("list").querySelectorAll('[aria-expanded="true"]'),
          b => visibleTickets[Number(b.dataset.expand)]?.id));
        if (!data && next.tickets.some(hasOpen)) el("filter").value = "open";
        data = next;
        render();
        visibleTickets.forEach((t,i) => {
          if (t.id && expanded.has(t.id)) el("list").querySelector(`[data-expand="${i}"]`)?.click();
        });
      }
    } catch (e) {
      if (token === loadNumber) el("status").textContent = e.message;
    }
  }
  function show(title, button, html) {
    el("dialog-title").textContent = title;
    el("submit").textContent = button;
    el("submit").disabled = false;
    el("error").textContent = "";
    el("fields").innerHTML = html;
    el("dialog").showModal();
  }
  function addLeg(seed = {}) {
    const block = document.createElement("fieldset");
    block.seed = seed;
    block.className = "track-leg";
    block.innerHTML =
      "<legend>Prop</legend>" +
      label("Player and game", '<select name="player" required></select>') +
      '<div class="track-grid">' +
      label(
        "Market",
        '<select name="stat">' +
          Object.entries(statNames)
            .map(([k, v]) => choice(k, v))
            .join("") +
          "</select>",
      ) +
      label(
        "Side",
        '<select name="side"><option value="over">Over</option><option value="under">Under</option></select>',
      ) +
      "</div>" +
      '<div class="track-grid">' +
      label("Line taken", numberInput("line", 'min="0" step="0.5"')) +
      '<button type="button" data-remove>Remove leg</button></div>' +
      label(
        "My angle (optional)",
        '<select name="angle">' +
          choice("", "Automatic only") +
          Object.entries(angles)
            .map(([key, title]) => choice(key, title))
            .join("") +
          "</select>",
      );
    const player = block.querySelector("[name=player]");
    player.replaceChildren(
      new Option("Choose a player", ""),
      ...options.map((p, i) => new Option(p.name + " · " + p.team + " · " + p.matchup, i)),
    );
    const market = seed.market;
    if (market) {
      const idx = options.findIndex(
        (p) =>
          p.game_id === market.game_id && p.team_id === market.team_id && p.player_id === market.player_id,
      );
      if (idx >= 0) player.value = String(idx);
      block.querySelector("[name=stat]").value = market.stat;
      block.querySelector("[name=line]").value = market.line;
      block.querySelector("[name=side]").value = seed.side;
    }
    el("legs").append(block);
    adjustLegButtons();
  }
  function adjustLegButtons() {
    const rows = el("legs").children;
    for (const b of el("legs").querySelectorAll("[data-remove]")) b.hidden = rows.length < 2;
    el("add").disabled = !options.length || rows.length >= 25;
    el("price-label").firstChild.textContent =
      rows.length > 1 ? "Combined odds taken (American)" : "Odds taken (American)";
  }
  async function loadOptions(seeds = []) {
    const token = ++optionNumber;
    el("legs").replaceChildren();
    el("submit").disabled = true;
    el("add").disabled = true;
    options = [];
    try {
      const result = await request("/api/tracker-options?day=" + encodeURIComponent(el("day").value));
      if (token !== optionNumber || !el("dialog").open) return;
      options = result;
      for (const seed of seeds.length ? seeds : [{}]) addLeg(seed);
      el("submit").disabled = !options.length;
      el("error").textContent = options.length ? "" : "No NBA rosters saved for that slate date.";
    } catch (e) {
      if (token === optionNumber) el("error").textContent = e.message;
    }
  }
  async function draft(seeds = [], price) {
    if (state.data_kind !== "observed") return;
    const now = new Date();
    editing = { kind: "ticket", id: crypto.randomUUID() };
    show(
      "Log ticket",
      "Save ticket",
      '<div class="track-grid">' +
        label("Slate date (ET)", '<input id="track-day" type="date" required>') +
        label(
          "Book",
          '<select name="book"><option value="fanduel">FanDuel NJ</option><option value="bet365">bet365</option><option value="other">Other book / region</option></select>',
        ) +
        "</div>" +
        '<label id="track-custom-book" hidden>Sportsbook and region<input name="customBook" maxlength="60" disabled required></label><p class="track-muted">Pregame evidence is attached automatically when available.</p><div id="track-legs"></div><button type="button" id="track-add">Add leg</button><div class="track-grid">' +
        '<label id="track-price-label">Odds taken (American)' +
        numberInput("american", "step=1") +
        "</label>" +
        label("Stake (units)", numberInput("stake", 'min="0.0001" step="any"')) +
        "</div>" +
        label("Time taken (device local time)", '<input type="datetime-local" name="placed" required>'),
    );
    const form = el("form").elements;
    el("day").value = state.slate_date;
    form.book.value = seeds[0]?.market.book || "fanduel";
    form.placed.value = localInput(now);
    form.placed.dataset.opened = now.toISOString();
    const decimal = seeds.length === 1 ? seeds[0].market[seeds[0].side + "_odds"] : price;
    if (decimal) form.american.value = Number(odds(decimal));
    if (seeds.length > 1) form.stake.value = "0.25";
    const clearPrice = () => {
      form.american.value = "";
    };
    form.book.onchange = () => {
      clearPrice();
      el("custom-book").hidden = form.customBook.disabled = form.book.value !== "other";
    };
    el("day").onchange = () => {
      clearPrice();
      loadOptions();
    };
    el("legs").onchange = (event) => {
      if (event.target.name !== "angle") clearPrice();
    };
    el("add").onclick = () => {
      clearPrice();
      addLeg();
      if (el("legs").children.length === 2 && !form.stake.value) form.stake.value = "0.25";
    };
    el("legs").onclick = (e) => {
      if (e.target.closest("[data-remove]")) {
        clearPrice();
        e.target.closest("fieldset").remove();
        adjustLegButtons();
      }
    };
    await loadOptions(seeds);
  }
  function modify(id, kind) {
    const t = data.tickets.find((t) => t.id === id);
    editing = { id, kind, version: t.version };
    if (kind === "settlement") {
      show(
        "Update book result",
        "Save result",
        label(
          "Book result",
          '<select name="status">' +
            Object.entries({
              auto: t.receipt?.settlement ? "Use original book receipt" : "Use final box score",
              won: "Won",
              lost: "Lost",
              push: "Push",
              void: "Void / refunded",
              cashout: "Cashed out",
              excluded: "Exclude mistaken entry",
            })
              .map(([k, v]) => choice(k, v))
              .join("") +
            "</select>",
        ) +
          '<div id="track-return">' +
          label("Total returned, including stake (units)", numberInput("returned", "min=0 step=any")) +
          "</div>",
      );
      const f = el("form").elements;
      f.status.value = t.book_settled ? t.status : "auto";
      const adjust = () => {
        const show = ["won", "cashout"].includes(f.status.value);
        el("return").hidden = !show;
        f.returned.disabled = !show;
      };
      if (t.returned != null) f.returned.value = t.returned;
      f.status.onchange = adjust;
      adjust();
    } else {
      const single = t.legs.length === 1;
      show(
        "Enter book close",
        "Save closing quote",
        "<p>" +
          safe(single ? legText(t.legs[0]) : t.legs.map(legText).join(" + ")) +
          "</p>" +
          (single
            ? label("Closing line", numberInput("line", "min=0 step=0.5")) +
              '<div class="track-grid">' +
              label("Closing over (American)", numberInput("over", "step=1")) +
              label("Closing under (American)", numberInput("under", "step=1")) +
              "</div>"
            : label(
                "Exact combined closing odds for these legs (American)",
                numberInput("american", "step=1"),
              )) +
          (t.manual_close ? '<button type="button" id="track-clear">Remove entered close</button>' : ""),
      );
      const form = el("form").elements;
      if (single) {
        const c = t.legs[0].close;
        form.line.value = c?.line ?? t.legs[0].line;
        if (c) {
          form.over.value = Number(odds(c.over));
          form.under.value = Number(odds(c.under));
        }
      } else if (t.combined_close) form.american.value = Number(odds(t.combined_close));
      if (el("clear")) el("clear").onclick = () => save({ clear: true });
    }
  }
  async function save(fields) {
    el("submit").disabled = true;
    try {
      await post(editing.kind === "ticket" ? "/api/tracker" : "/api/tracker-update", {
        ...editing,
        ...fields,
      });
      el("dialog").close();
      mode = "actual";
      month = "";
      limit = 100;
      el("filter").value = "";
      if (document.getElementById("tracker").hidden) showView("tracker");
      else await open();
    } catch (e) {
      el("error").textContent = e.message;
      el("submit").disabled = false;
    }
  }
  el("form").onsubmit = (e) => {
    e.preventDefault();
    const form = el("form").elements;
    if (editing.kind === "ticket") {
      const legs = [...el("legs").children].map((block) => {
        const val = (name) => block.querySelector('[name="' + name + '"]').value,
          p = options[Number(val("player"))];
        const leg = {
          game_id: p.game_id,
          team_id: p.team_id,
          player_id: p.player_id,
          stat: val("stat"),
          side: val("side"),
          line: Number(val("line")),
        };
        if (val("angle")) leg.tag = val("angle");
        const seed = block.seed;
        const samePlayer =
          seed.market && ["game_id", "player_id", "team_id"].every((k) => leg[k] === seed.market[k]);
        if (samePlayer && seed.scenarioOut?.length) leg.scenario_out = seed.scenarioOut;
        if (
          samePlayer &&
          seed.market.stat === leg.stat &&
          seed.market.line === leg.line &&
          seed.side === leg.side &&
          seed.market.book === form.book.value
        )
          leg.entry = seed.entry;
        return leg;
      });
      save({
        book: form.book.value === "other" ? form.customBook.value : form.book.value,
        stake: Number(form.stake.value),
        american: Number(form.american.value),
        placed:
          form.placed.value === localInput(new Date(form.placed.dataset.opened))
            ? form.placed.dataset.opened
            : new Date(form.placed.value).toISOString(),
        legs,
      });
    } else save(Object.fromEntries(new FormData(el("form"))));
  };
  el("dialog").addEventListener("close", () => {
    optionNumber++;
  });
  el("cancel").onclick = () => el("dialog").close();
  el("new").onclick = () => draft();
  el("reload").onclick = open;
  el("filter").onchange = () => {
    month = "";
    limit = 100;
    render();
  };
  el("months").onclick = (event) => {
    const tile = event.target.closest("[data-month]");
    if (!tile) return;
    month = month === tile.dataset.month ? "" : tile.dataset.month;
    el("filter").value = "settled";
    limit = 100;
    render();
    el("months").querySelector(`[data-month="${tile.dataset.month}"]`)?.focus();
  };
  el("all-months").onclick = () => {
    month = "";
    limit = 100;
    render();
    el("months").querySelector("button")?.focus();
  };
  el("more").onclick = () => {
    limit += 100;
    render();
  };
  el("actual").onclick = () => {
    mode = "actual";
    render();
  };
  el("paper").onclick = () => {
    mode = "paper";
    render();
  };
  el("list").addEventListener(
    "error",
    (e) => {
      if (e.target.matches?.(".slip-portrait img")) e.target.hidden = true;
    },
    true,
  );
  el("list").onclick = (e) => {
    const s = e.target.closest("[data-settle],[data-close]");
    if (s) return modify(s.dataset.settle || s.dataset.close, s.dataset.settle ? "settlement" : "close");
    const toggle = e.target.closest(".track-row")?.querySelector("[data-expand]");
    if (toggle) {
      const detail = document.getElementById(toggle.getAttribute("aria-controls"));
      const cell = detail.cells[0];
      if (!cell.firstElementChild)
        cell.innerHTML = expandedTicket(visibleTickets[Number(toggle.dataset.expand)]);
      detail.hidden = !detail.hidden;
      toggle.setAttribute("aria-expanded", String(!detail.hidden));
      if (!detail.hidden) paintLive();
    }
  };
  return { open, draft };
})();
