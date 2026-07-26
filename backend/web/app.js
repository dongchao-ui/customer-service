const state = {
  user: null,
  session: null,
  messages: [],
  panel: null,
  view: "chat",
  loading: false,
  pendingImage: "",
  adminSelectedSessionId: null,
  adminDetail: null,
};

const toolNames = {
  search_products: "商品检索",
  search_knowledge: "知识库检索",
  get_product_offer: "价格/活动查询",
  analyze_image: "图片分析",
  update_user_profile: "画像更新",
  transfer_to_human: "转人工",
};

function api(path, options = {}) {
  return fetch(path, {
    headers: options.body instanceof FormData ? {} : { "Content-Type": "application/json" },
    ...options,
  }).then(async (response) => {
    if (!response.ok) throw new Error(await response.text());
    return response.json();
  });
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;",
  })[char]);
}

function productImage(url) {
  return url || "/static/products/foundation.svg";
}

function render() {
  const root = document.querySelector("#app");
  if (!state.user || !state.session) {
    root.innerHTML = renderLogin();
    bindLogin();
    return;
  }
  root.innerHTML = `
    <div class="shell">
      <aside class="sidebar">
        <div class="brand">
          <div class="mark">B</div>
          <div><strong>美妆顾问 Agent</strong><span>售前客服平台</span></div>
        </div>
        <nav class="nav">
          <button data-view="chat" class="${state.view === "chat" ? "active" : ""}">顾客咨询</button>
          <button data-view="products" class="${state.view === "products" ? "active" : ""}">商品库</button>
          <button data-view="admin" class="${state.view === "admin" ? "active" : ""}">工作台</button>
        </nav>
        <button class="secondary" id="new-session">新 AI 会话</button>
        <div class="user-card">
          <span class="eyebrow">当前顾客</span>
          <strong>${esc(state.user.phone)}</strong>
          <small>会话 #${state.session.id}</small>
        </div>
      </aside>
      <main class="main">${renderView()}</main>
    </div>
  `;
  bindShell();
}

function renderLogin() {
  return `
    <div class="login">
      <section class="login-box">
        <div class="brand">
          <div class="mark">B</div>
          <div><strong>美妆售前客服 Agent</strong><span>真实业务导向 Demo</span></div>
        </div>
        <h1>进入顾客咨询</h1>
        <p>输入手机号即可恢复历史会话、用户画像和售前咨询上下文。真实商城里，这个页面可以作为商品详情页点击咨询后的客服组件。</p>
        <form class="login-form">
          <label>手机号</label>
          <input name="phone" value="13800000000" />
          <button class="primary">${state.loading ? "进入中..." : "进入客服"}</button>
          <div class="error" id="login-error"></div>
        </form>
      </section>
    </div>
  `;
}

function bindLogin() {
  document.querySelector(".login-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    state.loading = true;
    render();
    try {
      const phone = event.target.phone.value.trim();
      const data = await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ phone }),
      });
      Object.assign(state, {
        user: data.user,
        session: data.session,
        messages: data.messages,
        panel: data.agent_panel,
        loading: false,
      });
      render();
    } catch (error) {
      state.loading = false;
      render();
      document.querySelector("#login-error").textContent = "进入失败，请确认后端服务已启动。";
    }
  });
}

function renderView() {
  if (state.view === "products") return renderProducts();
  if (state.view === "admin") return renderAdmin();
  return renderChat();
}

function renderChat() {
  const source = state.panel?.source_product?.name || "未从商品页进入";
  const pending = state.session.handoff_status === "pending";
  return `
    <div class="workspace">
      <section class="card chat">
        <header class="header">
          <div><span class="eyebrow">顾客侧</span><h2>在线美妆顾问</h2></div>
          <span class="status ${pending ? "pending" : ""}">${pending ? "已转人工" : "AI 接待中"}</span>
        </header>
        <div class="source"><span>来源商品</span><strong>${esc(source)}</strong></div>
        <div class="messages" id="messages">
          ${state.messages.map(renderMessage).join("")}
          ${state.loading ? `<div class="bubble">顾问正在分析需求和工具结果...</div>` : ""}
        </div>
        <div class="pending-image" id="pending-image" style="${state.pendingImage ? "display:flex" : ""}">
          ${state.pendingImage ? `<img src="${esc(state.pendingImage)}" /><span>图片已添加，发送后由 Agent 判断是否调用视觉分析工具。</span>` : ""}
        </div>
        <div class="composer">
          <label class="icon">图<input type="file" id="image" accept="image/*" /></label>
          <input id="draft" ${pending ? "disabled" : ""} placeholder="${pending ? "已转人工，等待顾问回复" : "例如：混油皮黄二白想选通勤粉底"}" />
          <button id="send" class="primary" ${pending ? "disabled" : ""}>发</button>
        </div>
      </section>
      ${renderPanel()}
    </div>
  `;
}

