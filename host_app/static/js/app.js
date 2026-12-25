/* Main application controller: navigation, theme, Overview, Diagnostics & Timing Calculator */
window.AppState = {
  topology: { boards: [], can_interfaces: [], serial_ports: [], dfu_devices: [] },
  canOpen: [],
  canStats: {},
  serialStates: {},
  diagnostics: null,
  activeTab: "overview",
  wsConnected: false,
};

(() => {
  const { esc, fmtBitrate, fmtBytes, toast, copyText } = window.Utils;

  function switchTab(tab) {
    window.AppState.activeTab = tab;
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${tab}`));
    if (tab === "can") window.CanView.mount();
    if (tab === "serial") window.SerialView.mount();
    if (tab === "test") window.TestView.mount();
    if (tab === "tools") loadDiagnostics();
  }

  function applyTheme(theme) {
    const t = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", t);
    localStorage.setItem("canable_theme", t);
  }

  function renderTopbarBoards() {
    const box = document.getElementById("topbar-boards");
    const boards = window.AppState.topology.boards || [];
    if (!boards.length) {
      box.innerHTML = `<span class="pill pill-err">未检测到 v3.0 板卡</span>`;
      return;
    }
    box.innerHTML = boards.map((b) => {
      const slotCls = b.slot === "A" ? "slot-a" : (b.slot === "B" ? "slot-b" : "");
      const canUp = b.can?.is_up;
      return `
        <div class="board-chip ${slotCls}" title="Hub ${esc(b.hub_path)} · SN ${esc(b.usb_serial)}">
          <span class="dot" style="width:7px;height:7px;border-radius:50%;background:${canUp ? "var(--ok)" : "var(--text-dim)"};"></span>
          <span class="chip-name">${esc(b.display_name)}</span>
          <span class="chip-if">${esc(b.can?.iface || "—")} · ${esc(b.serial?.name || "—")}</span>
        </div>
      `;
    }).join("");
  }

  function renderOverview() {
    const root = document.getElementById("view-overview");
    const topo = window.AppState.topology;
    const boards = topo.boards || [];
    const openSet = new Set(window.AppState.canOpen || []);
    const serStates = window.AppState.serialStates || {};

    const alerts = [];
    if (topo.dfu_devices?.length) {
      alerts.push(`<div class="banner banner-err">⚠ 检测到 ${topo.dfu_devices.length} 台设备处于 STM32 ROM DFU (0483:df11) 模式！请刷写固件并关闭 PB8-BOOT0（nSWBOOT0=0, nBOOT0=1）。</div>`);
    }
    if (topo.ch340_by_id_collision) {
      alerts.push(`<div class="banner banner-info">ℹ 检测到多颗无唯一序列号的 CH340C（<code>/dev/serial/by-id/</code> 会互相覆盖）。本上位机已按 <strong>SL2.1A USB Hub 父节点拓扑</strong>（如 <code>1-1</code> / <code>1-4</code>）准确配对每块板的 <code>canX</code> 与 <code>/dev/ttyUSBx</code>。</div>`);
    }

    const boardCards = boards.length ? boards.map((b) => {
      const slotCls = b.slot === "A" ? "slot-a" : "slot-b";
      const pillCls = b.slot === "A" ? "pill-a" : "pill-b";
      const can = b.can;
      const ser = b.serial;
      const canIsOpen = can && openSet.has(can.iface);
      const serIsOpen = ser && serStates[ser.port]?.open;
      const statePill = can
        ? (can.state === "BUS-OFF" ? "pill-err" : can.state === "ERROR-PASSIVE" ? "pill-warn" : can.is_up ? "pill-ok" : "pill-muted")
        : "pill-muted";
      return `
        <div class="card board-card ${slotCls}">
          <div class="row-between">
            <div class="row">
              <span class="pill ${pillCls}">Hub ${esc(b.hub_path)}</span>
              <input type="text" class="mono" style="width:150px;font-weight:700;" value="${esc(b.alias)}" placeholder="${esc(b.default_name)}" data-alias-key="${esc(b.board_key)}" title="回车或失焦保存板卡别名" />
              ${b.complete_pair ? `<span class="pill pill-ok">配对完整</span>` : `<span class="pill pill-warn">缺少串口</span>`}
            </div>
            <span class="mono small dim">SN: ${esc(b.usb_serial)}</span>
          </div>
          <div class="small muted" style="margin-top:4px;">${esc(b.product)} · 固件 bcdDevice=${esc(b.bcd_device)} · ${esc(b.manufacturer)}</div>

          <div class="grid-2" style="margin-top:6px;gap:8px;">
            <div class="sub-block" style="margin-top:0;">
              <div class="row-between" style="margin-bottom:6px;">
                <span class="card-title mono">${esc(can?.iface || "—")} <span class="pill ${statePill}">${esc(can?.state || "离线")}</span></span>
                <span class="pill ${can?.is_up ? "pill-ok" : "pill-muted"}">${can?.is_up ? "UP" : "DOWN"}</span>
              </div>
              <div class="kv-grid">
                <div class="kv"><span class="k">驱动</span><span class="v">${esc(can?.driver || "—")}</span></div>
                <div class="kv"><span class="k">时钟</span><span class="v">${can?.clock_hz ? `${can.clock_hz / 1e6} MHz` : "—"}</span></div>
                <div class="kv"><span class="k">仲裁速率</span><span class="v">${fmtBitrate(can?.bitrate)} (${can?.sample_point ? (can.sample_point * 100).toFixed(1) : "—"}%)</span></div>
                <div class="kv"><span class="k">数据速率</span><span class="v">${can?.fd_enabled ? `${fmtBitrate(can?.dbitrate)} (${can?.dsample_point ? (can.dsample_point * 100).toFixed(1) : "—"}%)` : "FD 关闭"}</span></div>
                <div class="kv"><span class="k">错误计数</span><span class="v">TEC=${can?.tx_err ?? 0} REC=${can?.rx_err ?? 0}</span></div>
                <div class="kv"><span class="k">内核收发</span><span class="v">${can?.stats?.rx_packets ?? 0} / ${can?.stats?.tx_packets ?? 0}</span></div>
              </div>
              <div class="row" style="margin-top:8px;justify-content:flex-end;">
                <button class="btn btn-xs" data-ov-cfg="${esc(can?.iface || "")}">配置速率</button>
                <button class="btn btn-xs ${canIsOpen ? "btn-err" : "btn-primary"}" data-ov-can="${esc(can?.iface || "")}">${canIsOpen ? "进入监控" : "打开 CAN"}</button>
              </div>
            </div>

            <div class="sub-block" style="margin-top:0;">
              <div class="row-between" style="margin-bottom:6px;">
                <span class="card-title mono">${esc(ser?.port || "—")}</span>
                <span class="pill ${serIsOpen ? "pill-ok" : "pill-muted"}">${serIsOpen ? "已打开" : "空闲"}</span>
              </div>
              <div class="kv-grid">
                <div class="kv"><span class="k">芯片</span><span class="v">CH340C (1a86:7523)</span></div>
                <div class="kv"><span class="k">驱动</span><span class="v">${esc(ser?.driver || "—")}</span></div>
                <div class="kv"><span class="k">读写权限</span><span class="v">${ser?.readable && ser?.writable ? "OK (RW)" : "受限"}</span></div>
                <div class="kv"><span class="k">复用接口</span><span class="v">485 / 232 / 3.3V TTL</span></div>
                <div class="kv"><span class="k">USB 路径</span><span class="v">${esc(ser?.usb?.bus_path || "—")}</span></div>
                <div class="kv"><span class="k">by-path</span><span class="v" title="${esc(ser?.by_path || "")}">${ser?.by_path ? "唯一" : "—"}</span></div>
              </div>
              <div class="row" style="margin-top:8px;justify-content:flex-end;">
                <button class="btn btn-xs btn-primary" data-ov-ser="${esc(ser?.port || "")}">打开串口助手</button>
              </div>
            </div>
          </div>
        </div>
      `;
    }).join("") : `<div class="card muted" style="text-align:center;padding:30px;">未检测到 CANable v3.0 (1d50:606f) 板卡，请检查 Type-C 连线后点击右上角“刷新设备”。</div>`;

    const cn7 = [
      { n: 1, name: "CANL", dom: "隔离", cls: "iso" },
      { n: 2, name: "CANH", dom: "隔离", cls: "iso" },
      { n: 3, name: "485A", dom: "隔离", cls: "iso" },
      { n: 4, name: "485B", dom: "隔离", cls: "iso" },
      { n: 5, name: "232_RX", dom: "隔离 IN", cls: "iso" },
      { n: 6, name: "232_TX", dom: "隔离 OUT", cls: "iso" },
      { n: 7, name: "AGND", dom: "隔离地", cls: "iso" },
      { n: 8, name: "TTL_RX", dom: "3.3V IN", cls: "usb" },
      { n: 9, name: "TTL_TX", dom: "3.3V OUT", cls: "usb" },
      { n: 10, name: "GND", dom: "USB 地", cls: "usb" },
    ];

    root.innerHTML = `
      ${alerts.join("")}
      <div class="grid-4">
        <div class="stat-tile"><div class="stat-label">已配对 v3.0 板卡</div><div class="stat-val" style="color:var(--ok);">${boards.length} 块</div></div>
        <div class="stat-tile"><div class="stat-label">SL2.1A USB Hub</div><div class="stat-val">${topo.hub_count || 0} 个</div></div>
        <div class="stat-tile"><div class="stat-label">DFU 卡死检测 (0483:df11)</div><div class="stat-val" style="color:${topo.dfu_devices?.length ? "var(--err)" : "var(--ok)"};">${topo.dfu_devices?.length ? topo.dfu_devices.length : "0 (正常)"}</div></div>
        <div class="stat-tile"><div class="stat-label">快捷工作流</div><div style="margin-top:4px;" class="row"><button class="btn btn-xs btn-primary" id="ov-go-dual">双板对测</button><button class="btn btn-xs" id="ov-go-can">CAN-FD</button><button class="btn btn-xs" id="ov-go-ser">串口</button></div></div>
      </div>

      <div class="grid-2">${boardCards}</div>

      <div class="card">
        <div class="row-between" style="margin-bottom:8px;">
          <div class="card-title">CN7 10P 端子引脚速查（v3.0 Rev C）</div>
          <span class="small muted">顶面 2 位 <code>SW4</code>：USB 在左时，<strong>向左（朝 USB）为 ON</strong>（1=CAN 120Ω, 2=RS485 120Ω）</span>
        </div>
        <div class="cn7-strip">
          ${cn7.map((p) => `<div class="cn7-pin ${p.cls}"><div class="pnum">${p.n}</div><div class="pname">${p.name}</div><div class="pdom">${p.dom}</div></div>`).join("")}
        </div>
        <div class="banner banner-warn" style="margin-top:8px;padding:6px 10px;font-size:11.5px;">
          <span><strong>两条电气红线：</strong>① 严禁短接 <code>7 (AGND)</code> 与 <code>10 (GND)</code>（会破坏功能隔离）；② 同一块板的 RS485 / RS232 / 3.3V TTL 共用同一颗 CH340C，<strong>同一时刻只能接一路</strong>，其余两路保持悬空。</span>
        </div>
      </div>
    `;

    document.getElementById("ov-go-dual").onclick = () => switchTab("test");
    document.getElementById("ov-go-can").onclick = () => switchTab("can");
    document.getElementById("ov-go-ser").onclick = () => switchTab("serial");

    root.querySelectorAll("[data-alias-key]").forEach((inp) => {
      const save = async () => {
        try {
          await window.Api.post("/api/config/alias", { board_key: inp.dataset.aliasKey, alias: inp.value });
          await window.AppRefresh();
          toast("板卡别名已更新", "ok");
        } catch (e) { toast(e.message, "err"); }
      };
      inp.onchange = save;
    });
    root.querySelectorAll("[data-ov-can]").forEach((btn) => {
      btn.onclick = async () => {
        const iface = btn.dataset.ovCan;
        if (!iface) return;
        try {
          if (!openSet.has(iface)) await window.Api.post("/api/can/open", { iface });
          await window.AppRefresh();
          switchTab("can");
        } catch (e) { toast(e.message, "err"); }
      };
    });
    root.querySelectorAll("[data-ov-cfg]").forEach((btn) => {
      btn.onclick = () => {
        const iface = btn.dataset.ovCfg;
        if (!iface) return;
        switchTab("can");
        window.CanView.mount();
        window.CanView.openConfigModal(iface);
      };
    });
    root.querySelectorAll("[data-ov-ser]").forEach((btn) => {
      btn.onclick = () => switchTab("serial");
    });
  }

  async function loadDiagnostics() {
    const root = document.getElementById("view-tools");
    root.innerHTML = `<div class="card muted">正在读取系统与硬件诊断信息...</div>`;
    try {
      const d = await window.Api.get("/api/diagnostics");
      window.AppState.diagnostics = d;
      renderTools(d);
    } catch (e) {
      root.innerHTML = `<div class="card banner banner-err">诊断读取失败: ${esc(e.message)}</div>`;
    }
  }

  function renderTools(d) {
    const root = document.getElementById("view-tools");
    const ref = d.reference || {};
    const toolBadges = Object.entries(d.tools || {}).map(([k, v]) =>
      `<span class="pill ${v ? "pill-ok" : "pill-muted"} mono">${esc(k)}: ${v ? "OK" : "缺失"}</span>`
    ).join(" ");

    root.innerHTML = `
      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <div class="card-title">本机环境与权限审计（只读）</div>
            <button class="btn btn-xs" id="tools-refresh">重新检测</button>
          </div>
          <div class="kv-grid" style="grid-template-columns:1fr;">
            <div class="kv"><span class="k">udev 规则</span><span class="v">${d.udev_rule_present ? `✓ ${esc(d.udev_rule_path)}` : "✕ 未安装"}</span></div>
            <div class="kv"><span class="k">brltty 冲突检测</span><span class="v" style="color:${d.brltty?.installed ? "var(--warn)" : "var(--ok)"};">${d.brltty?.installed ? "⚠ 已安装 (可能劫持 CH340)" : "✓ 未安装"}</span></div>
            <div class="kv"><span class="k">dialout 串口组</span><span class="v">${d.in_dialout ? "✓ 已加入" : "⚠ 未加入"}</span></div>
            <div class="kv"><span class="k">当前权限</span><span class="v">${d.is_root ? "root" : `普通用户 (UID ${d.uid})`}</span></div>
            <div class="kv"><span class="k">libusb-1.0-0</span><span class="v">${esc(d.libusb_version || "未知")}</span></div>
            <div class="kv"><span class="k">/dev/serial/by-id 冲突</span><span class="v" style="color:${d.topology?.ch340_by_id_collision ? "var(--warn)" : "var(--ok)"};">${d.topology?.ch340_by_id_collision ? "存在（已改用 Hub 拓扑配对）" : "无"}</span></div>
          </div>
          <div class="row" style="margin-top:10px;gap:6px;">${toolBadges}</div>
        </div>

        <div class="card">
          <div class="card-header">
            <div class="card-title">CAN-FD 位定时计算器（gs_usb 160 MHz）</div>
          </div>
          <div class="grid-4" style="gap:6px;">
            <div class="field"><label>时钟 (MHz)</label><input type="number" id="tc-clk" value="160" class="mono" /></div>
            <div class="field"><label>波特率 (bps)</label><input type="number" id="tc-br" value="500000" class="mono" /></div>
            <div class="field"><label>目标采样点</label><input type="number" id="tc-sp" value="0.80" step="0.01" class="mono" /></div>
            <div class="field"><label>段类型</label><select id="tc-data"><option value="0">仲裁段</option><option value="1">数据段(FD)</option></select></div>
          </div>
          <div class="row" style="margin-top:8px;justify-content:flex-end;">
            <button class="btn btn-xs btn-primary" id="tc-calc">计算候选参数</button>
          </div>
          <div class="table-wrap" style="max-height:175px;margin-top:8px;">
            <table class="data-table">
              <thead><tr><th>BRP</th><th>TQ(ns)</th><th>总TQ</th><th>TSEG1/TSEG2/SJW</th><th>实际速率</th><th>误差</th><th>采样点</th></tr></thead>
              <tbody id="tc-tbody"></tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header"><div class="card-title">v3.0 (Rev C) 硬件规格与维护速查</div></div>
          <div class="small" style="display:flex;flex-direction:column;gap:6px;">
            <div><strong>主控：</strong>${esc(ref.mcu)}</div>
            <div><strong>时钟：</strong>${esc(ref.clock)}</div>
            <div><strong>引脚：</strong>${esc(ref.pins)}</div>
            <div><strong>隔离：</strong>${esc(ref.isolator)}</div>
            <div><strong>收发器：</strong>${esc(ref.transceivers)}</div>
            <div><strong>BOOT0 保护：</strong>${esc(ref.boot0_note)}</div>
            <div><strong>SW4 拨码：</strong>${esc(ref.sw4)}</div>
          </div>
        </div>

        <div class="card">
          <div class="card-header"><div class="card-title">固件维护命令速查（不会自动执行）</div></div>
          <div class="small muted" style="margin-bottom:6px;">重进 DFU 升级固件（免拆壳，执行后拔插 Type-C 静置 2 秒；多板连接时请仅保留待刷板）：</div>
          <div class="row" style="gap:6px;margin-bottom:8px;">
            <div class="code-box" style="flex:1;">sudo python3 -B firmware/tools/enter_dfu.py</div>
            <button class="btn btn-xs" data-copy="sudo python3 -B firmware/tools/enter_dfu.py">复制</button>
          </div>
          <div class="small muted" style="margin-bottom:6px;">一键烧录 Candlelight 固件并自动禁用 PB8-BOOT0：</div>
          <div class="row" style="gap:6px;margin-bottom:8px;">
            <div class="code-box" style="flex:1;">sudo bash firmware/tools/flash_revc.sh</div>
            <button class="btn btn-xs" data-copy="sudo bash firmware/tools/flash_revc.sh">复制</button>
          </div>
          <div class="small muted" style="margin-bottom:6px;">只读检查双板 USB 枚举与 Hub 配对：</div>
          <div class="row" style="gap:6px;">
            <div class="code-box" style="flex:1;">python3 -B firmware/tools/self_test.py --usb --iface can0 && python3 -B firmware/tools/self_test.py --usb --iface can1</div>
            <button class="btn btn-xs" data-copy="python3 -B firmware/tools/self_test.py --usb --iface can0 && python3 -B firmware/tools/self_test.py --usb --iface can1">复制</button>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header"><div class="card-title">CN7 完整接线说明表</div></div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>脚号</th><th>信号名</th><th>域</th><th>方向</th><th>对端接法</th></tr></thead>
            <tbody>
              ${(ref.cn7 || []).map((r) => `<tr><td class="mono">${r.pin}</td><td class="mono" style="font-weight:700;">${esc(r.name)}</td><td>${esc(r.domain)}</td><td>${esc(r.dir)}</td><td>${esc(r.peer)}</td></tr>`).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;

    document.getElementById("tools-refresh").onclick = loadDiagnostics;
    root.querySelectorAll("[data-copy]").forEach((btn) => {
      btn.onclick = async () => {
        const ok = await copyText(btn.dataset.copy);
        toast(ok ? "命令已复制" : "复制失败", ok ? "ok" : "err");
      };
    });

    const calc = async () => {
      const clk = Math.round((Number(document.getElementById("tc-clk").value) || 160) * 1e6);
      const br = Math.round(Number(document.getElementById("tc-br").value) || 500000);
      const sp = Number(document.getElementById("tc-sp").value) || 0.80;
      const isData = document.getElementById("tc-data").value === "1";
      try {
        const res = await window.Api.get(`/api/can/timing?clock_hz=${clk}&bitrate=${br}&sample_point=${sp}&is_data=${isData}`);
        document.getElementById("tc-tbody").innerHTML = (res.candidates || []).map((c) => `
          <tr class="mono">
            <td>${c.brp}</td>
            <td>${c.tq_ns}</td>
            <td>${c.total_tq}</td>
            <td>${c.tseg1} / ${c.tseg2} / ${c.sjw}</td>
            <td>${c.actual_bitrate}</td>
            <td style="color:${Math.abs(c.error_pct) < 0.01 ? "var(--ok)" : "var(--warn)"};">${c.error_pct}%</td>
            <td>${(c.sample_point * 100).toFixed(2)}%</td>
          </tr>
        `).join("") || `<tr><td colspan="7" class="muted">无匹配候选</td></tr>`;
      } catch (e) { toast(e.message, "err"); }
    };
    document.getElementById("tc-calc").onclick = calc;
    calc();
  }

  function applySnapshot(msg) {
    if (msg.topology) window.AppState.topology = msg.topology;
    if (msg.can_open) window.AppState.canOpen = msg.can_open;
    if (msg.can_stats) window.AppState.canStats = msg.can_stats;
    if (msg.serial_states) window.AppState.serialStates = msg.serial_states;
    if (msg.can_periodic) window.CanView.syncPeriodicList(msg.can_periodic);
    if (msg.dual_test) window.TestView.updateJob(msg.dual_test);

    renderTopbarBoards();
    if (window.AppState.activeTab === "overview") renderOverview();
    window.CanView.onTopologyChange();
    window.SerialView.updateStats();
  }

  window.AppRefresh = async () => {
    try {
      const snap = await window.Api.get("/api/devices");
      applySnapshot(snap);
      if (window.AppState.activeTab === "serial") window.SerialView.render();
      if (window.AppState.activeTab === "test") window.TestView.onTopologyChange();
    } catch (e) {
      toast(`刷新设备失败: ${e.message}`, "err");
    }
  };

  async function init() {
    const savedTheme = localStorage.getItem("canable_theme");
    if (savedTheme) applyTheme(savedTheme);

    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.onclick = () => switchTab(btn.dataset.tab);
    });
    document.getElementById("btn-refresh").onclick = () => window.AppRefresh();
    document.getElementById("btn-theme").onclick = async () => {
      const cur = document.documentElement.getAttribute("data-theme") || "dark";
      const next = cur === "dark" ? "light" : "dark";
      applyTheme(next);
      try { await window.Api.post("/api/config/ui", { theme: next }); } catch (_) {}
    };

    window.Api.onMessage((msg) => {
      switch (msg.type) {
        case "_ws_state": {
          window.AppState.wsConnected = msg.connected;
          const pill = document.getElementById("ws-pill");
          pill.className = msg.connected ? "pill pill-ok" : "pill pill-err";
          pill.innerHTML = `<span class="dot"></span>${msg.connected ? "实时已连接" : "重连中..."}`;
          break;
        }
        case "hello":
        case "telemetry":
          applySnapshot(msg);
          break;
        case "can_frames":
          window.CanView.ingestFrames(msg.frames || []);
          break;
        case "can_periodic":
          window.CanView.updatePeriodic(msg);
          break;
        case "can_status":
          toast(msg.message, "warn");
          break;
        case "serial_chunks":
          window.SerialView.ingestChunks(msg.chunks || []);
          break;
        case "serial_periodic":
          window.SerialView.onPeriodic(msg);
          break;
        case "serial_error":
          toast(`串口 ${msg.port} 错误: ${msg.message}`, "err");
          window.AppRefresh();
          break;
        case "dual_test":
          window.TestView.updateJob(msg.state);
          break;
        default:
          break;
      }
    });

    try {
      const cfg = await window.Api.get("/api/config");
      if (!savedTheme && cfg.ui?.theme) applyTheme(cfg.ui.theme);
      window.CanView.setSlots(cfg.can_tx_slots || []);
      window.SerialView.setPresets(cfg.serial_presets || []);
    } catch (_) {}

    await window.AppRefresh();
    window.Api.connectWs();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
