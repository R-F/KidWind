#include <WiFiS3.h>

// ============================
// Access Point settings (OPEN)
// ============================
// Open AP (no password) for easiest connection
const char AP_SSID[] = "KidWind_JouleMeter";

// ============================
// Measurement settings
// ============================
const int   ANALOG_PIN = A0;
const float ADC_REF_VOLTAGE = 5.0f;     // Calibrate if needed (e.g., 4.98)
const int   ADC_BITS = 14;              // Uno R4 supports higher ADC resolution
const int   ADC_MAX = (1 << ADC_BITS) - 1;

// If using a voltage divider and you want to display/calculate actual load voltage,
// set VOLTAGE_SCALE to the divider ratio. Example: 2:1 divider => 2.0
// Per your request (display voltage from A0), leave at 1.0 unless needed.
const float VOLTAGE_SCALE = 1.0f;

const float LOAD_RESISTANCE_OHMS = 30.0f;     // KidWind load
const unsigned long RUN_DURATION_MS = 30000UL;
const unsigned long RUN_DURATION_US = 30000000UL;
const unsigned long SAMPLE_INTERVAL_US = 50000UL; // 50 ms = 20 Hz
const unsigned long LIVE_UPDATE_US    = 100000UL; // 100 ms refresh when idle

WiFiServer server(80);

// ============================
// Run state
// ============================
bool runActive = false;
bool runComplete = false;

unsigned long runStartUs = 0;
unsigned long runEndUs = 0;
unsigned long nextSampleUs = 0;
unsigned long lastIntegrationUs = 0;
unsigned long lastLiveReadUs = 0;

double joulesAccum = 0.0;
uint32_t runSamples = 0;
float latestVoltage = 0.0f;   // Displayed voltage (scaled by VOLTAGE_SCALE)

// ============================
// Forward declarations
// ============================
void startAccessPoint();
void handleHttpClient();
void handleRequest(WiFiClient &client, const String &path);
void sendHtml(WiFiClient &client);
void sendJson(WiFiClient &client, const String &json);
void sendText(WiFiClient &client, const String &text, int code = 200, const char* type = "text/plain");
String readRequestLine(WiFiClient &client);
void drainHeaders(WiFiClient &client);

float readVoltage();
void updateMeasurementEngine();
void startRun();
void resetRun();
String buildStatusJson();

void setup() {
  Serial.begin(115200);
  while (!Serial) { ; }

  analogReadResolution(ADC_BITS);
  pinMode(ANALOG_PIN, INPUT);

  startAccessPoint();
  server.begin();

  Serial.println();
  Serial.println(F("KidWind Joule Meter Web UI started (AP mode)."));
  Serial.print(F("Connect to WiFi SSID: "));
  Serial.println(AP_SSID);
  Serial.print(F("Then open: http://"));
  Serial.println(WiFi.localIP());

  // Prime initial reading
  latestVoltage = readVoltage();
  lastLiveReadUs = micros();
}

void loop() {
  updateMeasurementEngine();
  handleHttpClient();
}

// ============================
// AP Mode WiFi
// ============================
void startAccessPoint() {
  if (WiFi.status() == WL_NO_MODULE) {
    Serial.println(F("ERROR: WiFi module not found."));
    while (true) { delay(1000); }
  }

  Serial.println(F("Starting Arduino Access Point (OPEN network)..."));
  Serial.print(F("SSID: "));
  Serial.println(AP_SSID);

  WiFi.config(IPAddress(192, 168, 1, 10));

  // Open AP (no password)
  int status = WiFi.beginAP(AP_SSID);



  // Depending on library state, AP may report LISTENING or CONNECTED
  if (status != WL_AP_LISTENING && status != WL_AP_CONNECTED) {
    Serial.print(F("Failed to start AP. Status = "));
    Serial.println(status);
    while (true) { delay(1000); }
  }

  delay(1000); // Give AP stack a moment to initialize

  IPAddress ip = WiFi.localIP();
  Serial.print(F("AP started. IP address: "));
  Serial.println(ip);

  Serial.println(F("Connect your computer to the Arduino WiFi network."));
  Serial.println(F("No password is required (open network)."));
}

// ============================
// ADC / Voltage read
// ============================
float readVoltage() {
  // Small averaging to reduce noise
  const int N = 8;
  uint32_t sum = 0;
  for (int i = 0; i < N; i++) {
    sum += analogRead(ANALOG_PIN);
  }

  float adc = (float)sum / (float)N;
  float pinVoltage = (adc / (float)ADC_MAX) * ADC_REF_VOLTAGE;
  float measuredVoltage = pinVoltage * VOLTAGE_SCALE;
  return measuredVoltage;
}

