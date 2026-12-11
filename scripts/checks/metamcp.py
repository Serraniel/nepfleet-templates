# SPDX-License-Identifier: AGPL-3.0-or-later
# Run by test-templates.py, with its helpers (run, stack_name, OVERRIDES, …).


def after_deploy():
    """The admin from the inputs signs in as an administrator and sign-up is
    closed. A server's token can be saved, and is stored encrypted. An endpoint
    answers with its API key and not without. The gateway doesn't run as the
    database's superuser."""
    c = stack_name("metamcp")
    v = OVERRIDES["metamcp"]
    origin = run("docker", "exec", f"{c}-metamcp-1", "printenv", "APP_URL").stdout.strip()

    def post(path, body, *headers):
        """Status, headers and body of a POST as the browser sends it. The
        session cookie is Secure, which curl won't keep over plain http."""
        args = [a for h in (f"Origin: {origin}", "Content-Type: application/json", *headers) for a in ("-H", h)]
        out = run("docker", "exec", f"{c}-metamcp-1", "curl", "-s", "-i", "-m", "60", *args,
                  "-d", json.dumps(body), f"http://localhost:12008{path}").stdout
        head, _, text = out.replace("\r\n", "\n").partition("\n\n")
        return int(head.split()[1]), head, text

    def sql(query):
        return run("docker", "exec", f"{c}-db-1", "psql", "-U", "metamcp", "-Atc", query).stdout.strip()

    login = {"email": v["ADMIN_EMAIL"], "password": v["ADMIN_PASSWORD"]}
    status, head, text = post("/api/auth/sign-in/email", login)
    if status != 200:
        raise SystemExit(f"metamcp: the admin from the inputs can't sign in ({status}): {text}")
    cookie = "Cookie: " + "; ".join(re.findall(r"(?im)^set-cookie: ([^;]+)", head))
    if (role := sql("SELECT email || ' ' || role FROM users")) != f"{v['ADMIN_EMAIL']} admin":
        raise SystemExit(f"metamcp: expected the admin as the only account, got {role!r}")
    status, _, text = post("/api/auth/sign-up/email", {"email": "visitor@example.test", "password": "ci-visitor-password", "name": "Visitor"})
    if status < 400 or sql("SELECT count(*) FROM users") != "1":
        raise SystemExit(f"metamcp: sign-up is open ({status}): {text}")

    def trpc(name, body):
        status, _, text = post(f"/trpc/frontend/frontend.{name}", body, cookie)
        data = json.loads(text).get("result", {}).get("data", {}) if status == 200 else {}
        if not data or data.get("success") is False:
            raise SystemExit(f"metamcp: {name} failed ({status}): {text}")
        return data.get("data", data)

    server = trpc("mcpServers.create", {"name": "ci", "type": "STREAMABLE_HTTP", "url": "https://mcp.example.test/mcp", "bearerToken": "ci-upstream-token"})
    stored = sql("SELECT bearer_token FROM mcp_servers WHERE name = 'ci'")
    if not stored or "ci-upstream-token" in stored:
        raise SystemExit(f"metamcp: a server's token isn't stored encrypted: {stored!r}")
    namespace = trpc("namespaces.create", {"name": "ci", "mcpServerUuids": []})
    endpoint = trpc("endpoints.create", {"name": "ci", "namespaceUuid": namespace["uuid"], "enableClientMaxRate": False})
    key = trpc("apiKeys.create", {"name": "ci", "endpoint_uuid": endpoint["uuid"]})["key"]
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "ci", "version": "1"}}}
    accept = "Accept: application/json, text/event-stream"
    status, _, text = post("/metamcp/ci/mcp", hello, accept)
    if status != 401:
        raise SystemExit(f"metamcp: the endpoint answered {status} without a key, not 401: {text}")
    status, _, text = post("/metamcp/ci/mcp", hello, accept, f"Authorization: Bearer {key}")
    if status != 200 or "serverInfo" not in text:
        raise SystemExit(f"metamcp: the endpoint doesn't answer its key ({status}): {text}")
    roles = sql("SELECT DISTINCT usename || ' ' || usesuper FROM pg_stat_activity JOIN pg_user USING (usename) WHERE client_addr IS NOT NULL")
    if roles != "metamcp_runtime false":
        raise SystemExit(f"metamcp: the gateway's database connections are {roles!r}, not only metamcp_runtime without superuser")
    print(f"     admin signs in, sign-up closed, server {server['uuid']} with an encrypted token, endpoint needs its key")
