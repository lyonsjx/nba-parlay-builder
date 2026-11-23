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
    month = "",
    limit = 100,
    editing,
    options = [],
    loadNumber = 0,
    optionNumber = 0;
  function render() {
    if (!data) return;
    const s = data.summary;
    const metric = (title, value, caption) =>
      `<article><span>${title}</span><strong>${value}</strong><small>${caption}</small></article>`;
    const paper = mode === "paper",
      filter = el("filter").value;
    if (paper) {
      const singles = data.paper.filter((t) => t.legs.length === 1);
      const pairs = data.paper.filter((t) => t.legs.length > 1);
      const covered = singles.filter((t) => t.clv != null);
      const priced = pairs.filter((t) => t.raw_clv != null);
      const mean = (rows, key) =>
        rows.length ? rows.reduce((sum, t) => sum + t[key], 0) / rows.length : null;
      el("metrics").innerHTML =
        metric("Saved singles", singles.length, "Paper selections") +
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
    el("actual").setAttribute("aria-pressed", String(!paper));
    el("paper").setAttribute("aria-pressed", String(paper));
    el("filter").hidden = paper;
    el("monthly").hidden = paper;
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
    el("list").innerHTML = rows.length
      ? `<table class="track-table" aria-labelledby="track-list-title">
      <thead><tr><th class="track-date-col" scope="col">Date</th><th scope="col">Play</th>
      <th class="track-odds-col" scope="col" title="Decimal odds">Odds</th><th class="track-stake-col" scope="col">Stake</th>
      <th class="track-result-col" scope="col">Result</th><th class="track-pl-col" scope="col">${paper ? "CLV" : "P/L"}</th></tr></thead>
      <tbody>${rows.slice(0, limit).map(ticketView).join("")}</tbody></table>`
      : `<p class="track-empty">${paper ? "No saved paper picks yet." : "No tickets in this view."}</p>`;
    el("more").hidden = rows.length <= limit;
    el("status").textContent = data.monitor.running
      ? data.monitor.capture + " · " + data.monitor.finals
      : data.monitor.capture === "Waiting for tracked games"
        ? "Automatic capture is offline."
        : data.monitor.capture;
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
  function ticketView(t, index) {
    const receipt = t.receipt,
      doubles = receipt?.doubles;
    const single = t.legs.length === 1,
      value = single ? t.clv : t.raw_clv;
    const clvText = single ? "Fair CLV" : "Raw ticket CLV";
    const title = playSummary(t);
    const kind = doubles
      ? `Round robin · ${doubles.length} doubles`
      : single
        ? "Single"
        : `${t.legs.length}-leg parlay`;
    function legDetail(l) {
      const c = l.close;
      const line = c
        ? `Close ${c.line} (O ${odds(c.over)} / U ${odds(c.under)}) · line move ${sign(c.movement)}${c.movement} · ${safe(c.source)}${c.at ? " · " + stamp(c.at) : ""}`
        : !t.started
          ? "Awaiting tipoff"
          : "No qualifying close";
      return `<p><b>${safe(legText(l))}</b> · ${l.actual == null ? "" : "Result " + l.actual + " · "}${safe(statusNames[l.result])}<small class="track-muted">${line}</small></p>`;
    }
    const detail = receipt
      ? receipt.groups
          .map(
            (g, i) =>
              `<div><strong>Selection ${i + 1}${g.american == null ? "" : " · " + sign(g.american) + safe(g.american)}</strong>${g.legs.map((j) => legDetail(t.legs[j])).join("")}</div>`,
          )
          .join("")
      : t.legs.map(legDetail).join("");
    const structure = doubles
      ? doubles
          .map(
            (d) =>
              `<p>Double ${d.map((i) => i + 1).join(" + ")} · ${units(t.stake / doubles.length)} staked</p>`,
          )
          .join("")
      : "";
    const boost = receipt?.boost_pct
      ? `<p>${safe(receipt.boost_pct)}% profit boost on ${sign(receipt.base_american)}${safe(receipt.base_american)}</p>`
      : "";
    const payout = receipt?.full_return != null ? `<p>${units(receipt.full_return)} pays if all win</p>` : "";
    const priceText =
      t.price == null
        ? doubles
          ? "By double"
          : "Odds unlisted"
        : receipt?.boost_pct && t.price >= 2
          ? "+" + Number(((t.price - 1) * 100).toFixed(2))
          : odds(t.price);
    const date = receipt?.game_date ? safe(receipt.game_date) + " · game date" : stamp(t.placed);
    const raw =
      t.raw_clv == null
        ? ""
        : `<p>Raw price CLV ${pct(t.raw_clv)}${t.combined_close ? " · combined close " + odds(t.combined_close) + " · " + safe(t.combined_source) : ""}</p>`;
    const actions = t.id
      ? `<div class="track-actions"><button data-settle="${safe(t.id)}">Update result</button>${t.started && t.price != null && !receipt?.bonus_stake ? `<button data-close="${safe(t.id)}">Enter book close</button>` : ""}</div>`
      : "";
    const day = dayOf(t),
      net = cashNet(t),
      paper = !t.id;
    const decimal = t.price == null ? "—" : t.price.toFixed(2);
    const stake = paper ? "—" : t.stake.toFixed(2) + "u";
    const result = paper ? "Research" : statusNames[t.status];
    const detailId = "track-detail-" + index;
    const mobileTerms = [
      day,
      t.price != null && decimal + "×",
      !paper && stake + (receipt?.bonus_stake ? " bonus" : ""),
    ]
      .filter(Boolean)
      .join(" · ");
    return `<tr class="track-row"><td class="track-date-col">${safe(day)}</td>
      <td class="track-play"><button type="button" data-expand aria-expanded="false" aria-controls="${detailId}" title="${safe(title)}">
      <span class="track-play-name">${safe(title)}</span><small class="track-mobile-terms">${safe(mobileTerms)}</small></button></td>
      <td class="track-odds-col" title="${safe(priceText)}">${decimal}</td>
      <td class="track-stake-col">${stake}${receipt?.bonus_stake ? '<small class="track-bonus">Bonus</small>' : ""}</td>
      <td class="track-result-col"><span class="track-pill track-pill-${safe(t.status || "paper")}">${safe(result)}</span></td>
      <td class="track-pl-col ${tone(paper ? value : net)}" title="${paper ? clvText : net == null ? "Pending" : units(net)}">${paper ? pct(value) : netText(net)}</td></tr>
      <tr class="track-expanded" id="${detailId}" hidden><td colspan="6"><div class="track-detail">
      <p class="track-receipt-meta"><b>${safe(bookName(t.book))}</b> · ${kind} · ${date} · ${priceText} · ${clvText} ${pct(value)}</p>
      ${detail}${structure}${boost}${payout}${raw}
      ${t.returned != null ? `<p>${units(t.returned)} returned · ${t.book_settled ? "Book result entered" : "Final box score"}</p>` : ""}${actions}</div></td></tr>`;
  }
  async function open() {
    el("new").disabled = state.data_kind !== "observed";
    const token = ++loadNumber;
    try {
      const next = await request("/api/tracker");
      if (token === loadNumber) {
        data = next;
        render();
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
      '<button type="button" data-remove>Remove leg</button></div>';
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
    editing = { kind: "ticket", id: crypto.randomUUID() };
    const now = new Date();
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
        '<label id="track-custom-book" hidden>Sportsbook and region<input name="customBook" maxlength="60" disabled required></label><div id="track-legs"></div><button type="button" id="track-add">Add leg</button><div class="track-grid">' +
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
    el("legs").onchange = clearPrice;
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
        return {
          game_id: p.game_id,
          team_id: p.team_id,
          player_id: p.player_id,
          stat: val("stat"),
          side: val("side"),
          line: Number(val("line")),
        };
      });
      save({
        book: form.book.value === "other" ? form.customBook.value : form.book.value,
        stake: Number(form.stake.value),
        american: Number(form.american.value),
        placed: new Date(form.placed.value).toISOString(),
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
  el("list").onclick = (e) => {
    const s = e.target.closest("[data-settle],[data-close]");
    if (s) return modify(s.dataset.settle || s.dataset.close, s.dataset.settle ? "settlement" : "close");
    const toggle = e.target.closest(".track-row")?.querySelector("[data-expand]");
    if (toggle) {
      const detail = document.getElementById(toggle.getAttribute("aria-controls"));
      detail.hidden = !detail.hidden;
      toggle.setAttribute("aria-expanded", String(!detail.hidden));
    }
  };
  return { open, draft };
})();