// ============================
// Measurement engine
// ============================
void startRun() {
  runActive = true;
  runComplete = false;

  joulesAccum = 0.0;
  runSamples = 0;

  unsigned long nowUs = micros();
  runStartUs = nowUs;
  runEndUs = runStartUs + RUN_DURATION_US;
  nextSampleUs = nowUs;          // immediate first sample
  lastIntegrationUs = nowUs;

  latestVoltage = readVoltage();

  Serial.println(F("Run started (30 s)."));
}

void resetRun() {
  runActive = false;
  runComplete = false;
  joulesAccum = 0.0;
  runSamples = 0;
  latestVoltage = readVoltage();
  lastLiveReadUs = micros();

  Serial.println(F("Run reset."));
}

void updateMeasurementEngine() {
  unsigned long nowUs = micros();

  if (runActive) {
    // Take periodic samples for energy integration
    if ((long)(nowUs - nextSampleUs) >= 0) {
      // Clamp sample time to run end
      unsigned long sampleTimeUs = nowUs;
      if ((long)(sampleTimeUs - runEndUs) >= 0) {
        sampleTimeUs = runEndUs;
      }

      float v = readVoltage();
      latestVoltage = v;

      // Integrate energy: E += (V^2 / R) * dt
      if ((long)(sampleTimeUs - lastIntegrationUs) > 0) {
        double dt = (double)(sampleTimeUs - lastIntegrationUs) / 1000000.0;
        joulesAccum += ((double)v * (double)v / (double)LOAD_RESISTANCE_OHMS) * dt;
        lastIntegrationUs = sampleTimeUs;
      }

      runSamples++;

      // Advance sample schedule (catch up if loop lagged)
      do {
        nextSampleUs += SAMPLE_INTERVAL_US;
      } while ((long)(nowUs - nextSampleUs) >= 0);
    }

    // Stop at ~30 seconds
    if ((long)(nowUs - runEndUs) >= 0) {
      // Final tiny integration segment if needed
      if ((long)(runEndUs - lastIntegrationUs) > 0) {
        float v = readVoltage();
        latestVoltage = v;
        double dt = (double)(runEndUs - lastIntegrationUs) / 1000000.0;
        joulesAccum += ((double)v * (double)v / (double)LOAD_RESISTANCE_OHMS) * dt;
        lastIntegrationUs = runEndUs;
        runSamples++;
      }

      runActive = false;
      runComplete = true;

      Serial.print(F("Run complete. Joules = "));
      Serial.println(joulesAccum, 6);
    }
  } else {
    // Keep live voltage updated while idle
    if ((unsigned long)(nowUs - lastLiveReadUs) >= LIVE_UPDATE_US) {
      latestVoltage = readVoltage();
      lastLiveReadUs = nowUs;
    }
  }
}

// ============================
// HTTP server
// ============================
void handleHttpClient() {
  WiFiClient client = server.available();
  if (!client) return;

  // Wait briefly for incoming request data
  unsigned long startMs = millis();
  while (!client.available() && (millis() - startMs < 200)) {
    delay(1);
  }

  if (!client.available()) {
    client.stop();
    return;
  }

  String requestLine = readRequestLine(client);
  if (requestLine.length() == 0) {
    client.stop();
    return;
  }

  drainHeaders(client);

  // Example: "GET /api/status HTTP/1.1"
  int firstSpace = requestLine.indexOf(' ');
  int secondSpace = requestLine.indexOf(' ', firstSpace + 1);

  if (firstSpace < 0 || secondSpace < 0) {
    sendText(client, "Bad Request", 400);
    client.stop();
    return;
  }

  String method = requestLine.substring(0, firstSpace);
  String path = requestLine.substring(firstSpace + 1, secondSpace);

  // Strip query string if present
  int qIdx = path.indexOf('?');
  if (qIdx >= 0) path = path.substring(0, qIdx);

  if (method != "GET") {
    sendText(client, "Method Not Allowed", 405);
    client.stop();
    return;
  }

  handleRequest(client, path);
  delay(1);
  client.stop();
}

String readRequestLine(WiFiClient &client) {
  String line;
  unsigned long startMs = millis();

  while (millis() - startMs < 500) {
    while (client.available()) {
      char c = (char)client.read();
      if (c == '\r') continue;
      if (c == '\n') return line;
      line += c;
      if (line.length() > 256) return line; // basic protection
    }
  }
  return line;
}

void drainHeaders(WiFiClient &client) {
  String line;
  unsigned long startMs = millis();

  while (millis() - startMs < 500) {
    while (client.available()) {
      char c = (char)client.read();
      if (c == '\r') continue;
      if (c == '\n') {
        if (line.length() == 0) return; // blank line = end of headers
        line = "";
      } else {
        line += c;
      }
    }
  }
}

