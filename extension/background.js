// Pages can't reach the tracker themselves, so content scripts report through here.
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  const tab = sender.tab;
  if (!tab || tab.incognito || sender.id !== chrome.runtime.id) return;
  if (msg.type === "unnamed") {
    fetch("http://127.0.0.1:8765/api/unnamed").then((r) => r.json()).then(reply, () => reply([]));
    return true; // the reply comes later
  }
  if (msg.type === "site") sendIcon(tab.url);
  // For a video embedded in another page, name the page the person actually opened.
  const body = sender.frameId === 0 ? msg : { ...msg, url: tab.url, title: tab.title };
  fetch("http://127.0.0.1:8765/api/heartbeat", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Screen-Tracker": "1" },
    body: JSON.stringify(body),
  }).catch(() => {}); // the tracker isn't running
});

// Site icons come from Chrome's own cache, so no website is contacted for them.
const iconsSent = new Set();
async function sendIcon(url) {
  const host = new URL(url).hostname;
  if (iconsSent.has(host)) return;
  iconsSent.add(host);
  try {
    const r = await fetch(chrome.runtime.getURL(`/_favicon/?pageUrl=${encodeURIComponent(url)}&size=32`));
    const bytes = new Uint8Array(await r.arrayBuffer());
    let text = "";
    for (const b of bytes) text += String.fromCharCode(b);
    await fetch("http://127.0.0.1:8765/api/heartbeat", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Screen-Tracker": "1" },
      body: JSON.stringify({ type: "icon", url, data: "data:image/png;base64," + btoa(text) }),
    });
  } catch {
    iconsSent.delete(host); // try again later
  }
}

// Tabs opened before the extension was added or updated have no content script yet.
chrome.runtime.onInstalled.addListener(async () => {
  for (const tab of await chrome.tabs.query({ url: ["http://*/*", "https://*/*"] })) {
    chrome.scripting.executeScript({ target: { tabId: tab.id, allFrames: true }, files: ["content.js"] })
      .catch(() => {}); // pages Chrome protects, or tabs that are asleep
  }
});
