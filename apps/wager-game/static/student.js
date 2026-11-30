const app = {
  state: null,
  socket: null,
  reconnectTimer: null,
  serverOffsetMs: 0,
};

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function wsUrl(path) {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}${path}`;
}

function setConnection(text) {
  const el = document.getElementById("connection-status");
  if (el) el.textContent = text;
}

function connect() {
  app.socket = new WebSocket(wsUrl(`/ws/student/${window.PLAYER_ID}`));
  app.socket.onopen = () => setConnection("Connected");
  app.socket.onmessage = (event) => {
    const incoming = JSON.parse(event.data);
    if (incoming.server_time_ms) app.serverOffsetMs = incoming.server_time_ms - Date.now();
    app.state = incoming;
    render();
    updateStudentCountdown();
  };
  app.socket.onclose = () => {
    setConnection("Disconnected - retrying");
    clearTimeout(app.reconnectTimer);
    app.reconnectTimer = setTimeout(connect, 1500);
  };
  app.socket.onerror = () => setConnection("Connection issue");
}

async function postJson(url, body) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || "Request failed");
  return data;
}

function render() {
  const s = app.state;
  if (!s || s.error) return;
  renderSummary(s);
  renderLeaderboard(s);
  renderMain(s);
}

function secondsLeft(s) {
  if (!s || s.phase !== "answering" || !s.question_deadline_at_ms) return null;
  const adjustedNow = Date.now() + (app.serverOffsetMs || 0);
  return Math.max(0, Math.ceil((s.question_deadline_at_ms - adjustedNow) / 1000));
}

function updateStudentCountdown() {
  const s = app.state;
  if (!s) return;
  const value = secondsLeft(s);
  const el = document.getElementById("student-countdown");
  const note = document.getElementById("answer-timer-note");
  if (value === null) return;
  if (el) el.textContent = String(value);
  if (value === 0) {
    document.querySelectorAll(".choice-button").forEach(b => b.disabled = true);
    const textInput = document.getElementById("text-answer-input");
    const submit = document.getElementById("text-answer-submit");
    if (textInput) textInput.disabled = true;
    if (submit) submit.disabled = true;
    if (note) note.textContent = "Time expired. Wait for the host to reveal the answer.";
  }
}

function formHasTyping(formId, inputId) {
  const form = document.getElementById(formId);
  const input = document.getElementById(inputId);
  if (!form || !input) return false;
  return document.activeElement === input || String(input.value || "").length > 0;
}

function powerupCatalogByKey(s) {
  const result = {};
  ((s.powerups && s.powerups.catalog) || []).forEach(item => { result[item.key] = item; });
  return result;
}

function inventoryCount(s, key) {
  return Number((s.player && s.player.powerups && s.player.powerups[key]) || 0);
}

function activePowerup(s, key) {
  return Boolean(s.player && s.player.active_powerups && s.player.active_powerups[key]);
}

function renderInventory(s) {
  const catalog = powerupCatalogByKey(s);
  const inventory = (s.player && s.player.powerups) || {};
  const rows = Object.keys(inventory)
    .filter(key => Number(inventory[key]) > 0)
    .map(key => `<span class="pill powerup-pill">${esc((catalog[key] && catalog[key].name) || key)} × ${esc(inventory[key])}</span>`);
  return rows.length
    ? `<div class="inventory-row"><strong>Power-ups:</strong> ${rows.join(" ")}</div>`
    : `<div class="inventory-row small-note">No power-ups owned.</div>`;
}

function renderSummary(s) {
  const p = s.player;
  document.getElementById("student-summary").innerHTML = `
    <h2>${esc(p.name)}</h2>
    <div class="money-big">${esc(p.balance_display)}</div>
    <div class="summary-pill-row">
      <span class="pill">Phase: ${esc(s.phase_label)}</span>
      <span class="pill">Question: ${esc(s.round_number)} / ${esc(s.question_total)}</span>
      <span class="pill">Status: ${esc(p.status.replaceAll("_", " "))}</span>
      ${p.current_wager ? `<span class="pill">Wager: ${esc(p.current_wager_display)}</span>` : ""}
    </div>
    ${renderInventory(s)}
  `;
}

function renderLeaderboard(s) {
  const top = s.top_three || [];
  document.getElementById("top-three").innerHTML = top.length
    ? top.map(r => `
      <div class="leader-row">
        <div class="leader-rank">${r.rank}</div>
        <div><strong>${esc(r.name)}</strong><div class="small-note">${esc(r.status.replaceAll("_", " "))}</div></div>
        <div><strong>${esc(r.balance_display)}</strong></div>
      </div>
    `).join("")
    : `<p class="small-note">No players yet.</p>`;
  document.getElementById("own-rank").innerHTML = s.own_rank
    ? `Your current place: <strong>#${esc(s.own_rank)}</strong>`
    : `Your current place: not ranked`;
}

