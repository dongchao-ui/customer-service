import React, { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Bot,
  Boxes,
  BrainCircuit,
  ClipboardList,
  ImagePlus,
  LayoutDashboard,
  LogOut,
  MessageCircle,
  PanelRight,
  Phone,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  UserRound,
} from "lucide-react";
import { api } from "./api";
import "./styles.css";

function cx(...items) {
  return items.filter(Boolean).join(" ");
}

function App() {
  const [user, setUser] = useState(null);
  const [session, setSession] = useState(null);
  const [messages, setMessages] = useState([]);
  const [panel, setPanel] = useState(null);
  const [view, setView] = useState("chat");
  const [loading, setLoading] = useState(false);

  async function hydrate(data) {
    setUser(data.user);
    setSession(data.session);
    setMessages(data.messages || []);
    setPanel(data.agent_panel || null);
  }

  async function refresh() {
    if (!session) return;
    const [nextMessages, nextPanel] = await Promise.all([
      api.getMessages(session.id),
      api.getPanel(session.id),
    ]);
    setMessages(nextMessages);
    setPanel(nextPanel);
    setSession(nextPanel.session);
  }

  useEffect(() => {
    if (!session || session.handoff_status !== "pending") return;
    const id = window.setInterval(refresh, 3000);
    return () => window.clearInterval(id);
  }, [session?.id, session?.handoff_status]);

  if (!user || !session) {
    return <LoginScreen onLogin={hydrate} />;
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Sparkles size={20} /></div>
          <div>
            <strong>美妆顾问 Agent</strong>
            <span>售前客服平台</span>
          </div>
        </div>

        <nav className="nav">
          <button className={cx(view === "chat" && "active")} onClick={() => setView("chat")}>
            <MessageCircle size={18} /> 顾客咨询
          </button>
          <button className={cx(view === "products" && "active")} onClick={() => setView("products")}>
            <Boxes size={18} /> 商品库
          </button>
          <button className={cx(view === "admin" && "active")} onClick={() => setView("admin")}>
            <LayoutDashboard size={18} /> 工作台
          </button>
        </nav>

        <div className="sidebar-card">
          <span className="eyebrow">当前顾客</span>
          <strong>{user.phone}</strong>
          <small>会话 #{session.id}</small>
        </div>
        <button className="ghost-action" onClick={() => window.location.reload()}>
          <LogOut size={16} /> 退出
        </button>
      </aside>

      <main className="main">
        {view === "chat" && (
          <ChatWorkspace
            user={user}
            session={session}
            setSession={setSession}
            messages={messages}
            setMessages={setMessages}
            panel={panel}
            setPanel={setPanel}
            loading={loading}
            setLoading={setLoading}
          />
        )}
        {view === "products" && <ProductsView />}
        {view === "admin" && <AdminView activeSession={session} onRefreshChat={refresh} />}
      </main>
    </div>
  );
}

function LoginScreen({ onLogin }) {
  const [phone, setPhone] = useState("13800000000");
  const [loading, setLoading] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setLoading(true);
    try {
      const data = await api.login(phone);
      await onLogin(data);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-screen">
      <section className="login-panel">
        <div className="brand hero-brand">
          <div className="brand-mark"><Sparkles size={24} /></div>
          <div>
            <strong>美妆售前客服 Agent</strong>
            <span>真实业务导向 Demo</span>
          </div>
        </div>
        <h1>进入顾客咨询</h1>
        <p>输入手机号即可恢复历史会话、用户画像和售前咨询上下文。</p>
        <form onSubmit={submit} className="login-form">
          <label>手机号</label>
          <div className="input-with-icon">
            <Phone size={18} />
            <input value={phone} onChange={(event) => setPhone(event.target.value)} placeholder="请输入手机号" />
          </div>
          <button className="primary-button" disabled={loading}>
            {loading ? "进入中..." : "进入客服"}
          </button>
        </form>
        <div className="embed-note">
          <ShieldCheck size={18} />
          <span>真实商城可从商品详情页打开该客服组件，并传入当前商品上下文。</span>
        </div>
      </section>
    </div>
  );
}

