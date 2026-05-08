# Этап 8 — Фронтенд

## Контекст

Продолжение проекта **Personal AI Assistant**. Этапы 1-7 выполнены: агент работает, память и контекст настроены, воркер живёт самостоятельно, интеграции подключены.

Перед выполнением прочитай `personal_assistant_MASTER.md`.

---

## Цель этапа

Полноценный UI который приятно использовать каждый день:

- Чат с историей и SSE (уже работает — доработать визуально)
- Sidebar: задачи, цели, ритмы — просмотр и управление
- Browser Notifications
- Адаптивная вёрстка

---

## Дизайн-направление

**Refined dark utility** — инструмент для ежедневного использования. Не развлечение, не дашборд. Рабочая среда которая не мешает думать.

Принципы:
- Тёмный фон, высокий контраст текста
- Минимум декора — максимум информации
- Чёткая типографика с характером
- Цветовые акценты только для статусов и действий
- Плавные но быстрые переходы — не анимация ради анимации

Шрифты (через Google Fonts CDN):
- Заголовки/метки: `IBM Plex Mono` — технический, чёткий
- Тело/чат: `Inter` — читаемый на любом размере

Цветовая палитра (CSS переменные):
```css
--bg-primary: #0f0f0f;
--bg-secondary: #1a1a1a;
--bg-tertiary: #242424;
--border: #2e2e2e;
--text-primary: #f0f0f0;
--text-secondary: #888;
--text-muted: #444;
--accent-blue: #3b82f6;
--accent-green: #22c55e;
--accent-yellow: #eab308;
--accent-red: #ef4444;
--accent-purple: #a855f7;
```

---

## Структура UI

```
┌─────────────────────────────────────────────────┐
│  sidebar (260px)    │  chat (flex: 1)            │
│                     │                            │
│  [Ритмы]            │  messages                  │
│  • Разминка ⚠️    │                            │
│                     │  user: привет              │
│  [Задачи]           │  assistant: ...            │
│  • Позвонить врачу  │                            │
│                     │  [input area]              │
│  [Цели]             │                            │
│  • Прочитать 10 🟡  │                            │
│                     │                            │
│  [Бег] on_track ✅  │                            │
└─────────────────────────────────────────────────┘
```

---

## templates/index.html

Полный HTML с подключением шрифтов и скриптов:

```html
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Assistant</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=Inter:wght@400;500&display=swap" rel="stylesheet">
    <link rel="stylesheet" href="/static/css/main.css">
</head>
<body>
    <div id="app">

        <!-- Sidebar -->
        <aside id="sidebar">
            <div class="sidebar-header">
                <span class="sidebar-title">Assistant</span>
                <button id="refresh-btn" class="icon-btn" title="Обновить">↻</button>
            </div>

            <!-- Ритмы -->
            <section class="sidebar-section" id="section-rhythms">
                <div class="section-header">
                    <span class="section-label">Ритмы</span>
                    <button class="add-btn" data-type="rhythm">+</button>
                </div>
                <div class="section-items" id="rhythms-list">
                    <div class="loading-placeholder">...</div>
                </div>
            </section>

            <!-- Задачи -->
            <section class="sidebar-section" id="section-tasks">
                <div class="section-header">
                    <span class="section-label">Задачи</span>
                    <button class="add-btn" data-type="task">+</button>
                </div>
                <div class="section-items" id="tasks-list">
                    <div class="loading-placeholder">...</div>
                </div>
            </section>

            <!-- Цели -->
            <section class="sidebar-section" id="section-goals">
                <div class="section-header">
                    <span class="section-label">Цели</span>
                    <button class="add-btn" data-type="goal">+</button>
                </div>
                <div class="section-items" id="goals-list">
                    <div class="loading-placeholder">...</div>
                </div>
            </section>

            <!-- Интеграции -->
            <section class="sidebar-section" id="section-integrations">
                <div class="section-header">
                    <span class="section-label">Данные</span>
                </div>
                <div class="section-items" id="integrations-list">
                    <div class="loading-placeholder">...</div>
                </div>
            </section>
        </aside>

        <!-- Chat -->
        <main id="chat">
            <div id="messages"></div>

            <div id="input-area">
                <textarea
                    id="input"
                    placeholder="Напиши что-нибудь..."
                    rows="1"
                    autocomplete="off"
                    spellcheck="false"
                ></textarea>
                <button id="send-btn">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <line x1="22" y1="2" x2="11" y2="13"></line>
                        <polygon points="22 2 15 22 11 13 2 9 22 2"></polygon>
                    </svg>
                </button>
            </div>
        </main>

    </div>

    <script src="/static/js/sidebar.js"></script>
    <script src="/static/js/chat.js"></script>
    <script src="/static/js/notifications.js"></script>
</body>
</html>
```