function renderMain(s) {
  const p = s.player;
  const panel = document.getElementById("main-panel");
  const t = s.ui_text.student;

  if (p.status === "removed") {
    panel.innerHTML = `<h2>${esc(t.removed_title)}</h2>`;
    return;
  }
  if (p.status === "eliminated") {
    panel.innerHTML = `<h2 class="result-bad">${esc(t.eliminated_title)}</h2><p>${esc(t.eliminated_body)}</p>`;
    return;
  }
  if (p.status === "bankrupt_pending") {
    return renderRescue(s);
  }

  if (s.phase === "shop") return renderShop(s);
  if (s.phase === "lobby") return renderSimple(t.lobby_title, t.lobby_body);
  if (s.phase === "wager") return renderWager(s);
  if (s.phase === "answering") return renderAnswer(s);
  if (s.phase === "locked") return renderSimple(t.locked_title, "Wait for the host to reveal the answer and score the round.");
  if (s.phase === "revealed") return renderResult(s);
  if (s.phase === "finished") return renderFinished(s);
  renderSimple("Waiting", "Wait for the host.");
}

function renderSimple(title, body) {
  document.getElementById("main-panel").innerHTML = `<h2>${esc(title)}</h2><p>${esc(body)}</p>`;
}

function renderRescue(s) {
  const p = s.player;
  const t = s.ui_text.student;
  if (formHasTyping("rescue-form", "rescue-answer")) return;
  const rq = p.rescue_question || {a: "?", b: "?"};
  document.getElementById("main-panel").innerHTML = `
    <h2 class="result-bad">${esc(t.bankrupt_title)}</h2>
    <p>${esc(t.bankrupt_body)}</p>
    <div class="question-text">${esc(rq.a)} × ${esc(rq.b)} = ?</div>
    <form class="wager-box" id="rescue-form">
      <input id="rescue-answer" inputmode="numeric" type="number" required autofocus>
      <button type="submit">${esc(t.rescue_button)}</button>
    </form>
    <div id="action-error" class="small-note"></div>
  `;
  document.getElementById("rescue-form").addEventListener("submit", submitRescue);
}

function renderShop(s) {
  const items = (s.powerups && s.powerups.shop_items) || [];
  const rows = items.map(item => {
    const disabled = item.can_buy ? "" : "disabled";
    const reason = item.can_buy ? "" : `<div class="small-note">${esc(item.blocked_reason || "Unavailable")}</div>`;
    const effect = item.key === "steal" ? `<div class="small-note">Steals: ${esc(item.effect_amount_display || item.effect_amount)}</div>` : "";
    return `
      <div class="shop-item-card">
        <div>
          <h3>${esc(item.name)}</h3>
          <p>${esc(item.description)}</p>
          <div class="summary-pill-row">
            <span class="pill">Price: ${esc(item.price_display)}</span>
            <span class="pill">Owned: ${esc(item.owned)} / ${esc(item.max_owned)}</span>
            <span class="pill">Use: ${esc(item.timing.replaceAll("_", " "))}</span>
          </div>
          ${effect}
          ${reason}
        </div>
        <button ${disabled} onclick="buyPowerup('${esc(item.key)}')">Buy</button>
      </div>
    `;
  }).join("");

  document.getElementById("main-panel").innerHTML = `
    <h2>Power-Up Shop</h2>
    <p>Use your bank to buy power-ups. Purchased power-ups stay in your inventory until used.</p>
    <div class="money-big">${esc(s.player.balance_display)}</div>
    <div class="shop-grid">${rows || `<p class="small-note">No power-ups are currently available.</p>`}</div>
    <div id="action-error" class="small-note"></div>
  `;
}

