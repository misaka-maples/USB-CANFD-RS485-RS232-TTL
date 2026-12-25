/* REST + WebSocket client with auto-reconnect */
window.Api = (() => {
  const listeners = new Set();
  let ws = null;
  let retryTimer = null;
  let pingTimer = null;

  async function req(method, url, body = null) {
    const opts = { method, headers: {} };
    if (body !== null) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(url, opts);
    const ct = res.headers.get("content-type") || "";
    const data = ct.includes("application/json") ? await res.json() : await res.text();
    if (!res.ok) {
      const msg = (data && data.detail) || (typeof data === "string" ? data : `HTTP ${res.status}`);
      throw new Error(msg);
    }
    return data;
  }

  function emit(msg) {
    for (const fn of listeners) {
      try { fn(msg); } catch (e) { console.error("WS handler error", e); }
    }
  }

  function connectWs() {
    if (retryTimer) { clearTimeout(retryTimer); retryTimer = null; }
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const url = `${proto}://${location.host}/ws`;
    ws = new WebSocket(url);

    ws.onopen = () => {
      emit({ type: "_ws_state", connected: true });
      if (pingTimer) clearInterval(pingTimer);
      pingTimer = setInterval(() => {
        if (ws && ws.readyState === WebSocket.OPEN) ws.send("ping");
      }, 15000);
    };

    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type !== "pong") emit(msg);
      } catch (e) {
        console.error("Bad WS JSON", e);
      }
    };

    ws.onclose = () => {
      emit({ type: "_ws_state", connected: false });
      if (pingTimer) { clearInterval(pingTimer); pingTimer = null; }
      retryTimer = setTimeout(connectWs, 1500);
    };

    ws.onerror = () => {
      try { ws.close(); } catch (_) {}
    };
  }

  return {
    get: (url) => req("GET", url),
    post: (url, body = {}) => req("POST", url, body),
    put: (url, body = {}) => req("PUT", url, body),
    onMessage: (fn) => { listeners.add(fn); return () => listeners.delete(fn); },
    connectWs,
  };
})();