void handleRequest(WiFiClient &client, const String &path) {
  if (path == "/") {
    sendHtml(client);
    return;
  }

  if (path == "/api/status") {
    sendJson(client, buildStatusJson());
    return;
  }

  if (path == "/api/start") {
    if (!runActive) {
      startRun();
    }
    sendJson(client, buildStatusJson());
    return;
  }

  if (path == "/api/reset") {
    resetRun();
    sendJson(client, buildStatusJson());
    return;
  }

  sendText(client, "Not Found", 404);
}

String buildStatusJson() {
  unsigned long nowUs = micros();
  unsigned long remainingMs = 0;

  if (runActive) {
    long diffUs = (long)(runEndUs - nowUs);
    if (diffUs > 0) {
      remainingMs = (unsigned long)(diffUs / 1000UL);
    }
  }

  // Round up countdown seconds for user-friendly display
  unsigned long countdownSec = (remainingMs + 999UL) / 1000UL;

  String json = "{";
  json += "\"voltage\":" + String(latestVoltage, 4);
  json += ",\"running\":" + String(runActive ? "true" : "false");
  json += ",\"complete\":" + String(runComplete ? "true" : "false");
  json += ",\"remaining_ms\":" + String(remainingMs);
  json += ",\"countdown_s\":" + String(countdownSec);
  json += ",\"joules\":" + String(joulesAccum, 6);
  json += ",\"samples\":" + String(runSamples);
  json += "}";
  return json;
}

void sendJson(WiFiClient &client, const String &json) {
  client.println(F("HTTP/1.1 200 OK"));
  client.println(F("Content-Type: application/json"));
  client.println(F("Cache-Control: no-store"));
  client.println(F("Connection: close"));
  client.println();
  client.print(json);
}

void sendText(WiFiClient &client, const String &text, int code, const char* type) {
  client.print(F("HTTP/1.1 "));
  client.print(code);
  if (code == 200) client.println(F(" OK"));
  else if (code == 400) client.println(F(" Bad Request"));
  else if (code == 404) client.println(F(" Not Found"));
  else if (code == 405) client.println(F(" Method Not Allowed"));
  else client.println();

  client.print(F("Content-Type: "));
  client.println(type);
  client.println(F("Connection: close"));
  client.println();
  client.print(text);
}

