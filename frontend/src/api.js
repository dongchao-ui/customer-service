const API_BASE = import.meta.env.VITE_API_BASE || "http://127.0.0.1:8000";

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });
  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || `请求失败：${response.status}`);
  }
  return response.json();
}

export const api = {
  base: API_BASE,
  login(phone) {
    return request("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ phone }),
    });
  },
  initEmbed(payload) {
    return request("/api/embed/sessions/init", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  getMessages(sessionId) {
    return request(`/api/sessions/${sessionId}/messages`);
  },
  sendMessage(sessionId, payload) {
    return request(`/api/sessions/${sessionId}/messages`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  getPanel(sessionId) {
    return request(`/api/sessions/${sessionId}/agent-panel`);
  },
  uploadImage(sessionId, file) {
    const form = new FormData();
    form.append("file", file);
    return fetch(`${API_BASE}/api/sessions/${sessionId}/images`, {
      method: "POST",
      body: form,
    }).then((response) => {
      if (!response.ok) throw new Error("图片上传失败");
      return response.json();
    });
  },
  getProducts() {
    return request("/api/products");
  },
  getSessions() {
    return request("/api/admin/sessions");
  },
  getHandoffs() {
    return request("/api/admin/handoffs");
  },
  getToolLogs() {
    return request("/api/admin/tool-logs");
  },
  getProfiles() {
    return request("/api/admin/user-profiles");
  },
  getMetrics() {
    return request("/api/admin/session-metrics");
  },
  getRisks() {
    return request("/api/admin/risk-events");
  },
  sendHumanReply(sessionId, content) {
    return request(`/api/admin/sessions/${sessionId}/human-replies`, {
      method: "POST",
      body: JSON.stringify({ content }),
    });
  },
  grantConsent(userId, consentType) {
    return request("/api/privacy/consents", {
      method: "POST",
      body: JSON.stringify({
        user_id: userId,
        consent_type: consentType,
        granted: true,
        source: "frontend",
      }),
    });
  },
};