function renderMessage(message) {
  const cls = message.sender_type === "user" ? "user" : message.sender_type === "human" ? "human" : "";
  const avatar = message.sender_type === "user" ? "客" : message.sender_type === "human" ? "人" : "AI";
  return `
    <div class="message ${cls}">
      <div class="avatar">${avatar}</div>
      <div>
        <div class="bubble">
          ${message.image_url ? `<img src="${esc(message.image_url)}" />` : ""}
          ${esc(message.content || "")}
        </div>
        ${(message.product_cards || []).map(renderProductCard).join("")}
      </div>
    </div>
  `;
}

function renderProductCard(product) {
  return `
    <article class="product-card">
      <img src="${esc(productImage(product.image_url))}" alt="${esc(product.name)}" />
      <div>
        <strong>${esc(product.name)}</strong>
        <span>${esc(product.selling_points || "")}</span>
        <div class="price">¥${esc(product.price || "")}</div>
        <small>${esc(product.promotion || "暂无活动")}</small>
      </div>
    </article>
  `;
}

function renderPanel() {
  const profile = state.panel?.profile || [];
  const logs = state.panel?.tool_logs || [];
  const recommendations = state.panel?.recommendations || [];
  return `
    <aside class="card panel">
      <header class="header"><div><span class="eyebrow">Agent 面板</span><h2>决策过程</h2></div><strong>AI</strong></header>
      <section class="section">
        <h3>用户画像</h3>
        <div class="chips">
          ${profile.length ? profile.map((item) => `<span class="chip" title="${esc(item.evidence_text || "")}">${esc(item.profile_key)}：${esc(item.profile_value)}</span>`).join("") : `<span class="muted">等待顾客提供肤质、肤色或妆效偏好</span>`}
        </div>
      </section>
      <section class="section"><h3>当前意图</h3><div class="intent">${esc(state.panel?.intent || "售前咨询")}</div></section>
      <section class="section">
        <h3>工具调用</h3>
        <div class="timeline">
          ${logs.length ? logs.map((log) => `<div class="timeline-item"><b>${esc(toolNames[log.tool_name] || log.tool_name)}</b><span>${esc(log.summary)}</span></div>`).join("") : `<span class="muted">暂无工具调用</span>`}
        </div>
      </section>
      <section class="section"><h3>推荐结果</h3>${recommendations.length ? recommendations.map(renderProductCard).join("") : `<span class="muted">等待推荐商品</span>`}</section>
      <section class="section"><h3>回复策略</h3><p class="muted">${esc(state.panel?.reply_strategy || "专业准确优先，工具查事实，大模型负责自然表达。")}</p></section>
    </aside>
  `;
}

function bindShell() {
  document.querySelectorAll("[data-view]").forEach((button) => {
    button.addEventListener("click", () => {
      state.view = button.dataset.view;
      render();
      if (state.view === "products") loadProducts();
      if (state.view === "admin") loadAdmin();
    });
  });

  document.querySelector("#new-session")?.addEventListener("click", startNewSession);

  const send = document.querySelector("#send");
  if (send) {
    send.addEventListener("click", sendMessage);
    document.querySelector("#draft").addEventListener("keydown", (event) => {
      if (event.key === "Enter") sendMessage();
    });
    document.querySelector("#image").addEventListener("change", uploadImage);
    document.querySelector("#messages").scrollTop = document.querySelector("#messages").scrollHeight;
  }

  const reply = document.querySelector("#human-send");
  if (reply) reply.addEventListener("click", sendHumanReply);
}

async function startNewSession() {
  const data = await api("/api/sessions/new", {
    method: "POST",
    body: JSON.stringify({ phone: state.user.phone }),
  });
  state.user = data.user;
  state.session = data.session;
  state.messages = data.messages;
  state.panel = data.agent_panel;
  state.view = "chat";
  state.pendingImage = "";
  render();
}

async function sendMessage() {
  const draft = document.querySelector("#draft");
  const content = draft.value.trim();
  if ((!content && !state.pendingImage) || state.loading) return;
  state.loading = true;
  render();
  const data = await api(`/api/sessions/${state.session.id}/messages`, {
    method: "POST",
    body: JSON.stringify({ content, image_url: state.pendingImage || null }),
  });
  state.messages = data.messages;
  state.panel = data.agent_panel;
  state.session = data.agent_panel.session;
  state.pendingImage = "";
  state.loading = false;
  render();
}

