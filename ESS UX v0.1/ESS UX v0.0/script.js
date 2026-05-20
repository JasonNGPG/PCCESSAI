// ── 静态问答库：Copilot 预置提示按钮的固定回答（不需要后端） ─────────────────────────
const promptResponses = {
  "What is PCC ESS Agent?": {
    title: "PCC ESS Agent",
    summary: "PCC ESS Agent is a lightweight decision-support product for ESS operations. It helps teams review planning inputs, spot exceptions, capture DDS decisions, and keep inventory activities traceable."
  },
  "What can PCC ESS Agent do?": {
    title: "What it could do",
    summary: "It can manage Monthly forecast intake, Weekly delta review, Daily exception monitoring, DDS decision capture, Cycle Count traceability, and a Neo4j-style knowledge graph view for data relationships."
  },
  "What does Monthly dashboard do?": {
    title: "Monthly dashboard",
    summary: "Shows 6M forecast intake, version visibility, and a clean reference view for later Weekly and Daily decisions. It does not automate PSI in MVP."
  },
  "What does Weekly dashboard do?": {
    title: "Weekly dashboard",
    summary: "Structures the 8W rolling plan, highlights differences from Monthly, and supports ESS manual review before any DDS escalation."
  },
  "What does Daily dashboard do?": {
    title: "Daily dashboard",
    summary: "Shows the MVP core workflow: unified Daily data, 115 MSU trigger, shelf-life trigger, and a focused exception list for ESS action."
  },
  "What does DDS dashboard do?": {
    title: "DDS dashboard",
    summary: "Supports pre-meeting briefing, decision capture, and reusable traceability after the meeting."
  },
  "What does Cycle Count dashboard do?": {
    title: "Cycle Count dashboard",
    summary: "Tracks count trigger, system-versus-physical compare, and whether a result is archived or investigated."
  },
  "What does Knowledge Graph page do?": {
    title: "Knowledge Graph page",
    summary: "Provides a Neo4j-style relationship map plus a simple maintenance area to view nodes, relationships, and update graph metadata."
  }
};

// ── DOM 元素引用 ─────────────────────────────────────────────────────────────
const navItems = Array.from(document.querySelectorAll(".nav-item"));
const sections = Array.from(document.querySelectorAll(".page-section"));
const jumpButtons = Array.from(document.querySelectorAll("[data-jump]"));
const promptButtons = Array.from(document.querySelectorAll(".prompt-button"));
const currentSectionLabel = document.getElementById("current-section-label");
const currentAreaTitle = document.getElementById("current-area-title");
const currentViewCopy = document.getElementById("current-view-copy");
const submitButton = document.getElementById("copilot-submit");
const input = document.getElementById("copilot-input");
const answerContainer = document.getElementById("copilot-answer");
const scopePill = document.getElementById("scope-pill");
const entryAlertStack = document.getElementById("entry-alert-stack");   // 首页预警堆叠区
const dailyAlertGrid = document.getElementById("daily-alert-grid");     // Daily 页全量预警

// 每个页面的标签文字与描述副本（用于顶部面包屑和右侧说明栏）
const pageMeta = {
  overview: {
    label: "Overview",
    copy: "What PCC ESS Agent is, what it could do, and where each functional module fits."
  },
  monthly: {
    label: "Monthly",
    copy: "6M forecast intake and reference view."
  },
  weekly: {
    label: "Weekly",
    copy: "8W rolling plan review and delta highlight."
  },
  daily: {
    label: "Daily",
    copy: "Exception-first Daily monitoring for operational risk."
  },
  dds: {
    label: "DDS",
    copy: "Pre-brief, decision capture, and post-meeting traceability."
  },
  cycle: {
    label: "Cycle Count",
    copy: "Count compare, archive, and investigation workflow."
  },
  graph: {
    label: "Knowledge Graph",
    copy: "Neo4j-style relationship map and maintenance view."
  }
};

// 每个页面右上角 Scope 标签文字
const scopeMeta = {
  overview: "P1 Scope",
  monthly: "P3 Scope",
  weekly: "P2 Scope",
  daily: "MVP Scope",
  dds: "P1 Scope",
  cycle: "P1 Scope",
  graph: "MVP Scope"
};

// alertData 由 loadDashboard() 从后端填充，初始化为加载占位状态
let alertData = [
  {
    variant: "warning",
    title: "加载中…",
    items: ["正在从图数据库读取当日预警…"]
  }
];

