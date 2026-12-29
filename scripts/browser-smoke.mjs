// Headless Chrome against a running UI, using a fresh profile and no intercepted HTTP.
import { spawn } from "node:child_process";
import { mkdtemp, readFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

const profile = await mkdtemp(join(tmpdir(), "cine-preview-"));
const browser = spawn(
  process.env.CHROME_PATH ||
    (process.platform === "win32"
      ? "C:/Program Files/Google/Chrome/Application/chrome.exe"
      : "google-chrome"),
  [
    "--headless=new",
    "--disable-gpu",
    "--disable-background-networking",
    "--no-first-run",
    "--user-data-dir=" + profile,
    "--remote-debugging-port=0",
    "about:blank",
  ],
  { windowsHide: true, stdio: "ignore" },
);
async function waitFor(fn, name) {
  for (let i = 0; i < 120; i++) {
    const value = await fn();
    if (value) return value;
    await sleep(125);
  }
  throw Error("Timed out waiting for " + name);
}
let socket;
try {
  const port = await waitFor(async () => {
    try {
      return (
        await readFile(join(profile, "DevToolsActivePort"), "utf8")
      ).split("\n")[0];
    } catch {
      return false;
    }
  }, "headless Chrome");
  const tabs = await (
    await fetch("http://127.0.0.1:" + port + "/json/list")
  ).json();
  socket = new WebSocket(
    tabs.find((t) => t.type === "page").webSocketDebuggerUrl,
  );
  await new Promise((resolve, reject) => {
    socket.onopen = resolve;
    socket.onerror = reject;
  });
  let seq = 0;
  const pending = new Map();
  const calls = [];
  socket.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.method === "Network.responseReceived") {
      const r = message.params.response;
      const path = new URL(r.url).pathname;
      if (path.startsWith("/api/v1/"))
        calls.push({ path, status: r.status, url: r.url });
    }
    if (pending.has(message.id)) {
      const { resolve, reject } = pending.get(message.id);
      pending.delete(message.id);
      if (message.error || message.result?.exceptionDetails)
        reject(
          Error(
            JSON.stringify(message.error || message.result.exceptionDetails),
          ),
        );
      else resolve(message.result);
    }
  };
  const send = (method, params = {}) =>
    new Promise((resolve, reject) => {
      pending.set(++seq, { resolve, reject });
      socket.send(JSON.stringify({ method, params, id: seq }));
    });
  const js = async (expression) =>
    (await send("Runtime.evaluate", { expression, returnByValue: true })).result
      .value;
  const wait = (expr) => waitFor(() => js(expr), expr);
  await send("Network.enable");
  await send("Page.enable");
  // Make the initial loading state observable even on loopback.
  const latency = (ms) => send("Network.emulateNetworkConditions", {
    offline: false, latency: ms, downloadThroughput: -1, uploadThroughput: -1,
  });
  await latency(200);
  await send("Emulation.setDeviceMetricsOverride", {
    width: 380,
    height: 840,
    deviceScaleFactor: 1,
    mobile: true,
  });
  await send("Page.navigate", {
    url: process.env.UI_URL || "http://localhost:5173/",
  });
  await wait("document.body?.innerText.includes('Loading movies')");
  await wait("document.querySelector('ul .movie-row')?.innerText");
  await latency(0);
  const first = await js("document.querySelector('ul .ticket').innerText");
  const page = (label) =>
    js(
      "Array.from(document.querySelectorAll('nav button')).find(b=>b.textContent.trim()===" +
        JSON.stringify(label) +
        ").click()",
    );
  await page("Next");
  await wait(
    "document.querySelector('ul .ticket') && document.querySelector('ul .ticket').innerText!==" +
      JSON.stringify(first),
  );
  await page("Previous");
  await wait(
    "document.querySelector('ul .ticket')?.innerText===" + JSON.stringify(first),
  );
  const title = await js(
    "document.querySelector('ul .movie-row .font-semibold').innerText",
  );
  async function search(term) {
    const start = calls.length;
    await js(
      "(()=>{const box=document.querySelector('input[type=search]'); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(box," +
        JSON.stringify(term) +
        ");box.dispatchEvent(new Event('input',{bubbles:true}));})()",
    );
    await js("document.querySelector('input[type=search]').form.requestSubmit()");
    await waitFor(
      () => calls.slice(start).some((c) => c.url.includes("&q=") && c.status === 200),
      "title search",
    );
  }
  await search("cinematch-missing-" + crypto.randomUUID());
  await wait("document.body.innerText.includes('No movies match this title')");
  await search(title.slice(0, 30));
  await wait("document.querySelector('ul .movie-row')?.innerText");
  await js("document.querySelector('ul .movie-row').click()");
  await wait("document.querySelector('section[aria-label] h2')?.textContent");
  const unavailable = process.argv.includes("--pending");
  for (const mode of ["similar", "personal"]) {
    if (mode === "personal")
      await js(
        "Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('5-star')).click()",
      );
    await waitFor(
      () =>
        calls.some(
          (c) =>
            c.path.endsWith("/recommendations/" + mode) &&
            c.status === (unavailable ? 503 : 200),
        ),
      mode + " request",
    );
    await wait(
      unavailable
        ? "document.querySelector('[role=alert]')?.textContent.includes('Recommendations unavailable')"
        : "document.querySelector('ol .movie-row')?.innerText",
    );
    if (!unavailable) {
      const ranks = await js(
        "Array.from(document.querySelectorAll('ol .ticket'), t=>t.innerText)",
      );
      if (!ranks.length || ranks.some((r, i) => r !== "#" + (i + 1)))
        throw Error("Unexpected display order");
    }
  }
  if (await js("document.documentElement.scrollWidth>innerWidth"))
    throw Error("Mobile overflow");
  console.log(
    "Verified search, details and both " +
      (unavailable ? "unavailable states" : "recommendation lists"),
    calls.map((c) => c.path + " " + c.status),
  );
  if (process.argv.includes("--phase2")) {
    const click = (label) => js("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.trim()==="+JSON.stringify(label)+").click()");
    const field = (name,value) => js("(()=>{const el=document.querySelector('[name='+JSON.stringify("+JSON.stringify(name)+")+']');const setter=Object.getOwnPropertyDescriptor(el instanceof HTMLTextAreaElement?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,'value').set;setter.call(el,"+JSON.stringify(value)+");el.dispatchEvent(new Event('input',{bubbles:true}));})()");
    const content=(value)=>wait("document.body.innerText.includes("+JSON.stringify(value)+")");
    const email="browser-"+crypto.randomUUID()+"@example.invalid";
    const password=crypto.randomUUID();
    await js("document.querySelector('section[aria-label=Account] summary').click()");
    await click("Create an account");
    await field("displayName","Browser acceptance");
    await field("email",email);
    await field("password",password);
    await click("Register");
    await content("Registration submitted");
    await field("email",email);
    await field("password",password);
    await click("Sign in");
    await content("My recommendations");
    await click("My collections");
    await content("No favorites yet");
    await field("name","Browser list");
    await click("Create watchlist");
    await content("Browser list");
    await click("Profile and preferences");
    await wait("!!document.querySelector('[name=languages]')");
    await field("languages","en");
    await click("Save profile");
    await content("Profile saved");
    await js("Array.from(document.querySelectorAll('summary')).find(b=>b.textContent.includes('Rate, review')).click()");
    await field("rating","4.5");
    await click("Save rating");
    await content("Rating saved");
    await field("review","Browser review");
    await click("Save review");
    await content("Review saved");
    await click("Add favorite");
    await content("Favorite saved");
    await click("Choose watchlist");
    await content("Add to Browser list");
    await click("Add to Browser list");
    await content("Added to watchlist");
    await click("My recommendations");
    await wait("!!document.querySelector('[aria-label=\"Personal recommendations\"]')");
    await click("Sign out");
    await content("Sign in or create an account");
    console.log("Phase 2 browser registration, login, mutations, personalized recommendation and logout passed");
  }
  await send("Browser.close");
} finally {
  socket?.close();
  if (browser.exitCode === null) browser.kill();
}