async function uploadImage(event) {
  const file = event.target.files[0];
  if (!file) return;
  await api("/api/privacy/consents", {
    method: "POST",
    body: JSON.stringify({ user_id: state.user.id, consent_type: "image_analysis", granted: true, source: "web" }),
  });
  const form = new FormData();
  form.append("file", file);
  const data = await api(`/api/sessions/${state.session.id}/images`, { method: "POST", body: form });
  state.pendingImage = data.image_url;
  render();
}

function renderProducts() {
  return `
    <section class="card page">
      <div class="toolbar">
        <div><span class="eyebrow">只读商品库</span><h1>模拟美妆商品</h1></div>
        <div class="search"><input id="product-search" placeholder="搜索肤质、品类、色号" /></div>
      </div>
      <div class="catalog" id="catalog"><span class="muted">加载中...</span></div>
    </section>
  `;
}

async function loadProducts() {
  const products = await api("/api/products");
  const catalog = document.querySelector("#catalog");
  const search = document.querySelector("#product-search");
  function draw() {
    const q = search.value.trim();
    const items = products.filter((product) => !q || JSON.stringify(product).includes(q));
    catalog.innerHTML = items.map((product) => `
      <article class="catalog-item">
        <img src="${esc(productImage(product.image_url))}" />
        <div>
          <span class="eyebrow">${esc(product.category)}</span>
          <h3>${esc(product.name)}</h3>
          <p>${esc(product.selling_points)}</p>
          <small>适合：${esc(product.suitable_skin_types)}</small><br />
          <small>色号/规格：${esc(product.shades)}</small><br />
          <small>活动：${esc(product.promotion)}</small>
        </div>
      </article>
    `).join("");
  }
  search.addEventListener("input", draw);
  draw();
}

function renderAdmin() {
  return `
    <div class="admin">
      <section class="card">
        <div class="toolbar"><div><span class="eyebrow">客服工作台</span><h1>转人工会话</h1></div><button class="secondary" id="admin-refresh">刷新</button></div>
        <div class="list" id="handoffs"><span class="muted">加载中...</span></div>
      </section>
      <section class="card">
        <div class="toolbar"><div><span class="eyebrow">人工接待</span><h1>会话详情</h1></div><button class="secondary" id="admin-refresh-detail">刷新详情</button></div>
        <div id="handoff-detail">${renderHandoffDetail()}</div>
      </section>
      <section class="card admin-wide">
        <div class="toolbar"><div><span class="eyebrow">运营后台</span><h1>日志与指标</h1></div></div>
        <div class="metrics" id="metrics"></div>
        <div class="list" id="logs"></div>
      </section>
    </div>
  `;
}

function renderHandoffDetail() {
  const detail = state.adminDetail;
  if (!detail) {
    return `<div class="empty-detail">请先在左侧选择一个转人工会话，人工客服会在这里看到完整聊天记录、用户画像和工具调用。</div>`;
  }
  const session = detail.session;
  const messages = detail.messages || [];
  const profile = detail.agent_panel?.profile || [];
  const tools = detail.agent_panel?.tool_logs || [];
  return `
    <div class="handoff-meta">
      <div><span class="eyebrow">会话</span><strong>#${session.id}</strong></div>
      <div><span class="eyebrow">状态</span><strong>${session.handoff_status === "pending" ? "等待人工" : "AI 接待中"}</strong></div>
      <div><span class="eyebrow">来源商品</span><strong>${esc(session.source_product_name || "无")}</strong></div>
    </div>
    <div class="agent-context">
      <div>
        <h3>用户画像</h3>
        <div class="chips">
          ${profile.length ? profile.map((item) => `<span class="chip">${esc(item.profile_key)}：${esc(item.profile_value)}</span>`).join("") : `<span class="muted">暂无画像</span>`}
        </div>
      </div>
      <div>
        <h3>最近工具</h3>
        <div class="compact-tools">
          ${tools.length ? tools.slice(0, 4).map((item) => `<span>${esc(toolNames[item.tool_name] || item.tool_name)}：${esc(item.summary || "")}</span>`).join("") : `<span class="muted">暂无工具调用</span>`}
        </div>
      </div>
    </div>
    <div class="handoff-messages" id="handoff-messages">
      ${messages.map(renderAdminMessage).join("")}
    </div>
    <div class="reply">
      <label>给会话 #${session.id} 发送人工回复</label>
      <textarea id="human-reply" placeholder="输入人工回复内容，顾客侧会通过轮询收到"></textarea>
      <button class="primary" id="human-send">发送人工回复</button>
    </div>
  `;
}

