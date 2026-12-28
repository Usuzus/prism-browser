/* Prizm Shield — Native Firefox (Gecko) Ad & Tracker Blocker */
"use strict";

const DEFAULT_BLOCK_DOMAINS = [
  "doubleclick.net",
  "googlesyndication.com",
  "googleadservices.com",
  "adservice.google.com",
  "ads.youtube.com",
  "adnxs.com",
  "adsrvr.org",
  "advertising.com",
  "pubmatic.com",
  "rubiconproject.com",
  "openx.net",
  "casalemedia.com",
  "criteo.com",
  "criteo.net",
  "taboola.com",
  "outbrain.com",
  "popads.net",
  "propellerads.com",
  "mgid.com",
  "amazon-adsystem.com",
  "media.net",
  "moatads.com",
  "adroll.com",
  "quantserve.com",
  "google-analytics.com",
  "googletagmanager.com",
  "analytics.google.com",
  "scorecardresearch.com",
  "hotjar.com",
  "fullstory.com",
  "mixpanel.com",
  "amplitude.com",
  "segment.io",
  "segment.com",
  "newrelic.com",
  "nr-data.net",
  "chartbeat.com",
  "mouseflow.com",
  "crazyegg.com",
  "clarity.ms",
  "pixel.facebook.com",
  "analytics.tiktok.com",
  "ads-twitter.com",
  "analytics.twitter.com",
  "bat.bing.com",
  "branch.io",
  "appsflyer.com",
  "adjust.com",
];

let state = {
  enabled: true,
  allowlist: [],
  totalBlocked: 0,
  tabBlocked: {},
  tabHosts: {},
};

function hostOf(url) {
  try {
    return new URL(url).hostname.toLowerCase();
  } catch (_) {
    return "";
  }
}

function matchesDomain(host, target) {
  return host === target || host.endsWith("." + target);
}

function isAllowlisted(host) {
  if (!host) return false;
  return state.allowlist.some((a) => matchesDomain(host, a.toLowerCase()));
}

function shouldBlock(url, pageHost) {
  if (!state.enabled) return false;
  if (isAllowlisted(pageHost)) return false;
  const h = hostOf(url);
  if (!h) return false;
  return DEFAULT_BLOCK_DOMAINS.some((d) => matchesDomain(h, d));
}

function updateBadge(tabId) {
  if (tabId < 0) return;
  const count = state.tabBlocked[tabId] || 0;
  browser.browserAction.setBadgeText({
    tabId,
    text: !state.enabled ? "OFF" : count > 0 ? String(count) : "",
  });
  browser.browserAction.setBadgeBackgroundColor({
    tabId,
    color: state.enabled ? "#6366f1" : "#64748b",
  });
}

browser.storage.local.get(["shieldEnabled", "allowlist", "totalBlocked"]).then((data) => {
  if (typeof data.shieldEnabled === "boolean") state.enabled = data.shieldEnabled;
  if (Array.isArray(data.allowlist)) state.allowlist = data.allowlist;
  if (typeof data.totalBlocked === "number") state.totalBlocked = data.totalBlocked;
});

browser.webRequest.onBeforeRequest.addListener(
  (details) => {
    const pageHost = state.tabHosts[details.tabId] || hostOf(details.originUrl || details.documentUrl || "");
    if (shouldBlock(details.url, pageHost)) {
      state.totalBlocked += 1;
      state.tabBlocked[details.tabId] = (state.tabBlocked[details.tabId] || 0) + 1;
      updateBadge(details.tabId);
      browser.storage.local.set({ totalBlocked: state.totalBlocked });
      return { cancel: true };
    }
    return {};
  },
  { urls: ["<all_urls>"] },
  ["blocking"]
);

browser.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.url || tab.url) {
    state.tabHosts[tabId] = hostOf(changeInfo.url || tab.url);
    if (changeInfo.status === "loading" && changeInfo.url) {
      state.tabBlocked[tabId] = 0;
      updateBadge(tabId);
    }
  }
});

browser.tabs.onRemoved.addListener((tabId) => {
  delete state.tabBlocked[tabId];
  delete state.tabHosts[tabId];
});

browser.runtime.onMessage.addListener(async (msg) => {
  if (!msg || typeof msg !== "object") return;
  if (msg.type === "get-state") {
    const tabs = await browser.tabs.query({ active: true, currentWindow: true });
    const tab = tabs[0];
    const host = tab ? hostOf(tab.url || "") : "";
    return {
      enabled: state.enabled,
      totalBlocked: state.totalBlocked,
      tabBlocked: tab ? state.tabBlocked[tab.id] || 0 : 0,
      host,
      allowlisted: isAllowlisted(host),
      ruleCount: DEFAULT_BLOCK_DOMAINS.length,
    };
  }
  if (msg.type === "toggle-shield") {
    state.enabled = Boolean(msg.enabled);
    await browser.storage.local.set({ shieldEnabled: state.enabled });
    const tabs = await browser.tabs.query({});
    tabs.forEach((t) => updateBadge(t.id));
    return { enabled: state.enabled };
  }
  if (msg.type === "toggle-allowlist" && msg.host) {
    const h = msg.host.toLowerCase();
    if (isAllowlisted(h)) {
      state.allowlist = state.allowlist.filter((x) => x.toLowerCase() !== h);
    } else {
      state.allowlist.push(h);
    }
    await browser.storage.local.set({ allowlist: state.allowlist });
    return { allowlisted: isAllowlisted(h) };
  }
});
