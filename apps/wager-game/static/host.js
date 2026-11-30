const host = {
  state: window.INITIAL_HOST_STATE || null,
  socket: null,
  reconnectTimer: null,
  lanUrls: (window.INITIAL_HOST_STATE && window.INITIAL_HOST_STATE.lan_urls) || [],
  localUrls: (window.INITIAL_HOST_STATE && window.INITIAL_HOST_STATE.local_urls) || [],
  hostAdminUrls: (window.INITIAL_HOST_STATE && window.INITIAL_HOST_STATE.host_admin_urls) || [],
  participantUrls: (window.INITIAL_HOST_STATE && window.INITIAL_HOST_STATE.participant_urls) || [],
  participantQrLinks: (window.INITIAL_HOST_STATE && window.INITIAL_HOST_STATE.participant_qr_links) || [],
  qrStatus: (window.INITIAL_HOST_STATE && window.INITIAL_HOST_STATE.qr_status) || { ok: true, message: "" },
  serverOffsetMs: 0,
  lastPhase: null,
  lastDeadlineMs: null,
  notifiedDeadlineMs: null,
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

function connectHost() {
  host.socket = new WebSocket(wsUrl("/ws/host"));
  host.socket.onmessage = (event) => {
    const incoming = JSON.parse(event.data);
    if (!incoming.lan_urls || incoming.lan_urls.length === 0) incoming.lan_urls = host.lanUrls;
    if (!incoming.local_urls || incoming.local_urls.length === 0) incoming.local_urls = host.localUrls;
    if (!incoming.host_admin_urls || incoming.host_admin_urls.length === 0) incoming.host_admin_urls = host.hostAdminUrls;
    if (!incoming.participant_urls || incoming.participant_urls.length === 0) incoming.participant_urls = host.participantUrls;
    if (!incoming.participant_qr_links || incoming.participant_qr_links.length === 0) incoming.participant_qr_links = host.participantQrLinks;
    if (!incoming.qr_status) incoming.qr_status = host.qrStatus;
    if (incoming.qr_status) host.qrStatus = incoming.qr_status;
    if (incoming.server_time_ms) host.serverOffsetMs = incoming.server_time_ms - Date.now();
    const previousPhase = host.state ? host.state.phase : null;
    const previousDeadline = host.state ? host.state.question_deadline_at_ms : null;
    if (incoming.question_deadline_at_ms !== previousDeadline) {
      host.notifiedDeadlineMs = null;
    }
    host.lastPhase = previousPhase;
    host.state = incoming;
    renderHost();
    updateHostCountdown();
    if (previousPhase === "answering" && incoming.phase === "locked" && host.notifiedDeadlineMs !== incoming.question_deadline_at_ms) {
      host.notifiedDeadlineMs = incoming.question_deadline_at_ms;
      notifyHostTimeExpired();
    }
  };
  host.socket.onclose = () => {
    clearTimeout(host.reconnectTimer);
    host.reconnectTimer = setTimeout(connectHost, 1500);
  };
}

async function postAction(action, extra = {}) {
  const res = await fetch("/api/host/action", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, ...extra }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) alert(data.detail || "Action failed");
  return data;
}

function renderHost() {
  const s = host.state;
  if (!s) return;
  renderStatus(s);
  renderLan(s);
  renderQuestionPacks(s);
  renderReconnectRequests(s);
  renderPowerups(s);
  renderControls(s);
  renderQuestion(s);
  renderLeaderboard(s);
}

function secondsLeft(s) {
  if (!s || s.phase !== "answering" || !s.question_deadline_at_ms) return null;
  const adjustedNow = Date.now() + (host.serverOffsetMs || 0);
  return Math.max(0, Math.ceil((s.question_deadline_at_ms - adjustedNow) / 1000));
}