// ── 预警卡片渲染 ─────────────────────────────────────────────────────────────
// isDismissible=true 时在卡片右上角渲染关闭按钮
function renderAlertCard(alert, isDismissible = false) {
  const listItems = alert.items.map((item) => `<li>${item}</li>`).join("");
  const closeButton = isDismissible
    ? '<button class="alert-close" type="button" data-dismiss-alert aria-label="Close alert">&times;</button>'
    : "";

  return `
    <article class="alert-card alert-${alert.variant}" data-alert-key="${alertKey(alert)}">
      <div class="alert-card-head">
        <div>
          <span class="label">${alert.title}</span>
        </div>
        ${closeButton}
      </div>
      <ul class="alert-list">${listItems}</ul>
    </article>
  `;
}

// ── 预警关闭持久化：同一会话中关闭的预警不再弹出 ────────────────────────────────
function alertKey(a) {
  // 稳定指纹：variant + title 组合（忽略 items 内容变动）
  return (a.variant || "") + "|" + (a.title || "");
}
function getDismissed() {
  // 从 sessionStorage 读取已关闭预警键集合（页面刷新后自动清除）
  try { return new Set(JSON.parse(sessionStorage.getItem("ess.dismissedAlerts") || "[]")); }
  catch { return new Set(); }
}
function addDismissed(key) {
  // 将指定预警键写入 sessionStorage 持久化
  const s = getDismissed();
  s.add(key);
  sessionStorage.setItem("ess.dismissedAlerts", JSON.stringify([...s]));
}

function renderAlerts() {
  // 首页只显示未关闭的预警（支持一键关闭）；Daily 页显示全量列表
  const dismissed = getDismissed();
  const visible = alertData.filter(a => !dismissed.has(alertKey(a)));

  if (entryAlertStack) {
    entryAlertStack.innerHTML = visible
      .map((alert) => renderAlertCard(alert, true))
      .join("");

    entryAlertStack.querySelectorAll("[data-dismiss-alert]").forEach((button) => {
      button.addEventListener("click", () => {
        const card = button.closest(".alert-card");
        if (card?.dataset.alertKey) addDismissed(card.dataset.alertKey);
        card?.remove();
      });
    });
  }

  if (dailyAlertGrid) {
    // Daily 页面保留完整列表，不受关闭操作影响
    dailyAlertGrid.innerHTML = alertData
      .map((alert) => renderAlertCard(alert))
      .join("");
  }
}

// ── 页面切换：更新导航高亮、显示对应 section、刷新顶部标题 ──────────────────────
function showSection(sectionId) {
  navItems.forEach((item) => {
    item.classList.toggle("is-active", item.dataset.section === sectionId);
  });

  sections.forEach((section) => {
    section.classList.toggle("is-visible", section.id === sectionId);
  });

  currentSectionLabel.textContent = pageMeta[sectionId]?.label || "Overview";
  currentAreaTitle.textContent = pageMeta[sectionId]?.label || "Overview";
  currentViewCopy.textContent = pageMeta[sectionId]?.copy || pageMeta.overview.copy;
  scopePill.textContent = scopeMeta[sectionId] || scopeMeta.overview;

  // Render DDS charts when section becomes visible (Chart.js needs visible canvas)
  if (sectionId === "dds") {
    console.log("[DDS] Section shown, scheduling chart render. cached:", !!_cachedMsuComposition, !!_cachedMsuBySku);
    setTimeout(() => {
      renderMsuCompositionChart(_cachedMsuComposition);
      renderMsuBySkuChart(_cachedMsuBySku);
      renderReleaseStatusChart(_cachedReleaseStatus);
    }, 100);
  }
}

// ── Markdown 表格渲染器（无需外部依赖） ─────────────────────────────────────────
// 支持：| 表格 |、**加粗**、# 标题、- 列表项、普通段落
function mdToHtml(md) {
  if (!md) return "";
  const lines = md.split("\n");
  let html = "";
  let inTable = false;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const isSep = /^\|[-| :]+\|$/.test(line.trim());
    const isRow = line.trim().startsWith("|") && line.trim().endsWith("|");

    if (isRow && !isSep) {
      if (!inTable) {
        html += '<div class="answer-table-wrap"><table class="answer-table"><thead>';
        inTable = "head";
      } else if (inTable === "head") {
        // separator row already consumed — switch to tbody
        html += "</thead><tbody>";
        inTable = "body";
      }
      const cells = line.split("|").slice(1, -1).map(c => c.trim());
      const tag = inTable === "head" ? "th" : "td";
      html += "<tr>" + cells.map(c => `<${tag}>${c}</${tag}>`).join("") + "</tr>";
    } else if (isSep) {
      // skip separator, will switch to tbody on next row
      inTable = "head";
    } else {
      if (inTable) { html += "</tbody></table></div>"; inTable = false; }
      // bold
      let t = line.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
      // headings
      if (t.startsWith("### ")) t = "<h4>" + t.slice(4) + "</h4>";
      else if (t.startsWith("## ")) t = "<h3>" + t.slice(3) + "</h3>";
      else if (t.startsWith("# ")) t = "<h2>" + t.slice(2) + "</h2>";
      // list items
      else if (t.startsWith("- ")) t = "<li>" + t.slice(2) + "</li>";
      else if (t.trim() !== "") t = "<p>" + t + "</p>";
      else t = "";
      html += t;
    }
  }
  if (inTable) html += "</tbody></table></div>";
  return html;
}