function wagerPowerupPanel(s) {
  const usable = ["sneak_peek", "shield", "double_down", "steal"];
  const catalog = powerupCatalogByKey(s);
  const buttons = usable.map(key => {
    const item = catalog[key];
    if (!item || !item.enabled) return "";
    const owned = inventoryCount(s, key);
    const active = activePowerup(s, key);
    const disabled = owned <= 0 || active ? "disabled" : "";
    const label = active ? `${item.name} active` : `Use ${item.name} (${owned})`;
    return `<button type="button" class="ghost" ${disabled} onclick="usePowerup('${esc(key)}')">${esc(label)}</button>`;
  }).join("");

  const sneak = s.powerups && s.powerups.sneak_peek;
  const sneakMarkup = sneak ? `
    <div class="sneak-peek-box">
      <strong>Sneak Peek:</strong>
      <span>Category: ${esc(sneak.category)}</span>
      <span>Difficulty: ${esc(sneak.difficulty)}</span>
      <span>Type: ${esc(String(sneak.input_mode || sneak.type).replaceAll("_", " "))}</span>
    </div>
  ` : "";

  return `
    <div class="powerup-use-panel">
      <h3>Optional power-ups</h3>
      <div class="button-row">${buttons}</div>
      ${sneakMarkup}
    </div>
  `;
}

function answeringPowerupPanel(s, q) {
  if (!q || q.input_mode !== "choice") return "";
  const catalog = powerupCatalogByKey(s);
  const item = catalog["fifty_fifty"];
  if (!item || !item.enabled) return "";
  const owned = inventoryCount(s, "fifty_fifty");
  const active = activePowerup(s, "fifty_fifty");
  const enoughChoices = (q.choices || []).length > 2;
  const disabled = owned <= 0 || active || !enoughChoices ? "disabled" : "";
  const label = active ? "Fifty-Fifty active" : `Use Fifty-Fifty (${owned})`;
  return `
    <div class="powerup-use-panel compact-powerup-panel">
      <div class="button-row"><button type="button" class="ghost" ${disabled} onclick="usePowerup('fifty_fifty')">${esc(label)}</button></div>
      ${!enoughChoices && !active ? `<div class="small-note">Fifty-Fifty is unavailable after choices have already been removed.</div>` : ""}
    </div>
  `;
}

function renderWager(s) {
  const p = s.player;
  const t = s.ui_text.student;
  if (p.current_wager) {
    document.getElementById("main-panel").innerHTML = `
      <h2>${esc(t.wager_submitted)}</h2>
      <p>Your wager is ${esc(p.current_wager_display)}.</p>
      ${wagerPowerupPanel(s)}
      <div id="action-error" class="small-note"></div>
    `;
    return;
  }
  const maxWager = Math.floor(Number(p.balance || 0));
  if (maxWager < 1) {
    renderSimple(t.bankrupt_title, "Your balance is below $1. Wait for the rescue screen, or refresh this page.");
    return;
  }

  if (formHasTyping("wager-form", "wager-input")) {
    const input = document.getElementById("wager-input");
    const maxNote = document.getElementById("wager-max-note");
    if (input) input.max = String(maxWager);
    if (maxNote) maxNote.textContent = `Maximum whole-dollar wager: ${maxWager}`;
    return;
  }

  document.getElementById("main-panel").innerHTML = `
    <h2>${esc(t.wager_title)}</h2>
    <p>${esc(t.wager_body)}</p>
    <div class="money-big">${esc(p.balance_display)}</div>
    ${wagerPowerupPanel(s)}
    <form id="wager-form" class="wager-box">
      <label for="wager-input">Wager amount</label>
      <input id="wager-input" type="number" inputmode="numeric" min="1" max="${maxWager}" step="1" required autofocus>
      <button type="submit">${esc(t.wager_button)}</button>
    </form>
    <div id="wager-max-note" class="small-note">Maximum whole-dollar wager: ${maxWager}</div>
    <div id="action-error" class="small-note"></div>
  `;
  document.getElementById("wager-form").addEventListener("submit", submitWager);
}

