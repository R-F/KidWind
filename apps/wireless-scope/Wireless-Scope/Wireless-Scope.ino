#include <WiFiS3.h>
#include "Measurement.h"
#include "arduino_secrets.h"

// ==================================================
// NETWORK CONFIG (TOP OF FILE, DEFAULT STATIC IP ON)
// ==================================================
#define USE_STATIC_IP  1   // 1 = static IP, 0 = DHCP

// Default for your testing setup
IPAddress STATIC_IP   (192, 168, 1, 161);
IPAddress STATIC_DNS  (192, 168, 1, 1);
IPAddress STATIC_GW   (192, 168, 1, 1);
IPAddress STATIC_MASK (255, 255, 255, 0);

// ==================================================
// UI / LOGGING CONFIG
// ==================================================
#define PAGE_TITLE        "KidWind Joule Meter"
#define SERIAL_DEBUG      1       // 1=serial logs
#define LOG_LEVEL         2       // 0 none, 1 actions, 2 + perf summary + slow warnings, 3 + request lines
#define PERF_PRINT_MS     3000    // perf summary cadence
#define SLOW_REQ_US       200000  // log requests slower than this (200ms)
#define UI_POLL_MS        150     // browser telemetry poll rate (ms) - 150ms ~ 6.7Hz

// -------------------- Hardware / ADC --------------------
static const int   PIN_VOLTAGE = A0;
static const int   ADC_BITS = 14;
static const float VREF_VOLTS = 5.0f;
static const float ADC_MAX = (1 << ADC_BITS) - 1;

static const uint32_t SAMPLE_PERIOD_US = 5000;   // 200 Hz integration sampling
static const uint32_t GRAPH_PERIOD_US  = 50000;  // 20 Hz value for UI

static const uint32_t CAPTURE_DURATION_US = 30UL * 1000000UL;
static const uint32_t CAPTURE_DURATION_MS = 30000;

// Network
char ssid[] = SECRET_SSID;
char pass[] = SECRET_PASS;
WiFiServer server(80);

// -------------------- State --------------------
volatile float latestVoltsForGraph = 0.0f;
volatile uint32_t latestTmsForGraph = 0;

float resistorOhms = 30.0f;
float resistorLocked = 30.0f;

bool captureActive = false;
bool captureDone   = false;

float joules = 0.0f;
uint32_t captureStartUs = 0;
uint32_t captureLastUs  = 0;

uint32_t lastSampleUs = 0;
uint32_t lastGraphUs  = 0;
uint32_t runId = 0;

// -------------------- Perf / Debug stats --------------------
struct PerfStats {
  uint32_t totalReq = 0;
  uint32_t reqTelemetry = 0;
  uint32_t reqIndex = 0;
  uint32_t reqSetR = 0;
  uint32_t reqCapture = 0;
  uint32_t reqReset = 0;
  uint32_t reqCommon = 0;
  uint32_t reqOther = 0;

  uint32_t sumHandleUs = 0;
  uint32_t maxHandleUs = 0;

  uint32_t lastPrintMs = 0;
  uint32_t lastReqCountAtPrint = 0;

  bool firstHttpSeen = false;

  // record a few "other" paths once
  String otherSeen[8];
  uint8_t otherSeenCount = 0;
} perf;