// ── API 端点自动检测 ─────────────────────────────────────────────────────────
// 使用相对路径，与端口、IP 无关；本地和远程用户均可正确路由
// 前提：HTML 由同一个 FastAPI 服务提供（静态文件挂载）
const API_BASE = "";

// ── Copilot 查询历史记录 ────────────────────────────────────────────────────
// 每次查询结果追加到历史列表，折叠展示；最新一条默认展开
const chatHistory = [];   // [{question, intent, answerHtml, cypherBlock}]

function renderHistory() {
  if (chatHistory.length === 0) { answerContainer.innerHTML = ""; return; }

  let html = `<div class="chat-history">`;
  for (let idx = chatHistory.length - 1; idx >= 0; idx--) {
    const item = chatHistory[idx];
    const isLatest = idx === chatHistory.length - 1;
    const openAttr = isLatest ? " open" : "";
    html += `
      <details class="chat-item"${openAttr}>
        <summary class="chat-summary">
          <span class="chat-q-icon">Q</span>
          <span class="chat-q-text">${item.question}</span>
          <span class="chat-intent-badge">${item.intent}</span>
        </summary>
        <div class="chat-answer-body">
          ${item.answerHtml}
          ${item.cypherBlock}
        </div>
      </details>`;
  }
  html += `</div>`;
  answerContainer.innerHTML = html;
}

// ── Copilot 自然语言查询 ─────────────────────────────────────────────────────
// 向后端 POST /api/query，流程：发送问题 → 显示动画 → 渲染 Markdown 答案 + Cypher
async function askAgent(question) {
  if (!question) return;

  // 临时插入一条 loading 条目
  const loadingIdx = chatHistory.length;
  chatHistory.push({ question, intent: "查询中…", answerHtml: `<p class="answer-loading">查询中<span class="dots"></span></p>`, cypherBlock: "" });
  renderHistory();

  // 动画省略号
  const dots = answerContainer.querySelector(".dots");
  let d = 0;
  const dotTimer = setInterval(() => { if (dots) dots.textContent = ".".repeat((d++ % 3) + 1); }, 400);

  try {
    const res = await fetch(`${API_BASE}/api/query`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    clearInterval(dotTimer);

    if (!res.ok) {
      const err = await res.text();
      chatHistory[loadingIdx] = { question, intent: "错误", answerHtml: `<p>${err}</p>`, cypherBlock: "" };
      renderHistory();
      return;
    }

    const data = await res.json();
    const answerHtml = `<div class="answer-body">${mdToHtml(data.answer || "")}</div>`;
    const cypherBlock = data.cypher
      ? `<details class="cypher-details"><summary>查看 Cypher</summary><pre class="cypher-pre">${data.cypher}</pre></details>`
      : "";

    chatHistory[loadingIdx] = { question, intent: data.intent || "ESS Agent", answerHtml, cypherBlock };
    renderHistory();
  } catch (e) {
    clearInterval(dotTimer);
    chatHistory[loadingIdx] = {
      question, intent: "连接失败",
      answerHtml: `<p>无法连接到 ESS Agent 后端（<code>${API_BASE}/api/query</code>）。<br>请确认已启动服务：<code>uvicorn api.app:app --reload --port 80</code></p>`,
      cypherBlock: ""
    };
    renderHistory();
  }
}

function renderAnswer(promptText) {
  // 兼容预置提示按钮：有静态回答则立即展示，否则转发给真实 API
  const knownStatic = promptResponses[promptText];
  if (knownStatic) {
    chatHistory.push({ question: promptText, intent: knownStatic.title, answerHtml: `<p>${knownStatic.summary}</p>`, cypherBlock: "" });
    renderHistory();
  } else {
    askAgent(promptText);
  }
}

navItems.forEach((item) => {
  item.addEventListener("click", () => showSection(item.dataset.section));
});

jumpButtons.forEach((button) => {
  button.addEventListener("click", () => {
    const target = button.dataset.jump;
    if (target) {
      showSection(target);
    }
  });
});

promptButtons.forEach((button) => {
  button.addEventListener("click", () => {
    const promptText = button.dataset.prompt;
    if (promptText) {
      showSection("copilot");
      input.value = promptText;
      renderAnswer(promptText);
    }
  });
});

submitButton.addEventListener("click", () => {
  askAgent(input.value.trim());
});

input.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    askAgent(input.value.trim());
  }
});

showSection("overview");
renderAlerts();
loadDashboard();
loadGraphNetwork();
// 每 60 秒自动刷新 Dashboard，保持数据与图数据库同步
setInterval(loadDashboard, 60000);

