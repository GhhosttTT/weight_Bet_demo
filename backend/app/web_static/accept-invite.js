"use strict";

const summary = document.getElementById("summary");
const code = new URLSearchParams(window.location.search).get("handoff");
const newLink = "登录交接链接已失效。请返回原页面重新登录，获取新的继续链接。";

async function restoreHandoffSession() {
    if (!code) {
        summary.textContent = newLink;
        return;
    }
    try {
        const response = await fetch("/api/auth/handoff/redeem", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ code }),
        });
        if (response.ok) {
            // The generic handoff identifies an account, not a particular invitation.
            // Do not use or persist the returned tokens to pick or accept an invitation.
            summary.textContent = summary.dataset.destination === "plan"
                ? "打开 App，在 App 首页创建计划。如有需要，请使用同一账号在 App 内登录。"
                : "请打开 App，进入邀请列表确认具体邀请。如有需要，请使用同一账号在 App 内登录。";
        } else {
            summary.textContent = response.status === 400 ? newLink : "暂时无法恢复登录，请稍后重试。";
        }
    } catch {
        summary.textContent = "暂时无法恢复登录，请检查网络后重试。";
    }
}

restoreHandoffSession();