function renderStatus(s) {
  const localSeconds = secondsLeft(s);
  const showTimer = localSeconds !== null || s.phase === "locked";
  const expired = s.phase === "locked" || localSeconds === 0;
  document.getElementById("host-status").innerHTML = `
    <div class="host-state-line">
      <span class="pill">Phase: ${esc(s.phase_label)}</span>
      <span class="pill">Question: ${esc(s.round_number)} / ${esc(s.question_total)}</span>
      ${showTimer ? `<span class="pill ${expired ? "timer-expired-pill" : ""}">Time left: <span id="host-countdown">${expired ? "0" : esc(localSeconds)}</span>s</span>` : ""}
      <span class="pill">Players: ${esc(s.players.length)}</span>
      ${s.shop_open ? `<span class="pill shop-open-pill">Shop Open</span>` : ""}
    </div>
    <div id="timer-expired-banner" class="timer-expired-banner ${expired ? "visible" : ""}">${s.phase === "locked" ? "TIME EXPIRED — answers are locked." : "Timer reached zero — locking answers."}</div>
    <div class="host-message">${esc(s.last_host_message)}</div>
  `;
}

function updateHostCountdown() {
  const s = host.state;
  if (!s) return;
  const el = document.getElementById("host-countdown");
  const banner = document.getElementById("timer-expired-banner");
  const value = secondsLeft(s);
  if (value === null) return;
  if (el) el.textContent = String(value);
  if (banner) {
    if (value === 0) banner.classList.add("visible");
    else if (s.phase !== "locked") banner.classList.remove("visible");
  }
  if (value === 0 && host.notifiedDeadlineMs !== s.question_deadline_at_ms) {
    host.notifiedDeadlineMs = s.question_deadline_at_ms;
    notifyHostTimeExpired();
  }
}

function notifyHostTimeExpired() {
  const banner = document.getElementById("timer-expired-banner");
  if (banner) banner.classList.add("visible");
  try {
    const AudioContext = window.AudioContext || window.webkitAudioContext;
    if (!AudioContext) return;
    const ctx = new AudioContext();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.value = 880;
    gain.gain.setValueAtTime(0.0001, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.15, ctx.currentTime + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.35);
    osc.connect(gain).connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.38);
  } catch (_) {
    // Browser may block audio. The visible banner still provides the notification.
  }
}

function qrLinksForUrl(s, url) {
  const links = s.participant_qr_links || host.participantQrLinks || [];
  return links.find(item => item.url === url) || {
    url,
    qr_page: `/join-qr?url=${encodeURIComponent(url)}`,
    qr_image: `/join-qr.png?url=${encodeURIComponent(url)}`
  };
}

function copyText(value) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(value).catch(() => {});
  }
}

function renderLan(s) {
  const localUrls = s.local_urls && s.local_urls.length ? s.local_urls : host.localUrls;
  const hostAdminUrls = s.host_admin_urls && s.host_admin_urls.length ? s.host_admin_urls : host.hostAdminUrls;
  const participantUrls = s.participant_urls && s.participant_urls.length ? s.participant_urls : (s.lan_urls && s.lan_urls.length ? s.lan_urls : host.participantUrls);

  const localHtml = localUrls.length
    ? localUrls.map((url, idx) => `<a class="lan-url local-url" href="${esc(hostAdminUrls[idx] || `${url}/host`)}" target="_blank">${esc(hostAdminUrls[idx] || `${url}/host`)}</a>`).join("")
    : `<p class="small-note">Local address not detected yet. Try http://localhost:8000/host on this computer.</p>`;

  const qrStatus = s.qr_status || host.qrStatus || { ok: true, message: "" };
  const qrWarning = qrStatus.ok ? "" : `
    <div class="warning-box">
      <strong>QR generation is not available on this computer.</strong><br>
      ${esc(qrStatus.message || "Run: python -m pip install -r requirements.txt")}
    </div>
  `;

  const participantHtml = participantUrls.length
    ? participantUrls.map((url, idx) => {
        const qr = qrLinksForUrl(s, url);
        const primary = idx === 0 ? `<span class="pill recommended-pill">Recommended</span>` : "";
        return `
          <div class="participant-address-card">
            <div class="participant-address-main">
              <div>
                <div class="small-note">Participant join address ${primary}</div>
                <a class="lan-url participant-url" href="${esc(url)}" target="_blank">${esc(url)}</a>
              </div>
              <div class="qr-preview-wrap">
                <a href="${esc(qr.qr_page)}" target="_blank" title="Open participant QR code">
                  <img class="qr-preview" src="${esc(qr.qr_image)}" alt="QR code for ${esc(url)}">
                </a>
              </div>
            </div>
            <div class="qr-action-row">
              <button class="ghost" onclick="copyText('${esc(url)}')">Copy Link</button>
              <a class="qr-link" href="${esc(qr.qr_page)}" target="_blank">Open Large QR</a>
            </div>
          </div>
        `;
      }).join("")
    : `<p class="small-note">No LAN address detected. Make sure this computer is connected to Wi-Fi, then refresh the host page.</p>`;

  document.getElementById("lan-urls").innerHTML = `
    <div class="network-section">
      <h3>Open admin on this computer</h3>
      ${localHtml}
    </div>
    <div class="network-section">
      <h3>Give this to participants</h3>
      ${qrWarning}
      ${participantHtml}
    </div>
  `;
}