// ── 知识图谱实时渲染（vis-network） ──────────────────────────────────────────
// NODE_COLORS：每种节点标签对应的显示颜色（与图例保持一致）
const NODE_COLORS = {
  Product:          "#45e7ff",
  Material:         "#7a5cff",
  Batch:            "#ffb347",
  InventorySnapshot:"#6ee7b7",
  Rule:             "#ff6b9d",
  ExceptionCase:    "#ff4d6d",
  DDSMeeting:       "#c9b9ff",
  Decision:         "#ffd166",
  ActionItem:       "#ffa600",
  Constraint:       "#e0aaff",
  Plant:            "#4cc9f0",
  Warehouse:        "#4895ef",
  ProductionLine:   "#560bad",
  ProductionRecord: "#f72585",
  DailyPlan:        "#b5179e",
  RiskSignal:       "#ff477e",
  SourceFile:       "#90be6d",
  CellEvidence:     "#43aa8b",
  Supplier:         "#577590",
};

let graphNetwork = null;
let graphFilterInited = false;
let graphMode = "schema";   // 当前图模式：'schema'（本体结构）| 'data'（实例数据）

// loadGraphNetwork：从后端 /api/graph 取数据并用 vis-network 渲染
// label 为可选节点标签过滤条件（data 模式专用）
async function loadGraphNetwork(label = "") {
  const container = document.getElementById("graph-live");
  if (!container) return;
  container.innerHTML = '<p class="muted-note" style="padding:20px">加载图数据…</p>';

  try {
    const params = new URLSearchParams({ mode: graphMode });
    if (graphMode === "data") {
      params.set("limit", "300");
      if (label) params.set("label", label);
    }
    const res = await fetch(`${API_BASE}/api/graph?${params}`);
    if (!res.ok) throw new Error(res.statusText);
    const { nodes, edges, total_edges, mode } = await res.json();

    const modeLabel = mode === "schema" ? "本体 Schema" : "实例 Data";
    setLive("graph.networkTitle",
      `${modeLabel} · ${nodes.length} 节点 / ${total_edges} 关系`);

    // Filter dropdown only applies to data mode
    const filterSel = document.getElementById("graph-filter");
    if (filterSel) {
      filterSel.disabled = (mode === "schema");
      if (mode === "data" && !graphFilterInited) {
        const labels = [...new Set(nodes.map(n => n.group))].sort();
        labels.forEach(l => {
          const opt = document.createElement("option");
          opt.value = l; opt.textContent = l;
          filterSel.appendChild(opt);
        });
        filterSel.addEventListener("change", () => loadGraphNetwork(filterSel.value));
        graphFilterInited = true;
      }
    }

    // Legend
    const legendEl = document.getElementById("graph-legend");
    if (legendEl) {
      const usedTypes = [...new Set(nodes.map(n => n.group))].sort();
      legendEl.innerHTML = usedTypes.map(t =>
        `<span class="legend-item"><span class="legend-dot" style="background:${NODE_COLORS[t] || '#888'}"></span>${t}</span>`
      ).join("");
    }

    container.innerHTML = "";

    const isSchema = (mode === "schema");
    const visNodes = nodes.map(n => ({
      id: n.id,
      label: isSchema
        ? n.label                                // "Product\n(22)"
        : ((n.label || "").length > 18 ? n.label.slice(0, 16) + "…" : n.label),
      title: n.title,
      group: n.group,
      color: {
        background: NODE_COLORS[n.group] || "#888",
        border: "#0a1018",
        highlight: { background: "#fff", border: NODE_COLORS[n.group] || "#45e7ff" },
      },
      font: {
        color: isSchema ? "#0a1018" : "#0a1018",
        size: isSchema ? 13 : 11,
        face: "Aptos",
        multi: true,
        bold: { color: "#0a1018", size: 14 },
      },
      shape: "dot",
      value: isSchema ? (n.value || 1) : 14,
      size: isSchema ? undefined : 14,
    }));

    const visEdges = edges.map((e, i) => ({
      id: `e${i}`,
      from: e.from,
      to: e.to,
      label: e.label,
      title: e.title,
      arrows: "to",
      value: e.value || 1,
      color: { color: "rgba(134, 169, 184, 0.5)", highlight: "#45e7ff" },
      font: { color: "#c9d7de", size: isSchema ? 11 : 9, strokeWidth: 2, strokeColor: "#060b14", align: "middle" },
      smooth: { type: "dynamic" },
    }));

    graphNetwork = new vis.Network(
      container,
      { nodes: new vis.DataSet(visNodes), edges: new vis.DataSet(visEdges) },
      {
        physics: {
          stabilization: { iterations: isSchema ? 250 : 150 },
          barnesHut: {
            gravitationalConstant: isSchema ? -12000 : -8000,
            springLength: isSchema ? 180 : 120,
            avoidOverlap: isSchema ? 0.5 : 0.1,
          },
        },
        nodes: { scaling: { min: 18, max: 46, label: { enabled: isSchema, min: 12, max: 20 } } },
        edges: { scaling: { min: 1, max: 6 } },
        interaction: { hover: true, tooltipDelay: 200, navigationButtons: true },
        layout: { improvedLayout: true },
      }
    );

    // 点击节点 → 浮动 Popover 显示节点属性
    const popover = document.getElementById("node-popover");
    const popBody = document.getElementById("node-popover-body");
    const popClose = document.getElementById("node-popover-close");
    popClose?.addEventListener("click", () => { popover.hidden = true; });
    graphNetwork.on("click", params => {
      if (!params.nodes.length) { popover.hidden = true; return; }
      const nid = params.nodes[0];
      const n = nodes.find(x => x.id === nid);
      if (!n) return;
      const dom = params.pointer.DOM || { x: 40, y: 40 };
      const color = NODE_COLORS[n.group] || "#45e7ff";
      const propsHtml = n.props
        ? Object.entries(n.props).map(([k, v]) =>
            `<tr><th>${k}</th><td>${String(v ?? "—").replace(/</g, "&lt;")}</td></tr>`).join("")
        : `<tr><td colspan="2" class="muted-note">${(n.title || "").replace(/\n/g, "<br>")}</td></tr>`;
      popBody.innerHTML = `
        <div class="node-popover-head">
          <span class="legend-dot" style="background:${color}"></span>
          <strong>${n.group || "Node"}</strong>
          <span class="muted-note">${n.label.replace(/\n/g, " ")}</span>
        </div>
        <table class="node-popover-table"><tbody>${propsHtml}</tbody></table>`;
      const rect = container.getBoundingClientRect();
      const maxX = rect.width - 280;
      const maxY = rect.height - 220;
      popover.style.left = Math.max(8, Math.min(dom.x + 12, maxX)) + "px";
      popover.style.top = Math.max(8, Math.min(dom.y + 12, maxY)) + "px";
      popover.hidden = false;
    });
  } catch (e) {
    container.innerHTML = `<p class="muted-note" style="padding:20px">加载图失败：${e.message}</p>`;
  }
}

