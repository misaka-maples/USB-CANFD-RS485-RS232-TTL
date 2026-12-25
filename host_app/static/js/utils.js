/* Shared formatting, escaping, filtering, and export helpers */
window.Utils = (() => {
  const VALID_FD_LENS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64];

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtTs(epochSec, mode = "abs", baseSec = 0, prevSec = null) {
    if (mode === "rel") {
      return `${(epochSec - baseSec).toFixed(4)}s`;
    }
    if (mode === "delta") {
      if (prevSec == null) return "0.00ms";
      return `${((epochSec - prevSec) * 1000).toFixed(2)}ms`;
    }
    const d = new Date(epochSec * 1000);
    const pad = (n, w = 2) => String(n).padStart(w, "0");
    return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}.${pad(d.getMilliseconds(), 3)}`;
  }

  function fmtBytes(n) {
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KiB`;
    return `${(n / 1024 / 1024).toFixed(2)} MiB`;
  }

  function fmtBitrate(bps) {
    if (!bps) return "—";
    if (bps >= 1_000_000) return `${(bps / 1_000_000).toFixed(bps % 1_000_000 === 0 ? 0 : 2)}M`;
    if (bps >= 1_000) return `${(bps / 1_000).toFixed(bps % 1_000 === 0 ? 0 : 1)}k`;
    return `${bps}`;
  }

  function countHexBytes(str) {
    const clean = String(str || "")
      .replace(/[,;_]/g, " ")
      .replace(/0[xX]/g, "")
      .trim();
    if (!clean) return { count: 0, error: "" };
    const tokens = clean.split(/\s+/);
    let total = 0;
    for (const tok of tokens) {
      if (!/^[0-9a-fA-F]+$/.test(tok)) return { count: 0, error: `非法字符: ${tok}` };
      if (tok.length <= 2) total += 1;
      else if (tok.length % 2 === 0) total += tok.length / 2;
      else return { count: 0, error: `长度需为偶数: ${tok}` };
    }
    return { count: total, error: "" };
  }

  function nextFdLen(n) {
    for (const v of VALID_FD_LENS) if (n <= v) return v;
    return -1;
  }

  function parseIdFilter(expr) {
    const s = String(expr || "").trim();
    if (!s) return null;
    const ranges = [];
    for (const part of s.split(/[\s,;]+/)) {
      if (!part) continue;
      if (part.includes("-")) {
        const [a, b] = part.split("-");
        const lo = parseInt(a.replace(/^0x/i, ""), 16);
        const hi = parseInt(b.replace(/^0x/i, ""), 16);
        if (!Number.isNaN(lo) && !Number.isNaN(hi)) ranges.push([Math.min(lo, hi), Math.max(lo, hi)]);
      } else {
        const v = parseInt(part.replace(/^0x/i, ""), 16);
        if (!Number.isNaN(v)) ranges.push([v, v]);
      }
    }
    return ranges.length ? ranges : null;
  }

  function matchIdFilter(canId, ranges) {
    if (!ranges) return true;
    for (const [lo, hi] of ranges) {
      if (canId >= lo && canId <= hi) return true;
    }
    return false;
  }

  function downloadText(filename, content, mime = "text/plain;charset=utf-8") {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function copyText(text) {
    if (navigator.clipboard?.writeText) {
      return navigator.clipboard.writeText(text).then(() => true).catch(() => false);
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (_) {}
    ta.remove();
    return Promise.resolve(ok);
  }

  function toast(message, kind = "info", duration = 3200) {
    const box = document.getElementById("toast-container");
    if (!box) return;
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = message;
    box.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transition = "opacity 0.2s";
      setTimeout(() => el.remove(), 220);
    }, duration);
  }

  function openModal(html) {
    const bg = document.getElementById("modal-backdrop");
    const box = document.getElementById("modal-box");
    box.innerHTML = html;
    bg.classList.remove("hidden");
    bg.onclick = (e) => {
      if (e.target === bg) closeModal();
    };
  }

  function closeModal() {
    document.getElementById("modal-backdrop").classList.add("hidden");
  }

  return {
    VALID_FD_LENS,
    esc,
    fmtTs,
    fmtBytes,
    fmtBitrate,
    countHexBytes,
    nextFdLen,
    parseIdFilter,
    matchIdFilter,
    downloadText,
    copyText,
    toast,
    openModal,
    closeModal,
  };
})();