function renderQuestionPacks(s) {
  const current = s.current_question_pack || {};
  const packs = s.question_packs || [];
  const options = packs.map(pack => `
    <option value="${esc(pack.file)}" ${pack.current ? "selected" : ""} ${pack.valid ? "" : "disabled"}>
      ${esc(pack.name)} — ${pack.valid ? `${pack.question_count} questions` : `invalid: ${pack.error}`}
    </option>
  `).join("");
  const invalidRows = packs.filter(p => !p.valid).map(pack => `
    <div class="alert error compact-alert"><strong>${esc(pack.file)}</strong>: ${esc(pack.error)}</div>
  `).join("");

  document.getElementById("question-pack-panel").innerHTML = `
    <div class="host-answer">
      <strong>Current pack:</strong> ${esc(current.name || current.file || "Unknown")}
      <div class="small-note">${esc(current.file || "")} ${current.question_count ? `• ${esc(current.question_count)} questions` : ""}</div>
      ${current.description ? `<div class="small-note">${esc(current.description)}</div>` : ""}
    </div>
    <form id="question-pack-form" class="stack-form compact-form">
      <label for="question-pack-select">Select question pack</label>
      <select id="question-pack-select" ${packs.length ? "" : "disabled"}>${options || `<option>No valid question packs found</option>`}</select>
      <button type="submit" class="warning" ${packs.length ? "" : "disabled"}>Load Selected Pack</button>
      <div class="small-note">Place future packs in <code>config/question_packs/</code>. Loading a new pack resets the active game.</div>
    </form>
    ${invalidRows}
  `;
  const form = document.getElementById("question-pack-form");
  if (form) form.addEventListener("submit", selectQuestionPack);
}

function renderReconnectRequests(s) {
  const requests = s.reconnect_requests || [];
  const rows = requests.map(req => {
    const connection = req.connected ? `Online (${req.connection_count})` : "Disconnected";
    const warn = req.connected ? `<div class="small-note warning-note">Seat is currently online. Approve only if you recognize the player.</div>` : "";
    return `
      <tr>
        <td><strong>${esc(req.name)}</strong>${warn}</td>
        <td>${esc(req.seat_status.replaceAll("_", " "))}</td>
        <td>${esc(connection)}</td>
        <td>${esc(req.requested_ip || "unknown")}</td>
        <td>${esc(req.age_seconds)}s ago</td>
        <td class="row-actions">
          <button class="ghost" onclick="approveReconnect('${esc(req.token)}')">Approve</button>
          <button class="danger" onclick="denyReconnect('${esc(req.token)}')">Deny</button>
        </td>
      </tr>
    `;
  }).join("");

  document.getElementById("reconnect-requests").innerHTML = requests.length
    ? `
      <table>
        <thead><tr><th>Name</th><th>Seat</th><th>Connection</th><th>Request IP</th><th>Age</th><th>Tools</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    `
    : `<p class="small-note">No pending reconnect requests.</p>`;
}