// ── 图模式切换按钮（Schema / Data） ─────────────────────────────────────────
document.querySelectorAll("[data-graph-mode]").forEach(btn => {
  btn.addEventListener("click", () => {
    graphMode = btn.dataset.graphMode;
    document.querySelectorAll("[data-graph-mode]").forEach(b =>
      b.classList.toggle("is-active", b === btn));
    // reset filter state when switching modes
    const sel = document.getElementById("graph-filter");
    if (sel) sel.value = "";
    loadGraphNetwork("");
  });
});
document.getElementById("graph-refresh")?.addEventListener("click", () => {
  const cur = document.getElementById("graph-filter")?.value || "";
  loadGraphNetwork(cur);
});

// ── Production Plan state & helpers ───────────────────────────────────────────
let _cachedProdPlan = {};   // { "宝洁线": [...], "二线": [...], "裹膜": [...] }
let _activeProdLine = "宝洁线";

function renderProdPlanTable() {
  const rows = _cachedProdPlan[_activeProdLine] || [];
  renderTableInto("daily-production-plan",
    [
      { key: "planDate",     label: "日期" },
      { key: "planTime",     label: "开始时间" },
      { key: "endTime",      label: "截止时间" },
      { key: "product",      label: "产品" },
      { key: "planMSU",      label: "计划 MSU" },
      { key: "actualMSU",    label: "已完成 MSU" },
      { key: "remainingMSU", label: "剩余 MSU" },
    ],
    rows,
    `${_activeProdLine} 暂无排产数据。`
  );
}

function renderProdPlanSummary() {
  const el = document.getElementById("prod-plan-summary");
  if (!el) return;
  const rows = (_cachedProdPlan[_activeProdLine] || []).filter(r => !r.isChangeOver);
  if (!rows.length) { el.innerHTML = ""; return; }
  const totalPlan = rows.reduce((s, r) => s + (r.planMSU || 0), 0);
  const totalActual = rows.reduce((s, r) => s + (r.actualMSU || 0), 0);
  const totalRemain = rows.reduce((s, r) => s + (r.remainingMSU || 0), 0);
  el.innerHTML =
    `<span><strong>SKU 数：</strong>${rows.length}</span>` +
    `<span><strong>计划 MSU：</strong>${totalPlan.toFixed(4)}</span>` +
    `<span><strong>已完成：</strong>${totalActual.toFixed(4)}</span>` +
    `<span><strong>剩余：</strong>${totalRemain.toFixed(4)}</span>`;
}