void sendHtml(WiFiClient &client) {
  client.println(F("HTTP/1.1 200 OK"));
  client.println(F("Content-Type: text/html; charset=utf-8"));
  client.println(F("Cache-Control: no-store"));
  client.println(F("Connection: close"));
  client.println();

  client.print(R"HTML(
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>KidWind Joule Meter</title>
  <style>
    body { font-family: Arial, sans-serif; margin: 16px; background: #f7f7f7; color: #222; }
    .card { background: white; border-radius: 12px; padding: 16px; box-shadow: 0 2px 8px rgba(0,0,0,0.08); max-width: 820px; margin: 0 auto; }
    h1 { margin-top: 0; font-size: 1.4rem; }
    .row { display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 12px; }
    .stat { flex: 1; min-width: 180px; background: #fafafa; border: 1px solid #eee; border-radius: 10px; padding: 10px; }
    .label { font-size: 0.85rem; color: #666; }
    .value { font-size: 1.5rem; font-weight: bold; }
    .buttons { display: flex; gap: 10px; margin: 12px 0; }
    button { font-size: 1rem; padding: 10px 16px; border: none; border-radius: 10px; cursor: pointer; }
    #startBtn { background: #1f8f4f; color: white; }
    #resetBtn { background: #d64545; color: white; }
    button:disabled { opacity: 0.5; cursor: not-allowed; }
    canvas { width: 100%; height: 260px; background: #fff; border: 1px solid #ddd; border-radius: 10px; }
    .small { font-size: 0.9rem; color: #555; margin-top: 8px; }
    .status { font-weight: bold; }
  </style>
</head>
<body>
  <div class="card">
    <h1>KidWind Joule Meter (Uno R4 WiFi AP Mode)</h1>

    <div class="row">
      <div class="stat">
        <div class="label">Live Voltage (A0 / scaled)</div>
        <div class="value" id="voltage">0.000 V</div>
      </div>
      <div class="stat">
        <div class="label">Countdown</div>
        <div class="value" id="countdown">30 s</div>
      </div>
      <div class="stat">
        <div class="label">Joules (30Ω load)</div>
        <div class="value" id="joules">0.000000 J</div>
      </div>
    </div>

    <div class="buttons">
      <button id="startBtn">Start</button>
      <button id="resetBtn">Reset</button>
    </div>

    <canvas id="graph" width="760" height="260"></canvas>

    <div class="small">
      Status: <span class="status" id="statusText">Idle</span><br>
      Samples in current/last run: <span id="samples">0</span>
    </div>
  </div>

  <script>
    const voltageEl = document.getElementById('voltage');
    const countdownEl = document.getElementById('countdown');
    const joulesEl = document.getElementById('joules');
    const statusTextEl = document.getElementById('statusText');
    const samplesEl = document.getElementById('samples');
    const startBtn = document.getElementById('startBtn');
    const resetBtn = document.getElementById('resetBtn');

    const canvas = document.getElementById('graph');
    const ctx = canvas.getContext('2d');

    let points = [];
    const maxPoints = 240;
    let maxGraphVoltage = 5.0; // auto-expands as data increases

    function pushVoltage(v) {
      points.push(v);
      if (points.length > maxPoints) points.shift();
      if (v > maxGraphVoltage * 0.95) {
        maxGraphVoltage = Math.ceil((v + 0.5) * 2) / 2;
      }
      drawGraph();
    }

    function clearGraph() {
      points = [];
      maxGraphVoltage = 5.0;
      drawGraph();
    }

    function drawGraph() {
      const w = canvas.width;
      const h = canvas.height;

      ctx.clearRect(0, 0, w, h);

      // Background
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, w, h);

      // Grid
      ctx.strokeStyle = '#e6e6e6';
      ctx.lineWidth = 1;
      const gridLines = 5;
      for (let i = 0; i <= gridLines; i++) {
        const y = (h - 20) * i / gridLines + 10;
        ctx.beginPath();
        ctx.moveTo(40, y);
        ctx.lineTo(w - 10, y);
        ctx.stroke();
      }
      for (let i = 0; i <= 6; i++) {
        const x = 40 + (w - 50) * i / 6;
        ctx.beginPath();
        ctx.moveTo(x, 10);
        ctx.lineTo(x, h - 10);
        ctx.stroke();
      }

      // Y-axis labels
      ctx.fillStyle = '#555';
      ctx.font = '12px Arial';
      for (let i = 0; i <= gridLines; i++) {
        const y = (h - 20) * i / gridLines + 10;
        const v = (maxGraphVoltage * (1 - i / gridLines)).toFixed(1);
        ctx.fillText(v + 'V', 4, y + 4);
      }

      // Plot line
      if (points.length > 1) {
        ctx.strokeStyle = '#1976d2';
        ctx.lineWidth = 2;
        ctx.beginPath();

        for (let i = 0; i < points.length; i++) {
          const x = 40 + (w - 50) * (i / (maxPoints - 1));
          const v = Math.max(0, Math.min(points[i], maxGraphVoltage));
          const y = 10 + (h - 20) * (1 - (v / maxGraphVoltage));

          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.stroke();
      }

      // Border
      ctx.strokeStyle = '#cccccc';
      ctx.lineWidth = 1;
      ctx.strokeRect(40, 10, w - 50, h - 20);
    }

    async function api(path) {
      const res = await fetch(path, { cache: 'no-store' });
      return res.json();
    }

    function updateUI(data) {
      voltageEl.textContent = `${Number(data.voltage).toFixed(4)} V`;
      countdownEl.textContent = `${Math.max(0, data.countdown_s)} s`;
      joulesEl.textContent = `${Number(data.joules).toFixed(6)} J`;
      samplesEl.textContent = data.samples ?? 0;

      if (data.running) {
        statusTextEl.textContent = 'Collecting data...';
        startBtn.disabled = true;
      } else if (data.complete) {
        statusTextEl.textContent = 'Run complete';
        startBtn.disabled = false;
      } else {
        statusTextEl.textContent = 'Idle';
        startBtn.disabled = false;
      }

      pushVoltage(Number(data.voltage || 0));
    }

    async function poll() {
      try {
        const data = await api('/api/status');
        updateUI(data);
      } catch (e) {
        statusTextEl.textContent = 'Connection error';
      }
    }

    startBtn.addEventListener('click', async () => {
      try {
        const data = await api('/api/start');
        updateUI(data);
      } catch (e) {
        statusTextEl.textContent = 'Start failed';
      }
    });

    resetBtn.addEventListener('click', async () => {
      try {
        const data = await api('/api/reset');
        clearGraph();
        updateUI(data);
      } catch (e) {
        statusTextEl.textContent = 'Reset failed';
      }
    });

    drawGraph();
    poll();
    setInterval(poll, 200); // 5 Hz UI updates
  </script>
</body>
</html>
)HTML");
}