# SPDX-License-Identifier: AGPL-3.0-or-later
# Run by test-templates.py, with its helpers (run, stack_name, OVERRIDES, …).


def sign_in(c, v):
    """An access token for the owner, got as the dashboard gets one: the
    embedded identity provider's login form, then the code exchange (PKCE).
    It talks to the server's container address from here; the redirects
    name the public domain, which is mapped back to that address."""
    import base64
    import hashlib
    import http.cookiejar
    import urllib.parse
    import urllib.request

    ip = run("docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}",
             f"{c}-netbird-server-1").stdout.split()[0]
    public = run("docker", "exec", f"{c}-dashboard-1", "printenv", "AUTH_AUTHORITY").stdout.strip().removesuffix("/oauth2")
    local = f"http://{ip}"
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    redirect = public + "/nb-auth"

    class Stop(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), Stop())

    def go(url, data=None):
        """Status, Location and body; public URLs are sent to the container."""
        url = url.replace(public, local) if url.startswith(public) else urllib.parse.urljoin(local, url)
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None,
                                     headers={"Host": urllib.parse.urlparse(public).netloc})
        try:
            with opener.open(req, timeout=30) as r:
                return r.status, r.headers.get("Location", ""), r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Location", ""), e.read().decode()

    query = urllib.parse.urlencode({"client_id": "netbird-dashboard", "response_type": "code", "scope": "openid profile email",
                                    "redirect_uri": redirect, "state": "ci", "code_challenge": challenge, "code_challenge_method": "S256"})
    status, location, body = go(f"{local}/oauth2/auth?{query}")
    form = None
    for _ in range(6):   # to the local login form, through any connector choice
        if location:
            status, location, body = go(location)
            continue
        m = re.search(r'<form[^>]*action="([^"]+)"', body)
        if m and 'name="password"' in body:
            form = m.group(1).replace("&amp;", "&")
            break
        m = re.search(r'href="([^"]*/auth/local[^"]*)"', body)
        if not m:
            break
        status, location, body = go(m.group(1).replace("&amp;", "&"))
    if not form:
        raise SystemExit(f"netbird: no login form ({status}): {body[:300]}")
    status, location, body = go(form, {"login": v["ADMIN_EMAIL"], "password": v["ADMIN_PASSWORD"]})
    for _ in range(6):   # past an approval screen, if any, to the dashboard with a code
        if location.startswith(redirect):
            break
        if location:
            status, location, body = go(location)
            continue
        m = re.search(r'<form[^>]*method="post"[^>]*action="([^"]*)"', body) or re.search(r'<form[^>]*action="([^"]*)"', body)
        req = re.search(r'name="req" value="([^"]+)"', body)
        if not (m and req):
            break
        status, location, body = go(m.group(1).replace("&amp;", "&") or "/oauth2/approval", {"req": req.group(1), "approval": "approve"})
    code = urllib.parse.parse_qs(urllib.parse.urlparse(location).query).get("code", [""])[0]
    if not code:
        raise SystemExit(f"netbird: the owner from the inputs can't sign in ({status} {location}): {body[:300]}")
    status, _, body = go(f"{local}/oauth2/token", {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect,
                                                   "client_id": "netbird-dashboard", "code_verifier": verifier})
    if status != 200:
        raise SystemExit(f"netbird: no token for the owner ({status}): {body[:300]}")
    tokens = json.loads(body)
    return tokens.get("access_token") or tokens["id_token"]


def after_deploy():
    """The owner from the inputs exists and the first-run page is closed. A
    setup key made through the API lets a real NetBird client join, and the
    peer then shows in the API."""
    c = stack_name("netbird")
    net = f"{c}_default"

    def api(method, path, body=None, token=None):
        """Status and body, asked from inside the stack's network: the
        server's image has no curl."""
        args = ["wget", "-q", "-S", "-O", "-", "--header", "Content-Type: application/json"]
        if token:
            args += ["--header", f"Authorization: Bearer {token}"]
        if method == "POST":
            args += ["--post-data", json.dumps(body or {})]
        script = " ".join("'" + a.replace("'", "'\\''") + "'" for a in args) + f" http://netbird-server:80/api{path} 2>&1; true"
        out = run("docker", "run", "--rm", "--network", net, ALPINE, "sh", "-c", script).stdout
        m = re.search(r"HTTP/\S+ (\d+)", out)
        start = min([i for i in (out.find("{"), out.find("[")) if i >= 0], default=-1)
        try:
            data = json.loads(out[start:]) if start >= 0 else None
        except ValueError:
            data = None
        return (int(m.group(1)) if m else 0), data

    status, data = api("GET", "/instance")
    if status != 200 or data.get("setup_required") is not False:
        raise SystemExit(f"netbird: setup didn't make the owner ({status}): {data}")
    status, data = api("POST", "/setup", {"email": "visitor@example.test", "password": "ci-visitor-password", "name": "Visitor"})
    if status < 400:
        raise SystemExit(f"netbird: the first-run setup is still open ({status}): {data}")

    token = sign_in(c, OVERRIDES["netbird"])
    status, key = api("POST", "/setup-keys", {"name": "ci", "type": "one-off", "expires_in": 86400, "auto_groups": [], "usage_limit": 1}, token)
    if status != 200 or not key.get("key"):
        raise SystemExit(f"netbird: no setup key ({status}): {key}")

    peer = f"{c}-ci-peer"
    run("docker", "run", "-d", "--name", peer, "--network", net, "--cap-add", "NET_ADMIN", "--hostname", "ci-peer",
        "-e", f"NB_SETUP_KEY={key['key']}", "-e", "NB_MANAGEMENT_URL=http://netbird-server:80",
        "-e", "NB_FOREGROUND_MODE=true", "netbirdio/netbird:0.85.1")
    try:
        peers = []
        for _ in range(45):
            status, peers = api("GET", "/peers", token=token)
            if status == 200 and any(p.get("hostname") == "ci-peer" for p in peers or []):
                break
            time.sleep(2)
        else:
            logs = run("docker", "logs", "--tail", "30", peer, check=False).stderr
            raise SystemExit(f"netbird: the client didn't join ({status}): {peers}\n{logs}")
    finally:
        run("docker", "rm", "-fv", peer, check=False)
    print("     owner set up, first-run page closed, a client joined with a setup key")