// Wire prod-plan line tabs
document.querySelectorAll("#prod-plan-tabs .mode-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#prod-plan-tabs .mode-btn").forEach(b => b.classList.remove("is-active"));
    btn.classList.add("is-active");
    _activeProdLine = btn.getAttribute("data-prod-line");
    renderProdPlanTable();
    renderProdPlanSummary();
  });
});

// ── Dashboard 实时数据加载器 ──────────────────────────────────────────────────
// setLive：将值绑定到所有 [data-live="key"] 元素的文本内容
function setLive(key, value) {
  document.querySelectorAll(`[data-live="${key}"]`).forEach(el => {
    el.textContent = value;
  });
}

// renderTableInto：将行数组渲染为 HTML 表格并注入指定容器
function renderTableInto(containerId, headers, rows, emptyMsg) {
  const el = document.getElementById(containerId);
  if (!el) return;
  if (!rows || rows.length === 0) {
    el.innerHTML = `<p class="muted-note">${emptyMsg || "（无数据）"}</p>`;
    return;
  }
  const thead = "<thead><tr>" + headers.map(h => `<th>${h.label}</th>`).join("") + "</tr></thead>";
  const tbody = "<tbody>" + rows.map(r =>
    "<tr>" + headers.map(h => {
      const v = r[h.key];
      return `<td>${v == null ? "" : v}</td>`;
    }).join("") + "</tr>"
  ).join("") + "</tbody>";
  el.innerHTML = `<table class="answer-table">${thead}${tbody}</table>`;
}

// loadDashboard：从 /api/dashboard 拉取全量仪表板数据，更新各页面绑定元素
async function loadDashboard() {
  const snapshotPill = document.getElementById("snapshot-pill");
  try {
    const res = await fetch(`${API_BASE}/api/dashboard`);
    if (!res.ok) throw new Error(res.statusText);
    const d = await res.json();

    if (d.error) {
      if (snapshotPill) snapshotPill.textContent = "Neo4j 未连接";
      alertData = [{
        variant: "warning",
        title: "后端连接失败",
        items: [d.error, "请确认 Neo4j Desktop 已启动，数据库处于 Active 状态。"]
      }];
      renderAlerts();
      return;
    }

    if (snapshotPill) snapshotPill.textContent = `快照：${d.snapshot_date}`;

    // Overview
    const ov = d.overview || {};
    setLive("ov.batches",     ov.total_batches);
    setLive("ov.products",    ov.total_products);
    setLive("ov.exceptions",  ov.total_exceptions);

    // Daily
    const age = d.daily?.age || {};
    setLive("daily.green",  age.green  ?? 0);
    setLive("daily.yellow", age.yellow ?? 0);
    setLive("daily.red",    age.red    ?? 0);
    setLive("daily.frozen", d.daily?.frozen_count ?? 0);
    setLive("daily.excCount", `共 ${d.daily?.exceptions?.length || 0} 条`);

    renderTableInto("daily-exception-table",
      [
        { key: "severity", label: "严重度" },
        { key: "rule",     label: "规则" },
        { key: "product",  label: "产品" },
        { key: "batch",    label: "批次" },
        { key: "reason",   label: "原因" },
      ],
      d.daily?.exceptions,
      "当前无 Open 状态异常。"
    );

    renderTableInto("daily-top-aging",
      [
        { key: "product", label: "产品" },
        { key: "batch",   label: "批次" },
        { key: "age",     label: "库龄天数" },
        { key: "qty",     label: "库存箱数" },
      ],
      d.daily?.top_yellow,
      "当前无批次进入黄色预警区间。"
    );

    // ── Production Plan (by line, with tab switching) ─────────────────────
    _cachedProdPlan = d.daily?.production_plan || {};
    const lines = Object.keys(_cachedProdPlan);
    // Set default active tab to first available line if current not present
    if (lines.length && !_cachedProdPlan[_activeProdLine]) {
      _activeProdLine = lines[0];
    }
    renderProdPlanTable();
    renderProdPlanSummary();

    // ── Shipment Plan ─────────────────────────────────────────────────────
    const shipRows = d.daily?.shipment_plan || [];
    const shipSummaryEl = document.getElementById("daily-shipment-summary");
    if (shipSummaryEl && shipRows.length) {
      const totalQty = shipRows.reduce((s, r) => s + (r.plannedQtyCS || 0), 0);
      const totalMSU = shipRows.reduce((s, r) => s + (r.plannedMSU || 0), 0);
      shipSummaryEl.innerHTML =
        `<span><strong>SKU 数：</strong>${shipRows.length}</span>` +
        `<span><strong>计划箱数：</strong>${totalQty.toLocaleString()}</span>` +
        `<span><strong>计划 MSU：</strong>${totalMSU.toFixed(4)}</span>`;
    }
    renderTableInto("daily-shipment-plan",
      [
        { key: "productCode", label: "产品编码" },
        { key: "product",     label: "产品名称" },
        { key: "plannedQtyCS", label: "计划箱数" },
        { key: "plannedMSU",  label: "计划 MSU" },
      ],
      shipRows,
      "暂无发运计划数据。"
    );

    // DDS
    const dds = d.dds?.decisions || [];
    setLive("dds.meetingCount",  new Set(dds.map(x => x.date)).size);
    setLive("dds.decisionCount", dds.length);
    setLive("dds.actionCount",   dds.filter(x => x.actionOwner).length);
    renderTableInto("dds-decision-table",
      [
        { key: "date",        label: "会议日期" },
        { key: "owner",       label: "决策人" },
        { key: "type",        label: "类型" },
        { key: "comment",     label: "决策内容" },
        { key: "actionOwner", label: "行动责任人" },
        { key: "actionDue",   label: "截止日期" },
      ],
      dds,
      "暂无 DDS 决策记录。"
    );

    // DDS Charts — MSU composition (cache data; render deferred to showSection)
    _cachedMsuComposition = d.dds?.msu_composition || null;
    _cachedMsuBySku = d.dds?.msu_by_sku || null;
    _cachedReleaseStatus = d.dds?.release_status || null;
    // If DDS section is currently visible, render now
    if (document.getElementById('dds')?.classList.contains('is-visible')) {
      renderMsuCompositionChart(_cachedMsuComposition);
      renderMsuBySkuChart(_cachedMsuBySku);
      renderReleaseStatusChart(_cachedReleaseStatus);
    }

    // Graph
    const nodeCounts = d.graph?.node_counts || [];
    const relCounts  = d.graph?.rel_counts  || [];
    setLive("graph.nodeTypeCount", nodeCounts.length);
    setLive("graph.relTypeCount",  relCounts.length);
    setLive("graph.nodeTypeList",
      nodeCounts.slice(0, 6).map(x => `${x.label}(${x.count})`).join(" · "));
    setLive("graph.relTypeList",
      relCounts.slice(0, 6).map(x => `${x.type}(${x.count})`).join(" · "));

    renderTableInto("graph-rel-table",
      [
        { key: "fromType", label: "From" },
        { key: "rel",      label: "Relationship" },
        { key: "toType",   label: "To" },
        { key: "cnt",      label: "Count" },
      ],
      d.graph?.sample_rels,
      "图库中暂无关系。"
    );

    // Alerts (data-driven)
    if (d.alerts && d.alerts.length) {
      alertData = d.alerts;
      renderAlerts();
    }
  } catch (e) {
    if (snapshotPill) snapshotPill.textContent = "后端未启动";
    alertData = [{
      variant: "warning",
      title: "后端未启动",
      items: [
        `无法连接 ${API_BASE}/api/dashboard`,
        "请运行：uvicorn api.app:app --port 80"
      ]
    }];
    renderAlerts();
  }
}