function renderAnswer(s) {
  const p = s.player;
  const t = s.ui_text.student;
  if (!p.current_wager) {
    renderSimple("No wager submitted", "You did not submit a wager for this question. Wait for the next round.");
    return;
  }
  if (p.has_answered) {
    renderSimple(t.answer_submitted, "Your answer is locked for this question.");
    return;
  }
  const q = s.question;
  if (!q) {
    renderSimple("Question unavailable", "Wait for the host.");
    return;
  }
  if (q.input_mode !== "choice" && formHasTyping("text-answer-form", "text-answer-input")) return;

  const timer = secondsLeft(s) ?? s.time_left ?? s.timer_seconds;
  const answerNote = q.input_mode === "choice"
    ? "Choose before the timer reaches zero."
    : "Submit before the timer reaches zero.";
  const answerMarkup = q.input_mode === "choice" ? choiceAnswerMarkup(q) : textAnswerMarkup(q);
  document.getElementById("main-panel").innerHTML = `
    <div class="summary-pill-row">
      ${q.difficulty ? `<span class="pill">Difficulty: ${esc(q.difficulty)}</span>` : ""}
      ${q.category ? `<span class="pill">Category: ${esc(q.category)}</span>` : ""}
      <span class="pill">Wager: ${esc(p.current_wager_display)}</span>
    </div>
    <div class="timer-big"><span id="student-countdown">${esc(timer)}</span></div>
    <div id="answer-timer-note" class="small-note">${answerNote}</div>
    <div class="question-text">${esc(q.text)}</div>
    ${answeringPowerupPanel(s, q)}
    ${answerMarkup}
    <div id="action-error" class="small-note"></div>
  `;

  if (q.input_mode === "choice") {
    document.querySelectorAll(".choice-button").forEach(btn => {
      btn.addEventListener("click", () => submitAnswer(btn.dataset.option));
    });
  } else {
    document.getElementById("text-answer-form").addEventListener("submit", submitTypedAnswer);
  }
  updateStudentCountdown();
}

function choiceAnswerMarkup(q) {
  const choices = q.choices || [];
  return `
    <div class="choice-grid">
      ${choices.map(choice => `<button class="choice-button" data-option="${esc(choice.id)}">${esc(choice.text)}</button>`).join("")}
    </div>
  `;
}

function textAnswerMarkup(q) {
  const inputType = q.input_mode === "numeric" ? "number" : "text";
  const inputMode = q.input_mode === "numeric" ? "decimal" : "text";
  const step = q.input_mode === "numeric" ? ` step="any"` : "";
  return `
    <form id="text-answer-form" class="wager-box">
      <label for="text-answer-input">Answer</label>
      <input id="text-answer-input" type="${inputType}" inputmode="${inputMode}"${step} required autofocus autocomplete="off">
      <button id="text-answer-submit" type="submit">Submit Answer</button>
    </form>
  `;
}

