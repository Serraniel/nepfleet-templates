// SPDX-License-Identifier: AGPL-3.0-or-later
// Keeps one status page listing every monitor NepFleet deployed, grouped by
// stack, so a new stack shows up there by itself and a removed one goes.
// AutoKuma can't put monitors on a status page, so this does, every minute.
//
// NepFleet tags each AutoKuma monitor "nepfleet-id" with host/stack/id. A
// group whose monitors all have that tag (or that is empty) is this script's
// and is rebuilt; a group with any other monitor is the user's and is kept as
// it is, in its place. The page's own settings (title, description, logo,
// domains) are the user's after it is made.
// Runs with Kuma's own image, which ships socket.io-client. No dollar-brace
// placeholders in here: NepFleet would fill them in when it renders the file.
const { io } = require("socket.io-client");

const kuma = process.env.KUMA_URL || "http://uptime-kuma:3001";
const username = process.env.KUMA_USERNAME;
const password = process.env.KUMA_PASSWORD;
const slug = (process.env.STATUS_PAGE || "").trim();
const title = process.env.STATUS_TITLE || "Status";
const TAG = "nepfleet-id";
const EVERY = 60 * 1000;

if (!slug) {
    console.log("no status page (STATUS_PAGE is empty); idle");
    setInterval(() => {}, 1 << 30);
    return;
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const call = (socket, event, ...args) =>
    new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error(event + ": no answer")), 30000);
        socket.emit(event, ...args, (res) => {
            clearTimeout(timer);
            if (res && res.ok === false) {
                reject(new Error(event + ": " + res.msg));
            } else {
                resolve(res);
            }
        });
    });

// One signed-in connection, and the monitor list Kuma sends after sign-in
// and after every change.
function connect() {
    return new Promise((resolve, reject) => {
        const socket = io(kuma, { reconnection: false, timeout: 20000 });
        let monitors = null;
        socket.on("monitorList", (list) => {
            monitors = list;
        });
        socket.once("connect_error", reject);
        socket.once("connect", async () => {
            try {
                await call(socket, "login", { username, password, token: "" });
                for (let i = 0; i < 30 && monitors === null; i++) {
                    await sleep(500);
                }
                resolve({ socket, monitors: () => monitors || {} });
            } catch (e) {
                socket.close();
                reject(e);
            }
        });
    });
}

// The stack's group name from host/stack/id; the host is added when the
// same stack name runs on several hosts.
function groups(monitors) {
    const byStack = new Map();
    for (const m of Object.values(monitors)) {
        if (m.type === "group") {
            continue; // a group monitor only repeats its members
        }
        const tag = (m.tags || []).find((t) => t.name === TAG && t.value);
        if (!tag) {
            continue;
        }
        const [host, stack] = tag.value.split("/");
        if (!stack) {
            continue;
        }
        if (!byStack.has(stack)) {
            byStack.set(stack, new Map());
        }
        const hosts = byStack.get(stack);
        if (!hosts.has(host)) {
            hosts.set(host, []);
        }
        hosts.get(host).push(m);
    }
    const out = [];
    for (const [stack, hosts] of byStack) {
        for (const [host, list] of hosts) {
            const name = hosts.size > 1 ? stack + " (" + host + ")" : stack;
            list.sort((a, b) => a.name.localeCompare(b.name));
            out.push({ name, monitorList: list.map((m) => ({ id: m.id })) });
        }
    }
    return out.sort((a, b) => a.name.localeCompare(b.name));
}

async function sync() {
    const { socket, monitors } = await connect();
    try {
        let page = await call(socket, "getStatusPage", slug).catch(() => null);
        if (!page) {
            await call(socket, "addStatusPage", title, slug);
            console.log("status page /status/" + slug + " created");
            page = await call(socket, "getStatusPage", slug);
        }
        const res = await fetch(kuma + "/api/status-page/" + encodeURIComponent(slug));
        const current = res.ok ? (await res.json()).publicGroupList || [] : [];
        const all = monitors();
        const tagged = (id) => ((all[id] && all[id].tags) || []).some((t) => t.name === TAG);
        const mine = (g) => (g.monitorList || []).every((m) => tagged(m.id));
        const wanted = groups(all);

        // The user's groups stay, in their place; ours follow, by name.
        const kept = current.filter((g) => !mine(g)).map((g) => ({
            id: g.id,
            name: g.name,
            monitorList: (g.monitorList || []).map((m) => ({ id: m.id, sendUrl: m.sendUrl, url: m.url })),
        }));
        const reuse = new Map(current.filter(mine).map((g) => [g.name, g.id]));
        const next = kept.concat(wanted.map((g) => ({ ...g, id: reuse.get(g.name) })));

        const shape = (list) => JSON.stringify(list.map((g) => [g.name, g.monitorList.map((m) => m.id)]));
        const before = shape(current.map((g) => ({ name: g.name, monitorList: g.monitorList || [] })));
        if (shape(next) === before) {
            return;
        }
        const config = page.config;
        await call(socket, "saveStatusPage", slug, config, config.icon || "", next);
        console.log("status page /status/" + slug + ": " + wanted.map((g) => g.name + " (" + g.monitorList.length + ")").join(", "));
    } finally {
        socket.close();
    }
}

(async () => {
    for (;;) {
        try {
            await sync();
        } catch (e) {
            console.log("status page: " + e.message + "; trying again in a minute");
        }
        await sleep(EVERY);
    }
})();
