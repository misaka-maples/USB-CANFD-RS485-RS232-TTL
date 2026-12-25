/* Dual-port 3-in-1 Serial Assistant (3.3V TTL / Isolated RS232 / Isolated RS485) */
window.SerialView = (() => {
  const { esc, fmtTs, fmtBytes, toast, downloadText } = window.Utils;

  const MODE_META = {
    ttl: {
      label: "3.3V TTL (非隔离)",
      pins: "CN7.8 (TTL_RX ↔ 对端TX) · CN7.9 (TTL_TX ↔ 对端RX) · CN7.10 (GND)",
      note: "TXS0102 固定 3.3V，严禁直连 5V / 1.8V，严禁短接 AGND 与 GND。",
      warnMaxBaud: 2000000,
    },
    rs232: {
      label: "隔离 RS232",
      pins: "CN7.5 (232_RX ↔ DB9 TX) · CN7.6 (232_TX ↔ DB9 RX) · CN7.7 (AGND)",
      note: "SP3232EN-L 规格保证 120 kbps（典型 235 kbps），高速通信请确认对端兼容。",
      warnMaxBaud: 230400,
    },
    rs485: {
      label: "隔离 RS485",
      pins: "CN7.3 (485A / +) · CN7.4 (485B / -) · CN7.7 (AGND)",
      note: "板载 Q7 自动方向收发，无需控制 RTS/DTR；SW4.2 拨左(朝USB)接入 120Ω 终端。",
      warnMaxBaud: 2000000,
    },
  };

  const BAUDS = [1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600, 1500000, 2000000];

  const state = {
    mounted: false,
    split: true,
    presets: [],
    panes: {}, // port -> { chunks, viewMode, showTs, autoScroll, paused, ifaceMode, txMode, ending, checksum, periodMs, txText, periodicRunning, dtr, rts, prefs }
  };

  function ensurePane(port, defaultMode = "rs485") {
    if (!state.panes[port]) {
      state.panes[port] = {
        chunks: [],
        viewMode: "mixed",  // hex | text | mixed
        showTs: true,
        autoScroll: true,
        paused: false,
        ifaceMode: defaultMode,
        baudrate: 115200,
        bytesize: 8,
        parity: "N",
        stopbits: "1",
        txMode: "hex",
        ending: "none",
        checksum: "none",
        periodMs: 500,
        txText: "01 03 00 00 00 02",
        periodicRunning: false,
        dtr: false,
        rts: false,
      };
    }
    return state.panes[port];
  }

  function getPorts() {
    const boards = window.AppState?.topology?.boards || [];
    const list = [];
    for (const b of boards) {
      if (b.serial) list.push({ port: b.serial.port, label: `${b.display_name} (${b.serial.name})`, slot: b.slot });
    }
    for (const s of (window.AppState?.topology?.other_serial || [])) {
      list.push({ port: s.port, label: s.name, slot: "OTHER" });
    }
    return list;
  }

  function setPresets(presets) {
    state.presets = Array.isArray(presets) ? JSON.parse(JSON.stringify(presets)) : [];
    if (state.mounted) render();
  }

  function mount() {
    if (state.mounted) return;
    state.mounted = true;
    render();
  }

  function render() {
    const root = document.getElementById("view-serial");
    if (!root) return;
    const ports = getPorts();
    if (!ports.length) {
      root.innerHTML = `<div class="card muted" style="text-align:center;padding:30px;">未检测到 CH340 串口设备（请检查 USB 连接或是否被 brltty 占用）</div>`;
      return;
    }

    const visiblePorts = state.split ? ports.slice(0, 2) : ports.slice(0, 1);
    const states = window.AppState?.serialStates || {};

    root.innerHTML = `
      <div class="card row-between">
        <div class="row">
          <span class="card-title">三合一串口助手（RS485 / RS232 / 3.3V TTL）</span>
          <span class="pill pill-warn">单板三路互斥 · 同一时刻只接一路</span>
        </div>
        <div class="row">
          ${ports.length >= 2 ? `<button class="btn btn-sm ${state.split ? "btn-active" : ""}" id="ser-toggle-split">${state.split ? "双栏并排" : "切换双栏"}</button>` : ""}
          <button class="btn btn-sm" id="ser-preset-mgr">管理快捷指令</button>
        </div>
      </div>

      <div class="serial-grid ${visiblePorts.length === 1 ? "single" : ""}">
        ${visiblePorts.map((item) => renderPaneHtml(item, states[item.port])).join("")}
      </div>
    `;

    const splitBtn = document.getElementById("ser-toggle-split");
    if (splitBtn) splitBtn.onclick = () => { state.split = !state.split; render(); };
    document.getElementById("ser-preset-mgr").onclick = openPresetModal;

    visiblePorts.forEach((item) => bindPane(item.port, states[item.port]));
  }

  function renderPaneHtml(item, srvState) {
    const p = ensurePane(item.port);
    const isOpen = Boolean(srvState && srvState.open);
    const slotCls = item.slot === "A" ? "slot-a" : (item.slot === "B" ? "slot-b" : "");
    const pillCls = item.slot === "A" ? "pill-a" : (item.slot === "B" ? "pill-b" : "pill-muted");
    const m = MODE_META[p.ifaceMode] || MODE_META.ttl;
    const baudWarn = p.baudrate > m.warnMaxBaud;
    const idPrefix = item.port.replace(/[^a-zA-Z0-9]/g, "_");

    return `
      <div class="card serial-pane ${slotCls}" data-port="${esc(item.port)}" id="serpane-${idPrefix}">
        <div class="row-between">
          <div class="row">
            <span class="pill ${pillCls}">${esc(item.label)}</span>
            <span class="pill ${isOpen ? "pill-ok" : "pill-muted"}"><span class="dot"></span>${isOpen ? "已打开" : "未打开"}</span>
            <span class="mono small muted" id="serstat-${idPrefix}">RX ${fmtBytes(srvState?.rx_bytes || 0)} · TX ${fmtBytes(srvState?.tx_bytes || 0)}</span>
          </div>
          <div class="row">
            <button class="btn btn-xs ${isOpen ? "btn-err" : "btn-ok"}" data-act="toggle">${isOpen ? "关闭串口" : "打开串口"}</button>
          </div>
        </div>

        <div class="row" style="gap:6px;">
          <select data-f="ifaceMode" title="选择当前实际接线的物理接口模式">
            <option value="rs485" ${p.ifaceMode === "rs485" ? "selected" : ""}>隔离 RS485</option>
            <option value="rs232" ${p.ifaceMode === "rs232" ? "selected" : ""}>隔离 RS232</option>
            <option value="ttl" ${p.ifaceMode === "ttl" ? "selected" : ""}>3.3V TTL</option>
          </select>
          <select data-f="baudrate" ${isOpen ? "disabled" : ""} class="mono">
            ${BAUDS.map((b) => `<option value="${b}" ${b === p.baudrate ? "selected" : ""}>${b}</option>`).join("")}
          </select>
          <select data-f="bytesize" ${isOpen ? "disabled" : ""}>
            ${[8, 7, 6, 5].map((b) => `<option value="${b}" ${b === p.bytesize ? "selected" : ""}>${b}</option>`).join("")}
          </select>
          <select data-f="parity" ${isOpen ? "disabled" : ""}>
            ${["N", "E", "O", "M", "S"].map((x) => `<option value="${x}" ${x === p.parity ? "selected" : ""}>${x}</option>`).join("")}
          </select>
          <select data-f="stopbits" ${isOpen ? "disabled" : ""}>
            ${["1", "1.5", "2"].map((x) => `<option value="${x}" ${x === p.stopbits ? "selected" : ""}>${x}</option>`).join("")}
          </select>
          <div class="spacer"></div>
          <label class="check small"><input type="checkbox" data-line="dtr" ${srvState?.dtr ? "checked" : ""} ${!isOpen ? "disabled" : ""} />DTR</label>
          <label class="check small"><input type="checkbox" data-line="rts" ${srvState?.rts ? "checked" : ""} ${!isOpen ? "disabled" : ""} />RTS</label>
        </div>

        <div class="banner ${baudWarn ? "banner-warn" : "banner-info"}" style="padding:5px 8px;font-size:11px;">
          <span><strong>${esc(m.pins)}</strong> — ${esc(m.note)}${baudWarn ? " ⚠ 当前波特率超出 RS232 推荐上限！" : ""}</span>
        </div>

        <div class="row" style="gap:6px;">
          <select data-f="viewMode">
            <option value="mixed" ${p.viewMode === "mixed" ? "selected" : ""}>HEX + ASCII</option>
            <option value="hex" ${p.viewMode === "hex" ? "selected" : ""}>仅 HEX</option>
            <option value="text" ${p.viewMode === "text" ? "selected" : ""}>UTF-8 文本</option>
          </select>
          <label class="check small"><input type="checkbox" data-f="showTs" ${p.showTs ? "checked" : ""} />时间戳</label>
          <label class="check small"><input type="checkbox" data-f="autoScroll" ${p.autoScroll ? "checked" : ""} />自动滚动</label>
          <div class="spacer"></div>
          <button class="btn btn-xs ${p.paused ? "btn-warn" : ""}" data-act="pause">${p.paused ? "继续" : "暂停"}</button>
          <button class="btn btn-xs" data-act="export">导出</button>
          <button class="btn btn-xs" data-act="clear">清空</button>
        </div>

        <div class="serial-log" id="serlog-${idPrefix}">${buildLogHtml(p)}</div>

        <div class="row" style="gap:6px;">
          ${state.presets.slice(0, 6).map((pr, i) => `
            <button class="btn btn-xs" data-preset="${i}" title="${esc(pr.data)}">${esc(pr.name)}</button>
          `).join("")}
        </div>

        <div style="display:flex;flex-direction:column;gap:6px;">
          <textarea data-f="txText" rows="2" class="mono" placeholder="输入十六进制字节 (例: 01 03 00 00 00 02) 或文本...">${esc(p.txText)}</textarea>
          <div class="row" style="gap:6px;">
            <select data-f="txMode">
              <option value="hex" ${p.txMode === "hex" ? "selected" : ""}>HEX</option>
              <option value="text" ${p.txMode === "text" ? "selected" : ""}>文本</option>
            </select>
            <select data-f="ending">
              <option value="none" ${p.ending === "none" ? "selected" : ""}>无行尾</option>
              <option value="crlf" ${p.ending === "crlf" ? "selected" : ""}>\\r\\n</option>
              <option value="lf" ${p.ending === "lf" ? "selected" : ""}>\\n</option>
              <option value="cr" ${p.ending === "cr" ? "selected" : ""}>\\r</option>
            </select>
            <select data-f="checksum" title="自动追加校验码">
              <option value="none" ${p.checksum === "none" ? "selected" : ""}>无校验</option>
              <option value="modbus_crc16" ${p.checksum === "modbus_crc16" ? "selected" : ""}>+Modbus CRC16</option>
              <option value="crc16_ccitt" ${p.checksum === "crc16_ccitt" ? "selected" : ""}>+CRC16-CCITT</option>
              <option value="sum8" ${p.checksum === "sum8" ? "selected" : ""}>+SUM8</option>
              <option value="xor8" ${p.checksum === "xor8" ? "selected" : ""}>+XOR8</option>
            </select>
            <input type="number" data-f="periodMs" value="${p.periodMs}" min="20" class="mono" style="width:68px;" title="周期发送间隔 (ms)" />
            <div class="spacer"></div>
            <button class="btn btn-sm ${p.periodicRunning ? "btn-warn" : "btn-ok"}" data-act="periodic" ${!isOpen ? "disabled" : ""}>${p.periodicRunning ? "停周期" : "周期发送"}</button>
            <button class="btn btn-sm btn-primary" data-act="send" ${!isOpen ? "disabled" : ""}>发送</button>
          </div>
        </div>
      </div>
    `;
  }

  function buildLogHtml(p) {
    if (!p.chunks.length) {
      return `<div class="muted small" style="padding:12px;text-align:center;">暂无收发数据</div>`;
    }
    return p.chunks.slice(-300).map((c) => {
      const cls = c.dir === "TX" ? "tx" : "rx";
      const ts = p.showTs ? `<span class="ser-meta">[${fmtTs(c.ts)}]</span>` : "";
      let body = "";
      if (p.viewMode === "hex") body = esc(c.hex);
      else if (p.viewMode === "text") body = esc(c.text);
      else body = `${esc(c.hex)}  <span class="dim">| ${esc(c.ascii)}</span>`;
      return `<div class="ser-entry ${cls}">${ts}<span class="ser-dir">${c.dir}</span><span class="dim">(${c.len}B)</span><span class="ser-data">${body}</span></div>`;
    }).join("");
  }

  function bindPane(port, srvState) {
    const idPrefix = port.replace(/[^a-zA-Z0-9]/g, "_");
    const paneEl = document.getElementById(`serpane-${idPrefix}`);
    if (!paneEl) return;
    const p = ensurePane(port);

    paneEl.querySelectorAll("[data-f]").forEach((el) => {
      const f = el.dataset.f;
      const update = () => {
        if (el.type === "checkbox") p[f] = el.checked;
        else if (el.type === "number") p[f] = Number(el.value) || 0;
        else p[f] = el.value;
        if (["ifaceMode", "baudrate"].includes(f)) render();
        else if (["viewMode", "showTs"].includes(f)) refreshLog(port);
      };
      if (el.type === "checkbox" || el.tagName === "SELECT") el.onchange = update;
      else el.oninput = () => {
        p[f] = el.type === "number" ? (Number(el.value) || 0) : el.value;
      };
    });

    paneEl.querySelectorAll("[data-line]").forEach((el) => {
      el.onchange = async () => {
        const line = el.dataset.line;
        try {
          await window.Api.post("/api/serial/lines", { port, [line]: el.checked });
        } catch (e) {
          toast(e.message, "err");
        }
      };
    });

    paneEl.querySelector('[data-act="toggle"]').onclick = async () => {
      const isOpen = Boolean(srvState && srvState.open);
      try {
        if (isOpen) {
          await window.Api.post("/api/serial/close", { port });
          p.periodicRunning = false;
          toast(`已关闭 ${port}`, "info");
        } else {
          await window.Api.post("/api/serial/open", {
            port,
            baudrate: Number(p.baudrate) || 115200,
            bytesize: Number(p.bytesize) || 8,
            parity: p.parity,
            stopbits: p.stopbits,
            iface_mode: p.ifaceMode,
          });
          toast(`已打开 ${port} (${p.baudrate} ${p.bytesize}${p.parity}${p.stopbits})`, "ok");
        }
        await window.AppRefresh();
        render();
      } catch (e) {
        toast(e.message, "err");
      }
    };

    paneEl.querySelector('[data-act="pause"]').onclick = () => {
      p.paused = !p.paused;
      render();
    };
    paneEl.querySelector('[data-act="clear"]').onclick = async () => {
      p.chunks = [];
      await window.Api.post("/api/serial/clear", { port });
      refreshLog(port);
    };
    paneEl.querySelector('[data-act="export"]').onclick = () => {
      const lines = p.chunks.map((c) => `[${fmtTs(c.ts)}] ${c.dir} (${c.len}B): ${c.hex} | ${c.ascii}`).join("\n");
      downloadText(`serial_${port.replace(/\W+/g, "_")}.txt`, lines + "\n");
    };
    paneEl.querySelector('[data-act="send"]').onclick = async () => {
      try {
        await window.Api.post("/api/serial/send", {
          port,
          data: p.txText,
          mode: p.txMode,
          ending: p.ending,
          checksum: p.checksum,
        });
      } catch (e) {
        toast(`发送失败: ${e.message}`, "err");
      }
    };
    paneEl.querySelector('[data-act="periodic"]').onclick = async () => {
      try {
        if (p.periodicRunning) {
          await window.Api.post("/api/serial/periodic/stop", { port });
          p.periodicRunning = false;
        } else {
          await window.Api.post("/api/serial/periodic/start", {
            port,
            data: p.txText,
            mode: p.txMode,
            ending: p.ending,
            checksum: p.checksum,
            period_ms: Math.max(20, Number(p.periodMs) || 500),
          });
          p.periodicRunning = true;
        }
        render();
      } catch (e) {
        toast(e.message, "err");
      }
    };

    paneEl.querySelectorAll("[data-preset]").forEach((btn) => {
      btn.onclick = () => {
        const pr = state.presets[Number(btn.dataset.preset)];
        if (!pr) return;
        p.txText = pr.data;
        p.txMode = pr.mode || "hex";
        p.ending = pr.ending || "none";
        p.checksum = pr.checksum || "none";
        render();
      };
    });

    const logEl = document.getElementById(`serlog-${idPrefix}`);
    if (logEl && p.autoScroll) logEl.scrollTop = logEl.scrollHeight;
  }

  function refreshLog(port) {
    const idPrefix = port.replace(/[^a-zA-Z0-9]/g, "_");
    const el = document.getElementById(`serlog-${idPrefix}`);
    const p = state.panes[port];
    if (!el || !p) return;
    el.innerHTML = buildLogHtml(p);
    if (p.autoScroll) el.scrollTop = el.scrollHeight;
  }

  function ingestChunks(chunks) {
    const touched = new Set();
    for (const c of chunks) {
      const p = ensurePane(c.port);
      p.chunks.push(c);
      if (p.chunks.length > 2000) p.chunks.splice(0, p.chunks.length - 2000);
      if (!p.paused) touched.add(c.port);
    }
    if (state.mounted) {
      for (const port of touched) refreshLog(port);
    }
  }

  function updateStats() {
    if (!state.mounted) return;
    const states = window.AppState?.serialStates || {};
    for (const [port, s] of Object.entries(states)) {
      const idPrefix = port.replace(/[^a-zA-Z0-9]/g, "_");
      const el = document.getElementById(`serstat-${idPrefix}`);
      if (el) {
        el.textContent = `RX ${fmtBytes(s.rx_bytes || 0)} (${s.rx_bps || 0}B/s) · TX ${fmtBytes(s.tx_bytes || 0)}`;
      }
    }
  }

  function openPresetModal() {
    const { openModal, closeModal } = window.Utils;
    const listHtml = () => state.presets.map((pr, i) => `
      <div class="row" style="margin-bottom:6px;gap:6px;" data-pi="${i}">
        <input type="text" value="${esc(pr.name)}" data-pf="name" style="width:120px;" />
        <select data-pf="mode">
          <option value="hex" ${pr.mode === "hex" ? "selected" : ""}>HEX</option>
          <option value="text" ${pr.mode === "text" ? "selected" : ""}>文本</option>
        </select>
        <input type="text" value="${esc(pr.data)}" data-pf="data" class="mono" style="flex:1;" />
        <select data-pf="checksum">
          <option value="none" ${pr.checksum === "none" ? "selected" : ""}>无校验</option>
          <option value="modbus_crc16" ${pr.checksum === "modbus_crc16" ? "selected" : ""}>Modbus CRC16</option>
          <option value="crc16_ccitt" ${pr.checksum === "crc16_ccitt" ? "selected" : ""}>CRC16-CCITT</option>
          <option value="sum8" ${pr.checksum === "sum8" ? "selected" : ""}>SUM8</option>
          <option value="xor8" ${pr.checksum === "xor8" ? "selected" : ""}>XOR8</option>
        </select>
        <button class="btn btn-xs btn-err" data-pdel="${i}">✕</button>
      </div>
    `).join("");

    openModal(`
      <div class="row-between" style="margin-bottom:10px;">
        <div class="card-title">管理串口快捷指令</div>
        <button class="btn btn-xs" onclick="window.Utils.closeModal()">✕</button>
      </div>
      <div id="preset-list">${listHtml()}</div>
      <div class="row-between" style="margin-top:12px;">
        <button class="btn btn-sm" id="preset-add">+ 新增指令</button>
        <div class="row">
          <button class="btn btn-sm" onclick="window.Utils.closeModal()">取消</button>
          <button class="btn btn-sm btn-primary" id="preset-save">保存</button>
        </div>
      </div>
    `);

    const wire = () => {
      document.querySelectorAll("#preset-list [data-pi]").forEach((row) => {
        const i = Number(row.dataset.pi);
        row.querySelectorAll("[data-pf]").forEach((el) => {
          el.oninput = el.onchange = () => { state.presets[i][el.dataset.pf] = el.value; };
        });
        row.querySelector("[data-pdel]").onclick = () => {
          state.presets.splice(i, 1);
          document.getElementById("preset-list").innerHTML = listHtml();
          wire();
        };
      });
    };
    wire();
    document.getElementById("preset-add").onclick = () => {
      state.presets.push({ id: `sp-${Date.now()}`, name: "新指令", mode: "hex", data: "01 03 00 00 00 02", ending: "none", checksum: "none" });
      document.getElementById("preset-list").innerHTML = listHtml();
      wire();
    };
    document.getElementById("preset-save").onclick = async () => {
      try {
        await window.Api.put("/api/config/serial-presets", { presets: state.presets });
        toast("快捷指令已保存", "ok");
        closeModal();
        render();
      } catch (e) {
        toast(e.message, "err");
      }
    };
  }

  return {
    mount,
    render,
    setPresets,
    ingestChunks,
    updateStats,
    onPeriodic: (m) => {
      if (m && state.panes[m.port]) {
        state.panes[m.port].periodicRunning = Boolean(m.running);
        if (state.mounted) render();
      }
    },
  };
})();