---

## static/css/main.css

```css
/* ── Reset & Variables ── */
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

:root {
    --bg-primary: #0f0f0f;
    --bg-secondary: #1a1a1a;
    --bg-tertiary: #242424;
    --border: #2e2e2e;
    --text-primary: #f0f0f0;
    --text-secondary: #888;
    --text-muted: #444;
    --accent-blue: #3b82f6;
    --accent-green: #22c55e;
    --accent-yellow: #eab308;
    --accent-red: #ef4444;
    --accent-purple: #a855f7;
    --font-mono: 'IBM Plex Mono', monospace;
    --font-body: 'Inter', sans-serif;
    --sidebar-width: 260px;
    --radius: 6px;
    --transition: 150ms ease;
}

html, body { height: 100%; overflow: hidden; }

body {
    font-family: var(--font-body);
    background: var(--bg-primary);
    color: var(--text-primary);
    font-size: 14px;
    line-height: 1.5;
    -webkit-font-smoothing: antialiased;
}

/* ── Layout ── */
#app {
    display: flex;
    height: 100vh;
}

/* ── Sidebar ── */
#sidebar {
    width: var(--sidebar-width);
    background: var(--bg-secondary);
    border-right: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    overflow-y: auto;
    flex-shrink: 0;
}

.sidebar-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 16px;
    border-bottom: 1px solid var(--border);
    position: sticky;
    top: 0;
    background: var(--bg-secondary);
    z-index: 1;
}

.sidebar-title {
    font-family: var(--font-mono);
    font-size: 13px;
    font-weight: 500;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-secondary);
}

.icon-btn {
    background: none;
    border: none;
    color: var(--text-muted);
    cursor: pointer;
    font-size: 16px;
    padding: 4px;
    border-radius: var(--radius);
    transition: color var(--transition);
}
.icon-btn:hover { color: var(--text-primary); }

/* ── Sidebar Sections ── */
.sidebar-section {
    border-bottom: 1px solid var(--border);
    padding: 12px 0;
}

.section-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 16px 8px;
}

.section-label {
    font-family: var(--font-mono);
    font-size: 10px;
    font-weight: 500;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--text-muted);
}

.add-btn {
    background: none;
    border: 1px solid var(--border);
    color: var(--text-muted);
    cursor: pointer;
    font-size: 14px;
    width: 20px;
    height: 20px;
    border-radius: 4px;
    display: flex;
    align-items: center;
    justify-content: center;
    transition: all var(--transition);
    line-height: 1;
}
.add-btn:hover {
    color: var(--text-primary);
    border-color: var(--text-secondary);
}

/* ── Sidebar Items ── */
.sidebar-item {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    padding: 6px 16px;
    cursor: pointer;
    transition: background var(--transition);
    border-radius: 0;
}
.sidebar-item:hover { background: var(--bg-tertiary); }

.item-status {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    margin-top: 5px;
    flex-shrink: 0;
}
.status-ok     { background: var(--accent-green); }
.status-warn   { background: var(--accent-yellow); }
.status-overdue{ background: var(--accent-red); }
.status-todo   { background: var(--text-muted); }
.status-active { background: var(--accent-blue); }

.item-body { flex: 1; min-width: 0; }

.item-title {
    font-size: 13px;
    color: var(--text-primary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.item-meta {
    font-size: 11px;
    color: var(--text-secondary);
    margin-top: 1px;
    font-family: var(--font-mono);
}

/* Прогресс-бар для целей */
.progress-bar {
    height: 2px;
    background: var(--bg-tertiary);
    border-radius: 1px;
    margin-top: 4px;
    overflow: hidden;
}
.progress-fill {
    height: 100%;
    background: var(--accent-blue);
    border-radius: 1px;
    transition: width 0.3s ease;
}
.progress-fill.on-track   { background: var(--accent-green); }
.progress-fill.behind     { background: var(--accent-yellow); }
.progress-fill.far-behind { background: var(--accent-red); }

/* Интеграции */
.integration-item {
    padding: 8px 16px;
    font-size: 12px;
}
.integration-name {
    font-family: var(--font-mono);
    color: var(--text-secondary);
    font-size: 11px;
}
.integration-summary {
    color: var(--text-primary);
    margin-top: 2px;
    line-height: 1.4;
    white-space: pre-line;
    font-size: 12px;
}

.loading-placeholder {
    padding: 6px 16px;
    color: var(--text-muted);
    font-size: 12px;
    font-family: var(--font-mono);
}

/* ── Chat ── */
#chat {
    flex: 1;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    background: var(--bg-primary);
}

#messages {
    flex: 1;
    overflow-y: auto;
    padding: 24px 32px;
    display: flex;
    flex-direction: column;
    gap: 16px;
    scroll-behavior: smooth;
}

#messages::-webkit-scrollbar { width: 4px; }
#messages::-webkit-scrollbar-track { background: transparent; }
#messages::-webkit-scrollbar-thumb { background: var(--border); border-radius: 2px; }

/* ── Messages ── */
.message {
    display: flex;
    flex-direction: column;
    gap: 4px;
    max-width: 680px;
    animation: msg-in 200ms ease forwards;
    opacity: 0;
    transform: translateY(4px);
}

@keyframes msg-in {
    to { opacity: 1; transform: translateY(0); }
}

.message.user { align-self: flex-end; align-items: flex-end; }
.message.assistant { align-self: flex-start; align-items: flex-start; }

.message-role {
    font-family: var(--font-mono);
    font-size: 10px;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--text-muted);
    padding: 0 4px;
}

.message-bubble {
    padding: 10px 14px;
    border-radius: var(--radius);
    font-size: 14px;
    line-height: 1.6;
    white-space: pre-wrap;
    word-break: break-word;
}

.message.user .message-bubble {
    background: var(--accent-blue);
    color: #fff;
    border-bottom-right-radius: 2px;
}

.message.assistant .message-bubble {
    background: var(--bg-tertiary);
    color: var(--text-primary);
    border-bottom-left-radius: 2px;
    border: 1px solid var(--border);
}

/* Сообщения от воркера — чуть другой стиль */
.message.assistant.wakeup .message-bubble {
    border-left: 2px solid var(--accent-purple);
}

.message.assistant.reminder .message-bubble {
    border-left: 2px solid var(--accent-yellow);
}

/* Typing indicator */
.typing-indicator {
    display: flex;
    gap: 4px;
    padding: 12px 14px;
    background: var(--bg-tertiary);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    border-bottom-left-radius: 2px;
    width: fit-content;
}
.typing-dot {
    width: 5px;
    height: 5px;
    background: var(--text-muted);
    border-radius: 50%;
    animation: typing 1.2s ease infinite;
}
.typing-dot:nth-child(2) { animation-delay: 0.2s; }
.typing-dot:nth-child(3) { animation-delay: 0.4s; }
@keyframes typing {
    0%, 60%, 100% { transform: translateY(0); opacity: 0.4; }
    30% { transform: translateY(-4px); opacity: 1; }
}

/* ── Input Area ── */
#input-area {
    display: flex;
    align-items: flex-end;
    gap: 8px;
    padding: 12px 32px 16px;
    border-top: 1px solid var(--border);
    background: var(--bg-primary);
}

#input {
    flex: 1;
    background: var(--bg-secondary);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    color: var(--text-primary);
    font-family: var(--font-body);
    font-size: 14px;
    line-height: 1.5;
    padding: 10px 14px;
    resize: none;
    max-height: 160px;
    outline: none;
    transition: border-color var(--transition);
}
#input::placeholder { color: var(--text-muted); }
#input:focus { border-color: var(--accent-blue); }

#send-btn {
    background: var(--accent-blue);
    border: none;
    border-radius: var(--radius);
    color: #fff;
    cursor: pointer;
    width: 38px;
    height: 38px;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    transition: background var(--transition), transform var(--transition);
}
#send-btn:hover { background: #2563eb; }
#send-btn:active { transform: scale(0.95); }
#send-btn:disabled { background: var(--text-muted); cursor: not-allowed; }

/* ── Quick action при клике + в sidebar ── */
.quick-add-hint {
    font-size: 11px;
    color: var(--text-muted);
    padding: 4px 16px 8px;
    font-family: var(--font-mono);
}
```

