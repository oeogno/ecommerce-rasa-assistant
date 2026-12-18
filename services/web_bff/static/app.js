(() => {
  "use strict";

  const SESSION_KEY = "ecommerce-cs-session";
  const SESSIONS_KEY = "ecommerce-cs-sessions";
  const SESSION_PATTERN = /^[A-Za-z0-9][A-Za-z0-9_-]{7,127}$/;
  const MAX_INPUT_HEIGHT = 160;

  const els = {
    welcome: document.getElementById("welcome"),
    messages: document.getElementById("messages"),
    typing: document.getElementById("typing"),
    scroll: document.getElementById("chat-scroll"),
    form: document.getElementById("chat-form"),
    input: document.getElementById("message-input"),
    send: document.getElementById("send-button"),
    newChat: document.getElementById("new-chat"),
    status: document.getElementById("service-status"),
    statusText: document.getElementById("status-text"),
    toast: document.getElementById("toast"),
    historyList: document.getElementById("history-list"),
    historyEmpty: document.getElementById("history-empty"),
  };

  let sessionId = loadSession();
  let busy = false;
  let toastTimer = null;

  function createSessionId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    return `s-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
  }

  function saveSession(id) {
    try {
      window.localStorage.setItem(SESSION_KEY, id);
    } catch (_) {
      // Private browsing may reject localStorage; the in-memory id still works.
    }
  }

  function loadSession() {
    try {
      const saved = window.localStorage.getItem(SESSION_KEY);
      if (saved && SESSION_PATTERN.test(saved)) {
        return saved;
      }
    } catch (_) {
      // Fall through to a fresh id.
    }
    const id = createSessionId();
    saveSession(id);
    return id;
  }

  function loadSessions() {
    try {
      const raw = window.localStorage.getItem(SESSIONS_KEY);
      const parsed = raw ? JSON.parse(raw) : {};
      return parsed && typeof parsed === "object" && !Array.isArray(parsed)
        ? parsed
        : {};
    } catch (_) {
      return {};
    }
  }

  function saveSessions(sessions) {
    try {
      window.localStorage.setItem(SESSIONS_KEY, JSON.stringify(sessions));
    } catch (_) {
      // Private browsing may reject localStorage; history stays in memory only.
    }
  }

  function formatTime(timestamp) {
    try {
      const date = new Date(timestamp || Date.now());
      const now = new Date();
      const hm = `${String(date.getHours()).padStart(2, "0")}:${String(
        date.getMinutes()
      ).padStart(2, "0")}`;
      return date.toDateString() === now.toDateString()
        ? hm
        : `${date.getMonth() + 1}/${date.getDate()} ${hm}`;
    } catch (_) {
      return "";
    }
  }

  function pushMessage(record) {
    const sessions = loadSessions();
    const current = sessions[sessionId] || {
      title: "",
      updatedAt: Date.now(),
      messages: [],
    };
    if (!current.title && record.role === "user" && record.text) {
      current.title = record.text.slice(0, 24);
    }
    current.messages.push(record);
    current.updatedAt = Date.now();
    sessions[sessionId] = current;
    saveSessions(sessions);
    renderHistory();
  }

  function scrollToBottom(force = false) {
    window.requestAnimationFrame(() => {
      const distance =
        els.scroll.scrollHeight - els.scroll.scrollTop - els.scroll.clientHeight;
      if (force || distance < 160) {
        els.scroll.scrollTop = els.scroll.scrollHeight;
      }
    });
  }

  function hideWelcome() {
    if (els.welcome && !els.welcome.hidden) {
      els.welcome.hidden = true;
    }
  }

  function setBusy(value) {
    busy = value;
    els.send.disabled = value;
    els.newChat.disabled = value;
    els.form.setAttribute("aria-busy", String(value));
  }

  function showTyping(value) {
    els.typing.hidden = !value;
    if (value) {
      scrollToBottom(true);
    }
  }

  function showToast(text) {
    window.clearTimeout(toastTimer);
    els.toast.textContent = text;
    els.toast.classList.add("is-visible");
    toastTimer = window.setTimeout(() => {
      els.toast.classList.remove("is-visible");
    }, 1800);
  }

  function setStatus(state, text, detail = "") {
    els.status.className = `status status--${state}`;
    els.statusText.textContent = text;
    els.status.title = detail || text;
  }

  function resizeInput() {
    els.input.style.height = "auto";
    els.input.style.height = `${Math.min(
      els.input.scrollHeight,
      MAX_INPUT_HEIGHT
    )}px`;
  }

  function appendUser(text, persist = true) {
    const row = document.createElement("div");
    row.className = "message message--user";

    const bubble = document.createElement("div");
    bubble.className = "bubble";
    const paragraph = document.createElement("p");
    paragraph.className = "bubble-text";
    paragraph.textContent = text;
    bubble.append(paragraph);
    row.append(bubble);

    els.messages.append(row);
    scrollToBottom(true);

    if (persist) {
      pushMessage({ role: "user", text });
    }
  }

  function appendBot(text, buttons = [], image = null, isError = false, persist = true) {
    if (!text && !buttons.length && !image) {
      return;
    }

    const row = document.createElement("div");
    row.className = "message message--bot";

    const avatar = document.createElement("span");
    avatar.className = "avatar avatar--bot";
    avatar.textContent = "柚";
    avatar.setAttribute("aria-hidden", "true");

    const bubble = document.createElement("div");
    bubble.className = `bubble${isError ? " bubble--error" : ""}`;

    if (text) {
      const paragraph = document.createElement("p");
      paragraph.className = "bubble-text";
      paragraph.textContent = text;
      bubble.append(paragraph);
    }

    if (image) {
      const picture = document.createElement("img");
      picture.className = "bubble-image";
      picture.src = image;
      picture.alt = "客服消息图片";
      picture.loading = "lazy";
      picture.referrerPolicy = "no-referrer";
      bubble.append(picture);
    }

    if (buttons.length) {
      const quickReplies = document.createElement("div");
      quickReplies.className = "quick-replies";
      for (const button of buttons) {
        const quickReply = document.createElement("button");
        quickReply.type = "button";
        quickReply.className = "quick-reply";
        quickReply.textContent = button.title;
        quickReply.addEventListener("click", () => sendMessage(button.payload));
        quickReplies.append(quickReply);
      }
      bubble.append(quickReplies);
    }

    row.append(avatar, bubble);
    els.messages.append(row);
    scrollToBottom(true);

    if (persist) {
      pushMessage({ role: "bot", text, buttons, image, isError });
    }
  }

  function renderBotMessages(messages) {
    const texts = [];
    const buttons = [];
    const seen = new Set();
    let image = null;

    for (const message of messages) {
      if (!message || typeof message !== "object") {
        continue;
      }
      if (typeof message.text === "string" && message.text.trim()) {
        texts.push(message.text.trim());
      }
      if (Array.isArray(message.buttons)) {
        for (const button of message.buttons) {
          if (!button || typeof button.title !== "string") {
            continue;
          }
          const title = button.title.trim();
          const payload =
            typeof button.payload === "string" && button.payload.trim()
              ? button.payload.trim()
              : title;
          const key = `${title}\u0000${payload}`;
          if (!title || seen.has(key)) {
            continue;
          }
          seen.add(key);
          buttons.push({ title, payload });
        }
      }
      if (!image && typeof message.image === "string" && message.image.trim()) {
        image = message.image.trim();
      }
    }

    const text = texts.join("\n\n");
    if (text || buttons.length || image) {
      appendBot(text, buttons, image);
    } else {
      appendBot("抱歉，我没有收到有效回复，请稍后再试。", [], null, true);
    }
  }

  async function fetchWithTimeout(url, options = {}, timeoutMs = 70000) {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), timeoutMs);
    try {
      return await fetch(url, { ...options, signal: controller.signal });
    } finally {
      window.clearTimeout(timer);
    }
  }

  async function readJson(response) {
    try {
      return await response.json();
    } catch (_) {
      return null;
    }
  }

  function formatHttpError(data, status) {
    const detail = data && data.detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail.trim();
    }
    if (Array.isArray(detail)) {
      const parts = detail
        .map((item) => (item && typeof item.msg === "string" ? item.msg : ""))
        .filter(Boolean);
      if (parts.length) {
        return `请求格式有误：${parts.join("；")}`;
      }
    }
    return `请求失败（HTTP ${status}），请稍后重试。`;
  }

  async function sendMessage(raw) {
    if (busy) {
      return;
    }
    const message = String(raw || "").trim();
    if (!message) {
      return;
    }

    hideWelcome();
    appendUser(message);
    setBusy(true);
    showTyping(true);

    try {
      const response = await fetchWithTimeout(
        "/api/chat",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: sessionId, message }),
        },
        70000
      );
      const data = await readJson(response);
      if (!response.ok) {
        throw new Error(formatHttpError(data, response.status));
      }
      renderBotMessages(
        data && Array.isArray(data.messages) ? data.messages : []
      );
    } catch (error) {
      if (error && error.name === "AbortError") {
        appendBot("请求超时，请稍后重试。", [], null, true);
      } else {
        const text =
          error instanceof Error && error.message
            ? error.message
            : "网络连接失败，请检查服务是否已启动。";
        appendBot(text, [], null, true);
      }
    } finally {
      showTyping(false);
      setBusy(false);
      els.input.focus();
    }
  }

  async function checkHealth() {
    try {
      const response = await fetchWithTimeout(
        "/api/health",
        { cache: "no-store" },
        5000
      );
      const data = await readJson(response);
      if (!response.ok || !data) {
        setStatus("error", "服务连接失败", "健康检查请求失败");
        return;
      }
      if (data.status === "ok") {
        setStatus("ok", "服务正常");
        return;
      }
      const details = [];
      if (data.rasa !== "ok") {
        details.push("对话服务异常");
      }
      if (data.ai_service !== "ok") {
        details.push("知识库服务异常");
      }
      setStatus(
        "degraded",
        "部分服务降级",
        details.join("；") || "部分依赖服务不可用"
      );
    } catch (_) {
      setStatus(
        "error",
        "服务连接失败",
        "请确认 Web BFF、Rasa 和 AI Service 已启动"
      );
    }
  }

  function renderHistory() {
    const sessions = loadSessions();
    const items = Object.keys(sessions)
      .map((id) => ({ id, ...sessions[id] }))
      .filter((item) => Array.isArray(item.messages) && item.messages.length)
      .sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0));

    els.historyList.replaceChildren();
    els.historyEmpty.hidden = items.length > 0;

    for (const item of items) {
      const li = document.createElement("li");
      li.className =
        "history-item" + (item.id === sessionId ? " is-active" : "");

      const main = document.createElement("button");
      main.type = "button";
      main.className = "history-item__main";
      main.title = item.title || "新对话";

      const title = document.createElement("span");
      title.className = "history-item__title";
      title.textContent = item.title || "新对话";

      const meta = document.createElement("span");
      meta.className = "history-item__meta";
      meta.textContent = formatTime(item.updatedAt);

      main.append(title, meta);
      main.addEventListener("click", () => switchSession(item.id));

      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "history-item__delete";
      remove.textContent = "×";
      remove.title = "删除该对话";
      remove.setAttribute("aria-label", "删除该对话");
      remove.addEventListener("click", (event) => {
        event.stopPropagation();
        deleteSession(item.id);
      });

      li.append(main, remove);
      els.historyList.append(li);
    }
  }

  function switchSession(id) {
    if (busy) {
      return;
    }
    sessionId = id;
    saveSession(sessionId);
    els.messages.replaceChildren();
    const sessions = loadSessions();
    const session = sessions[id];
    els.welcome.hidden = !!(session && session.messages && session.messages.length);
    if (session && Array.isArray(session.messages)) {
      for (const record of session.messages) {
        if (record.role === "user") {
          appendUser(record.text || "", false);
        } else {
          appendBot(
            record.text || "",
            record.buttons || [],
            record.image || null,
            record.isError === true,
            false
          );
        }
      }
    }
    scrollToBottom(true);
    renderHistory();
    els.input.focus();
  }

  function deleteSession(id) {
    const sessions = loadSessions();
    delete sessions[id];
    saveSessions(sessions);

    if (id === sessionId) {
      const remaining = Object.keys(sessions)
        .filter(
          (key) =>
            sessions[key] &&
            sessions[key].messages &&
            sessions[key].messages.length
        )
        .sort(
          (a, b) => (sessions[b].updatedAt || 0) - (sessions[a].updatedAt || 0)
        );
      if (remaining.length) {
        switchSession(remaining[0]);
        return;
      }
      sessionId = createSessionId();
      saveSession(sessionId);
      els.messages.replaceChildren();
      els.welcome.hidden = false;
    }
    renderHistory();
  }

  function startNewChat() {
    if (busy) {
      return;
    }
    sessionId = createSessionId();
    saveSession(sessionId);
    els.messages.replaceChildren();
    els.welcome.hidden = false;
    els.input.value = "";
    resizeInput();
    els.scroll.scrollTo({ top: 0, behavior: "smooth" });
    renderHistory();
    showToast("已开始新对话");
    els.input.focus();
  }

  function init() {
    els.form.addEventListener("submit", (event) => {
      event.preventDefault();
      const message = els.input.value.trim();
      if (!message) {
        return;
      }
      els.input.value = "";
      resizeInput();
      sendMessage(message);
    });

    els.input.addEventListener("input", resizeInput);
    els.input.addEventListener("keydown", (event) => {
      if (
        event.key === "Enter" &&
        !event.shiftKey &&
        !event.isComposing &&
        event.keyCode !== 229
      ) {
        event.preventDefault();
        els.form.requestSubmit();
      }
    });

    els.welcome.addEventListener("click", (event) => {
      const target = event.target;
      if (!(target instanceof Element)) {
        return;
      }
      const trigger = target.closest("[data-message]");
      if (!trigger) {
        return;
      }
      const message = trigger.getAttribute("data-message");
      if (message) {
        sendMessage(message);
      }
    });

    els.newChat.addEventListener("click", startNewChat);

    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") {
        checkHealth();
      }
    });

    resizeInput();
    renderHistory();
    checkHealth();
    window.setInterval(checkHealth, 30000);
    els.input.focus();
  }

  init();
})();
