"use strict";

let current = { enabled: true, host: "", allowlisted: false };

async function refresh() {
  const st = await browser.runtime.sendMessage({ type: "get-state" });
  if (!st) return;
  current = st;
  document.getElementById("host").textContent = st.host || "Internal page";
  document.getElementById("tab-count").textContent = String(st.tabBlocked || 0);
  document.getElementById("total-count").textContent = String(st.totalBlocked || 0);
  const shBtn = document.getElementById("toggle-shield");
  shBtn.textContent = st.enabled ? "Pause Shield" : "Enable Shield";
  shBtn.className = st.enabled ? "primary" : "";
  const alBtn = document.getElementById("toggle-allow");
  alBtn.textContent = st.allowlisted ? "Re-enable on this site" : "Allow this site";
  alBtn.disabled = !st.host;
}

document.getElementById("toggle-shield").addEventListener("click", async () => {
  await browser.runtime.sendMessage({ type: "toggle-shield", enabled: !current.enabled });
  refresh();
});

document.getElementById("toggle-allow").addEventListener("click", async () => {
  if (!current.host) return;
  await browser.runtime.sendMessage({ type: "toggle-allowlist", host: current.host });
  refresh();
});

refresh();