---

## static/js/sidebar.js

```javascript
const API = '/api';

// ── Загрузка данных ──────────────────────────────────────────

async function loadSidebar() {
    await Promise.allSettled([
        loadRhythms(),
        loadTasks(),
        loadGoals(),
        loadIntegrations(),
    ]);
}

async function loadRhythms() {
    const el = document.getElementById('rhythms-list');
    try {
        const res = await fetch(`${API}/rhythms`);
        const data = await res.json();
        const rhythms = data.rhythms || data;
        el.innerHTML = rhythms.length
            ? rhythms.map(renderRhythm).join('')
            : '<div class="loading-placeholder">нет ритмов</div>';
    } catch {
        el.innerHTML = '<div class="loading-placeholder">ошибка загрузки</div>';
    }
}

async function loadTasks() {
    const el = document.getElementById('tasks-list');
    try {
        const res = await fetch(`${API}/tasks?status=todo`);
        const data = await res.json();
        const tasks = data.tasks || data;
        el.innerHTML = tasks.length
            ? tasks.map(renderTask).join('')
            : '<div class="loading-placeholder">нет задач</div>';
    } catch {
        el.innerHTML = '<div class="loading-placeholder">ошибка загрузки</div>';
    }
}

async function loadGoals() {
    const el = document.getElementById('goals-list');
    try {
        const res = await fetch(`${API}/goals?status=active`);
        const data = await res.json();
        const goals = data.goals || data;
        el.innerHTML = goals.length
            ? goals.map(renderGoal).join('')
            : '<div class="loading-placeholder">нет целей</div>';
    } catch {
        el.innerHTML = '<div class="loading-placeholder">ошибка загрузки</div>';
    }
}

async function loadIntegrations() {
    const el = document.getElementById('integrations-list');
    try {
        const res = await fetch(`${API}/integrations/status`);
        const data = await res.json();
        const items = data.integrations || [];
        const enabled = items.filter(i => i.enabled && i.status === 'ok');
        el.innerHTML = enabled.length
            ? enabled.map(renderIntegration).join('')
            : '<div class="loading-placeholder">нет данных</div>';
    } catch {
        el.innerHTML = '<div class="loading-placeholder">ошибка загрузки</div>';
    }
}

// ── Рендер элементов ────────────────────────────────────────

function renderRhythm(r) {
    const now = new Date();
    const nextDue = r.next_due_at ? new Date(r.next_due_at) : null;
    const isOverdue = nextDue && nextDue < now;
    const isToday = nextDue && !isOverdue &&
        nextDue.toDateString() === now.toDateString();

    const statusClass = isOverdue ? 'status-overdue'
                      : isToday   ? 'status-warn'
                      :             'status-ok';

    const meta = r.last_done_at
        ? `последний раз ${daysAgo(r.last_done_at)}`
        : 'ни разу';

    return `
        <div class="sidebar-item" onclick="askAbout('${escHtml(r.title)}')">
            <div class="item-status ${statusClass}"></div>
            <div class="item-body">
                <div class="item-title">${escHtml(r.title)}</div>
                <div class="item-meta">${meta}</div>
            </div>
        </div>`;
}

function renderTask(t) {
    const now = new Date();
    const dueAt = t.due_at ? new Date(t.due_at) : null;
    const isOverdue = dueAt && dueAt < now;

    const statusClass = isOverdue ? 'status-overdue' : 'status-todo';
    const meta = dueAt
        ? `до ${formatDate(dueAt)}`
        : '';

    return `
        <div class="sidebar-item" onclick="askAbout('${escHtml(t.title)}')">
            <div class="item-status ${statusClass}"></div>
            <div class="item-body">
                <div class="item-title">${escHtml(t.title)}</div>
                ${meta ? `<div class="item-meta">${meta}</div>` : ''}
            </div>
        </div>`;
}

function renderGoal(g) {
    const pct = g.target_metric && g.current_metric !== null
        ? Math.min(100, Math.round(g.current_metric / g.target_metric * 100))
        : null;

    const fillClass = pct === null ? '' : pct >= 80 ? 'on-track' : pct >= 50 ? 'behind' : 'far-behind';
    const meta = pct !== null
        ? `${g.current_metric} / ${g.target_metric} ${g.metric_unit || ''} (${pct}%)`
        : g.deadline ? `до ${g.deadline}` : '';

    return `
        <div class="sidebar-item" onclick="askAbout('${escHtml(g.title)}')">
            <div class="item-status status-active"></div>
            <div class="item-body">
                <div class="item-title">${escHtml(g.title)}</div>
                ${meta ? `<div class="item-meta">${meta}</div>` : ''}
                ${pct !== null ? `
                <div class="progress-bar">
                    <div class="progress-fill ${fillClass}" style="width:${pct}%"></div>
                </div>` : ''}
            </div>
        </div>`;
}

function renderIntegration(i) {
    // Показываем только первую строку summary
    const firstLine = (i.summary || '').split('\n')[0].replace(/^\[.*?\]\s*/, '');
    return `
        <div class="integration-item">
            <div class="integration-name">${escHtml(i.name.replace('_', ' '))}</div>
            <div class="integration-summary">${escHtml(firstLine)}</div>
        </div>`;
}

// ── Быстрые действия ────────────────────────────────────────

// Клик по элементу sidebar → вставляет запрос в чат
function askAbout(title) {
    const input = document.getElementById('input');
    input.value = `расскажи про "${title}"`;
    input.focus();
}

// Кнопка + → подсказка в поле ввода
document.querySelectorAll('.add-btn').forEach(btn => {
    btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const type = btn.dataset.type;
        const input = document.getElementById('input');
        const hints = {
            task: 'добавь задачу ',
            goal: 'хочу достичь цели: ',
            rhythm: 'каждый день в ',
        };
        input.value = hints[type] || '';
        input.focus();
        input.setSelectionRange(input.value.length, input.value.length);
    });
});

// Кнопка обновить
document.getElementById('refresh-btn').addEventListener('click', loadSidebar);

// ── Утилиты ─────────────────────────────────────────────────

function daysAgo(dateStr) {
    const days = Math.floor((Date.now() - new Date(dateStr)) / 86400000);
    if (days === 0) return 'сегодня';
    if (days === 1) return 'вчера';
    return `${days}д назад`;
}

function formatDate(date) {
    return date.toLocaleDateString('ru', {day: 'numeric', month: 'short'});
}

function escHtml(str) {
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

// Начальная загрузка
loadSidebar();

// Автообновление sidebar каждые 2 минуты
setInterval(loadSidebar, 120_000);
```

