const API = "/api";

const state = {
    sending: false,
    messagesEl: null,
    inputEl: null,
    sendEl: null,
    eventSource: null,
};

function scrollToBottom() {
    if (state.messagesEl) {
        state.messagesEl.scrollTop = state.messagesEl.scrollHeight;
    }
}

function autoResize() {
    const el = state.inputEl;
    if (!el) {
        return;
    }

    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
}

function appendFormattedText(parent, text) {
    const pattern = /\*\*([^*\n][\s\S]*?[^*\n])\*\*/g;
    let lastIndex = 0;
    let match;

    while ((match = pattern.exec(text)) !== null) {
        if (match.index > lastIndex) {
            parent.appendChild(document.createTextNode(text.slice(lastIndex, match.index)));
        }

        const strong = document.createElement("strong");
        strong.textContent = match[1];
        parent.appendChild(strong);
        lastIndex = pattern.lastIndex;
    }

    if (lastIndex < text.length) {
        parent.appendChild(document.createTextNode(text.slice(lastIndex)));
    }
}

function createMessageElement(role, content, extraClass = "") {
    const item = document.createElement("div");
    item.className = `message ${role}${extraClass ? ` ${extraClass}` : ""}`;
    appendFormattedText(item, content);
    return item;
}

async function readResponsePayload(response) {
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
        try {
            return await response.json();
        } catch (error) {
            return null;
        }
    }

    return await response.text();
}

function renderMessage(role, content, extraClass = "") {
    const message = createMessageElement(role, content, extraClass);
    state.messagesEl.appendChild(message);
    scrollToBottom();
    return message;
}

async function loadHistory() {
    const response = await fetch(`${API}/chat/history?limit=50`);
    const data = await readResponsePayload(response);

    if (!response.ok) {
        const detail = typeof data === "string" && data ? data : "Не удалось загрузить историю";
        throw new Error(detail);
    }

    state.messagesEl.innerHTML = "";
    for (const message of data?.messages || []) {
        renderMessage(message.role, message.content);
    }

    if (!state.messagesEl.children.length) {
        renderMessage("assistant", "Напиши сообщение, и я отвечу.");
    }
}

async function sendMessage(text) {
    const response = await fetch(`${API}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text }),
    });

    const data = await readResponsePayload(response);

    if (!response.ok) {
        const detail = typeof data === "string" ? data : data?.detail || data?.error || `HTTP ${response.status}`;
        throw new Error(detail);
    }

    if (typeof data === "string") {
        return { response: data };
    }

    return data;
}

async function handleSend() {
    const text = state.inputEl.value.trim();
    if (!text || state.sending) {
        return;
    }

    state.sending = true;
    state.sendEl.disabled = true;

    renderMessage("user", text);
    state.inputEl.value = "";
    autoResize();

    const typing = renderMessage("assistant", "Печатает...", "typing");

    try {
        const result = await sendMessage(text);
        typing.remove();
        renderMessage("assistant", result.response);
        window.loadSidebar?.();
    } catch (error) {
        typing.remove();
        renderMessage("assistant", `Ошибка: ${error.message}`);
    } finally {
        state.sending = false;
        state.sendEl.disabled = false;
        state.inputEl.focus();
    }
}

function bindEvents() {
    state.sendEl.addEventListener("click", handleSend);
    state.inputEl.addEventListener("input", autoResize);
    state.inputEl.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            handleSend();
        }
    });
}

function connectSSE() {
    if (!window.EventSource || state.eventSource) {
        return;
    }

    const eventSource = new EventSource("/api/events");
    state.eventSource = eventSource;

    eventSource.onmessage = (event) => {
        let data;
        try {
            data = JSON.parse(event.data);
        } catch (error) {
            return;
        }

        if (data.type !== "message" || !data.content) {
            return;
        }

        renderMessage("assistant", data.content, data.source || "");
        window.loadSidebar?.();

        window.AssistantNotifications?.notify(data.content);
    };

    eventSource.onerror = () => {
        eventSource.close();
        state.eventSource = null;
        window.setTimeout(connectSSE, 5000);
    };
}

async function init() {
    state.messagesEl = document.getElementById("messages");
    state.inputEl = document.getElementById("input");
    state.sendEl = document.getElementById("send");

    bindEvents();
    connectSSE();
    autoResize();

    try {
        await loadHistory();
    } catch (error) {
        state.messagesEl.innerHTML = "";
        renderMessage("assistant", `Не удалось загрузить историю: ${error.message}`);
    }
}

window.addEventListener("DOMContentLoaded", init);
