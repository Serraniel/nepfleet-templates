# SPDX-License-Identifier: AGPL-3.0-or-later
# Run by test-templates.py, with its helpers (run, stack_name, OVERRIDES, …).


def after_deploy():
    """The administrator from the inputs signs in, and sign-up without an
    invitation is refused. A resource the administrator publishes is served
    by Traefik over HTTPS, as Caddy reaches it, and with Pangolin's sign-in
    on it is refused without a session."""
    c = stack_name("pangolin")
    v = OVERRIDES["pangolin"]

    def api(method, path, body=None, cookie=None):
        args = ["-H", "Content-Type: application/json", "-H", "X-CSRF-Token: x-csrf-protection"]
        if cookie:
            args += ["-H", cookie]
        if body is not None:
            args += ["-d", json.dumps(body)]
        out = run("docker", "exec", f"{c}-pangolin-1", "curl", "-s", "-i", "-m", "60", "-X", method, *args,
                  f"http://localhost:3000/api/v1{path}").stdout
        head, _, text = out.replace("\r\n", "\n").partition("\n\n")
        try:
            data = json.loads(text)
        except ValueError:
            data = {}
        return int(head.split()[1]), head, data

    status, head, data = api("POST", "/auth/login", {"email": v["ADMIN_EMAIL"], "password": v["ADMIN_PASSWORD"]})
    if status != 200:
        raise SystemExit(f"pangolin: the administrator from the inputs can't sign in ({status}): {data}")
    cookie = "Cookie: " + "; ".join(re.findall(r"(?im)^set-cookie: ([^;]+)", head))
    status, _, data = api("PUT", "/auth/signup", {"email": "visitor@example.test", "password": "Ci-Visitor-Pass-1!"})
    if status < 400:
        raise SystemExit(f"pangolin: sign-up without an invitation is open ({status}): {data}")

    def create(path, body):
        status, _, data = api("PUT", path, body, cookie)
        if status >= 300:
            raise SystemExit(f"pangolin: PUT {path} failed ({status}): {data}")
        return data["data"]

    create("/org", {"orgId": "ci", "name": "CI", "subnet": "100.90.128.0/24", "utilitySubnet": "100.96.128.0/24"})
    site = create("/org/ci/site", {"name": "here", "type": "local"})
    res = create("/org/ci/resource", {"name": "ci", "subdomain": "ci", "domainId": "resources", "mode": "http"})
    # The target is Pangolin's own API, so the check needs no extra container.
    create(f"/resource/{res['resourceId']}/target", {"siteId": site["siteId"], "ip": "pangolin", "port": 3001, "method": "http"})
    host = res["fullDomain"]

    def fetch():
        """Status of the resource through Traefik over HTTPS, as Caddy asks."""
        out = run("docker", "run", "--rm", "--network", f"{c}_default", ALPINE, "sh", "-c",
                  f"wget -q -S -O /dev/null --no-check-certificate --header 'Host: {host}' https://gerbil/api/v1/ 2>&1 | head -1; true").stdout
        m = re.search(r"HTTP/\S+ (\d+)", out)
        return int(m.group(1)) if m else 0

    def wait_for(want, what):
        got = 0
        for _ in range(30):   # Traefik polls Pangolin every 5 seconds
            got = fetch()
            if got == want:
                return
            time.sleep(2)
        raise SystemExit(f"pangolin: {what}: Traefik answered {got}, not {want}")

    api("POST", f"/resource/{res['resourceId']}", {"sso": False}, cookie)
    wait_for(200, f"the resource {host} isn't served")
    api("POST", f"/resource/{res['resourceId']}", {"sso": True}, cookie)
    wait_for(401, f"the resource {host} with sign-in on is open")
    print(f"     admin signs in, sign-up closed, resource {host} served, and refused with sign-in on")