---

## static/js/chat.js

```javascript
const API = '/api';
const messagesEl = document.getElementById('messages');
const inputEl = document.getElementById('input');
const sendBtn = document.getElementById('send-btn');

// ── История ─────────────────────────────────────────────────

async function loadHistory() {
    try {
        const res = await fetch(`${API}/chat/history?limit=50`);
        const data = await res.json();
        (data.messages || []).forEach(m => renderMessage(m.role, m.content, m.source));
        scrollToBottom();
    } catch {}
}

// ── Отправка ────────────────────────────────────────────────

async function sendMessage() {
    const text = inputEl.value.trim();
    if (!text) return;

    inputEl.value = '';
    autoResize();
    sendBtn.disabled = true;

    renderMessage('user', text);
    const typing = renderTyping();
    scrollToBottom();

    try {
        const res = await fetch(`${API}/chat`, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({message: text}),
        });
        const data = await res.json();
        typing.remove();
        renderMessage('assistant', data.response || data.message?.content || '');
        // Обновить sidebar после действия агента
        if (typeof loadSidebar === 'function') loadSidebar();
    } catch {
        typing.remove();
        renderMessage('assistant', 'Ошибка соединения');
    }

    sendBtn.disabled = false;
    scrollToBottom();
}

// ── Рендер ──────────────────────────────────────────────────

function renderMessage(role, content, source = 'dialog') {
    const wrapper = document.createElement('div');
    wrapper.className = `message ${role}${source !== 'dialog' ? ' ' + source : ''}`;

    const roleLabel = document.createElement('div');
    roleLabel.className = 'message-role';
    roleLabel.textContent = role === 'user' ? 'вы' : 'ассистент';

    const bubble = document.createElement('div');
    bubble.className = 'message-bubble';
    bubble.textContent = content;

    wrapper.appendChild(roleLabel);
    wrapper.appendChild(bubble);
    messagesEl.appendChild(wrapper);
    return wrapper;
}

function renderTyping() {
    const wrapper = document.createElement('div');
    wrapper.className = 'message assistant';

    const roleLabel = document.createElement('div');
    roleLabel.className = 'message-role';
    roleLabel.textContent = 'ассистент';

    const indicator = document.createElement('div');
    indicator.className = 'typing-indicator';
    indicator.innerHTML = '<div class="typing-dot"></div><div class="typing-dot"></div><div class="typing-dot"></div>';

    wrapper.appendChild(roleLabel);
    wrapper.appendChild(indicator);
    messagesEl.appendChild(wrapper);
    return wrapper;
}

function scrollToBottom() {
    messagesEl.scrollTo({top: messagesEl.scrollHeight, behavior: 'smooth'});
}

// ── Input ────────────────────────────────────────────────────

function autoResize() {
    inputEl.style.height = 'auto';
    inputEl.style.height = Math.min(inputEl.scrollHeight, 160) + 'px';
}

inputEl.addEventListener('input', autoResize);

inputEl.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
    }
});

sendBtn.addEventListener('click', sendMessage);

// ── SSE ──────────────────────────────────────────────────────

function connectSSE() {
    const es = new EventSource(`${API}/events`);

    es.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.type === 'message') {
            renderMessage('assistant', data.content, data.source || 'wakeup');
            scrollToBottom();
            if (typeof loadSidebar === 'function') loadSidebar();

            // Browser Notification если вкладка не активна
            if (document.hidden && Notification.permission === 'granted') {
                new Notification('Ассистент', {
                    body: data.content,
                    icon: '/static/icon.png',
                });
            }
        }
    };

    es.onerror = () => setTimeout(connectSSE, 5000);
}

// ── Init ─────────────────────────────────────────────────────

loadHistory();
connectSSE();
```