function renderPowerups(s) {
  const rows = (s.powerups || []).map(item => {
    const checked = item.enabled ? "checked" : "";
    const effectInput = item.key === "steal"
      ? `<label>Steal amount <input id="powerup-effect-${esc(item.key)}" type="number" min="0" step="1" value="${esc(item.effect_amount || 0)}"></label>`
      : "";
    return `
      <form class="powerup-setting-card" onsubmit="updatePowerup(event, '${esc(item.key)}')">
        <div>
          <h3>${esc(item.name)}</h3>
          <p>${esc(item.description)}</p>
          <div class="small-note">Timing: ${esc(String(item.timing || "").replaceAll("_", " "))}</div>
        </div>
        <label class="inline-check"><input id="powerup-enabled-${esc(item.key)}" type="checkbox" ${checked}> Enabled</label>
        <label>Price <input id="powerup-price-${esc(item.key)}" type="number" min="0" step="1" value="${esc(item.price)}"></label>
        <label>Max owned <input id="powerup-max-${esc(item.key)}" type="number" min="0" step="1" value="${esc(item.max_owned)}"></label>
        ${effectInput}
        <button type="submit" class="ghost">Save ${esc(item.name)}</button>
      </form>
    `;
  }).join("");

  const shopControl = s.shop_open
    ? `<button class="warning" onclick="postAction('close_shop')">Close Shop</button>`
    : `<button onclick="postAction('open_shop')" ${s.can_open_shop ? "" : "disabled"}>Open Shop for Students</button>`;
  const lockNote = s.can_open_shop || s.shop_open
    ? "Shop can be opened before wagering or after a question has been revealed."
    : "Shop is locked during wager, question, and reveal scoring flow.";

  document.getElementById("powerup-panel").innerHTML = `
    <div class="button-row">${shopControl}</div>
    <div class="small-note">${esc(lockNote)}</div>
    <div class="powerup-settings-grid">${rows}</div>
  `;
}

function renderControls(s) {
  const t = s.ui_text.host;
  const shopLocked = s.shop_open;
  const buttons = [];
  buttons.push(`<button onclick="postAction('start_wager')" ${shopLocked ? "disabled" : ""}>${esc(t.start_wager)}</button>`);
  buttons.push(`<button onclick="postAction('open_question')" ${shopLocked ? "disabled" : ""}>${esc(t.open_question)}</button>`);
  buttons.push(`<button onclick="postAction('reveal_score')" ${shopLocked ? "disabled" : ""}>${esc(t.reveal_score)}</button>`);
  buttons.push(`<button class="warning" onclick="postAction('skip_question')" ${shopLocked ? "disabled" : ""}>${esc(t.skip_question)}</button>`);
  buttons.push(`<button class="danger" onclick="confirmReset()">${esc(t.reset_game)}</button>`);
  document.getElementById("host-controls").innerHTML = buttons.join("");
}

function renderQuestion(s) {
  const q = s.current_question;
  if (!q) {
    document.getElementById("current-question").innerHTML = `<p class="small-note">No current question selected.</p>`;
    return;
  }
  const choices = q.choices && q.choices.length
    ? `<div class="host-answer"><strong>Choices:</strong><ul>${q.choices.map(c => `<li>${esc(c.id)}: ${esc(c.text)}</li>`).join("")}</ul></div>`
    : "";
  document.getElementById("current-question").innerHTML = `
    <div class="summary-pill-row">
      <span class="pill">Type: ${esc((q.input_mode || q.type || "question").replaceAll("_", " "))}</span>
      ${q.difficulty ? `<span class="pill">Difficulty: ${esc(q.difficulty)}</span>` : ""}
      ${q.category ? `<span class="pill">Category: ${esc(q.category)}</span>` : ""}
      <span class="pill">ID: ${esc(q.id)}</span>
    </div>
    <p class="host-question-text">${esc(q.text)}</p>
    ${choices}
    <div class="host-answer"><strong>Correct answer:</strong> ${esc(q.correct_answer)}</div>
    <div class="host-answer"><strong>Explanation:</strong> ${esc(q.explanation || "")}</div>
  `;
}

function activePowerupLabels(p, catalog) {
  const active = p.active_powerups || {};
  return Object.keys(active).map(key => (catalog[key] && catalog[key].name) || key);
}

function inventoryLabels(p, catalog) {
  const inv = p.powerups || {};
  return Object.keys(inv).filter(key => Number(inv[key]) > 0).map(key => `${(catalog[key] && catalog[key].name) || key}×${inv[key]}`);
}