function renderResult(s) {
  const p = s.player;
  const t = s.ui_text.student;
  const r = p.last_result;
  if (!r) {
    renderSimple(t.revealed_title, "Scores have been updated.");
    return;
  }
  if (r.manual_adjustment || r.rescued !== undefined) {
    document.getElementById("main-panel").innerHTML = `
      <h2>${esc(r.message || t.revealed_title)}</h2>
      <p>Current balance: <strong>${esc(r.balance_display || p.balance_display)}</strong></p>
    `;
    return;
  }
  const resultClass = r.correct ? "result-good" : "result-bad";
  const resultText = r.correct ? s.ui_text.common.correct : (r.timed_out ? s.ui_text.common.timed_out : s.ui_text.common.incorrect);
  const used = (r.powerups_used || []).length
    ? `<p>Power-ups used: <strong>${esc((r.powerups_used || []).join(", "))}</strong></p>`
    : "";
  const stealBonus = Number(r.steal_bonus || 0) > 0
    ? `<p class="result-good">Steal bonus: <strong>+${esc(r.steal_bonus_display || r.steal_bonus)}</strong> from ${esc(r.steal_target || "top player")}</p>`
    : "";
  const stolenBy = (r.stolen_by || []).length
    ? `<p class="result-bad">Stolen from you: ${r.stolen_by.map(x => `${esc(x.amount_display)} by ${esc(x.name)}`).join(", ")}</p>`
    : "";
  const shield = r.shield_applied ? `<p>Shield applied: your loss was cut in half.</p>` : "";
  const doubleDown = r.double_down_applied ? `<p>Double Down applied: your winnings were doubled.</p>` : "";
  document.getElementById("main-panel").innerHTML = `
    <h2>${esc(t.revealed_title)}</h2>
    <h3 class="${resultClass}">${esc(resultText)}</h3>
    <p>Wager: <strong>${esc(r.wager_display)}</strong></p>
    <p>Multiplier: <strong>${esc(r.multiplier)}x</strong></p>
    ${used}
    ${shield}
    ${doubleDown}
    ${stealBonus}
    ${stolenBy}
    <p>Money change: <strong>${esc(r.delta_display)}</strong></p>
    <p>New balance: <strong>${esc(r.balance_display)}</strong></p>
    ${r.selected_answer ? `<p>Your answer: <strong>${esc(r.selected_answer)}</strong></p>` : ""}
    <p>Correct answer: <strong>${esc(r.correct_answer)}</strong></p>
    <div class="explanation-box"><strong>${esc(s.ui_text.common.explanation)}:</strong> ${esc(r.explanation)}</div>
  `;
}

function renderFinished(s) {
  const p = s.player;
  document.getElementById("main-panel").innerHTML = `
    <h2>${esc(s.ui_text.student.finished_title)}</h2>
    <p>Final balance: <strong>${esc(p.balance_display)}</strong></p>
    <p>Final place: <strong>${s.own_rank ? `#${esc(s.own_rank)}` : "not ranked"}</strong></p>
  `;
}

async function buyPowerup(key) {
  try {
    await postJson("/api/student/buy_powerup", { player_id: window.PLAYER_ID, key });
  } catch (err) {
    const el = document.getElementById("action-error");
    if (el) el.textContent = err.message;
  }
}

async function usePowerup(key) {
  try {
    await postJson("/api/student/use_powerup", { player_id: window.PLAYER_ID, key });
  } catch (err) {
    const el = document.getElementById("action-error");
    if (el) el.textContent = err.message;
  }
}

async function submitWager(event) {
  event.preventDefault();
  const amount = document.getElementById("wager-input").value;
  try {
    await postJson("/api/student/wager", { player_id: window.PLAYER_ID, amount });
  } catch (err) {
    const el = document.getElementById("action-error");
    if (el) el.textContent = err.message;
  }
}

async function submitAnswer(optionId) {
  try {
    document.querySelectorAll(".choice-button").forEach(b => b.disabled = true);
    await postJson("/api/student/answer", { player_id: window.PLAYER_ID, answer: optionId });
  } catch (err) {
    const el = document.getElementById("action-error");
    if (el) el.textContent = err.message;
    if (secondsLeft(app.state) !== 0) {
      document.querySelectorAll(".choice-button").forEach(b => b.disabled = false);
    }
  }
}

async function submitTypedAnswer(event) {
  event.preventDefault();
  const input = document.getElementById("text-answer-input");
  const submit = document.getElementById("text-answer-submit");
  const answer = input ? input.value : "";
  try {
    if (input) input.disabled = true;
    if (submit) submit.disabled = true;
    await postJson("/api/student/answer", { player_id: window.PLAYER_ID, answer });
  } catch (err) {
    const el = document.getElementById("action-error");
    if (el) el.textContent = err.message;
    if (secondsLeft(app.state) !== 0) {
      if (input) input.disabled = false;
      if (submit) submit.disabled = false;
    }
  }
}

async function submitRescue(event) {
  event.preventDefault();
  const answer = document.getElementById("rescue-answer").value;
  try {
    await postJson("/api/student/rescue", { player_id: window.PLAYER_ID, answer });
  } catch (err) {
    document.getElementById("action-error").textContent = err.message;
  }
}

setInterval(updateStudentCountdown, 250);
connect();