---

## static/js/notifications.js

```javascript
// Запросить разрешение на уведомления при первом открытии
(function initNotifications() {
    if (!('Notification' in window)) return;

    if (Notification.permission === 'default') {
        // Не спрашивать сразу при загрузке — только после первого взаимодействия
        document.addEventListener('click', function requestOnce() {
            Notification.requestPermission();
            document.removeEventListener('click', requestOnce);
        }, { once: true });
    }
})();
```

---

## Проверка после выполнения

```bash
# 1. Открыть браузер http://localhost:8003
# → Sidebar должен показывать ритмы, задачи, цели
# → Беговой портал должен показываться в разделе Данные

# 2. Написать сообщение — проверить typing indicator и ответ

# 3. Кликнуть + рядом с Ритмы
# → В поле ввода должно появиться "каждый день в "

# 4. Кликнуть на ритм "Разминка"
# → В поле ввода: 'расскажи про "Разминка — 5 минут в день"'

# 5. Проверить SSE — открыть DevTools → Network → /api/events
# → Соединение должно висеть открытым

# 6. Отправить webhook и проверить что сообщение появилось в чате без перезагрузки
curl -X POST http://localhost:8003/api/webhooks/home_assistant \
  -H "Content-Type: application/json" \
  -d '{"entity_id": "sensor.trash_bin", "state": "full"}'
```

---

## Что НЕ делать в этом этапе

- Не делать модальные окна редактирования — всё управление через чат
- Не делать drag-and-drop, сортировку — это излишество
- Не делать мобильную адаптацию — десктоп достаточно
- Не делать тёмную/светлую тему — только тёмная
