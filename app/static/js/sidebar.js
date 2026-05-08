const SIDEBAR_API = "/api";

function sidebarEscape(value) {
    return String(value ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
}

async function sidebarFetchJson(url) {
    const response = await fetch(url);
    if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
    }
    return response.json();
}

async function loadSidebar() {
    const integrations = await loadIntegrations();
    await Promise.allSettled([
        loadRhythms(),
        loadTasks(),
        loadGoals(integrations),
    ]);
}

async function loadRhythms() {
    const el = document.getElementById("rhythms-list");
    if (!el) return;

    try {
        const rhythms = await sidebarFetchJson(`${SIDEBAR_API}/rhythms`);
        el.innerHTML = rhythms.length
            ? rhythms.map(renderRhythm).join("")
            : `<div class="sidebar-muted">нет ритмов</div>`;
    } catch (error) {
        el.innerHTML = `<div class="sidebar-muted">ошибка загрузки</div>`;
    }
}

async function loadTasks() {
    const el = document.getElementById("tasks-list");
    if (!el) return;

    try {
        const tasks = await sidebarFetchJson(`${SIDEBAR_API}/tasks?status=todo`);
        el.innerHTML = tasks.length
            ? tasks.map(renderTask).join("")
            : `<div class="sidebar-muted">нет задач</div>`;
    } catch (error) {
        el.innerHTML = `<div class="sidebar-muted">ошибка загрузки</div>`;
    }
}

async function loadGoals(integrations = []) {
    const el = document.getElementById("goals-list");
    if (!el) return;

    try {
        const goals = await sidebarFetchJson(`${SIDEBAR_API}/goals?status=active`);
        el.innerHTML = goals.length
            ? goals.map((goal) => renderGoal(goal, integrations)).join("")
            : `<div class="sidebar-muted">нет целей</div>`;
    } catch (error) {
        el.innerHTML = `<div class="sidebar-muted">ошибка загрузки</div>`;
    }
}

async function loadIntegrations() {
    const el = document.getElementById("integrations-list");

    try {
        const data = await sidebarFetchJson(`${SIDEBAR_API}/integrations/status`);
        const integrations = data.integrations || [];
        if (el) {
            el.innerHTML = integrations.length
            ? integrations.map(renderIntegration).join("")
            : `<div class="sidebar-muted">нет данных</div>`;
        }
        return integrations;
    } catch (error) {
        if (el) {
            el.innerHTML = `<div class="sidebar-muted">ошибка загрузки</div>`;
        }
        return [];
    }
}

function renderRhythm(rhythm) {
    const isOverdue = Boolean(rhythm.display?.is_overdue);
    const status = isOverdue ? "overdue" : "ok";
    const meta = rhythm.display?.last_done_at
        ? `последний раз: ${rhythm.display.last_done_at}`
        : "последний раз: ни разу";
    return renderSidebarItem(rhythm.title, meta, status);
}

function renderTask(task) {
    const dueAt = task.due_at ? new Date(task.due_at) : null;
    const isOverdue = dueAt && dueAt < new Date();
    const meta = dueAt ? `до ${formatDate(dueAt)}` : "";
    return renderSidebarItem(task.title, meta, isOverdue ? "overdue" : "todo");
}

function renderGoal(goal, integrations = []) {
    let meta = "";
    let progress = "";
    const override = getGoalProgressOverride(goal, integrations);
    const currentMetric = override?.current ?? goal.current_metric;
    const targetMetric = override?.target ?? goal.target_metric;
    const unit = override?.unit ?? goal.metric_unit ?? "";

    if (targetMetric) {
        const current = Number(currentMetric || 0);
        const target = Number(targetMetric);
        const percent = Math.min(100, Math.round((current / target) * 100));
        meta = `${formatNumber(current)} / ${formatNumber(target)} ${unit} (${percent}%)`;
        if (override?.detail) {
            meta = `${meta} · ${override.detail}`;
        }
        progress = `<div class="sidebar-progress"><div style="width:${percent}%"></div></div>`;
    } else if (goal.deadline) {
        meta = `до ${goal.deadline}`;
    }
    return renderSidebarItem(goal.title, meta, "active", progress);
}

function getGoalProgressOverride(goal, integrations) {
    const running = integrations.find((integration) => integration.name === "running_portal" && integration.status === "ok");
    const data = running?.data;
    if (!data || data.status === "no_goal") return null;

    const text = `${goal.title || ""} ${goal.description || ""} ${goal.metric_unit || ""}`.toLowerCase();
    const isRunningGoal = text.includes("пробеж") || text.includes("бег") || text.includes("run");
    if (!isRunningGoal) return null;

    const progress = data.progress || {};
    const runningGoal = data.goal || {};
    const current = Number(progress.runs_count || 0);
    const target = Number(runningGoal.runs_goal || goal.target_metric || 0);
    const km = Number(progress.total_km || 0);
    if (!target) return null;

    return {
        current,
        target,
        unit: "пробежек",
        detail: `${formatNumber(km)} км`,
    };
}

function renderIntegration(integration) {
    const summary = (integration.summary || integration.status || "").split("\n")[0].replace(/^\[.*?\]\s*/, "");
    return `
        <div class="sidebar-integration">
            <div class="sidebar-integration-name">${sidebarEscape(integration.name.replace("_", " "))}</div>
            <div class="sidebar-integration-summary">${sidebarEscape(summary || "нет данных")}</div>
        </div>
    `;
}

function renderSidebarItem(title, meta, status, extra = "") {
    return `
        <button class="sidebar-item" type="button" data-title="${sidebarEscape(title)}">
            <span class="sidebar-dot ${status}"></span>
            <span class="sidebar-item-body">
                <span class="sidebar-item-title">${sidebarEscape(title)}</span>
                ${meta ? `<span class="sidebar-item-meta">${sidebarEscape(meta)}</span>` : ""}
                ${extra}
            </span>
        </button>
    `;
}

function formatDate(date) {
    return date.toLocaleDateString("ru", { day: "numeric", month: "short" });
}

function formatNumber(value) {
    return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

function setInputValue(value) {
    const input = document.getElementById("input");
    if (!input) return;
    input.value = value;
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
    input.dispatchEvent(new Event("input"));
}

function bindSidebarEvents() {
    document.getElementById("refresh-sidebar")?.addEventListener("click", loadSidebar);
    document.querySelectorAll(".sidebar-add").forEach((button) => {
        button.addEventListener("click", () => {
            const hints = {
                rhythm: "каждый день в ",
                task: "добавь задачу ",
                goal: "хочу достичь цели: ",
            };
            setInputValue(hints[button.dataset.type] || "");
        });
    });
    document.getElementById("sidebar")?.addEventListener("click", (event) => {
        const item = event.target.closest(".sidebar-item");
        if (!item) return;
        setInputValue(`расскажи про "${item.dataset.title}"`);
    });
}

window.loadSidebar = loadSidebar;

window.addEventListener("DOMContentLoaded", () => {
    bindSidebarEvents();
    loadSidebar();
    window.setInterval(loadSidebar, 120000);
});