function renderAdminMessage(message) {
  const label = message.sender_type === "user" ? "顾客" : message.sender_type === "human" ? "人工" : "AI";
  return `
    <div class="admin-message ${message.sender_type}">
      <div class="admin-message-head">
        <b>${label}</b>
        <small>${esc(message.created_at || "")}</small>
      </div>
      <div class="admin-message-body">
        ${message.image_url ? `<img src="${esc(message.image_url)}" />` : ""}
        ${esc(message.content || "")}
      </div>
      ${(message.product_cards || []).map(renderProductCard).join("")}
    </div>
  `;
}

async function loadAdmin() {
  const [sessions, handoffs, logs, profiles, metrics, risks] = await Promise.all([
    api("/api/admin/sessions"),
    api("/api/admin/handoffs"),
    api("/api/admin/tool-logs"),
    api("/api/admin/user-profiles"),
    api("/api/admin/session-metrics"),
    api("/api/admin/risk-events"),
  ]);
  if (!state.adminSelectedSessionId && handoffs.length) {
    state.adminSelectedSessionId = handoffs[0].session_id;
  }
  document.querySelector("#handoffs").innerHTML = handoffs.length ? handoffs.map((item) => `
    <button class="row handoff-row ${state.adminSelectedSessionId === item.session_id ? "selected" : ""}" data-session-id="${item.session_id}">
      <b>会话 #${item.session_id}</b>
      <span>${esc(item.phone)}</span>
      <small>${esc(item.reason)}</small>
    </button>
  `).join("") : `<div class="row muted">暂无转人工会话</div>`;
  const avg = metrics.length ? Math.round(metrics.reduce((sum, item) => sum + (item.response_time_ms || 0), 0) / metrics.length) : 0;
  document.querySelector("#metrics").innerHTML = `
    <div><b>${sessions.length}</b><span>会话</span></div>
    <div><b>${avg}ms</b><span>平均响应</span></div>
    <div><b>${metrics.filter((item) => item.handoff_triggered).length}</b><span>转人工</span></div>
    <div><b>${risks.length}</b><span>风险事件</span></div>
  `;
  document.querySelector("#logs").innerHTML = [
    ...logs.slice(0, 8).map((item) => `<div class="row"><b>${esc(toolNames[item.tool_name] || item.tool_name)}</b><small>${esc(item.summary)}</small></div>`),
    ...profiles.slice(0, 6).map((item) => `<div class="row"><b>${esc(item.phone)}</b><small>${esc(item.profile_key)}：${esc(item.profile_value)}</small></div>`),
    ...risks.slice(0, 6).map((item) => `<div class="row"><b>${esc(item.severity)}</b><small>${esc(item.description)}</small></div>`),
  ].join("") || `<div class="row muted">暂无后台数据</div>`;
  document.querySelector("#admin-refresh")?.addEventListener("click", loadAdmin);
  document.querySelector("#admin-refresh-detail")?.addEventListener("click", loadSelectedHandoffDetail);
  document.querySelectorAll(".handoff-row").forEach((button) => {
    button.addEventListener("click", async () => {
      state.adminSelectedSessionId = Number(button.dataset.sessionId);
      await loadSelectedHandoffDetail();
      await loadAdmin();
    });
  });
  if (state.adminSelectedSessionId) {
    await loadSelectedHandoffDetail();
  }
}

async function sendHumanReply() {
  const textarea = document.querySelector("#human-reply");
  const content = textarea.value.trim();
  if (!content) return;
  const targetSessionId = state.adminSelectedSessionId || state.adminDetail?.session?.id;
  if (!targetSessionId) return;
  await api(`/api/admin/sessions/${targetSessionId}/human-replies`, {
    method: "POST",
    body: JSON.stringify({ content }),
  });
  textarea.value = "";
  await loadSelectedHandoffDetail();
  if (state.session?.id === targetSessionId) {
    state.messages = await api(`/api/sessions/${state.session.id}/messages`);
    state.panel = await api(`/api/sessions/${state.session.id}/agent-panel`);
    state.session = state.panel.session;
  }
  render();
  if (state.view === "admin") loadAdmin();
}

async function loadSelectedHandoffDetail() {
  if (!state.adminSelectedSessionId) return;
  state.adminDetail = await api(`/api/admin/sessions/${state.adminSelectedSessionId}`);
  const holder = document.querySelector("#handoff-detail");
  if (holder) {
    holder.innerHTML = renderHandoffDetail();
    document.querySelector("#human-send")?.addEventListener("click", sendHumanReply);
    const box = document.querySelector("#handoff-messages");
    if (box) box.scrollTop = box.scrollHeight;
  }
}

window.setInterval(async () => {
  if (!state.session || state.session.handoff_status !== "pending" || state.view !== "chat") return;
  state.messages = await api(`/api/sessions/${state.session.id}/messages`);
  state.panel = await api(`/api/sessions/${state.session.id}/agent-panel`);
  state.session = state.panel.session;
  render();
}, 3000);

render();