function ChatWorkspace({ user, session, setSession, messages, setMessages, panel, setPanel, loading, setLoading }) {
  const [draft, setDraft] = useState("");
  const [imageUrl, setImageUrl] = useState("");
  const scrollRef = useRef(null);

  useEffect(() => {
    scrollRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  async function send() {
    if ((!draft.trim() && !imageUrl) || loading) return;
    const payload = { content: draft.trim(), image_url: imageUrl || null };
    setDraft("");
    setImageUrl("");
    setLoading(true);
    try {
      const data = await api.sendMessage(session.id, payload);
      setMessages(data.messages);
      setPanel(data.agent_panel);
      setSession(data.agent_panel.session);
    } finally {
      setLoading(false);
    }
  }

  async function upload(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    await api.grantConsent(user.id, "image_analysis");
    const data = await api.uploadImage(session.id, file);
    setImageUrl(data.image_url);
  }

  return (
    <div className="workspace-grid">
      <section className="chat-card">
        <header className="pane-header">
          <div>
            <span className="eyebrow">顾客侧</span>
            <h2>在线美妆顾问</h2>
          </div>
          <StatusBadge status={session.handoff_status} />
        </header>

        <div className="source-strip">
          <span>来源商品</span>
          <strong>{panel?.source_product?.name || "未从商品页进入"}</strong>
        </div>

        <div className="messages">
          {messages.map((message) => (
            <MessageBubble key={message.id} message={message} />
          ))}
          {loading && <div className="typing">顾问正在分析需求和工具结果...</div>}
          <div ref={scrollRef} />
        </div>

        {imageUrl && (
          <div className="pending-image">
            <img src={`${api.base}${imageUrl}`} alt="待发送图片" />
            <span>图片已添加，发送后会由 Agent 判断是否调用视觉分析工具。</span>
          </div>
        )}

        <div className="composer">
          <label className="icon-button" title="上传图片">
            <ImagePlus size={20} />
            <input type="file" accept="image/*" onChange={upload} />
          </label>
          <input
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") send();
            }}
            placeholder={session.handoff_status === "pending" ? "已转人工，等待顾问回复" : "请输入咨询内容，例如：混油皮黄二白想选通勤粉底"}
            disabled={session.handoff_status === "pending"}
          />
          <button className="send-button" onClick={send} disabled={loading || session.handoff_status === "pending"}>
            <Send size={19} />
          </button>
        </div>
      </section>

      <AgentPanel panel={panel} />
    </div>
  );
}

function MessageBubble({ message }) {
  const role = message.sender_type;
  const isUser = role === "user";
  const isHuman = role === "human";
  return (
    <div className={cx("message-row", isUser && "from-user")}>
      <div className="avatar">{isUser ? <UserRound size={18} /> : isHuman ? <PanelRight size={18} /> : <Bot size={18} />}</div>
      <div className="message-stack">
        <div className={cx("bubble", isUser && "user-bubble", isHuman && "human-bubble")}>
          {message.image_url && <img className="message-image" src={`${api.base}${message.image_url}`} alt="用户上传" />}
          {message.content}
        </div>
        {!!message.product_cards?.length && <ProductCards products={message.product_cards} compact />}
      </div>
    </div>
  );
}

function ProductCards({ products, compact = false }) {
  return (
    <div className={cx("product-cards", compact && "compact")}>
      {products.map((product) => (
        <article className="product-card" key={product.id}>
          <img src={`${api.base}${product.image_url}`} alt={product.name} />
          <div>
            <strong>{product.name}</strong>
            <span>{product.selling_points}</span>
            <div className="product-meta">
              <b>¥{product.price}</b>
              <small>{product.promotion || "暂无活动"}</small>
            </div>
            <button type="button">查看商品</button>
          </div>
        </article>
      ))}
    </div>
  );
}

