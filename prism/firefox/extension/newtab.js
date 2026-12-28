"use strict";

const DEFAULT_SHORTCUTS = [
  { title: "Google", url: "https://www.google.com", icon: "G", color: "#4285f4" },
  { title: "YouTube", url: "https://www.youtube.com", icon: "▶", color: "#ef4444" },
  { title: "GitHub", url: "https://github.com", icon: "⌘", color: "#6366f1" },
  { title: "Reddit", url: "https://www.reddit.com", icon: "R", color: "#f97316" },
  { title: "Wikipedia", url: "https://www.wikipedia.org", icon: "W", color: "#64748b" },
];

function updateClock() {
  const now = new Date();
  document.getElementById("clock").textContent = now.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
}

function renderShortcuts(list) {
  const grid = document.getElementById("shortcuts");
  grid.innerHTML = "";
  for (const s of list) {
    const a = document.createElement("a");
    a.className = "card";
    a.href = s.url;
    a.innerHTML = `<div class="icon" style="background:${s.color}"></div><span></span>`;
    a.querySelector(".icon").textContent = s.icon || "🌐";
    a.querySelector("span").textContent = s.title;
    grid.appendChild(a);
  }
  const add = document.createElement("button");
  add.className = "card";
  add.innerHTML = `<div class="icon" style="background:#262e49">+</div><span>Add</span>`;
  add.addEventListener("click", async () => {
    const title = prompt("Shortcut title:");
    if (!title) return;
    const url = prompt("URL:", "https://");
    if (!url) return;
    const icon = prompt("Icon letter/emoji:", title[0].toUpperCase()) || "🌐";
    const next = [...list, { title, url, icon, color: "#6366f1" }];
    await browser.storage.local.set({ shortcuts: next });
    renderShortcuts(next);
  });
  grid.appendChild(add);
}

document.getElementById("search-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const q = document.getElementById("search-input").value.trim();
  if (!q) return;
  if (/^https?:\/\//i.test(q)) {
    location.href = q;
  } else if (!q.includes(" ") && /^[a-z0-9-]+(\.[a-z0-9-]+)+/i.test(q)) {
    location.href = "https://" + q;
  } else {
    browser.search.search({ query: q });
  }
});

document.querySelectorAll(".bg-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const bg = btn.dataset.bg;
    document.body.className = "bg-" + bg;
    await browser.storage.local.set({ newtabBg: bg });
  });
});

updateClock();
setInterval(updateClock, 10000);

browser.storage.local.get(["shortcuts", "newtabBg"]).then((data) => {
  renderShortcuts(Array.isArray(data.shortcuts) ? data.shortcuts : DEFAULT_SHORTCUTS);
  if (data.newtabBg) document.body.className = "bg-" + data.newtabBg;
});

browser.runtime.sendMessage({ type: "get-state" }).then((st) => {
  if (!st) return;
  document.getElementById("blocked-total").textContent = String(st.totalBlocked || 0);
  document.getElementById("rule-count").textContent = String(st.ruleCount || 0);
});
