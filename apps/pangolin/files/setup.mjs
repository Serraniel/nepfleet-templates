// Pangolin's first-run screen asks for a one-time setup token from its log.
// This makes the administrator from the stack's inputs with that token
// instead, so the screen is never open on a public domain. It does nothing
// once a server administrator exists.
const api = "http://pangolin:3000/api/v1";
const headers = { "Content-Type": "application/json", "X-CSRF-Token": "x-csrf-protection" };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function setupDone() {
  for (let i = 0; i < 90; i++) {
    try {
      const r = await fetch(`${api}/auth/initial-setup-complete`);
      if (r.ok) return (await r.json()).data.complete;
    } catch {}
    await sleep(2000);
  }
  throw new Error("Pangolin didn't answer within three minutes");
}

const password = process.env.ADMIN_PASSWORD;
const strong = password.length >= 8 && /[A-Z]/.test(password) && /[a-z]/.test(password) &&
  /[0-9]/.test(password) && /[~!`@#$%^&*()_\-+={}[\]|\\:;"'<>,./?]/.test(password);

if (await setupDone()) {
  console.log("Pangolin already has its administrator");
  process.exit(0);
}
if (!strong) {
  console.error("ADMIN_PASSWORD needs 8 or more characters with an uppercase and a lowercase letter, a digit and a special character");
  process.exit(1);
}
const r = await fetch(`${api}/auth/set-server-admin`, {
  method: "PUT",
  headers,
  body: JSON.stringify({ email: process.env.ADMIN_EMAIL, password, setupToken: process.env.SETUP_TOKEN }),
});
if (!r.ok) {
  console.error(`Pangolin refused the administrator (${r.status}): ${await r.text()}`);
  process.exit(1);
}
console.log(`administrator ${process.env.ADMIN_EMAIL} created`);