// -------------------- HTML UI --------------------
static const char INDEX_HTML[] PROGMEM = R"HTML(
<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Loading…</title>

  <!-- Prevent favicon fetch storms -->
  <link rel="icon" href="data:,">

  <style>
    body { font-family: system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif; margin: 16px; }
    .row { display:flex; flex-wrap:wrap; gap:12px; align-items:center; margin: 10px 0; }
    input { padding:8px; font-size:16px; width:160px; }
    button { padding:10px 14px; font-size:16px; cursor:pointer; }
    button:disabled { cursor:not-allowed; opacity:0.5; }
    #status { white-space:pre; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; margin-top:8px; }
    canvas { border:1px solid #ccc; border-radius:8px; width:100%; max-width:900px; height:280px; }
    .card { padding:12px; border:1px solid #ddd; border-radius:10px; max-width:920px; }
    .badge { padding:6px 10px; border-radius:999px; font-weight:700; font-size:14px; border:1px solid #ccc; user-select:none; }
    .idle { background:#f7f7f7; }
    .capturing { background:#fff3cd; border-color:#ffe69c; }
    .done { background:#d1e7dd; border-color:#a3cfbb; }
    .err { background:#f8d7da; border-color:#f1aeb5; }
    .bar { position:relative; width:260px; height:12px; border:1px solid #ccc; border-radius:999px; overflow:hidden; background:#f7f7f7; }
    .barFill { height:100%; width:0%; background:#0b5; transition: width 120ms linear; }
    .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
  </style>
</head>
<body>
  <h2 id="titleH">Loading…</h2>

  <div class="card">
    <div class="row">
      <span id="badge" class="badge idle">IDLE</span>
      <span id="countdown" class="mono">—</span>
      <div class="bar"><div id="barFill" class="barFill"></div></div>
    </div>

    <div class="row">
      <label>Resistor (Ω):</label>
      <input id="r" type="number" step="0.1" min="0.1" />
      <button id="setR">Set R</button>
      <button id="capture">Capture 30s</button>
      <button id="reset">Reset</button>
    </div>

    <div id="status">Loading…</div>
    <canvas id="plot" width="900" height="280"></canvas>
  </div>

<script>
const CAPTURE_MS = 30000;
const WINDOW_MS = 10000;
const MAX_POINTS = 1200;
const POLL_MS = %POLL_MS%;

const canvas = document.getElementById('plot');
const ctx = canvas.getContext('2d');

const titleH = document.getElementById('titleH');
const rInput = document.getElementById('r');
const setRBtn = document.getElementById('setR');
const capBtn  = document.getElementById('capture');
const resetBtn= document.getElementById('reset');

const badge = document.getElementById('badge');
const countdownEl = document.getElementById('countdown');
const barFill = document.getElementById('barFill');
const statusEl = document.getElementById('status');

let points = [];
let rDirty = false;
let lastRunId = null;

let localCapturing = false;
let localDone = false;
let localRemainingMs = 0;

rInput.addEventListener('input', () => { rDirty = true; });

function setBadge(mode, textOverride=null) {
  badge.classList.remove('idle','capturing','done','err');
  if (mode === 'capturing') { badge.classList.add('capturing'); badge.textContent = textOverride || 'CAPTURING'; }
  else if (mode === 'done') { badge.classList.add('done'); badge.textContent = textOverride || 'DONE'; }
  else if (mode === 'err') { badge.classList.add('err'); badge.textContent = textOverride || 'ERROR'; }
  else { badge.classList.add('idle'); badge.textContent = textOverride || 'IDLE'; }
}

function setProgress(remainingMs) {
  const clamped = Math.max(0, Math.min(CAPTURE_MS, remainingMs));
  const pct = 100 * (1 - (clamped / CAPTURE_MS));
  barFill.style.width = pct.toFixed(1) + '%';
}

function applyUIState() {
  capBtn.disabled  = localCapturing || localDone;
  setRBtn.disabled = localCapturing;
  rInput.disabled  = localCapturing;

  if (localCapturing) setBadge('capturing');
  else if (localDone) setBadge('done');
  else setBadge('idle');

  countdownEl.textContent = localCapturing ? `${Math.ceil(localRemainingMs/1000)}s remaining` : (localDone ? 'Result ready' : '—');
  setProgress(localCapturing ? localRemainingMs : (localDone ? CAPTURE_MS : 0));
}

function drawAxes(vMaxLabel) {
  ctx.clearRect(0,0,canvas.width,canvas.height);
  ctx.beginPath();
  ctx.moveTo(40,10); ctx.lineTo(40,canvas.height-30); ctx.lineTo(canvas.width-10,canvas.height-30);
  ctx.strokeStyle = '#666'; ctx.lineWidth = 1; ctx.stroke();
  ctx.fillStyle = '#222';
  ctx.font = '12px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';
  ctx.fillText(`last ${WINDOW_MS/1000}s`, 50, canvas.height-10);
  ctx.fillText(vMaxLabel, 50, 20);
}

function draw() {
  if (points.length < 2) {
    drawAxes('Vmax ~ —');
    ctx.fillStyle = '#555';
    ctx.font = '14px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';
    ctx.fillText('Waiting for data…', 50, 50);
    return;
  }

  const tMax = points[points.length - 1].t;
  const tMin = Math.max(0, tMax - WINDOW_MS);
  const windowPts = points.filter(p => p.t >= tMin);

  let vMax = 0;
  for (const p of windowPts) vMax = Math.max(vMax, p.v);
  vMax = Math.max(0.5, vMax * 1.2);
  vMax = Math.min(5.0, vMax);

  drawAxes(`Vmax ~ ${vMax.toFixed(2)}V`);

  const x0 = 40, y0 = canvas.height-30;
  const x1 = canvas.width-10, y1 = 10;
  const w = x1 - x0, h = y0 - y1;

  ctx.beginPath();
  for (let i=0; i<windowPts.length; i++) {
    const p = windowPts[i];
    const x = x0 + ((p.t - tMin) / (tMax - tMin || 1)) * w;
    const y = y0 - ((p.v) / (vMax || 1)) * h;
    if (i === 0) ctx.moveTo(x,y); else ctx.lineTo(x,y);
  }
  ctx.strokeStyle = '#0b5'; ctx.lineWidth = 2; ctx.stroke();
}

async function fetchJSON(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return await r.json();
}

function showError(msg) {
  setBadge('err', 'ERROR');
  statusEl.textContent = `Error: ${msg}\n`;
}

async function pollTelemetry() {
  try {
    const t = await fetchJSON('/api/telemetry?t=' + Date.now());

    if (!rDirty && document.activeElement !== rInput) {
      rInput.value = Number(t.r).toFixed(2);
    }

    if (lastRunId === null) lastRunId = t.run_id;
    if (t.run_id !== lastRunId) {
      lastRunId = t.run_id;
      points = [];
    }

    localCapturing = !!t.capturing;
    localDone = !!t.done;
    localRemainingMs = Number(t.remaining_ms);

    points.push({ t: Number(t.t_ms), v: Number(t.v) });
    if (points.length > MAX_POINTS) points.shift();
    draw();

    let text = '';
    text += `V: ${Number(t.v).toFixed(3)} V\n`;
    text += `R: ${Number(t.r).toFixed(2)} Ω\n`;
    if (t.capturing) {
      text += `CAPTURING…\n`;
      text += `R locked: ${Number(t.r_locked).toFixed(2)} Ω\n`;
      text += `J (so far): ${Number(t.joules).toFixed(3)}\n`;
    } else if (t.done) {
      text += `DONE\n`;
      text += `R used: ${Number(t.r_locked).toFixed(2)} Ω\n`;
      text += `Joules: ${Number(t.joules).toFixed(3)}\n`;
    } else {
      text += `IDLE\n`;
    }
    statusEl.textContent = text;

    applyUIState();
  } catch (e) {
    showError(e.message || e);
  }
}

setRBtn.addEventListener('click', async () => {
  try {
    const raw = String(rInput.value).replace(',', '.');
    const v = Number(raw);
    if (!isFinite(v) || v <= 0) return;

    const resp = await fetchJSON(`/api/setR?value=${encodeURIComponent(v)}&t=${Date.now()}`);
    if (!resp.ok) return showError(resp.reason || 'setR failed');
    rDirty = false;
  } catch (e) {
    showError(e.message || e);
  }
});

capBtn.addEventListener('click', async () => {
  try {
    localCapturing = true;
    localDone = false;
    localRemainingMs = CAPTURE_MS;
    applyUIState();

    const resp = await fetchJSON('/api/capture?t=' + Date.now());
    if (!resp.ok) {
      localCapturing = false;
      applyUIState();
      return showError(resp.reason || 'capture failed');
    }

    lastRunId = resp.run_id;
    points = [];
    draw();
  } catch (e) {
    showError(e.message || e);
  }
});

resetBtn.addEventListener('click', async () => {
  try {
    points = [];
    draw();
    localCapturing = false;
    localDone = false;
    localRemainingMs = 0;
    applyUIState();

    const resp = await fetchJSON('/api/reset?t=' + Date.now());
    if (!resp.ok) return showError(resp.reason || 'reset failed');
  } catch (e) {
    showError(e.message || e);
  }
});

(async function main() {
  draw();
  try {
    const c = await fetchJSON('/api/config?t=' + Date.now());
    document.title = c.title;
    titleH.textContent = c.title;
    await pollTelemetry();
    setInterval(pollTelemetry, POLL_MS);
  } catch (e) {
    showError(e.message || e);
  }
})();
</script>
</body>
</html>
)HTML";

// -------------------- Helpers --------------------
static float readVoltageA0() {
  uint32_t acc = 0;
  for (int i = 0; i < 2; i++) acc += analogRead(PIN_VOLTAGE);
  float raw = acc / 2.0f;
  return (raw * VREF_VOLTS) / ADC_MAX;
}

static void sendJSON(WiFiClient &client, const String &json) {
  client.println("HTTP/1.1 200 OK");
  client.println("Content-Type: application/json");
  client.println("Cache-Control: no-store");
  client.println("Connection: close");
  client.println();
  client.print(json);
}

static void sendNoContent(WiFiClient &client) {
  client.println("HTTP/1.1 204 No Content");
  client.println("Cache-Control: no-store");
  client.println("Connection: close");
  client.println();
}

static void sendNotFound(WiFiClient &client) {
  client.println("HTTP/1.1 404 Not Found");
  client.println("Cache-Control: no-store");
  client.println("Connection: close");
  client.println();
}

static String htmlWithPollInjected() {
  String page = INDEX_HTML;
  page.replace("%POLL_MS%", String(UI_POLL_MS));
  return page;
}

static void sendIndex(WiFiClient &client) {
  String page = htmlWithPollInjected();
  client.println("HTTP/1.1 200 OK");
  client.println("Content-Type: text/html; charset=utf-8");
  client.println("Cache-Control: no-store");
  client.println("Connection: close");
  client.println();
  client.print(page);
}

static bool getQueryParamValue(const String &path, const char *key, float &outVal) {
  int q = path.indexOf('?');
  if (q < 0) return false;
  String qs = path.substring(q + 1);
  int start = 0;
  while (start < (int)qs.length()) {
    int amp = qs.indexOf('&', start);
    if (amp < 0) amp = qs.length();
    String pair = qs.substring(start, amp);
    int eq = pair.indexOf('=');
    if (eq > 0) {
      String k = pair.substring(0, eq);
      String v = pair.substring(eq + 1);
      if (k == key) {
        v.replace("%2B", "+");
        return parseResistance(v.c_str(), outVal);
      }
    }
    start = amp + 1;
  }
  return false;
}

static bool rememberOtherPathOnce(const String &path, String (&seen)[8], uint8_t &count) {
  for (uint8_t i = 0; i < count; i++) if (seen[i] == path) return false;
  if (count < 8) seen[count++] = path;
  return true;
}

static void perfMaybePrint() {
#if SERIAL_DEBUG
  if (LOG_LEVEL < 2) return;
  uint32_t nowMs = millis();
  if (nowMs - perf.lastPrintMs < PERF_PRINT_MS) return;

  uint32_t reqSince = perf.totalReq - perf.lastReqCountAtPrint;
  uint32_t dtMs = (perf.lastPrintMs == 0) ? PERF_PRINT_MS : (nowMs - perf.lastPrintMs);
  float rps = (dtMs > 0) ? (1000.0f * reqSince / dtMs) : 0.0f;
  uint32_t avgUs = (perf.totalReq > 0) ? (perf.sumHandleUs / perf.totalReq) : 0;

  Serial.println("---- PERF ----");
  Serial.print("req_total="); Serial.print(perf.totalReq);
  Serial.print(" rps~"); Serial.print(rps, 1);
  Serial.print(" avg_handle_us="); Serial.print(avgUs);
  Serial.print(" max_handle_us="); Serial.println(perf.maxHandleUs);

  Serial.print("telemetry="); Serial.print(perf.reqTelemetry);
  Serial.print(" index="); Serial.print(perf.reqIndex);
  Serial.print(" setR="); Serial.print(perf.reqSetR);
  Serial.print(" capture="); Serial.print(perf.reqCapture);
  Serial.print(" reset="); Serial.print(perf.reqReset);
  Serial.print(" common="); Serial.print(perf.reqCommon);
  Serial.print(" other="); Serial.println(perf.reqOther);

  Serial.print("state: capturing="); Serial.print(captureActive);
  Serial.print(" done="); Serial.print(captureDone);
  Serial.print(" runId="); Serial.print(runId);
  Serial.print(" R="); Serial.print(resistorOhms, 2);
  Serial.print(" J="); Serial.println(joules, 3);
  Serial.println("------------");

  perf.lastPrintMs = nowMs;
  perf.lastReqCountAtPrint = perf.totalReq;
#endif
}

// -------------------- HTTP handling --------------------
static void handleClient(WiFiClient &client) {
  uint32_t t0 = micros();

  // Wait briefly for bytes (avoid blocking readStringUntil)
  uint32_t startMs = millis();
  while (!client.available()) {
    if (millis() - startMs > 30) { client.stop(); return; }
    delay(1);
  }

  client.setTimeout(60);
  String reqLine = client.readStringUntil('\n');
  reqLine.trim();
  if (reqLine.length() == 0) return;

  // consume headers quickly
  while (client.available()) {
    String line = client.readStringUntil('\n');
    if (line == "\r" || line.length() == 0) break;
  }

  int sp1 = reqLine.indexOf(' ');
  int sp2 = reqLine.indexOf(' ', sp1 + 1);
  if (sp1 < 0 || sp2 < 0) return;

  String method = reqLine.substring(0, sp1);
  String path   = reqLine.substring(sp1 + 1, sp2);

#if SERIAL_DEBUG
  if (!perf.firstHttpSeen) {
    perf.firstHttpSeen = true;
    Serial.println("[NET] First HTTP activity detected (browser connected).");
  }
  if (LOG_LEVEL >= 3) {
    Serial.print("[HTTP] "); Serial.println(reqLine);
  }
#endif

  if (method != "GET") {
    sendNotFound(client);
    return;
  }

  // common browser noise
  if (path == "/favicon.ico" ||
      path == "/apple-touch-icon.png" ||
      path == "/apple-touch-icon-precomposed.png" ||
      path == "/generate_204" ||
      path == "/hotspot-detect.html" ||
      path == "/robots.txt" ||
      path == "/manifest.json" ||
      path == "/service-worker.js") {
    perf.reqCommon++;
    sendNoContent(client);
  }
  else if (path == "/" || path.startsWith("/?")) {
    perf.reqIndex++;
    sendIndex(client);
#if SERIAL_DEBUG
    if (LOG_LEVEL >= 2) Serial.println("[UI] Served / (index)");
#endif
  }
  else if (path.startsWith("/api/config")) {
    String json = "{";
    json += "\"ok\":true,";
    json += "\"title\":\"" + String(PAGE_TITLE) + "\"";
    json += "}";
    sendJSON(client, json);
  }
  else if (path.startsWith("/api/telemetry")) {
    perf.reqTelemetry++;

    uint32_t remainingMs = 0;
    if (captureActive) {
      uint32_t elapsed = (micros() - captureStartUs);
      if (elapsed < CAPTURE_DURATION_US) remainingMs = (CAPTURE_DURATION_US - elapsed) / 1000UL;
    }

    String json = "{";
    json += "\"t_ms\":" + String(latestTmsForGraph) + ",";
    json += "\"v\":" + String((float)latestVoltsForGraph, 6) + ",";
    json += "\"run_id\":" + String(runId) + ",";
    json += "\"capturing\":" + String(captureActive ? "true" : "false") + ",";
    json += "\"done\":" + String(captureDone ? "true" : "false") + ",";
    json += "\"remaining_ms\":" + String(remainingMs) + ",";
    json += "\"joules\":" + String(joules, 6) + ",";
    json += "\"r\":" + String(resistorOhms, 6) + ",";
    json += "\"r_locked\":" + String(resistorLocked, 6);
    json += "}";
    sendJSON(client, json);
  }
  else if (path.startsWith("/api/setR")) {
    perf.reqSetR++;

    float v = 0;
    bool ok = false;
    String reason = "";

    if (captureActive) { ok = false; reason = "capturing_in_progress"; }
    else if (getQueryParamValue(path, "value", v)) {
      resistorOhms = v;
      ok = true;
    } else { ok = false; reason = "bad_value"; }

#if SERIAL_DEBUG
    if (LOG_LEVEL >= 1) {
      Serial.print("[setR] ok="); Serial.print(ok);
      Serial.print(" value="); Serial.print(v, 3);
      Serial.print(" R_now="); Serial.println(resistorOhms, 3);
    }
#endif

    String json = "{";
    json += "\"ok\":" + String(ok ? "true" : "false") + ",";
    json += "\"reason\":\"" + reason + "\",";
    json += "\"r\":" + String(resistorOhms, 6);
    json += "}";
    sendJSON(client, json);
  }
  else if (path.startsWith("/api/capture")) {
    perf.reqCapture++;

    bool ok = false;
    String reason = "";

    if (captureActive) { ok = false; reason = "already_capturing"; }
    else if (captureDone) { ok = false; reason = "must_reset"; }
    else {
      runId++;
      captureActive = true;
      captureDone   = false;
      joules = 0.0f;
      resistorLocked = resistorOhms;
      captureStartUs = micros();
      captureLastUs  = captureStartUs;
      ok = true;
    }

#if SERIAL_DEBUG
    if (LOG_LEVEL >= 1) {
      Serial.print("[capture] ok="); Serial.print(ok);
      Serial.print(" reason="); Serial.print(reason);
      Serial.print(" runId="); Serial.print(runId);
      Serial.print(" R_locked="); Serial.print(resistorLocked, 3);
      Serial.print(" capturing="); Serial.println(captureActive);
    }
#endif

    String json = "{";
    json += "\"ok\":" + String(ok ? "true" : "false") + ",";
    json += "\"reason\":\"" + reason + "\",";
    json += "\"run_id\":" + String(runId) + ",";
    json += "\"duration_ms\":" + String(CAPTURE_DURATION_MS);
    json += "}";
    sendJSON(client, json);
  }
  else if (path.startsWith("/api/reset")) {
    perf.reqReset++;
    captureActive = false;
    captureDone   = false;
    joules = 0.0f;

#if SERIAL_DEBUG
    if (LOG_LEVEL >= 1) {
      Serial.print("[reset] ok=true R="); Serial.println(resistorOhms, 3);
    }
#endif

    String json = "{";
    json += "\"ok\":true,";
    json += "\"r\":" + String(resistorOhms, 6);
    json += "}";
    sendJSON(client, json);
  }
  else {
    perf.reqOther++;
#if SERIAL_DEBUG
    if (LOG_LEVEL >= 2 && rememberOtherPathOnce(path, perf.otherSeen, perf.otherSeenCount)) {
      Serial.print("[other] "); Serial.println(path);
    }
#endif
    sendNotFound(client);
  }

  // perf accounting
  uint32_t dtUs = micros() - t0;
  perf.totalReq++;
  perf.sumHandleUs += dtUs;
  if (dtUs > perf.maxHandleUs) perf.maxHandleUs = dtUs;

#if SERIAL_DEBUG
  if (LOG_LEVEL >= 2 && dtUs > SLOW_REQ_US) {
    Serial.print("[SLOW] "); Serial.print(path);
    Serial.print(" "); Serial.print(dtUs);
    Serial.println(" us");
  }
#endif

  perfMaybePrint();
}

// -------------------- Setup/Loop --------------------
static void printNetInfo() {
#if SERIAL_DEBUG
  Serial.print("SSID: "); Serial.println(WiFi.SSID());
  Serial.print("IP: "); Serial.println(WiFi.localIP());
  Serial.print("Open: http://"); Serial.println(WiFi.localIP());
#endif
}

void setup() {
  Serial.begin(115200);
  while (!Serial) { ; }

  analogReadResolution(ADC_BITS);

#if SERIAL_DEBUG
  Serial.println("=== UNO R4 Joule Meter ===");
  Serial.print("TITLE: "); Serial.println(PAGE_TITLE);
  Serial.print("USE_STATIC_IP: "); Serial.println(USE_STATIC_IP);
  if (USE_STATIC_IP) {
    Serial.print("STATIC_IP: "); Serial.println(STATIC_IP);
    Serial.print("STATIC_GW: "); Serial.println(STATIC_GW);
    Serial.print("STATIC_DNS: "); Serial.println(STATIC_DNS);
    Serial.print("STATIC_MASK: "); Serial.println(STATIC_MASK);
  }
  Serial.print("UI_POLL_MS: "); Serial.println(UI_POLL_MS);
#endif

  if (WiFi.status() == WL_NO_MODULE) {
#if SERIAL_DEBUG
    Serial.println("WiFi module not found / failed.");
#endif
    while (true) delay(1000);
  }

  if (USE_STATIC_IP) {
    WiFi.config(STATIC_IP, STATIC_DNS, STATIC_GW, STATIC_MASK);
  }

#if SERIAL_DEBUG
  Serial.print("Connecting to: ");
  Serial.println(ssid);
#endif

  int status = WL_IDLE_STATUS;
  while (status != WL_CONNECTED) {
    status = WiFi.begin(ssid, pass);
    delay(1200);
#if SERIAL_DEBUG
    Serial.print(".");
#endif
  }

#if SERIAL_DEBUG
  Serial.println("\nConnected.");
#endif
  printNetInfo();

  server.begin();
  lastSampleUs = micros();
  lastGraphUs  = micros();
  perf.lastPrintMs = millis();
}

void loop() {
  uint32_t nowUs = micros();

  // Integration sampling
  if ((uint32_t)(nowUs - lastSampleUs) >= SAMPLE_PERIOD_US) {
    uint32_t sampleUs = nowUs;
    float v = readVoltageA0();

    if (captureActive) {
      const uint32_t elapsed = captureElapsedUs(captureStartUs, sampleUs, CAPTURE_DURATION_US);
      const uint32_t integrationEndUs = captureStartUs + elapsed;
      float dt = (integrationEndUs - captureLastUs) * 1e-6f;
      captureLastUs = integrationEndUs;

      float P = (resistorLocked > 0.0f) ? (v * v / resistorLocked) : 0.0f;
      joules += P * dt;

      if (elapsed == CAPTURE_DURATION_US) {
        captureActive = false;
        captureDone   = true;

#if SERIAL_DEBUG
        if (LOG_LEVEL >= 1) {
          Serial.print("[capture_done] runId="); Serial.print(runId);
          Serial.print(" J="); Serial.println(joules, 4);
        }
#endif
      }
    }

    lastSampleUs = sampleUs;
  }

  // UI voltage value
  if ((uint32_t)(nowUs - lastGraphUs) >= GRAPH_PERIOD_US) {
    latestVoltsForGraph = readVoltageA0();
    latestTmsForGraph = millis();
    lastGraphUs = nowUs;
  }

  // Web server
  WiFiClient client = server.available();
  if (client) {
    handleClient(client);
    client.stop();
  }
}
