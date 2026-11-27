"use strict";
const Screener = (() => {
  const el = (id) => document.getElementById("screen-" + id);
  const stats = { points: "PTS", rebounds: "REB", assists: "AST", threes: "3PM" };
  const percent = (n) => (n == null ? "—" : Math.round(100 * n) + "%");
  const american = (n) => (n >= 2 ? "+" + Math.round((n - 1) * 100) : String(Math.round(-100 / (n - 1))));
  const metric = (n, digits = 1) => (n == null ? "—" : n.toFixed(digits));
  const safe = (v) => escapeHtml(String(v ?? ""));
  const searchText = (v) =>
    v
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase();
  let board,
    history,
    model,
    records = [],
    filtered = [],
    page = 0,
    openedAt = 0;
  let historyStatus = "",
    modelStatus = "",
    refreshMessage = "",
    feedMessage = "",
    checkingFeed = false;
  const size = 20;
  function graded(values, line, side) {
    if (line == null) return { hits: 0, n: 0, rate: null };
    const n = values.filter((v) => v !== line).length;
    const hits = values.filter((v) => (side === "under" ? v < line : v > line)).length;
    return { hits, n, rate: n ? hits / n : null };
  }
  function baseRows() {
    const latestMarkets = model?.markets && model.slate_date === board.slate_date &&
      Date.parse(model.as_of) >= Date.parse(board.as_of) ? model.markets : board.markets;
    const markets = new Map(
      latestMarkets
        .filter((m) => m.book === "fanduel")
        .map((m) => [[m.game_id, m.player_id, m.stat].join("/"), m]),
    );
    const games = new Map(board.games.filter((g) => g.status === 1).map((g) => [g.id, g]));
    records = [];
    for (const p of board.players) {
      const g = games.get(p.game_id);
      if (!g || p.historical || p.pregame_closed) continue;
      const opponent = g.home_id === p.team_id ? g.away_id : g.home_id;
      const opp = board.teams[opponent],
        key = g.id + "/" + p.id;
      for (const stat of Object.keys(stats))
        records.push({
          p,
          g,
          key,
          stat,
          opponent,
          opp,
          search: searchText(
            [p.name, p.team, board.teams[p.team_id]?.name, opp?.name, opp?.abbreviation].join(" "),
          ),
          m: markets.get(key + "/" + stat),
        });
    }
  }
  function matchingScore(m) {
    const s = m && (model?.scores[m.id] || model?.saved_price_scores?.[m.id]);
    return s &&
      s.observed_at === m.observed_at && s.confirmed_at === m.confirmed_at &&
      s.line === m.line &&
      s.over_odds === m.over_odds &&
      s.under_odds === m.under_odds
      ? s
      : null;
  }
  function stalePrice(m) {
    return m && Date.now() - Date.parse(m.confirmed_at || m.observed_at) > (model?.price_age_minutes ?? 15) * 60000;
  }
  function currentScore(m) {
    return m && !stalePrice(m) && model?.scores[m.id] && matchingScore(m);
  }
  function compare(a, b) {
    if (a.order == null || b.order == null) return Number(b.order != null) - Number(a.order != null);
    return b.order - a.order;
  }
  function render() {
    if (!board) return;
    const q = searchText(el("search").value.trim()),
      sort = el("sort").value,
      sideChoice = el("side").value;
    const windowSize = Number(el("window").value),
      min = Number(el("hit").value),
      selectedStat = el("stat").value;
    filtered = [];
    for (const row of records) {
      const { p, g, key, m, stat } = row;
      if (
        Date.parse(g.starts_at) <= Date.now() ||
        (el("offers").checked && !m) ||
        (selectedStat && selectedStat !== stat) ||
        (el("game").value && el("game").value !== g.id) ||
        !row.search.includes(q)
      )
        continue;
      const score = matchingScore(m);
      const side = sideChoice !== "best" ? sideChoice : score?.under.ev > score?.over.ev ? "under" : "over";
      const price = score?.[side],
        ev = price?.ev ?? null;
      if (el("edge").checked && !(ev > 0)) continue;
      const games = history?.history[key] || [],
        recent = games.slice(-windowSize).map((r) => r[stat]);
      const hits = graded(recent, m?.line, side);
      if (min && (hits.rate == null || hits.rate < min)) continue;
      const h2h = graded(
        games.filter((r) => r.opp === row.opponent).map((r) => r[stat]),
        m?.line,
        side,
      );
      const pos = history?.position[key]?.[stat],
        team = history?.teams[key],
        avg = recent.length ? recent.reduce((a, b) => a + b, 0) / recent.length : null;
      const fit = pos && (side === "over" ? pos.rank : pos.teams + 1 - pos.rank);
      const matchup = pos
        ? fit > (2 * pos.teams) / 3
          ? "Favorable"
          : fit <= pos.teams / 3
            ? "Tough"
            : "Neutral"
        : "—";
      if (el("fit").value && matchup !== el("fit").value) continue;
      const order = { ev, hit: hits.rate, h2h: h2h.rate, fit, pace: team?.pace }[sort];
      filtered.push({ ...row, side, price, ev, recent, hits, h2h, pos, team, avg, order, matchup });
    }
    filtered.sort(
      (a, b) =>
        compare(a, b) ||
        a.g.starts_at.localeCompare(b.g.starts_at) ||
        a.p.name.localeCompare(b.p.name) ||
        a.stat.localeCompare(b.stat),
    );
    const pages = Math.max(1, Math.ceil(filtered.length / size));
    page = Math.min(page, pages - 1);
    el("comparison").querySelectorAll("th[data-sort-key]").forEach(th => {
      th.classList.toggle("screen-sort-column", th.dataset.sortKey === sort);
    });
    el("rows").innerHTML =
      filtered
        .slice(page * size, (page + 1) * size)
        .map((row, index) => renderRow(row, page * size + index, sideChoice, sort))
        .join("") || '<tr><td colspan="14">No props match these filters.</td></tr>';
    el("prev").disabled = page === 0;
    el("next").disabled = page + 1 >= pages;
    el("page").textContent = page + 1 + " / " + pages;
    const modeled = filtered.filter(r => r.ev != null);
    const coverage = model ? modeled.length + " with model EV" : "";
    const saved = modeled.filter(r => stalePrice(r.m)).length;
    el("status").textContent = [filtered.length + " props", coverage, saved && saved + " at saved prices", historyStatus, modelStatus, feedMessage, refreshMessage]
      .filter(Boolean)
      .join(" · ");
    renderPicks();
  }
  function renderRow(r, index, sideChoice, sort) {
    const { p, m, pos, team, price, side } = r;
    const max = Math.max(1, ...r.recent, m?.line || 0);
    const bars = r.recent
      .map((v, i) => {
        const tone =
          !m || v === m.line ? "push" : (side === "over" ? v > m.line : v < m.line) ? "win" : "loss";
        const height = Math.max(2, Math.round((22 * v) / max));
        return `<rect x="${i * 8}" y="${22 - height}" width="7" height="${height}" rx="1.5" class="${tone}"><title>${v}</title></rect>`;
      })
      .join("");
    const chart = r.recent.length
      ? `<svg class="screen-bars" role="img" aria-label="Recent results: ${safe(r.recent.join(", "))}" viewBox="0 0 ${r.recent.length * 8} 22">${bars}</svg>`
      : "—";
    const result = (x) => (x.n ? percent(x.rate) + " <small>" + x.hits + "/" + x.n + "</small>" : "—");
    const stale = stalePrice(m);
    const priceTime = stale ? new Date(m.confirmed_at || m.observed_at).toLocaleString("en-US", {
      month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: "America/Toronto",
    }) + " ET" : "";
    const savedNote = stale ? `<small title="FanDuel price last verified ${safe(priceTime)}">Recheck price</small>` : "";
    const reason = !price && m && model && (model.unavailable?.[m.id] ||
      (model.scores[m.id] || model.saved_price_scores?.[m.id] ? "Price changed" : "No projection"));
    const posLabel = (p.position || "")
      .replace(/^guard$/i, "G")
      .replace(/^forward$/i, "F")
      .replace(/^center$/i, "C");
    const avatar = /^\d+$/.test(p.id) ? `<img loading="lazy" alt="" src="/nba-media/headshots/${p.id}">` : "";
    const location = r.g.home_id === p.team_id ? "vs" : "@";
    const matchup = [`${p.team} ${location} ${r.opp?.abbreviation || "—"}`, posLabel].filter(Boolean).join(" · ");
    const availability = [p.status, p.pregame?.role && p.pregame.certainty + " " + p.pregame.role].filter(Boolean).join(" · ");
    const statusFlag = p.status && p.status.toLowerCase() !== "available" ? p.status : "";
    const odds = m
      ? `${american(m.over_odds)} / ${american(m.under_odds)}${savedNote}`
      : "—";
    const sideLabel = sideChoice === "best" && !price ? "Over ref." : side === "over" ? "Over" : "Under";
    const ranked = (value, rank) => (value == null ? "—" : `${metric(value)} <small>#${rank}</small>`);
    const sorted = key => sort === key ? "screen-sort-column" : "";
    const log = m ? `<button class="track-plus" data-log="${index}" aria-label="Log ${safe(p.name)} ${side} ${safe(m.line)} ${stats[r.stat]}">+</button>` : "";
    const compactLine = m
      ? `<b>${sideLabel} ${safe(m.line)} ${stats[r.stat]}</b>
        <span class="screen-selected-price">${american(m[side + "_odds"])} ${log}</span>${savedNote}`
      : `${stats[r.stat]}<small>No line</small>`;
    return `<tr>
      <td><button class="screen-player" data-index="${index}">${avatar}<span>${safe(p.name)}<small>${safe(matchup)}<span class="screen-wide-only">${availability ? " · " + safe(availability) : ""}</span></small>${statusFlag ? `<small class="screen-compact-only">${safe(statusFlag)}</small>` : ""}</span></button></td>
      <td><span class="screen-wide-only"><b>${safe(m?.line ?? "—")}</b> ${stats[r.stat]}</span>
        <span class="screen-compact-only">${compactLine}</span></td>
      <td>${odds} ${log}</td>
      <td>${chart}</td><td class="${sorted("hit")}">${result(r.hits)}</td><td>${metric(r.avg)}</td><td>${sideLabel}</td>
      <td>${percent(price?.p)}${reason ? `<small>${safe(reason)}</small>` : ""}</td><td class="${sorted("ev")} ${r.ev > 0 ? "screen-plus" : ""}">${r.ev > 0 ? "+" : ""}${percent(r.ev)}${stale && price ? '<small>Saved odds</small>' : ""}${reason ? `<small class="screen-compact-only">${safe(reason)}</small>` : ""}</td>
      <td><span class="screen-fit screen-fit-${r.matchup.toLowerCase()}">${safe(r.matchup)}</span></td><td class="${sorted("h2h")}">${result(r.h2h)}</td>
      <td class="${sorted("fit")}" title="Measured team games: ${pos?.games ?? 0}">${pos ? "#" + pos.rank : "—"}</td>
      <td>${ranked(team?.def_rating, team?.def_rank)}</td><td class="${sorted("pace")}">${ranked(team?.pace, team?.pace_rank)}</td></tr>`;
  }
  function renderPicks() {
    const target = el("picks");
    if (!model) {
      target.textContent = modelStatus;
      return;
    }
    const active = records.filter((r) => r.m && Date.parse(r.g.starts_at) > Date.now());
    const matching = (id) => active.find((r) => r.m.id === id);
    const singles = model.singles.filter((s) => currentScore(matching(s.market.id)?.m));
    const leg = (p) => safe(p.side + " " + p.market.line + " " + stats[p.market.stat]);
    target.innerHTML =
      singles
        .map((p) => {
          const slice = model.slices.find(
            (s) => s.anchor.key === p.key && Date.parse(s.quote.expires_at) > Date.now(),
          );
          const partner = slice || p.research_partner;
          const second = partner && matching(partner.secondary.market.id);
          const text =
            second && second.m.line === partner.secondary.market.line && currentScore(second.m)
              ? slice
                ? "0.25u pair · " + leg(slice.secondary) + " at " + metric(slice.decimal_odds, 2)
                : "Pair to price · " +
                  leg(partner.secondary) +
                  " · combined odds ≥ " +
                  (Math.ceil(100 * partner.minimum_decimal_odds) / 100).toFixed(2) +
                  " decimal"
              : "No fresh qualifying partner";
          return `<article><button data-pick="${safe(p.market.id)}">${safe(p.market.player_name)}</button>
            <b>${leg(p)} · ${american(p.decimal_odds)}</b>
            <span>${percent(p.win_probability)} model win · ${percent(p.expected_return_per_unit)} EV · ${p.evidence.games} games</span>
            <span>Projected ${metric(p.evidence.mean?.[p.market.stat])} ${stats[p.market.stat]} in ${metric(p.evidence.projected_minutes, 0)} minutes</span>
            <small>${text}</small><div class="track-shortcuts"><button data-single="${safe(p.market.id)}">Log single</button>
            ${second && currentScore(second.m) ? `<button data-pair="${safe(p.market.id)}">Log pair</button>` : ""}</div></article>`;
        })
        .join("") ||
      (Object.keys(model.scores).length
        ? "No singles currently qualify at a fresh FanDuel price."
        : "No fresh FanDuel prices with eligible projections. Refresh odds to check the board.");
  }
  async function open(s, background = false) {
    if (board === s && Date.now() - openedAt < 60000) {
      render();
      return;
    }
    const retain = background && board?.slate_date === s.slate_date;
    board = s;
    openedAt = Date.now();
    const token = openedAt;
    if (!retain) {
      history = null;
      model = null;
      page = 0;
      historyStatus = "Loading game logs";
    }
    modelStatus = "Calculating projections";
    baseRows();
    const game = el("game").value;
    el("game").replaceChildren(
      new Option("All games", ""),
      ...s.games.filter((g) => g.status === 1).map((g) => new Option(g.away + " @ " + g.home, g.id)),
    );
    el("game").value = [...el("game").options].some((o) => o.value === game) ? game : "";
    el("day").textContent = s.slate_date + " · " + s.games.length + " games";
    el("schedule").hidden = s.data_kind !== "observed" || s.games.length > 0;
    el("refresh").hidden = !s.fanline_enabled;
    render();
    for (const [path, isModel] of [
      ["/api/screener", false],
      ["/api/screener-model", true],
    ]) {
      if (retain && !isModel && history) continue;
      request(path, undefined, 120000)
        .then((data) => {
          if (token !== openedAt) return;
          if (isModel) {
            model = data;
            baseRows();
            modelStatus =
              new Date(data.as_of).toLocaleTimeString("en-US", {
                hour: "numeric",
                minute: "2-digit",
                timeZone: "America/Toronto",
              }) +
              " ET";
          } else {
            history = data;
            historyStatus = "";
          }
          render();
        })
        .catch(() => {
          if (token === openedAt) {
            if (isModel) modelStatus = "Model unavailable";
            else historyStatus = "Game logs unavailable";
            render();
          }
        });
    }
  }
  const preferenceIds = ["stat", "side", "window", "sort", "hit", "fit", "edge", "offers"];
  const filters = ["game", "search", ...preferenceIds];
  const defaults = Object.fromEntries(
    preferenceIds.map((id) => [id, el(id).type === "checkbox" ? el(id).checked : el(id).value]),
  );
  function apply(saved) {
    for (const id of preferenceIds) {
      const input = el(id),
        value = saved[id];
      if (input.type === "checkbox" && typeof value === "boolean") input.checked = value;
      else if (input.options && [...input.options].some((o) => o.value === value)) input.value = value;
    }
  }
  try {
    apply(JSON.parse(localStorage.getItem("courtside-screener-filters") || "{}"));
  } catch {}
  el("save").onclick = () => {
    try {
      localStorage.setItem(
        "courtside-screener-filters",
        JSON.stringify(
          Object.fromEntries(
            preferenceIds.map((id) => [id, el(id).type === "checkbox" ? el(id).checked : el(id).value]),
          ),
        ),
      );
      refreshMessage = "Filters saved on this device";
    } catch {
      refreshMessage = "Browser storage unavailable";
    }
    render();
  };
  el("reset").onclick = () => {
    apply(defaults);
    el("game").value = "";
    el("search").value = "";
    page = 0;
    refreshMessage = "";
    try {
      localStorage.removeItem("courtside-screener-filters");
    } catch {}
    render();
  };
  for (const id of filters)
    el(id).addEventListener(id === "search" ? "input" : "change", () => {
      page = 0;
      render();
    });
  el("columns").onclick = () => {
    const full = el("comparison").classList.toggle("all-columns");
    el("columns").setAttribute("aria-pressed", String(full));
    el("comparison").scrollLeft = 0;
  };
  el("prev").onclick = () => {
    page--;
    render();
  };
  el("next").onclick = () => {
    page++;
    render();
  };
  el("rows").onclick = (e) => {
    const log = e.target.closest("[data-log]");
    if (log) {
      const row = filtered[Number(log.dataset.log)];
      Tracker.draft([{market: row.m, side:row.side,entry:"screener"}]);
      return;
    }
    const b = e.target.closest("[data-index]");
    if (b) {
      const r = filtered[Number(b.dataset.index)];
      PropView.choose(r.p, r.stat, { side: r.side });
    }
  };
  el("picks").onclick = (e) => {
    const log = e.target.closest("[data-single],[data-pair]");
    if (log) {
      const pick = model.singles.find(p => p.market.id === (log.dataset.single || log.dataset.pair));
      if (log.dataset.single) Tracker.draft([{...pick,entry:"shortlist"}]);
      else {
        const slice = model.slices.find(s=>s.anchor.key===pick.key && Date.parse(s.quote.expires_at)>Date.now());
        const partner = slice || pick.research_partner;
        if (partner) Tracker.draft([{...pick,entry:"shortlist"},{...partner.secondary,entry:"shortlist"}],slice?.decimal_odds);
      }
      return;
    }
    const b = e.target.closest("[data-pick]");
    if (b) {
      const r = records.find((r) => r.m?.id === b.dataset.pick);
      const pick = model.singles.find((s) => s.market.id === b.dataset.pick);
      if (r && pick) PropView.choose(r.p, r.stat, { side: pick.side });
    }
  };
  el("schedule").onclick = () => {
    showView("slate");
    document.getElementById("refresh").click();
  };
  el("refresh").onclick = async () => {
    el("refresh").disabled = true;
    refreshMessage = "Checking FanDuel";
    render();
    try {
      await post("/api/refresh-fanduel", {});
      state = await request("/api/state");
      refreshMessage = "";
      renderState();
    } catch (e) {
      refreshMessage = e.message;
      render();
    } finally {
      el("refresh").disabled = false;
    }
  };
  async function checkBoard() {
    if (!board || document.hidden || document.getElementById("screener").hidden || checkingFeed) return;
    render();
    if (!board.fanline_enabled) return;
    checkingFeed = true;
    const token = openedAt;
    try {
      const feed = await request("/api/fanduel-status");
      if (token !== openedAt) return;
      feedMessage = feed.last_check ? "FanDuel checked " + new Date(feed.last_check).toLocaleTimeString(
        "en-US", {hour: "numeric", minute: "2-digit", timeZone: "America/Toronto"}) + " ET" : "";
      if (feed.confirmed && Date.parse(feed.last_check) - Date.parse(feed.confirmed) > 900000)
        feedMessage += " · No recent feed update";
      if (feed.message && !["Checked the pregame FanDuel board", "Waiting for tracked games"].includes(feed.message))
        feedMessage = [feedMessage, feed.message].filter(Boolean).join(" · ");
      const today = new Date().toLocaleDateString("en-CA", {timeZone: "America/Toronto"});
      if (Date.parse(feed.last_check) > Math.max(Date.parse(board.as_of), Date.parse(model?.as_of || board.as_of)) ||
          today !== board.slate_date || (modelStatus === "Model unavailable")) {
        const next = await request("/api/state", undefined, 30000);
        if (token === openedAt) {
          state = next;
          open(next, true);
        }
      } else render();
    } catch {
      feedMessage = "Automatic refresh status unavailable";
      render();
    } finally {
      checkingFeed = false;
    }
  }
  setInterval(checkBoard, 30000);
  document.addEventListener("visibilitychange", checkBoard);
  return { open };
})();
