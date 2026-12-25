/* Dual-Board Automated Cross-Test Workbench (CAN-FD & UART) */
window.TestView = (() => {
  const { esc, toast, downloadText } = window.Utils;

  const state = {
    mounted: false,
    job: { running: false, progress: 0, message: "就绪", cases: [], latencies_ms: [], summary: null, error: "" },
  };

  function mount() {
    if (state.mounted) return;
    state.mounted = true;
    renderStatic();
    renderStatus();
  }

  function renderStatic() {
    const root = document.getElementById("view-test");
    const cans = window.AppState?.topology?.can_interfaces || [];
    const sers = window.AppState?.topology?.serial_ports || [];
    const c0 = cans[0]?.iface || "can0";
    const c1 = cans[1]?.iface || c0;
    const s0 = sers[0]?.port || "/dev/ttyUSB0";
    const s1 = sers[1]?.port || s0;

    root.innerHTML = `
      <div class="banner banner-warn">
        <span>⚠ <strong>主动发帧安全提示：</strong>本页面会向所选 CAN / 串口总线主动发送测试帧。请确认当前为<strong>双板对连</strong>或<strong>单板离线回环</strong>，切勿在未知现场总线上直接运行！</span>
      </div>

      <div class="grid-2">
        <!-- CAN-FD Dual Test -->
        <div class="card">
          <div class="card-header">
            <div class="card-title">CAN-FD 双板对测（过滤本地回显，仅认对端真实物理接收）</div>
            <span class="pill pill-a">MSG_DONTROUTE 校验</span>
          </div>
          <div class="small muted" style="margin-bottom:10px;">
            接线：两板 <code>CN7.2 (CANH)↔CANH</code>、<code>CN7.1 (CANL)↔CANL</code>、<code>CN7.7 (AGND)↔AGND</code>；两端 <code>SW4.1</code> 拨向左(朝 USB)启用 120Ω 终端。
          </div>
          <div class="grid-2" style="gap:8px;">
            <div class="field">
              <label>板卡 A 接口</label>
              <select id="t-can-a" class="mono">${(cans.length ? cans.map((c) => c.iface) : ["can0", "can1"]).map((n) => `<option value="${esc(n)}" ${n === c0 ? "selected" : ""}>${esc(n)}</option>`).join("")}</select>
            </div>
            <div class="field">
              <label>板卡 B 接口</label>
              <select id="t-can-b" class="mono">${(cans.length ? cans.map((c) => c.iface) : ["can0", "can1"]).map((n) => `<option value="${esc(n)}" ${n === c1 ? "selected" : ""}>${esc(n)}</option>`).join("")}</select>
            </div>
            <div class="field">
              <label>每组长度测试轮次</label>
              <input type="number" id="t-can-rounds" value="5" min="1" max="500" class="mono" />
            </div>
            <div class="field">
              <label>帧间隔 (ms)</label>
              <input type="number" id="t-can-delay" value="2" min="0" max="200" class="mono" />
            </div>
          </div>
          <div class="row" style="margin-top:10px;gap:12px;">
            <label class="check"><input type="checkbox" id="t-s-std" checked /> CAN 2.0 标准 (0–8B)</label>
            <label class="check"><input type="checkbox" id="t-s-ext" checked /> CAN 2.0 扩展 (29-bit)</label>
            <label class="check"><input type="checkbox" id="t-s-fd" checked /> CAN-FD+BRS (全 DLC 0–64B)</label>
            <label class="check"><input type="checkbox" id="t-s-stress" /> 64B 压力帧</label>
            <label class="check"><input type="checkbox" id="t-can-bi" checked /> 双向 A↔B</label>
          </div>
          <div class="row" style="margin-top:12px;justify-content:flex-end;">
            <button class="btn btn-sm btn-err" id="t-can-stop">停止</button>
            <button class="btn btn-sm btn-primary" id="t-can-start">开始 CAN-FD 对测</button>
          </div>
        </div>

        <!-- UART Dual Test -->
        <div class="card">
          <div class="card-header">
            <div class="card-title">三合一串口双板 / 回环对测（CRC32 帧校验）</div>
            <span class="pill pill-b">A↔B 交叉校验</span>
          </div>
          <div class="small muted" style="margin-bottom:10px;">
            RS485：<code>3↔3 (A)</code>、<code>4↔4 (B)</code>、<code>7↔7 (AGND)</code> · RS232：<code>5↔6</code> 交叉、<code>7↔7</code> · 3.3V TTL：<code>8↔9</code> 交叉、<code>10↔10 (GND)</code>（每板同时只接一路）。
          </div>
          <div class="grid-2" style="gap:8px;">
            <div class="field">
              <label>串口 A</label>
              <select id="t-ser-a" class="mono">${(sers.length ? sers.map((s) => s.port) : ["/dev/ttyUSB0", "/dev/ttyUSB1"]).map((p) => `<option value="${esc(p)}" ${p === s0 ? "selected" : ""}>${esc(p)}</option>`).join("")}</select>
            </div>
            <div class="field">
              <label>串口 B（同口则为单板回环）</label>
              <select id="t-ser-b" class="mono">${(sers.length ? sers.map((s) => s.port) : ["/dev/ttyUSB0", "/dev/ttyUSB1"]).map((p) => `<option value="${esc(p)}" ${p === s1 ? "selected" : ""}>${esc(p)}</option>`).join("")}</select>
            </div>
            <div class="field">
              <label>单包载荷字节数</label>
              <input type="number" id="t-ser-size" value="128" min="8" max="2048" class="mono" />
            </div>
            <div class="field">
              <label>每波特率轮次</label>
              <input type="number" id="t-ser-rounds" value="10" min="1" max="200" class="mono" />
            </div>
          </div>
          <div class="row" style="margin-top:10px;gap:12px;">
            <label class="check"><input type="checkbox" class="t-baud" value="9600" /> 9600</label>
            <label class="check"><input type="checkbox" class="t-baud" value="115200" checked /> 115200</label>
            <label class="check"><input type="checkbox" class="t-baud" value="460800" /> 460800</label>
            <label class="check"><input type="checkbox" class="t-baud" value="921600" /> 921600 (TTL/485)</label>
            <label class="check"><input type="checkbox" id="t-ser-bi" checked /> 双向 A↔B</label>
          </div>
          <div class="row" style="margin-top:12px;justify-content:flex-end;">
            <button class="btn btn-sm btn-err" id="t-ser-stop">停止</button>
            <button class="btn btn-sm btn-primary" id="t-ser-start">开始串口对测</button>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="row-between" style="margin-bottom:8px;">
          <div class="row">
            <span class="card-title">测试进度与结果</span>
            <span id="t-status-pill" class="pill pill-muted">就绪</span>
          </div>
          <div class="row">
            <button class="btn btn-xs" id="t-export-json">导出 JSON 报告</button>
            <button class="btn btn-xs" id="t-export-md">导出 Markdown 报告</button>
          </div>
        </div>
        <div class="progress-track"><div class="progress-fill" id="t-progress"></div></div>
        <div class="small muted mono" id="t-msg" style="margin:6px 0 10px;">就绪</div>
        <div id="t-summary"></div>
        <div class="grid-2" style="margin-top:10px;gap:12px;">
          <div class="table-wrap" style="max-height:240px;">
            <table class="data-table">
              <thead>
                <tr><th>用例</th><th>发/收</th><th>错/超时</th><th>延迟 avg/max (ms)</th><th>结果</th></tr>
              </thead>
              <tbody id="t-cases-tbody"><tr><td colspan="5" class="muted" style="text-align:center;padding:18px;">尚未运行对测</td></tr></tbody>
            </table>
          </div>
          <div>
            <div class="small muted" style="margin-bottom:4px;">帧传输延迟分布 (ms)</div>
            <canvas id="t-hist" class="hist-canvas" width="520" height="140"></canvas>
          </div>
        </div>
      </div>
    `;

    document.getElementById("t-can-start").onclick = async () => {
      const suites = [];
      if (document.getElementById("t-s-std").checked) suites.push("std");
      if (document.getElementById("t-s-ext").checked) suites.push("ext");
      if (document.getElementById("t-s-fd").checked) suites.push("fd_brs");
      if (document.getElementById("t-s-stress").checked) suites.push("fd_64_stress");
      try {
        await window.Api.post("/api/test/can/start", {
          tx_iface: document.getElementById("t-can-a").value,
          rx_iface: document.getElementById("t-can-b").value,
          suites,
          rounds: Number(document.getElementById("t-can-rounds").value) || 5,
          delay_ms: Number(document.getElementById("t-can-delay").value) || 2,
          bidirectional: document.getElementById("t-can-bi").checked,
        });
      } catch (e) { toast(e.message, "err"); }
    };
    document.getElementById("t-can-stop").onclick = () => window.Api.post("/api/test/stop");
    document.getElementById("t-ser-stop").onclick = () => window.Api.post("/api/test/stop");
    document.getElementById("t-ser-start").onclick = async () => {
      const baudrates = Array.from(document.querySelectorAll(".t-baud:checked")).map((x) => Number(x.value));
      if (!baudrates.length) return toast("请至少选择一个波特率", "warn");
      try {
        await window.Api.post("/api/test/uart/start", {
          port_a: document.getElementById("t-ser-a").value,
          port_b: document.getElementById("t-ser-b").value,
          baudrates,
          payload_size: Number(document.getElementById("t-ser-size").value) || 128,
          rounds: Number(document.getElementById("t-ser-rounds").value) || 10,
          bidirectional: document.getElementById("t-ser-bi").checked,
        });
      } catch (e) { toast(e.message, "err"); }
    };

    document.getElementById("t-export-json").onclick = () => {
      downloadText("dual_test_report.json", JSON.stringify(state.job, null, 2), "application/json");
    };
    document.getElementById("t-export-md").onclick = exportMd;
  }

  function exportMd() {
    const j = state.job;
    const lines = [
      `# CANFD与多路串口双节点协同测试及数据分析软件 V1.0 对测报告`,
      ``,
      `- 状态: ${j.summary ? (j.summary.passed ? "PASS" : "FAIL") : j.message}`,
      `- 时间: ${new Date().toLocaleString()}`,
      ``,
      `| 用例 | 发送 | 通过 | 错误 | 超时 | avg (ms) | max (ms) | 结果 |`,
      `|---|---:|---:|---:|---:|---:|---:|---|`,
      ...(j.cases || []).map((c) => `| ${c.name} | ${c.sent} | ${c.ok} | ${c.mismatch} | ${c.timeout} | ${c.latency.avg_ms} | ${c.latency.max_ms} | ${c.passed ? "PASS" : "FAIL"} |`),
    ];
    downloadText("dual_test_report.md", lines.join("\n") + "\n", "text/markdown");
  }

  function updateJob(job) {
    state.job = job || state.job;
    if (state.mounted) renderStatus();
  }

  function renderStatus() {
    if (!state.mounted) return;
    const j = state.job;
    const pill = document.getElementById("t-status-pill");
    if (j.running) { pill.className = "pill pill-tx"; pill.textContent = "运行中"; }
    else if (j.error) { pill.className = "pill pill-err"; pill.textContent = "出错"; }
    else if (j.summary?.passed) { pill.className = "pill pill-ok"; pill.textContent = "全部通过 PASS"; }
    else if (j.summary) { pill.className = "pill pill-err"; pill.textContent = "存在失败 FAIL"; }
    else { pill.className = "pill pill-muted"; pill.textContent = "就绪"; }

    document.getElementById("t-progress").style.width = `${j.progress || 0}%`;
    document.getElementById("t-msg").textContent = j.error ? `${j.message}` : `${j.message || "就绪"} (${j.progress || 0}%)`;

    const sumEl = document.getElementById("t-summary");
    if (j.summary) {
      const s = j.summary;
      const errDeltaHtml = s.err_delta
        ? Object.entries(s.err_delta).map(([k, v]) => `${esc(k)}: ΔTEC=${v.tec}, ΔREC=${v.rec}, ${esc(v.state)}`).join(" · ")
        : "";
      sumEl.innerHTML = `
        <div class="grid-4" style="margin-bottom:8px;">
          <div class="stat-tile"><div class="stat-label">通过 / 发送</div><div class="stat-val" style="color:${s.passed ? "var(--ok)" : "var(--err)"};">${s.total_ok} / ${s.total_sent}</div></div>
          <div class="stat-tile"><div class="stat-label">耗时 / 吞吐</div><div class="stat-val">${s.elapsed_s}s · ${s.kind === "can" ? `${s.fps} fps` : `${s.bytes_per_sec} B/s`}</div></div>
          <div class="stat-tile"><div class="stat-label">平均 / P99 延迟</div><div class="stat-val">${s.latency.avg_ms} / ${s.latency.p99_ms} ms</div></div>
          <div class="stat-tile"><div class="stat-label">数据总量</div><div class="stat-val">${s.total_bytes} B</div></div>
        </div>
        ${errDeltaHtml ? `<div class="small mono muted" style="margin-bottom:6px;">错误计数变化: ${errDeltaHtml}</div>` : ""}
      `;
    } else {
      sumEl.innerHTML = "";
    }

    const tbody = document.getElementById("t-cases-tbody");
    const cases = j.cases || [];
    tbody.innerHTML = cases.length ? cases.map((c) => `
      <tr>
        <td>${esc(c.name)}</td>
        <td class="mono">${c.sent} / ${c.ok}</td>
        <td class="mono" style="color:${c.mismatch || c.timeout ? "var(--err)" : "inherit"};">${c.mismatch} / ${c.timeout}</td>
        <td class="mono">${c.latency.avg_ms} / ${c.latency.max_ms}</td>
        <td><span class="pill ${c.passed ? "pill-ok" : "pill-err"}">${c.passed ? "PASS" : "FAIL"}</span></td>
      </tr>
    `).join("") : `<tr><td colspan="5" class="muted" style="text-align:center;padding:18px;">尚未运行对测</td></tr>`;

    drawHist(j.latencies_ms || []);
  }

  function drawHist(samples) {
    const canvas = document.getElementById("t-hist");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    if (!samples.length) {
      ctx.fillStyle = "#637085";
      ctx.font = "12px monospace";
      ctx.fillText("暂无采样数据", w / 2 - 42, h / 2 + 4);
      return;
    }
    const maxV = Math.max(...samples, 0.5);
    const barW = Math.max(2, w / samples.length);
    samples.forEach((v, i) => {
      const bh = Math.max(2, (v / maxV) * (h - 24));
      const x = i * barW;
      ctx.fillStyle = v > maxV * 0.8 ? "#fb923c" : "#22d3ee";
      ctx.fillRect(x, h - 16 - bh, Math.max(1, barW - 1), bh);
    });
    ctx.fillStyle = "#8b98ab";
    ctx.font = "10px monospace";
    ctx.fillText(`0 ms`, 6, h - 4);
    ctx.fillText(`max ${maxV.toFixed(2)} ms`, w - 88, h - 4);
  }

  return { mount, updateJob, onTopologyChange: () => { if (state.mounted && !state.job.running) renderStatic(); } };
})();
