/* CAN-FD Monitor, ID Overwrite Table, Sparkline, Multi-slot TX & Config Modal */
window.CanView = (() => {
  const { esc, fmtTs, fmtBitrate, countHexBytes, nextFdLen, parseIdFilter, matchIdFilter, toast, openModal, closeModal, copyText } = window.Utils;

  const state = {
    mounted: false,
    frames: [],            // ring buffer
    maxFrames: 5000,
    overwriteMap: new Map(), // key: `${iface}:${is_ext?1:0}:${id_hex}` -> { frame, count, prevTs, periodMs, diffSet }
    mode: "stream",        // stream | overwrite
    tsMode: "abs",         // abs | rel | delta
    paused: false,
    autoScroll: true,
    filterIface: "all",
    filterDir: "all",
    filterType: "all",
    filterId: "",
    filterPayload: "",
    baseTs: null,
    lastTsByKey: new Map(),
    fpsHistory: new Array(60).fill(0),
    dirty: false,
    slots: [],
    periodicMap: {},       // task_id -> meta
    pendingRender: false,
  };

  function getRoot() { return document.getElementById("view-can"); }

  function ifaceSlotClass(iface) {
    const boards = window.AppState?.topology?.boards || [];
    const b = boards.find((x) => x.can && x.can.iface === iface);
    if (b?.slot === "A") return "pill-a";
    if (b?.slot === "B") return "pill-b";
    return "pill-muted";
  }

  function mount() {
    if (state.mounted) return;
    state.mounted = true;
    const root = getRoot();
    root.innerHTML = `
      <div class="card can-toolbar" id="can-toolbar">
        <div class="row" id="can-iface-bar"></div>
        <div class="spacer"></div>
        <div class="row">
          <div class="sparkline-box" title="总帧率趋势 (fps)"><canvas id="can-spark" width="190" height="30"></canvas></div>
          <span class="pill pill-muted mono" id="can-stat-fps">0 fps</span>
          <span class="pill pill-ok mono" id="can-stat-rx">RX 0</span>
          <span class="pill pill-tx mono" id="can-stat-tx">TX 0</span>
          <span class="pill pill-err mono" id="can-stat-err">ERR 0</span>
        </div>
      </div>

      <div class="can-body">
        <div class="card can-monitor-card">
          <div class="row" style="margin-bottom:8px;">
            <select id="can-mode" title="显示模式">
              <option value="stream">滚动流水</option>
              <option value="overwrite">ID 合并覆写 (变化高亮)</option>
            </select>
            <select id="can-ts-mode" title="时间格式">
              <option value="abs">绝对时间</option>
              <option value="rel">相对时间</option>
              <option value="delta">帧间隔 Δt</option>
            </select>
            <select id="can-filter-iface" title="筛选通道"><option value="all">全部通道</option></select>
            <select id="can-filter-dir" title="筛选方向">
              <option value="all">全部方向</option>
              <option value="RX">仅 RX</option>
              <option value="TX">仅 TX</option>
              <option value="ERR">仅 ERR</option>
            </select>
            <select id="can-filter-type" title="筛选帧型">
              <option value="all">全部帧型</option>
              <option value="fd">仅 CAN-FD</option>
              <option value="std">仅 CAN 2.0 标准</option>
              <option value="ext">仅扩展帧</option>
            </select>
            <input type="text" id="can-filter-id" placeholder="ID 筛选 例: 100-1FF, 321" style="width:180px;" class="mono" />
            <input type="text" id="can-filter-data" placeholder="数据Hex子串" style="width:120px;" class="mono" />
            <div class="spacer"></div>
            <button class="btn btn-sm" id="can-btn-pause">暂停显示</button>
            <button class="btn btn-sm" id="can-btn-clear">清空</button>
            <select id="can-export-sel" title="导出日志">
              <option value="">导出...</option>
              <option value="csv">CSV (.csv)</option>
              <option value="json">JSON (.json)</option>
              <option value="log">candump (.log)</option>
            </select>
          </div>

          <div class="table-wrap" id="can-table-wrap">
            <table class="data-table">
              <thead>
                <tr id="can-thead-row"></tr>
              </thead>
              <tbody id="can-tbody"></tbody>
            </table>
          </div>
          <div class="row-between small muted" style="margin-top:6px;">
            <span id="can-table-info" class="mono">缓存 0 帧 · 最多 5000 帧</span>
            <label class="check"><input type="checkbox" id="can-autoscroll" checked /> 自动滚动到底部</label>
          </div>
        </div>

        <div class="card can-tx-card">
          <div class="row-between" style="margin-bottom:8px;">
            <div class="card-title">多槽位发送队列（支持经典 CAN 2.0 / CAN-FD + BRS / 周期发送）</div>
            <div class="row">
              <button class="btn btn-sm" id="can-add-slot">+ 新增槽位</button>
              <button class="btn btn-sm" id="can-save-slots">保存配置</button>
              <button class="btn btn-sm btn-err" id="can-stop-all">停止全部周期</button>
            </div>
          </div>
          <div class="table-wrap" style="max-height:190px;">
            <table class="data-table">
              <thead>
                <tr>
                  <th>备注</th>
                  <th>通道</th>
                  <th>ID (Hex)</th>
                  <th>标志</th>
                  <th>数据 (Hex，空格分隔)</th>
                  <th>字节</th>
                  <th>周期(ms)</th>
                  <th>次数(0无限)</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody id="can-tx-tbody"></tbody>
            </table>
          </div>
        </div>
      </div>
    `;

    // Bind controls
    document.getElementById("can-mode").onchange = (e) => { state.mode = e.target.value; renderTable(); };
    document.getElementById("can-ts-mode").onchange = (e) => { state.tsMode = e.target.value; renderTable(); };
    document.getElementById("can-filter-iface").onchange = (e) => { state.filterIface = e.target.value; renderTable(); };
    document.getElementById("can-filter-dir").onchange = (e) => { state.filterDir = e.target.value; renderTable(); };
    document.getElementById("can-filter-type").onchange = (e) => { state.filterType = e.target.value; renderTable(); };
    document.getElementById("can-filter-id").oninput = (e) => { state.filterId = e.target.value; renderTable(); };
    document.getElementById("can-filter-data").oninput = (e) => { state.filterPayload = e.target.value.trim().toUpperCase(); renderTable(); };
    document.getElementById("can-autoscroll").onchange = (e) => { state.autoScroll = e.target.checked; };
    document.getElementById("can-btn-pause").onclick = () => {
      state.paused = !state.paused;
      const b = document.getElementById("can-btn-pause");
      b.textContent = state.paused ? "继续显示" : "暂停显示";
      b.classList.toggle("btn-warn", state.paused);
      if (!state.paused) renderTable();
    };
    document.getElementById("can-btn-clear").onclick = async () => {
      state.frames = [];
      state.overwriteMap.clear();
      state.lastTsByKey.clear();
      state.baseTs = null;
      await window.Api.post("/api/can/clear");
      renderTable();
      updateStatsBar();
    };
    document.getElementById("can-export-sel").onchange = (e) => {
      const fmt = e.target.value;
      if (!fmt) return;
      const q = state.filterIface !== "all" ? `&iface=${encodeURIComponent(state.filterIface)}` : "";
      window.open(`/api/can/export?fmt=${fmt}${q}`, "_blank");
      e.target.value = "";
    };
    document.getElementById("can-add-slot").onclick = () => {
      const firstIf = window.AppState?.topology?.can_interfaces?.[0]?.iface || "can0";
      state.slots.push({
        id: `slot-${Date.now()}`,
        name: `帧 ${state.slots.length + 1}`,
        iface: firstIf,
        can_id: "123",
        is_ext: false,
        is_rtr: false,
        is_fd: false,
        brs: false,
        esi: false,
        data: "01 02 03 04",
        period_ms: 500,
        count: 0,
      });
      renderTxSlots();
    };
    document.getElementById("can-save-slots").onclick = saveSlots;
    document.getElementById("can-stop-all").onclick = async () => {
      await window.Api.post("/api/can/periodic/stop");
      toast("已停止全部周期发送", "ok");
    };

    renderIfaceControls();
    renderTxSlots();
    renderTable();
    drawSparkline();
  }

  function setSlots(slots) {
    state.slots = Array.isArray(slots) ? JSON.parse(JSON.stringify(slots)) : [];
    if (state.mounted) renderTxSlots();
  }

  async function saveSlots() {
    try {
      await window.Api.put("/api/config/can-slots", { slots: state.slots });
      toast("发送槽位已保存", "ok");
    } catch (e) {
      toast(`保存失败: ${e.message}`, "err");
    }
  }

  function renderIfaceControls() {
    if (!state.mounted) return;
    const bar = document.getElementById("can-iface-bar");
    const filterSel = document.getElementById("can-filter-iface");
    const ifaces = window.AppState?.topology?.can_interfaces || [];
    const openSet = new Set(window.AppState?.canOpen || []);

    const prevFilter = filterSel.value || "all";
    filterSel.innerHTML = `<option value="all">全部通道</option>` +
      ifaces.map((c) => `<option value="${esc(c.iface)}">${esc(c.iface)}</option>`).join("");
    filterSel.value = ifaces.some((c) => c.iface === prevFilter) ? prevFilter : "all";
    state.filterIface = filterSel.value;

    if (!ifaces.length) {
      bar.innerHTML = `<span class="muted">未检测到 SocketCAN 接口</span>`;
      return;
    }

    bar.innerHTML = ifaces.map((c) => {
      const isOpen = openSet.has(c.iface);
      const pillCls = ifaceSlotClass(c.iface);
      const rateStr = c.fd_enabled
        ? `${fmtBitrate(c.bitrate)}/${fmtBitrate(c.dbitrate)} FD`
        : `${fmtBitrate(c.bitrate)} CAN2.0`;
      const stBadge = c.state === "BUS-OFF"
        ? `<span class="pill pill-err">BUS-OFF</span>`
        : c.state === "ERROR-PASSIVE"
          ? `<span class="pill pill-warn">PASSIVE</span>`
          : c.is_up ? `<span class="pill pill-ok">UP</span>` : `<span class="pill pill-muted">DOWN</span>`;
      const modeTags = [
        c.loopback ? "LB" : "",
        c.listen_only ? "LO" : "",
      ].filter(Boolean).join("/");
      return `
        <div class="row" style="gap:5px;padding:3px 8px;border:1px solid var(--border);border-radius:6px;background:var(--bg-elev);">
          <span class="pill ${pillCls} mono">${esc(c.iface)}</span>
          ${stBadge}
          <span class="mono small muted">${esc(rateStr)}${modeTags ? ` [${modeTags}]` : ""}</span>
          <span class="mono small dim" title="TX / RX 错误计数器">E:${c.tx_err}/${c.rx_err}</span>
          <button class="btn btn-xs ${isOpen ? "btn-err" : "btn-ok"}" data-can-toggle="${esc(c.iface)}">${isOpen ? "关闭监听" : "打开监听"}</button>
          <button class="btn btn-xs" data-can-cfg="${esc(c.iface)}">配置</button>
        </div>
      `;
    }).join("");

    bar.querySelectorAll("[data-can-toggle]").forEach((btn) => {
      btn.onclick = () => toggleChannel(btn.dataset.canToggle);
    });
    bar.querySelectorAll("[data-can-cfg]").forEach((btn) => {
      btn.onclick = () => openConfigModal(btn.dataset.canCfg);
    });
  }

  async function toggleChannel(iface) {
    const openSet = new Set(window.AppState?.canOpen || []);
    try {
      if (openSet.has(iface)) {
        await window.Api.post("/api/can/close", { iface });
        toast(`已关闭 ${iface}`, "info");
      } else {
        await window.Api.post("/api/can/open", { iface });
        toast(`已打开 ${iface} 监听（只读安全，不主动发帧）`, "ok");
      }
      await window.AppRefresh();
    } catch (e) {
      toast(e.message, "err");
    }
  }

  function openConfigModal(iface) {
    const info = (window.AppState?.topology?.can_interfaces || []).find((c) => c.iface === iface);
    if (!info) return;
    const br = info.bitrate || 500000;
    const dbr = info.dbitrate || 2000000;
    const sp = info.sample_point || 0.800;
    const dsp = info.dsample_point || 0.750;
    openModal(`
      <div class="row-between" style="margin-bottom:12px;">
        <div class="card-title">配置 SocketCAN 接口 <span class="pill pill-tx mono">${esc(iface)}</span></div>
        <button class="btn btn-xs" onclick="window.Utils.closeModal()">✕</button>
      </div>
      <div class="grid-2" style="gap:10px;">
        <div class="field">
          <label>仲裁段波特率 (bps)</label>
          <select id="cfg-br-sel">
            ${[125000, 250000, 500000, 800000, 1000000].map((v) => `<option value="${v}" ${v === br ? "selected" : ""}>${v / 1000} kbps</option>`).join("")}
            <option value="custom" ${![125000, 250000, 500000, 800000, 1000000].includes(br) ? "selected" : ""}>自定义</option>
          </select>
          <input type="number" id="cfg-br" value="${br}" class="mono" />
        </div>
        <div class="field">
          <label>仲裁采样点 (0.50–0.95)</label>
          <input type="number" id="cfg-sp" value="${sp.toFixed(3)}" step="0.005" min="0.5" max="0.95" class="mono" />
        </div>
        <div class="field">
          <label>数据段波特率 (CAN-FD, v3.0 额定 ≤5M)</label>
          <select id="cfg-dbr-sel">
            ${[1000000, 2000000, 4000000, 5000000].map((v) => `<option value="${v}" ${v === dbr ? "selected" : ""}>${v / 1000000} Mbps</option>`).join("")}
            <option value="custom" ${![1000000, 2000000, 4000000, 5000000].includes(dbr) ? "selected" : ""}>自定义</option>
          </select>
          <input type="number" id="cfg-dbr" value="${dbr}" class="mono" />
        </div>
        <div class="field">
          <label>数据采样点 (0.50–0.95)</label>
          <input type="number" id="cfg-dsp" value="${dsp.toFixed(3)}" step="0.005" min="0.5" max="0.95" class="mono" />
        </div>
      </div>

      <div class="row" style="margin-top:12px;gap:14px;">
        <label class="check"><input type="checkbox" id="cfg-fd" ${info.fd_enabled ? "checked" : ""} /> 启用 CAN-FD</label>
        <label class="check"><input type="checkbox" id="cfg-lo" ${info.listen_only ? "checked" : ""} /> Listen-Only (只听)</label>
        <label class="check"><input type="checkbox" id="cfg-lb" ${info.loopback ? "checked" : ""} /> Loopback (回环)</label>
        <label class="check"><input type="checkbox" id="cfg-os" ${info.one_shot ? "checked" : ""} /> One-Shot</label>
      </div>

      <div id="cfg-lb-warn" class="banner banner-warn" style="margin-top:10px;display:${info.loopback && !info.listen_only ? "flex" : "none"};">
        ⚠ 仅开启 Loopback 而不开启 Listen-Only 会走外部回环并主动向 CANH/CANL 发帧，接入现场总线前请勿启用！
      </div>

      <div class="field" style="margin-top:10px;">
        <label>Bus-Off 自动恢复时间 restart-ms (0=手动)</label>
        <input type="number" id="cfg-restart" value="${info.restart_ms || 100}" min="0" max="60000" class="mono" style="width:140px;" />
      </div>

      <div class="field" style="margin-top:10px;">
        <label>对应命令预览（若非 root 将尝试 pkexec 弹窗提权，或可复制手动执行）</label>
        <div class="code-box" id="cfg-preview">生成中...</div>
      </div>

      <div id="cfg-result" style="margin-top:8px;"></div>

      <div class="row" style="margin-top:14px;justify-content:space-between;">
        <div class="row">
          <button class="btn btn-sm btn-warn" id="cfg-act-restart">重启网卡 (清 BUS-OFF)</button>
          <button class="btn btn-sm btn-err" id="cfg-act-down">拉下 DOWN</button>
          <button class="btn btn-sm" id="cfg-copy">复制命令</button>
        </div>
        <div class="row">
          <button class="btn btn-sm" onclick="window.Utils.closeModal()">取消</button>
          <button class="btn btn-sm btn-primary" id="cfg-apply">应用并拉起 UP</button>
        </div>
      </div>
    `);

    const readPayload = (action = "configure", dryRun = false) => ({
      iface,
      action,
      bitrate: Number(document.getElementById("cfg-br").value) || 500000,
      sample_point: Number(document.getElementById("cfg-sp").value) || 0.800,
      fd: document.getElementById("cfg-fd").checked,
      dbitrate: Number(document.getElementById("cfg-dbr").value) || 2000000,
      dsample_point: Number(document.getElementById("cfg-dsp").value) || 0.750,
      loopback: document.getElementById("cfg-lb").checked,
      listen_only: document.getElementById("cfg-lo").checked,
      one_shot: document.getElementById("cfg-os").checked,
      restart_ms: Number(document.getElementById("cfg-restart").value) || 0,
      dry_run: dryRun,
    });

    const updatePreview = async () => {
      const lb = document.getElementById("cfg-lb").checked;
      const lo = document.getElementById("cfg-lo").checked;
      document.getElementById("cfg-lb-warn").style.display = (lb && !lo) ? "flex" : "none";
      try {
        const res = await window.Api.post("/api/can/config", readPayload("configure", true));
        document.getElementById("cfg-preview").textContent = res.command_preview || "";
      } catch (e) {
        document.getElementById("cfg-preview").textContent = e.message;
      }
    };

    document.getElementById("cfg-br-sel").onchange = (e) => {
      if (e.target.value !== "custom") document.getElementById("cfg-br").value = e.target.value;
      updatePreview();
    };
    document.getElementById("cfg-dbr-sel").onchange = (e) => {
      if (e.target.value !== "custom") document.getElementById("cfg-dbr").value = e.target.value;
      updatePreview();
    };
    ["cfg-br", "cfg-sp", "cfg-dbr", "cfg-dsp", "cfg-fd", "cfg-lo", "cfg-lb", "cfg-os", "cfg-restart"].forEach((id) => {
      document.getElementById(id).oninput = updatePreview;
      document.getElementById(id).onchange = updatePreview;
    });
    document.getElementById("cfg-copy").onclick = async () => {
      const ok = await copyText(document.getElementById("cfg-preview").textContent);
      toast(ok ? "已复制 ip link 命令" : "复制失败", ok ? "ok" : "err");
    };

    const runAction = async (action) => {
      const box = document.getElementById("cfg-result");
      box.innerHTML = `<div class="banner banner-info">正在执行 ${action} ...（如弹出系统密码框请授权）</div>`;
      try {
        const res = await window.Api.post("/api/can/config", readPayload(action, false));
        if (res.ok) {
          box.innerHTML = `<div class="banner banner-ok">✓ 配置已生效 (${esc(res.mode)})</div>`;
          toast(`${iface} ${action} 成功`, "ok");
          await window.AppRefresh();
          setTimeout(closeModal, 600);
        } else {
          box.innerHTML = `<div class="banner banner-err">失败 (${esc(res.mode)}): ${esc(res.stderr || "权限不足")}</div>`;
          document.getElementById("cfg-preview").textContent = res.command_preview || "";
        }
      } catch (e) {
        box.innerHTML = `<div class="banner banner-err">${esc(e.message)}</div>`;
      }
    };

    document.getElementById("cfg-apply").onclick = () => runAction("configure");
    document.getElementById("cfg-act-restart").onclick = () => runAction("restart");
    document.getElementById("cfg-act-down").onclick = () => runAction("down");
    updatePreview();
  }

  function renderTxSlots() {
    if (!state.mounted) return;
    const tbody = document.getElementById("can-tx-tbody");
    const ifaces = (window.AppState?.topology?.can_interfaces || []).map((c) => c.iface);
    const opts = ifaces.length ? ifaces : ["can0", "can1"];

    tbody.innerHTML = state.slots.map((s, idx) => {
      const pMeta = state.periodicMap[s.id];
      const running = Boolean(pMeta && pMeta.running);
      const bc = countHexBytes(s.data);
      let lenText = `${bc.count} B`;
      let lenStyle = "";
      if (bc.error) { lenText = "错误"; lenStyle = "color:var(--err)"; }
      else if (s.is_fd) {
        if (bc.count > 64) { lenText = `${bc.count}>64!`; lenStyle = "color:var(--err)"; }
        else {
          const pad = nextFdLen(bc.count);
          if (pad !== bc.count) { lenText = `${bc.count}→${pad}B`; lenStyle = "color:var(--warn)"; }
        }
      } else if (bc.count > 8) {
        lenText = `${bc.count}>8!`; lenStyle = "color:var(--err)";
      }
      return `
        <tr data-idx="${idx}">
          <td><input type="text" value="${esc(s.name || "")}" data-f="name" style="width:110px;" /></td>
          <td>
            <select data-f="iface">
              ${opts.map((o) => `<option value="${esc(o)}" ${o === s.iface ? "selected" : ""}>${esc(o)}</option>`).join("")}
            </select>
          </td>
          <td><input type="text" value="${esc(s.can_id)}" data-f="can_id" class="mono" style="width:86px;" /></td>
          <td>
            <div class="row" style="gap:6px;flex-wrap:nowrap;">
              <label class="check" title="扩展帧 29-bit"><input type="checkbox" data-f="is_ext" ${s.is_ext ? "checked" : ""} />EXT</label>
              <label class="check" title="远程帧 RTR"><input type="checkbox" data-f="is_rtr" ${s.is_rtr ? "checked" : ""} />RTR</label>
              <label class="check" title="CAN-FD"><input type="checkbox" data-f="is_fd" ${s.is_fd ? "checked" : ""} />FD</label>
              <label class="check" title="比特率切换 BRS"><input type="checkbox" data-f="brs" ${s.brs ? "checked" : ""} />BRS</label>
            </div>
          </td>
          <td><input type="text" value="${esc(s.data)}" data-f="data" class="mono" style="width:100%;min-width:190px;" ${s.is_rtr ? "disabled" : ""} /></td>
          <td class="mono small" style="white-space:nowrap;${lenStyle}">${lenText}</td>
          <td><input type="number" value="${s.period_ms || 500}" min="5" data-f="period_ms" class="mono" style="width:68px;" /></td>
          <td><input type="number" value="${s.count || 0}" min="0" data-f="count" class="mono" style="width:58px;" /></td>
          <td style="white-space:nowrap;">
            <button class="btn btn-xs btn-primary" data-act="send">发送</button>
            <button class="btn btn-xs ${running ? "btn-warn" : "btn-ok"}" data-act="periodic">${running ? `停 (${pMeta.sent})` : "周期"}</button>
            <button class="btn btn-xs" data-act="dup" title="复制">⧉</button>
            <button class="btn btn-xs btn-err" data-act="del" title="删除">✕</button>
          </td>
        </tr>
      `;
    }).join("");

    tbody.querySelectorAll("tr").forEach((tr) => {
      const idx = Number(tr.dataset.idx);
      const slot = state.slots[idx];
      tr.querySelectorAll("[data-f]").forEach((el) => {
        const f = el.dataset.f;
        const handler = () => {
          if (el.type === "checkbox") slot[f] = el.checked;
          else if (el.type === "number") slot[f] = Number(el.value) || 0;
          else slot[f] = el.value;
          if (f === "is_fd" && slot.is_fd === false) slot.brs = false;
          if (f === "brs" && slot.brs) { slot.is_fd = true; slot.is_rtr = false; }
          if (f === "is_rtr" && slot.is_rtr) { slot.is_fd = false; slot.brs = false; }
          if (["is_fd", "brs", "is_rtr", "data"].includes(f)) renderTxSlots();
        };
        if (el.type === "checkbox" || el.tagName === "SELECT") el.onchange = handler;
        else el.oninput = () => {
          if (el.type === "number") slot[f] = Number(el.value) || 0;
          else slot[f] = el.value;
        };
      });
      tr.querySelector('[data-act="send"]').onclick = async () => {
        try {
          await window.Api.post("/api/can/send", {
            iface: slot.iface,
            can_id: slot.can_id,
            data: slot.data,
            is_ext: !!slot.is_ext,
            is_rtr: !!slot.is_rtr,
            is_fd: !!slot.is_fd,
            brs: !!slot.brs,
            esi: !!slot.esi,
            pad_fd: true,
          });
        } catch (e) {
          toast(`发送失败: ${e.message}`, "err");
        }
      };
      tr.querySelector('[data-act="periodic"]').onclick = async () => {
        const running = Boolean(state.periodicMap[slot.id]?.running);
        try {
          if (running) {
            await window.Api.post(`/api/can/periodic/stop?task_id=${encodeURIComponent(slot.id)}`);
          } else {
            await window.Api.post("/api/can/periodic/start", {
              task_id: slot.id,
              iface: slot.iface,
              can_id: slot.can_id,
              data: slot.data,
              period_ms: Math.max(5, Number(slot.period_ms) || 500),
              count: Math.max(0, Number(slot.count) || 0),
              is_ext: !!slot.is_ext,
              is_rtr: !!slot.is_rtr,
              is_fd: !!slot.is_fd,
              brs: !!slot.brs,
              esi: !!slot.esi,
            });
          }
        } catch (e) {
          toast(`周期发送失败: ${e.message}`, "err");
        }
      };
      tr.querySelector('[data-act="dup"]').onclick = () => {
        state.slots.splice(idx + 1, 0, { ...slot, id: `slot-${Date.now()}`, name: `${slot.name} 副本` });
        renderTxSlots();
      };
      tr.querySelector('[data-act="del"]').onclick = () => {
        if (state.periodicMap[slot.id]?.running) {
          window.Api.post(`/api/can/periodic/stop?task_id=${encodeURIComponent(slot.id)}`);
        }
        state.slots.splice(idx, 1);
        renderTxSlots();
      };
    });
  }

  function ingestFrames(frames) {
    for (const f of frames) {
      if (state.baseTs === null) state.baseTs = f.ts;
      state.frames.push(f);
      if (state.frames.length > state.maxFrames) {
        state.frames.splice(0, state.frames.length - state.maxFrames);
      }

      const key = `${f.iface}:${f.is_ext ? 1 : 0}:${f.id_hex}:${f.is_err ? "E" : f.dir}`;
      const prev = state.overwriteMap.get(key);
      if (prev) {
        const oldBytes = prev.frame.data_hex ? prev.frame.data_hex.split(" ") : [];
        const newBytes = f.data_hex ? f.data_hex.split(" ") : [];
        const diffSet = new Set();
        for (let i = 0; i < newBytes.length; i++) {
          if (oldBytes[i] !== newBytes[i]) diffSet.add(i);
        }
        prev.periodMs = (f.ts - prev.frame.ts) * 1000;
        prev.count += 1;
        prev.frame = f;
        prev.diffSet = diffSet;
      } else {
        state.overwriteMap.set(key, { frame: f, count: 1, periodMs: 0, diffSet: new Set() });
      }
    }
    if (!state.paused && state.mounted && !state.pendingRender) {
      state.pendingRender = true;
      requestAnimationFrame(() => {
        state.pendingRender = false;
        renderTable();
      });
    }
  }

  function matchesFilter(f, ranges) {
    if (state.filterIface !== "all" && f.iface !== state.filterIface) return false;
    if (state.filterDir !== "all" && f.dir !== state.filterDir) return false;
    if (state.filterType === "fd" && !f.is_fd) return false;
    if (state.filterType === "std" && (f.is_fd || f.is_ext || f.is_err)) return false;
    if (state.filterType === "ext" && !f.is_ext) return false;
    if (!f.is_err && ranges && !matchIdFilter(f.can_id, ranges)) return false;
    if (state.filterPayload && !f.data_hex.includes(state.filterPayload)) return false;
    return true;
  }

  function flagsBadges(f) {
    if (f.is_err) return `<span class="pill pill-err">ERR</span>`;
    const parts = [];
    parts.push(`<span class="pill pill-muted">${f.is_ext ? "EXT" : "STD"}</span>`);
    if (f.is_rtr) parts.push(`<span class="pill pill-warn">RTR</span>`);
    if (f.is_fd) parts.push(`<span class="pill pill-tx">FD</span>`);
    if (f.brs) parts.push(`<span class="pill pill-warn">BRS</span>`);
    if (f.esi) parts.push(`<span class="pill pill-err">ESI</span>`);
    return parts.join(" ");
  }

  function formatDataHtml(f, diffSet = null) {
    if (f.is_err) return `<span class="mono">${esc(f.error_text)}</span>`;
    if (f.is_rtr) return `<span class="muted small">(远程帧)</span>`;
    if (!f.data_hex) return `<span class="dim">—</span>`;
    const bytes = f.data_hex.split(" ");
    if (!diffSet || diffSet.size === 0) return esc(f.data_hex);
    return bytes.map((b, i) => diffSet.has(i) ? `<span class="byte-diff">${esc(b)}</span>` : esc(b)).join(" ");
  }

  function renderTable() {
    if (!state.mounted) return;
    const thead = document.getElementById("can-thead-row");
    const tbody = document.getElementById("can-tbody");
    const wrap = document.getElementById("can-table-wrap");
    const info = document.getElementById("can-table-info");
    const ranges = parseIdFilter(state.filterId);

    if (state.mode === "overwrite") {
      thead.innerHTML = `<th>通道</th><th>方向</th><th>ID (Hex)</th><th>类型</th><th>Len/DLC</th><th>数据 (Hex · 橙色为变化字节)</th><th>ASCII</th><th>周期(ms)</th><th>次数</th>`;
      const rows = Array.from(state.overwriteMap.values())
        .filter((item) => matchesFilter(item.frame, ranges))
        .sort((a, b) => a.frame.iface.localeCompare(b.frame.iface) || a.frame.can_id - b.frame.can_id);
      tbody.innerHTML = rows.length ? rows.map((item) => {
        const f = item.frame;
        const rowCls = f.is_err ? "row-err" : (f.dir === "TX" ? "row-tx" : "");
        const dirCls = f.dir === "RX" ? "pill-ok" : (f.dir === "TX" ? "pill-tx" : "pill-err");
        return `
          <tr class="${rowCls}">
            <td><span class="pill ${ifaceSlotClass(f.iface)} mono">${esc(f.iface)}</span></td>
            <td><span class="pill ${dirCls}">${esc(f.dir)}</span></td>
            <td class="mono" style="font-weight:700;">0x${esc(f.id_hex)}</td>
            <td style="white-space:nowrap;">${flagsBadges(f)}</td>
            <td class="mono">${f.len}/${f.dlc}</td>
            <td class="mono" style="word-break:break-word;">${formatDataHtml(f, item.diffSet)}</td>
            <td class="mono dim small">${esc(f.ascii)}</td>
            <td class="mono">${item.periodMs > 0 ? item.periodMs.toFixed(1) : "—"}</td>
            <td class="mono">${item.count}</td>
          </tr>
        `;
      }).join("") : `<tr><td colspan="9" class="muted" style="text-align:center;padding:24px;">暂无匹配帧 — 点击上方通道“打开监听”开始接收</td></tr>`;
      info.textContent = `覆写视图 · ${rows.length} 个 ID · 缓存 ${state.frames.length} 帧`;
      return;
    }

    thead.innerHTML = `<th>#</th><th>时间</th><th>通道</th><th>方向</th><th>ID (Hex)</th><th>类型</th><th>Len</th><th>数据 (Hex)</th><th>ASCII</th>`;
    const filtered = state.frames.filter((f) => matchesFilter(f, ranges));
    const display = filtered.slice(-400);
    let prev = null;
    tbody.innerHTML = display.length ? display.map((f) => {
      const tsStr = fmtTs(f.ts, state.tsMode, state.baseTs || f.ts, prev);
      prev = f.ts;
      const rowCls = f.is_err ? "row-err" : (f.dir === "TX" ? "row-tx" : "");
      const dirCls = f.dir === "RX" ? "pill-ok" : (f.dir === "TX" ? "pill-tx" : "pill-err");
      return `
        <tr class="${rowCls}">
          <td class="mono dim">${f.seq}</td>
          <td class="mono small muted" style="white-space:nowrap;">${esc(tsStr)}</td>
          <td><span class="pill ${ifaceSlotClass(f.iface)} mono">${esc(f.iface)}</span></td>
          <td><span class="pill ${dirCls}">${esc(f.dir)}</span></td>
          <td class="mono" style="font-weight:700;">0x${esc(f.id_hex)}</td>
          <td style="white-space:nowrap;">${flagsBadges(f)}</td>
          <td class="mono">${f.len}</td>
          <td class="mono" style="word-break:break-word;">${formatDataHtml(f)}</td>
          <td class="mono dim small">${esc(f.ascii)}</td>
        </tr>
      `;
    }).join("") : `<tr><td colspan="9" class="muted" style="text-align:center;padding:24px;">暂无报文 — 请先打开 can0 / can1 监听或通过发送槽位发帧</td></tr>`;

    info.textContent = `显示最新 ${display.length} / 匹配 ${filtered.length} / 缓存 ${state.frames.length} 帧`;
    if (state.autoScroll) {
      wrap.scrollTop = wrap.scrollHeight;
    }
  }

  function updateStatsBar() {
    if (!state.mounted) return;
    const stats = window.AppState?.canStats || {};
    let rx = 0, tx = 0, err = 0, fps = 0;
    for (const s of Object.values(stats)) {
      rx += s.rx_count || 0;
      tx += s.tx_count || 0;
      err += s.err_count || 0;
      fps += s.fps || 0;
    }
    state.fpsHistory.push(fps);
    if (state.fpsHistory.length > 60) state.fpsHistory.shift();
    document.getElementById("can-stat-fps").textContent = `${fps.toFixed(0)} fps`;
    document.getElementById("can-stat-rx").textContent = `RX ${rx}`;
    document.getElementById("can-stat-tx").textContent = `TX ${tx}`;
    document.getElementById("can-stat-err").textContent = `ERR ${err}`;
    drawSparkline();
  }

  function drawSparkline() {
    const canvas = document.getElementById("can-spark");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    const maxVal = Math.max(10, ...state.fpsHistory);
    ctx.beginPath();
    state.fpsHistory.forEach((v, i) => {
      const x = (i / (state.fpsHistory.length - 1)) * w;
      const y = h - 2 - (v / maxVal) * (h - 6);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = "#22d3ee";
    ctx.lineWidth = 1.6;
    ctx.stroke();
    ctx.lineTo(w, h);
    ctx.lineTo(0, h);
    ctx.closePath();
    ctx.fillStyle = "rgba(34, 211, 238, 0.14)";
    ctx.fill();
  }

  function updatePeriodic(meta) {
    if (!meta || !meta.task_id) return;
    if (meta.running) state.periodicMap[meta.task_id] = meta;
    else {
      delete state.periodicMap[meta.task_id];
      if (meta.error) toast(`周期任务出错: ${meta.error}`, "err");
    }
    renderTxSlots();
  }

  function syncPeriodicList(list) {
    state.periodicMap = {};
    for (const m of list || []) state.periodicMap[m.task_id] = m;
    if (state.mounted) renderTxSlots();
  }

  function onTopologyChange() {
    if (!state.mounted) return;
    renderIfaceControls();
    updateStatsBar();
  }

  return {
    mount,
    setSlots,
    ingestFrames,
    onTopologyChange,
    updatePeriodic,
    syncPeriodicList,
    openConfigModal,
  };
})();