function AgentPanel({ panel }) {
  const profile = panel?.profile || [];
  const logs = panel?.tool_logs || [];
  const recommendations = panel?.recommendations || [];

  return (
    <aside className="agent-panel">
      <header className="pane-header">
        <div>
          <span className="eyebrow">Agent 面板</span>
          <h2>决策过程</h2>
        </div>
        <BrainCircuit size={22} />
      </header>

      <section className="panel-section">
        <h3>用户画像</h3>
        <div className="chips">
          {profile.length === 0 && <span className="muted">等待顾客提供肤质、肤色或妆效偏好</span>}
          {profile.map((item) => (
            <span className="chip" key={item.id} title={item.evidence_text || ""}>
              {item.profile_key}：{item.profile_value}
            </span>
          ))}
        </div>
      </section>

      <section className="panel-section">
        <h3>当前意图</h3>
        <div className="intent-card">{panel?.intent || "售前咨询"}</div>
      </section>

      <section className="panel-section">
        <h3>工具调用</h3>
        <div className="timeline">
          {logs.length === 0 && <span className="muted">暂无工具调用</span>}
          {logs.map((log) => (
            <div className="timeline-item" key={log.id}>
              <b>{toolLabel(log.tool_name)}</b>
              <span>{log.summary}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="panel-section">
        <h3>推荐结果</h3>
        {recommendations.length ? <ProductCards products={recommendations} /> : <span className="muted">等待推荐商品</span>}
      </section>

      <section className="panel-section">
        <h3>回复策略</h3>
        <p>{panel?.reply_strategy}</p>
      </section>
    </aside>
  );
}

function ProductsView() {
  const [products, setProducts] = useState([]);
  const [query, setQuery] = useState("");
  useEffect(() => {
    api.getProducts().then(setProducts);
  }, []);
  const filtered = useMemo(() => {
    if (!query) return products;
    return products.filter((product) => JSON.stringify(product).includes(query));
  }, [products, query]);

  return (
    <section className="page-panel">
      <header className="page-title">
        <div>
          <span className="eyebrow">只读商品库</span>
          <h1>模拟美妆商品</h1>
        </div>
        <div className="search-box">
          <Search size={18} />
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索肤质、品类、色号" />
        </div>
      </header>
      <div className="catalog-grid">
        {filtered.map((product) => (
          <article className="catalog-card" key={product.id}>
            <img src={`${api.base}${product.image_url}`} alt={product.name} />
            <div>
              <span className="eyebrow">{product.category}</span>
              <h3>{product.name}</h3>
              <p>{product.selling_points}</p>
              <div className="catalog-lines">
                <span>适合：{product.suitable_skin_types}</span>
                <span>色号/规格：{product.shades}</span>
                <span>活动：{product.promotion}</span>
              </div>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}

function AdminView({ activeSession, onRefreshChat }) {
  const [data, setData] = useState({ sessions: [], handoffs: [], logs: [], profiles: [], metrics: [], risks: [] });
  const [reply, setReply] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [handoffMessages, setHandoffMessages] = useState([]);
  const [newMsgSessions, setNewMsgSessions] = useState(new Set());
  const pollRef = useRef(null);

  async function load() {
    const [sessions, handoffs, logs, profiles, metrics, risks] = await Promise.all([
      api.getSessions(),
      api.getHandoffs(),
      api.getToolLogs(),
      api.getProfiles(),
      api.getMetrics(),
      api.getRisks(),
    ]);
    setData({ sessions, handoffs, logs, profiles, metrics, risks });
  }

  useEffect(() => {
    load();
    const id = window.setInterval(load, 5000);
    return () => window.clearInterval(id);
  }, []);

  // Poll messages for selected session
  useEffect(() => {
    if (selectedId === null) return;
    async function fetchMsgs() {
      const msgs = await api.getMessages(selectedId);
      // Check for new messages since last poll
      setHandoffMessages((prev) => {
        if (prev.length > 0 && prev.length < msgs.length) {
          // New message arrived while viewing
        }
        return msgs;
      });
    }
    fetchMsgs();
    const id = window.setInterval(fetchMsgs, 3000);
    return () => window.clearInterval(id);
  }, [selectedId]);

  // Track new messages for each session
  useEffect(() => {
    const counts = {};
    data.handoffs.forEach((h) => { counts[h.session_id] = 0; });
    // Count messages per session
    const unread = new Set();
    data.handoffs.forEach((h) => {
      if (h.session_id !== selectedId && h.status === "pending") {
        unread.add(h.session_id);
      }
    });
    setNewMsgSessions(unread);
  }, [data.handoffs, selectedId]);

  async function selectSession(sessionId) {
    setSelectedId(sessionId);
    setNewMsgSessions((prev) => {
      const next = new Set(prev);
      next.delete(sessionId);
      return next;
    });
    const msgs = await api.getMessages(sessionId);
    setHandoffMessages(msgs);
  }

  async function sendHumanReply() {
    if (!reply.trim() || selectedId === null) return;
    await api.sendHumanReply(selectedId, reply.trim());
    setReply("");
    const [msgs, _] = await Promise.all([api.getMessages(selectedId), load()]);
    setHandoffMessages(msgs);
    onRefreshChat();
  }

  return (
    <section className="admin-grid">
      <div className="page-panel">
        <header className="page-title">
          <div>
            <span className="eyebrow">?????</span>
            <h1>????? ({data.handoffs.filter((h) => h.status === "pending").length})</h1>
          </div>
          <button className="secondary-button" onClick={load}>??</button>
        </header>
        <div className="table-list">
          {data.handoffs.map((item) => (
            <div
              className={"table-row" + (item.session_id === selectedId ? " active" : "") + (newMsgSessions.has(item.session_id) ? " has-new" : "")}
              key={item.id}
              onClick={() => selectSession(item.session_id)}
              style={{ cursor: "pointer" }}
            >
              <b>?? #{item.session_id}</b>
              <span>{item.phone}</span>
              <small>{item.reason}</small>
              {newMsgSessions.has(item.session_id) && <span className="badge-new">???</span>}
            </div>
          ))}
          {data.handoffs.length === 0 && <div className="empty">???????</div>}
        </div>
      </div>

      {selectedId !== null && (
        <div className="page-panel">
          <header className="page-title">
            <div>
              <span className="eyebrow">?? #{selectedId}</span>
              <h1>????</h1>
            </div>
          </header>
          <div className="handoff-messages">
            {handoffMessages.map((msg) => (
              <div className={"msg-row " + msg.sender_type} key={msg.id}>
                <span className="msg-sender">{msg.sender_type === "user" ? "??" : msg.sender_type === "human" ? "??" : "AI"}</span>
                <span className="msg-content">{msg.content}</span>
                <span className="msg-time">{msg.created_at ? msg.created_at.slice(11, 19) : ""}</span>
              </div>
            ))}
            {handoffMessages.length === 0 && <div className="empty">????</div>}
          </div>
          <div className="human-reply-box">
            <label>????</label>
            <textarea value={reply} onChange={(event) => setReply(event.target.value)} placeholder="????????" />
            <button className="primary-button" onClick={sendHumanReply}>??????</button>
          </div>
        </div>
      )}

      {selectedId === null && (
        <div className="page-panel">
          <header className="page-title">
            <div>
              <span className="eyebrow">??</span>
              <h1>??????</h1>
            </div>
          </header>
          <div className="empty">??????????????????</div>
        </div>
      )}

      <div className="page-panel">
        <header className="page-title">
          <div>
            <span className="eyebrow">????</span>
            <h1>?????</h1>
          </div>
          <ClipboardList size={22} />
        </header>
        <MetricStrip metrics={data.metrics} sessions={data.sessions} risks={data.risks} />
        <div className="admin-columns">
          <MiniList title="????" items={data.logs} render={(item) => toolLabel(item.tool_name) + " ? " + item.summary} />
          <MiniList title="????" items={data.profiles} render={(item) => item.phone + " ? " + item.profile_key + "?" + item.profile_value} />
          <MiniList title="????" items={data.risks} render={(item) => item.severity + " ? " + item.description} />
        </div>
      </div>
    </section>
  );
}

function MiniList({ title, items, render }) {
  return (
    <section className="mini-list">
      <h3>{title}</h3>
      {items.slice(0, 8).map((item) => (
        <div className="mini-row" key={`${title}-${item.id}`}>{render(item)}</div>
      ))}
      {items.length === 0 && <span className="muted">暂无数据</span>}
    </section>
  );
}

function StatusBadge({ status }) {
  if (status === "pending") return <span className="status danger">已转人工</span>;
  return <span className="status">AI 接待中</span>;
}

function toolLabel(name) {
  const map = {
    search_products: "商品检索",
    search_knowledge: "知识库检索",
    get_product_offer: "价格/活动查询",
    analyze_image: "图片分析",
    update_user_profile: "画像更新",
    transfer_to_human: "转人工",
  };
  return map[name] || name;
}

createRoot(document.getElementById("root")).render(<App />);