// ── DDS 饼状图渲染 ──────────────────────────────────────────────────────────
const CHART_COLORS = ["#45e7ff", "#f72585", "#7209b7", "#4cc9f0", "#560bad",
  "#b5179e", "#3a0ca3", "#4361ee", "#4895ef", "#80ffdb",
  "#ffd166", "#ef476f", "#06d6a0", "#118ab2", "#073b4c"];

let _chartMsuComp = null;
let _chartMsuSku  = null;
let _cachedMsuComposition = null;
let _cachedMsuBySku = null;

function renderMsuCompositionChart(data) {
  console.log("[DDS Chart] renderMsuCompositionChart called, data:", data, "Chart available:", typeof Chart);
  const el = document.getElementById("chart-msu-composition");
  if (!el || !data) { console.log("[DDS Chart] Skipped: el=", !!el, "data=", !!data); return; }
  const totalLabel = document.getElementById("msu-comp-total");

  const totalMSU   = data.totalMSU   ?? 0;
  const e303MSU    = data.e303MSU    ?? 0;
  const planShipMSU = data.planShipMSU ?? 0;
  const frozenMSU  = data.frozenMSU  ?? 0;
  const agingMSU   = data.agingMSU   ?? 0;
  const normalMSU  = Math.max(totalMSU - e303MSU - planShipMSU - frozenMSU - agingMSU, 0);

  const labels = ["E303 库存", "计划发运", "冻结报警", "库龄报警", "正常库存"];
  const values = [e303MSU, planShipMSU, frozenMSU, agingMSU, normalMSU];
  const total = totalMSU;
  if (totalLabel) totalLabel.textContent = `总库存 ${total.toFixed(2)} MSU`;

  if (_chartMsuComp) _chartMsuComp.destroy();
  _chartMsuComp = new Chart(el, {
    type: "pie",
    data: {
      labels,
      datasets: [{
        data: values,
        backgroundColor: ["#f72585", "#4cc9f0", "#7209b7", "#ffd166", "#06d6a0"],
        borderWidth: 1,
        borderColor: "#1a1a2e",
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { position: "bottom", labels: { color: "#ccc", padding: 12 } },
        tooltip: {
          callbacks: {
            label(ctx) {
              const v = ctx.parsed;
              const pct = total > 0 ? ((v / total) * 100).toFixed(1) : 0;
              return `${ctx.label}: ${v.toFixed(2)} MSU (${pct}%)`;
            },
          },
        },
      },
    },
  });
}

function renderMsuBySkuChart(rows, filterCode) {
  const el = document.getElementById("chart-msu-by-sku");
  if (!el || !rows || !rows.length) return;
  const totalLabel = document.getElementById("msu-sku-total");
  const skuSelect = document.getElementById("sku-filter");

  // Populate dropdown (only once)
  if (skuSelect && skuSelect.options.length <= 1) {
    rows.forEach(r => {
      const opt = document.createElement("option");
      opt.value = r.code || "";
      opt.textContent = `${r.product || r.code || "未知"} (${(r.totalMSU ?? 0).toFixed(2)} MSU)`;
      skuSelect.appendChild(opt);
    });
  }

  // Filter rows if a specific SKU is selected
  const displayRows = filterCode && filterCode !== "__ALL__"
    ? rows.filter(r => r.code === filterCode)
    : rows;

  const labels = displayRows.map(r => r.product || r.code || "未知");
  const values = displayRows.map(r => r.totalMSU ?? 0);
  const grandTotal = rows.reduce((s, r) => s + (r.totalMSU ?? 0), 0);
  const displayTotal = values.reduce((a, b) => a + b, 0);
  if (totalLabel) totalLabel.textContent = `总库存 ${grandTotal.toFixed(2)} MSU · ${rows.length} SKU`;

  const colors = labels.map((_, i) => CHART_COLORS[i % CHART_COLORS.length]);

  if (_chartMsuSku) _chartMsuSku.destroy();
  _chartMsuSku = new Chart(el, {
    type: "pie",
    data: {
      labels,
      datasets: [{
        data: values,
        backgroundColor: colors,
        borderWidth: 1,
        borderColor: "#1a1a2e",
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { position: "bottom", labels: { color: "#ccc", padding: 8, font: { size: 11 } } },
        tooltip: {
          callbacks: {
            label(ctx) {
              const r = displayRows[ctx.dataIndex];
              const v = ctx.parsed;
              const pct = grandTotal > 0 ? ((v / grandTotal) * 100).toFixed(1) : 0;
              return [
                `${ctx.label}: ${v.toFixed(2)} MSU (${pct}%)`,
              ];
            },
          },
        },
      },
    },
  });
}

// Wire SKU dropdown
document.getElementById("sku-filter")?.addEventListener("change", (e) => {
  if (_cachedMsuBySku) renderMsuBySkuChart(_cachedMsuBySku, e.target.value);
});

// ── 放行状态饼图 ─────────────────────────────────────────────────────────────
let _chartRelStatus = null;
let _cachedReleaseStatus = null;

function renderReleaseStatusChart(data) {
  const el = document.getElementById("chart-release-status");
  if (!el || !data) return;
  const totalLabel = document.getElementById("release-status-total");

  const totalMSU      = data.totalMSU      ?? 0;
  const releasedMSU   = data.releasedMSU   ?? 0;
  const frozenMSU     = data.frozenMSU     ?? 0;
  const unreleasedMSU = data.unreleasedMSU ?? 0;
  const checkSum = releasedMSU + frozenMSU + unreleasedMSU;

  if (totalLabel) totalLabel.textContent = `总库存 ${totalMSU.toFixed(2)} MSU（校验合计 ${checkSum.toFixed(2)}）`;

  const labels = ["放行库存", "冻结库存", "未放行库存"];
  const values = [releasedMSU, frozenMSU, unreleasedMSU];

  if (_chartRelStatus) _chartRelStatus.destroy();
  _chartRelStatus = new Chart(el, {
    type: "pie",
    data: {
      labels,
      datasets: [{
        data: values,
        backgroundColor: ["#06d6a0", "#f72585", "#ffd166"],
        borderWidth: 1,
        borderColor: "#1a1a2e",
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { position: "bottom", labels: { color: "#ccc", padding: 12 } },
        tooltip: {
          callbacks: {
            label(ctx) {
              const v = ctx.parsed;
              const pct = totalMSU > 0 ? ((v / totalMSU) * 100).toFixed(1) : 0;
              return `${ctx.label}: ${v.toFixed(4)} MSU (${pct}%)`;
            },
          },
        },
      },
    },
  });
}