function renderLeaderboard(s) {
  const catalog = {};
  (s.powerups || []).forEach(item => { catalog[item.key] = item; });
  const rows = s.players.map(p => {
    const inventory = inventoryLabels(p, catalog).join(", ") || "—";
    const active = activePowerupLabels(p, catalog).join(", ") || "—";
    return `
      <tr>
        <td>#${esc(p.rank)}</td>
        <td><strong>${esc(p.name)}</strong></td>
        <td>${esc(p.balance_display)}</td>
        <td class="status-${esc(p.status)}">${esc(p.status.replaceAll("_", " "))}</td>
        <td class="connection-${p.connected ? "online" : "offline"}">${p.connected ? `Online (${esc(p.connection_count)})` : "Disconnected"}</td>
        <td>${p.current_wager ? esc(p.current_wager_display) : "—"}</td>
        <td>${p.has_answered ? "Yes" : "No"}</td>
        <td>${esc(inventory)}</td>
        <td>${esc(active)}</td>
        <td class="row-actions">
          <button class="ghost" onclick="adjustMoney('${esc(p.id)}', '${esc(p.name)}')">Adjust</button>
          <button class="danger" onclick="removePlayer('${esc(p.id)}', '${esc(p.name)}')">Remove</button>
        </td>
      </tr>
    `;
  }).join("");

  document.getElementById("full-leaderboard").innerHTML = `
    <table>
      <thead><tr><th>Rank</th><th>Name</th><th>Money</th><th>Status</th><th>Connection</th><th>Wager</th><th>Answered</th><th>Inventory</th><th>Active Power-Ups</th><th>Tools</th></tr></thead>
      <tbody>${rows || `<tr><td colspan="10" class="small-note">No players yet.</td></tr>`}</tbody>
    </table>
  `;
}

function confirmReset() {
  if (!confirm("Reset the entire game? This will clear questions, scores, wagers, answer history, all player names, and player power-up inventories.")) return;
  postAction("reset_game", { keep_players: false });
}

function adjustMoney(playerId, name) {
  const value = prompt(`Enter money adjustment for ${name}. Use a negative number to subtract.`);
  if (value === null) return;
  const amount = Number(value);
  if (!Number.isFinite(amount)) {
    alert("Enter a valid number.");
    return;
  }
  postAction("adjust_money", { player_id: playerId, amount });
}

function removePlayer(playerId, name) {
  if (!confirm(`Remove ${name} from the game?`)) return;
  postAction("remove_player", { player_id: playerId });
}

function selectQuestionPack(event) {
  event.preventDefault();
  const select = document.getElementById("question-pack-select");
  if (!select || !select.value) return;
  const label = select.options[select.selectedIndex] ? select.options[select.selectedIndex].textContent : select.value;
  if (!confirm(`Load ${label.trim()}? This resets the active game and clears all current players.`)) return;
  postAction("select_question_pack", { filename: select.value });
}

function updatePowerup(event, key) {
  event.preventDefault();
  const enabled = document.getElementById(`powerup-enabled-${key}`).checked;
  const price = Number(document.getElementById(`powerup-price-${key}`).value);
  const maxOwned = Number(document.getElementById(`powerup-max-${key}`).value);
  const payload = { key, enabled, price, max_owned: maxOwned };
  const effect = document.getElementById(`powerup-effect-${key}`);
  if (effect) payload.effect_amount = Number(effect.value);
  if (!Number.isFinite(price) || !Number.isFinite(maxOwned) || price < 0 || maxOwned < 0) {
    alert("Enter valid non-negative numbers for price and max owned.");
    return;
  }
  if (effect && (!Number.isFinite(payload.effect_amount) || payload.effect_amount < 0)) {
    alert("Enter a valid non-negative steal amount.");
    return;
  }
  postAction("update_powerup", payload);
}

function approveReconnect(token) {
  postAction("approve_reconnect", { token });
}

function denyReconnect(token) {
  postAction("deny_reconnect", { token });
}

setInterval(updateHostCountdown, 250);
renderHost();
connectHost();
