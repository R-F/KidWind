const token = window.RECONNECT_TOKEN;
const statusEl = document.getElementById("reconnect-status");
let pollTimer = null;

function setStatus(text, kind = "good") {
  if (!statusEl) return;
  statusEl.textContent = text;
  statusEl.className = `alert ${kind}`;
}

async function pollReconnect() {
  if (!token) return;
  try {
    const res = await fetch(`/api/reconnect/${encodeURIComponent(token)}`);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setStatus(data.detail || "Reconnect request not found.", "error");
      clearInterval(pollTimer);
      return;
    }
    if (data.status === "approved" && data.student_url) {
      setStatus(data.message || "Approved. Reconnecting now.", "good");
      window.location.href = data.student_url;
      return;
    }
    if (data.status === "denied" || data.status === "expired") {
      setStatus(data.message || "Reconnect request closed.", "error");
      clearInterval(pollTimer);
      return;
    }
    setStatus(data.message || "Waiting for host approval.", "good");
  } catch (_) {
    setStatus("Connection interrupted. Still trying to check approval status.", "error");
  }
}

pollReconnect();
pollTimer = setInterval(pollReconnect, 1500);
