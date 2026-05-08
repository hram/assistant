window.AssistantNotifications = {
    requestPermissionOnce() {
        if (!("Notification" in window) || Notification.permission !== "default") {
            return;
        }

        document.addEventListener(
            "click",
            () => {
                Notification.requestPermission().catch(() => {});
            },
            { once: true },
        );
    },

    notify(text) {
        if (!document.hidden || !("Notification" in window) || Notification.permission !== "granted") {
            return;
        }

        new Notification("Ассистент", { body: text });
    },
};

window.addEventListener("DOMContentLoaded", () => {
    window.AssistantNotifications.requestPermissionOnce();
});
