#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Installs templates the way a user does, with test values.

  test-templates.py deploy <nepfleet> NAME...     nepfleet apply (health-gated), then tear down
  test-templates.py deploy-swarm <nepfleet> NAME...
                                                 the same as a swarm stack, on a one-node
                                                 swarm (docker swarm init when there is none)
  test-templates.py soak <nepfleet> DIR NAME... --local [--domain ZONE]
                                                 install them in one fleet in DIR that stays,
                                                 with caddy, homepage and uptime-kuma, for
                                                 NepFleet's soak test (nepfleet verify over days);
                                                 names under ZONE (e.g. soak.home.arpa, which
                                                 Caddy serves from its own CA) instead of
                                                 example.test, for a host that resolves them
  test-templates.py list   [--deploy] [--swarm] [--changed BASE]
                                                 template names (for a CI matrix); with
                                                 --swarm, only those that support it; with
                                                 --changed, only those touched since BASE

Needs docker, git, sops and age-keygen on PATH. Values come from each
input's default, else from its type; scripts/test-values.json overrides
them per template where a type alone is not enough.
"""
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Never a real install's ingress network. Each run gets its own, because a run
# removes its network when it ends and would cut off another run's stacks.
NETWORK = "nepfleet_templates_it_" + secrets.token_hex(4)
ALPINE = "alpine:3.24@sha256:be2656061b536c1883c4034790e21d0a09c5aaaf51968b89368a3c0371ea2c9a"
RCLONE = "rclone/rclone:1.76.0@sha256:7cbeec24a44f206067597c0368be4de90ae19a64d5113c7d1938bd737a81e466"
OVERRIDES = json.loads((ROOT / "scripts" / "test-values.json").read_text())
# Templates deployed behind Anubis, each with a path its spec.botCheck.allow lets through.
BOT_CHECK = OVERRIDES.get("_bot_check", {})


def run(*args, cwd=None, env=None, check=True, capture=True):
    p = subprocess.run(args, cwd=cwd, env=env, text=True, capture_output=capture)
    if check and p.returncode != 0:
        raise SystemExit(f"$ {' '.join(map(str, args))}\n{p.stdout}{p.stderr}")
    return p


def catalogue(nf):
    return json.loads(run(nf, "template", "index", ROOT).stdout)["templates"]


def value(tpl, inp, fleet):
    """A test value for inp, or None to leave an optional input empty. Names
    are under example.test, or under fleet.domain (soak --domain)."""
    v = test_value(tpl, inp, fleet)
    if isinstance(v, str) and fleet.domain != "example.test":
        v = v.replace("example.test", fleet.domain)
    return v


def test_value(tpl, inp, fleet):
    name, typ = inp["name"], inp.get("type", "string")
    over = OVERRIDES.get(tpl["name"], {})
    if name in over:
        return over[name].format(**fleet.facts)
    if name in ("PUID", "PGID"):  # the runner's user owns the test's directories
        return str(fleet.facts["uid" if name == "PUID" else "gid"])
    if typ == "path":
        # Never a real host directory, even when the template defaults to one.
        v = fleet.dir / "paths" / tpl["name"] / name.lower()
        v.mkdir(parents=True, exist_ok=True)
        return str(v)
    if inp.get("default") and typ != "secret":
        return inp["default"]
    if not inp.get("required"):
        return None
    v = {
        "hostname": f"{tpl['name']}.example.test",
        "url": f"https://{tpl['name']}.example.test",
        "email": "ci@example.test",
        "int": "1",
        "bool": "false",
        "secret": "ci-" + secrets.token_hex(16),
    }.get(typ)
    if typ == "enum":
        v = inp["options"][0]
    return v if v is not None else "ci"


def replace(text, old, new):
    """str.replace that fails when nothing matched, so a changed skeleton
    cannot silently test the wrong thing."""
    if old not in text:
        raise SystemExit(f"test-templates.py: expected {old!r} in a generated file; nepfleet changed, update the script")
    return text.replace(old, new, 1)


class Fleet:
    """A throwaway fleet repository with this checkout as template source;
    with dir, one that stays (soak)."""

    def __init__(self, nf, dir=None, domain="example.test"):
        self.nf = nf
        self.domain = domain
        if dir:
            self.dir = Path(dir).resolve()
            self.dir.mkdir(parents=True)
        else:
            self.dir = Path(tempfile.mkdtemp(prefix="nepfleet-templates-it."))
        key = self.dir / "age.key"
        run("age-keygen", "-o", key)
        self.env = dict(os.environ, SOPS_AGE_KEY_FILE=str(key))
        pub = run("age-keygen", "-y", key).stdout.strip()
        run(nf, "init", self.dir / "fleet")
        self.fleet = self.dir / "fleet"
        y = (self.fleet / "fleet.yaml").read_text()
        y = replace(y, "      url: https://github.com/Serraniel/nepfleet-templates\n", f"      path: {ROOT}\n")
        y = replace(y, "      ref: main\n", "")
        y = replace(y, "    age: []", f'    age: ["{pub}"]')
        y = replace(y, "spec:\n", f"spec:\n  ingressNetwork: {NETWORK}\n")
        (self.fleet / "fleet.yaml").write_text(y)
        self.facts = {"workdir": self.dir, "age_public_key": pub, "uid": os.getuid(), "gid": os.getgid(),
                      "docker_gid": docker_gid()}

    def nepfleet(self, cmd, *args, check=True):
        return run(self.nf, cmd, "--fleet", self.fleet, "--state", self.dir / "state", "--host", "it", *args,
                   cwd=self.fleet, env=self.env, check=check)

    def new(self, tpl, mode="compose"):
        """Creates stack it-<template>: never a name a real project may have."""
        sets = []
        for inp in tpl["inputs"]:
            v = value(tpl, inp, self)
            if v is not None:
                sets += ["--set", f"{inp['name']}={v}"]
        p = run(self.nf, "new", tpl["name"], stack_name(tpl["name"]), "--target", "it", *sets,
                cwd=self.fleet, env=self.env, check=False)
        if p.returncode != 0:
            raise SystemExit(f"{tpl['name']}: nepfleet new refused the test values (add one to scripts/test-values.json):\n{p.stdout}{p.stderr}")
        stack = self.fleet / ("system" if tpl["tier"] == "system" else "stacks") / stack_name(tpl["name"]) / "stack.yaml"
        if mode == "swarm":
            stack.write_text(replace(stack.read_text(), "\nspec:\n", "\nspec:\n    mode: swarm\n"))  # yaml.v3 indents by 4
        elif tpl["name"] in BOT_CHECK:
            stack.write_text(replace(stack.read_text(), "\nspec:\n", "\nspec:\n    botCheck:\n        enabled: true\n"))

    def cleanup(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def docker_gid():
    """The group of the Docker socket (rootless Docker or DOCKER_HOST: ours)."""
    try:
        return os.stat("/var/run/docker.sock").st_gid
    except OSError:
        return os.getgid()


def stack_name(template):
    return "it-" + template


def deploy(nf, names):
    if not os.environ.get("CI") and "--local" not in sys.argv:
        raise SystemExit("deploy starts real containers (some watch or update the host's other containers); run it in CI, or pass --local")
    names = [n for n in names if n != "--local"]
    tpls = {t["name"]: t for t in catalogue(nf)}
    failed = []
    for name in names:
        if name in OVERRIDES.get("_ci_only", {}) and not os.environ.get("CI"):
            print(f"skip {name}: {OVERRIDES['_ci_only'][name]}")
            continue
        fleet = Fleet(nf)
        try:
            fleet.new(tpls[name])
            p = fleet.nepfleet("apply", "--yes", "--wait", "5m", stack_name(name), check=False)
            print(p.stdout + p.stderr)
            print(("ok   " if p.returncode == 0 else "FAIL ") + name)
            if p.returncode != 0:
                failed.append(name)
                # "Unhealthy" says little: the containers' own words are why.
                logs = run("docker", "compose", "-p", stack_name(name), "logs", "--no-color", "--tail", "40", check=False)
                print(logs.stdout + logs.stderr)
            else:
                try:
                    check_stays_up(name)
                    check_metrics(name)
                    check_bot_check(name)
                    after = template_check(name)
                    if after:
                        after()
                        print("ok   " + name + " works")
                except SystemExit as e:
                    print(e)
                    failed.append(name)
        finally:
            # Only this test's own project, by its rendered files: without
            # --file, compose would pick up a compose.yaml from the cwd.
            d = fleet.dir / "state" / "stacks" / stack_name(name)
            if (d / "compose.yaml").exists():
                run("docker", "compose", "--project-name", stack_name(name), "--project-directory", d,
                    "--file", d / "compose.yaml", "--env-file", d / ".env",
                    "down", "--volumes", "--remove-orphans", cwd=d, check=False)
            run("docker", "network", "rm", NETWORK, check=False)
            # Bind mounts may hold files containers wrote as root.
            run("docker", "run", "--rm", "-v", f"{fleet.dir}:/w", ALPINE, "rm", "-rf", "/w/paths", "/w/state", check=False)
            fleet.cleanup()
    if failed:
        raise SystemExit(f"{len(failed)} template(s) did not become healthy: {', '.join(failed)}")


def soak(nf, dir, names):
    """Installs the templates in one fleet that stays, to be checked over
    time with NepFleet's soak test (test/soak/soak.sh runs nepfleet verify).
    caddy, homepage and uptime-kuma are added when not named: verify asks
    them whether they acted on every stack's labels."""
    if not os.environ.get("CI") and "--local" not in names:
        raise SystemExit("soak starts real containers that stay; run it on a test host, and pass --local")
    names = [n for n in names if n != "--local"]
    domain = "example.test"
    if "--domain" in names:
        i = names.index("--domain")
        domain = names[i + 1]
        del names[i:i + 2]
    tpls = {t["name"]: t for t in catalogue(nf)}
    for system in ("caddy", "homepage", "uptime-kuma"):
        if system not in names:
            names.insert(0, system)
    unknown = [n for n in names if n not in tpls]
    if unknown:
        raise SystemExit("no such template: " + ", ".join(unknown))
    fleet = Fleet(nf, dir, domain)
    for name in names:
        fleet.new(tpls[name])
    for cfg in (["user.name", "template soak"], ["user.email", "soak@nepfleet.invalid"], ["commit.gpgsign", "false"]):
        run("git", "config", *cfg, cwd=fleet.fleet)
    run("git", "add", "-A", cwd=fleet.fleet)
    run("git", "commit", "-qm", "template soak: " + " ".join(names), cwd=fleet.fleet, check=False)
    failed = []
    for name in names:
        p = fleet.nepfleet("apply", "--yes", "--wait", "10m", stack_name(name), check=False)
        print(("ok   " if p.returncode == 0 else "FAIL ") + name)
        if p.returncode != 0:
            print(p.stdout[-3000:] + p.stderr[-3000:])
            failed.append(name)
    # What apply wrote (lock files, generated secrets) is part of the fleet.
    run("git", "add", "-A", cwd=fleet.fleet)
    run("git", "commit", "-qm", "template soak: applied", cwd=fleet.fleet, check=False)
    print(f"\nfleet {fleet.fleet}, state {fleet.dir / 'state'}, host it, SOPS_AGE_KEY_FILE={fleet.dir / 'age.key'}")
    print(f"nepfleet verify --fleet {fleet.fleet} --state {fleet.dir / 'state'} --host it")
    if failed:
        raise SystemExit(f"{len(failed)} template(s) did not become healthy: {', '.join(failed)}")


def supports_swarm(name):
    """Whether template NAME declares supports.swarm (read from its template.yaml)."""
    for tier in ("system", "apps"):
        f = ROOT / tier / name / "template.yaml"
        if f.exists():
            for line in f.read_text().splitlines():
                if line.strip().startswith("supports:"):
                    return "swarm: true" in line
    return False


def short_services(stack):
    """The stack's services that run fewer replicas than they want, as
    "name running/wanted". A one-shot that finished shows 0/1 with its task
    Complete: that is fine."""
    out = []
    ls = run("docker", "service", "ls", "--filter", f"label=com.docker.stack.namespace={stack}",
             "--format", "{{.Name}} {{.Replicas}}").stdout
    for line in ls.splitlines():
        if not line.strip():
            continue
        svc, replicas = line.split(" ", 1)
        running, wanted = replicas.split(" ")[0].split("/")
        if running == wanted:
            continue
        states = run("docker", "service", "ps", svc, "--format", "{{.CurrentState}}", check=False).stdout.splitlines()
        if states and states[0].startswith("Complete"):
            continue
        out.append(f"{svc} {running}/{wanted}")
    return out


def stack_gone(stack):
    """Waits until docker stack rm has removed the stack's services and containers."""
    for _ in range(90):
        services = run("docker", "service", "ls", "-q", "--filter", f"label=com.docker.stack.namespace={stack}", check=False).stdout.strip()
        containers = run("docker", "ps", "-aq", "--filter", f"label=com.docker.stack.namespace={stack}", check=False).stdout.strip()
        if not services and not containers:
            return
        time.sleep(1)


def deploy_swarm(nf, names):
    """Each template as a swarm stack, through nepfleet apply, on a one-node swarm."""
    if not os.environ.get("CI") and "--local" not in sys.argv:
        raise SystemExit("deploy-swarm starts real services and may turn swarm mode on; run it in CI, or pass --local")
    names = [n for n in names if n != "--local"]
    if run("docker", "info", "--format", "{{.Swarm.LocalNodeState}}").stdout.strip() != "active":
        run("docker", "swarm", "init", "--advertise-addr", "127.0.0.1")
    tpls = {t["name"]: t for t in catalogue(nf)}
    failed = []
    for name in names:
        fleet = Fleet(nf)
        stack = stack_name(name)
        try:
            fleet.new(tpls[name], mode="swarm")
            p = fleet.nepfleet("apply", "--yes", "--wait", "5m", stack, check=False)
            print(p.stdout + p.stderr)
            ok = p.returncode == 0
            if ok:
                short = short_services(stack)
                if short:
                    print("not all replicas run: " + "; ".join(short))
                    ok = False
                label = run("docker", "node", "ls", "--filter", f"node.label=nepfleet.data.{stack}", "-q").stdout.strip()
                print(f"data node for {stack}: {label or '(none: no local volumes)'}")
            after = template_check(name, swarm=True)
            if ok and after:
                try:
                    after()
                    print("ok   " + name + " works (swarm)")
                except SystemExit as e:
                    print(e)
                    ok = False
            print(("ok   " if ok else "FAIL ") + name + " (swarm)")
            if not ok:
                failed.append(name)
                ps = run("docker", "stack", "ps", stack, "--no-trunc", "--format", "{{.Name}} {{.CurrentState}} {{.Error}}", check=False)
                print(ps.stdout + ps.stderr)
                # A task's error is only its exit code: the services' own words are why.
                for svc in run("docker", "stack", "services", stack, "--format", "{{.Name}}", check=False).stdout.split():
                    logs = run("docker", "service", "logs", "--no-trunc", "--tail", "25", svc, check=False)
                    print(f"--- {svc}\n{logs.stdout}{logs.stderr}")
        finally:
            run("docker", "stack", "rm", stack, check=False)
            stack_gone(stack)
            for v in run("docker", "volume", "ls", "-q", "--filter", f"label=com.docker.stack.namespace={stack}", check=False).stdout.split():
                run("docker", "volume", "rm", v, check=False)
            node = run("docker", "info", "--format", "{{.Swarm.NodeID}}", check=False).stdout.strip()
            if node:  # docker node update takes no "self"
                run("docker", "node", "update", "--label-rm", f"nepfleet.data.{stack}", node, check=False)
            run("docker", "network", "rm", NETWORK, check=False)
            run("docker", "run", "--rm", "-v", f"{fleet.dir}:/w", ALPINE, "rm", "-rf", "/w/paths", "/w/state", check=False)
            fleet.cleanup()
    if failed:
        raise SystemExit(f"{len(failed)} swarm template(s) did not deploy: {', '.join(failed)}")


def check_immich():
    """The setup job created the admin from the inputs: Immich offers no admin
    sign-up any more, skips its welcome steps, and the admin signs in."""
    c = stack_name("immich")
    base = "http://localhost:2283/api"
    creds = json.dumps({"email": OVERRIDES["immich"]["ADMIN_EMAIL"], "password": OVERRIDES["immich"]["ADMIN_PASSWORD"]})

    def curl(*args):
        return run("docker", "exec", f"{c}-immich-server-1", "curl", "-s", *args, check=False).stdout

    config = json.loads(curl(f"{base}/server/config") or "{}")
    if not config.get("isInitialized") or not config.get("isOnboarded"):
        raise SystemExit(f"immich: still offers its first-run setup: {config}")
    login = json.loads(curl("-X", "POST", "-H", "Content-Type: application/json", "-d", creds, f"{base}/auth/login") or "{}")
    if not login.get("accessToken") or not login.get("isAdmin") or login.get("shouldChangePassword") or not login.get("isOnboarded"):
        raise SystemExit(f"immich: the admin from the inputs doesn't sign in ready to use: {login}")
    signup = curl("-o", "/dev/null", "-w", "%{http_code}", "-X", "POST", "-H", "Content-Type: application/json",
                  "-d", '{"email":"other@example.test","password":"x","name":"x"}', f"{base}/auth/admin-sign-up")
    if signup != "400":
        raise SystemExit(f"immich: admin sign-up answered {signup}, not 400")


def check_sure():
    """The worker processes jobs, sign-up is closed, the admin from the inputs
    signs in (and setup does nothing on a second run), and no usage data goes
    to Sure's PostHog project."""
    c = stack_name("sure")
    state = run("docker", "inspect", "--format", "{{.State.Status}} {{.RestartCount}}", f"{c}-worker-1").stdout.split()
    # A running Sidekiq registers itself in Redis (database 1, REDIS_URL).
    workers = []
    for _ in range(30):
        workers = run("docker", "exec", f"{c}-redis-1", "valkey-cli", "-n", "1", "smembers", "processes").stdout.split()
        if workers:
            break
        time.sleep(2)
    if state != ["running", "0"] or not workers:
        logs = run("docker", "logs", "--tail", "40", f"{c}-worker-1", check=False)
        raise SystemExit(f"sure: the worker isn't processing jobs ({state}):\n{logs.stdout}{logs.stderr}")
    domain = run("docker", "exec", f"{c}-web-1", "printenv", "APP_DOMAIN").stdout.strip()

    def get(path, *args):
        """Status, Location, cookie and body of a request to web for its domain.
        Sure's cookies are Secure, which curl won't keep over plain http, so
        the session cookie is carried by hand."""
        out = run("docker", "exec", f"{c}-web-1", "curl", "-s", "-D", "-", "-H", f"Host: {domain}",
                  "-H", "X-Forwarded-Proto: https", *args, "http://localhost:3000" + path).stdout
        # run() reads text, which turns the headers' \r\n into \n.
        head, _, body = out.replace("\r\n", "\n").partition("\n\n")
        lines = head.split("\n")
        hdr, cookies = {}, []
        for line in lines[1:]:
            k, _, v = line.partition(":")
            k, v = k.strip().lower(), v.strip()
            hdr.setdefault(k, v)
            if k == "set-cookie":
                cookies.append(v.split(";")[0])
        return lines[0].split(" ")[1], hdr.get("location", ""), "; ".join(cookies), body

    code, loc, _, _ = get("/registration/new")
    if code != "302" or not loc.endswith("/sessions/new"):
        raise SystemExit(f"sure: sign-up is open (registration answered {code} {loc})")
    _, _, cookie, body = get("/sessions/new")
    m = re.search(r'name="authenticity_token" value="([^"]+)"', body)
    if not m:
        raise SystemExit("sure: no sign-in form")
    code, loc, cookie, _ = get("/sessions", "-H", f"Cookie: {cookie}", "--data-urlencode", f"authenticity_token={m.group(1)}",
                               "--data-urlencode", f"email={OVERRIDES['sure']['ADMIN_EMAIL']}",
                               "--data-urlencode", f"password={OVERRIDES['sure']['ADMIN_PASSWORD']}")
    # Signed in, Sure sends a new user to its profile questions, not to sign-in.
    code2, loc2, _, _ = get("/", "-H", f"Cookie: {cookie}")
    if code != "302" or code2 != "302" or not loc2.endswith("/onboarding"):
        raise SystemExit(f"sure: the admin can't sign in (sign-in {code} {loc}, then / {code2} {loc2})")
    again = run("docker", "start", "-a", f"{c}-setup-1", check=False)
    if again.returncode != 0 or "no admin created" not in again.stdout:
        raise SystemExit(f"sure: setup isn't idempotent:\n{again.stdout}{again.stderr}")
    if run("docker", "exec", f"{c}-web-1", "printenv", "POSTHOG_FEEDBACK_ENABLED").stdout.strip() != "false":
        raise SystemExit("sure: shared PostHog feedback is on")

def check_mealie():
    """setup.py replaced the default admin: the inputs' login gets a token,
    the default changeme@example.com / MyPassword is refused, and visitors
    can't sign up."""
    c = stack_name("mealie")
    v = OVERRIDES["mealie"]

    def login(user, password):
        return run("docker", "exec", f"{c}-mealie-1", "curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                   "--data-urlencode", f"username={user}", "--data-urlencode", f"password={password}",
                   "http://127.0.0.1:9000/api/auth/token", check=False).stdout

    if (code := login(v["ADMIN_EMAIL"], v["ADMIN_PASSWORD"])) != "200":
        raise SystemExit(f"mealie: the admin from the inputs can't sign in ({code})")
    if (code := login("changeme@example.com", "MyPassword")) != "401":
        raise SystemExit(f"mealie: the default admin login answered {code}, not 401")
    about = json.loads(run("docker", "exec", f"{c}-mealie-1", "curl", "-s", "http://127.0.0.1:9000/api/app/about").stdout)
    if about.get("allowSignup") is not False:
        raise SystemExit(f"mealie: sign-up is open: {about}")
    signup = json.dumps({"email": "visitor@example.test", "username": "visitor", "fullName": "Visitor",
                         "password": "ci-visitor-pw", "passwordConfirm": "ci-visitor-pw", "group": "visitors",
                         "household": "visitors", "advanced": False, "private": False, "seedData": False, "locale": "en-US"})
    code = run("docker", "exec", f"{c}-mealie-1", "curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
               "-H", "Content-Type: application/json", "-d", signup,
               "http://127.0.0.1:9000/api/users/register", check=False).stdout
    if not code.startswith("4"):
        raise SystemExit(f"mealie: a visitor's sign-up answered {code}")
    print(f"mealie: inputs' login 200, default login 401, allowSignup false, sign-up {code}")


def check_open_webui():
    """The admin from the inputs signs in, and Open WebUI offers the model that
    Ollama downloads on its own (smollm:135m, 91 MB, in the test values)."""
    c = stack_name("open-webui") + "-open-webui-1"
    v = OVERRIDES["open-webui"]

    def curl(*args):
        return run("docker", "exec", c, "curl", "-s", *args, check=False).stdout

    body = json.dumps({"email": v["ADMIN_EMAIL"], "password": v["ADMIN_PASSWORD"]})
    got = curl("-H", "Content-Type: application/json", "-d", body, "http://localhost:8080/api/v1/auths/signin")
    try:
        token = json.loads(got)["token"]
    except (ValueError, KeyError):
        raise SystemExit(f"open-webui: the admin from the inputs can't sign in:\n{got[:500]}")
    print(f"     {v['ADMIN_EMAIL']} signs in")
    want, models = v["OLLAMA_MODELS"], []
    for _ in range(60):  # the download runs in the background after Ollama starts
        got = curl("-H", f"Authorization: Bearer {token}", "http://localhost:8080/api/models")
        try:
            models = [m["id"] for m in json.loads(got)["data"]]
        except (ValueError, KeyError):
            models = []
        if want in models:
            print(f"     /api/models offers {want}")
            return
        time.sleep(5)
    logs = run("docker", "logs", "--tail", "20", stack_name("open-webui") + "-ollama-1", check=False)
    raise SystemExit(f"open-webui: {want} never appeared in /api/models ({models}):\n{logs.stdout}{logs.stderr}")


def check_pihole():
    """Names under the home domain answer with the server's address, never upstream."""
    v = OVERRIDES["pihole"]
    c = stack_name("pihole") + "-pihole-1"
    got = run("docker", "exec", c, "dig", "+short", "@127.0.0.1", "jellyfin." + v["HOME_DOMAIN"]).stdout.split()
    if got != [v["HOME_ADDRESS"]]:
        raise SystemExit(f"pihole: jellyfin.{v['HOME_DOMAIN']} answered {got}, not {v['HOME_ADDRESS']}")

def check_beszel():
    """An agent pairs with the hub by itself: the read-only user reads the
    hub's key, and the agent token adds the agent as a new system."""
    c = stack_name("beszel")
    env = dict(line.split("=", 1) for line in run(
        "docker", "inspect", "--format", "{{range .Config.Env}}{{println .}}{{end}}", f"{c}-pair-1"
    ).stdout.splitlines() if "=" in line)
    curl_image = run("docker", "inspect", "--format", "{{.Config.Image}}", f"{c}-pair-1").stdout.strip()
    hub_image = run("docker", "inspect", "--format", "{{.Config.Image}}", f"{c}-beszel-1").stdout.strip()
    hub = f"http://{c}-beszel-1:8090"

    def curl(*args):
        return run("docker", "run", "--rm", "--network", NETWORK, curl_image, "-fsS", *args, check=False).stdout

    def login(identity, password):
        out = curl("--data-urlencode", "identity=" + identity, "--data-urlencode", "password=" + password,
                   hub + "/api/collections/users/auth-with-password")
        return json.loads(out or "{}").get("token")

    pair = login("agents@beszel.invalid", env["PAIR_PASSWORD"])
    if not pair:
        raise SystemExit("beszel: the read-only pairing user can't sign in")
    key = json.loads(curl("-H", "Authorization: " + pair, hub + "/api/beszel/info") or "{}").get("key", "")
    if not key.startswith("ssh-ed25519 "):
        raise SystemExit(f"beszel: the pairing user doesn't get the hub's key: {key!r}")
    admin = login(env["ADMIN_EMAIL"], env["ADMIN_PASSWORD"])
    agent = f"{c}-ci-agent"
    try:
        run("docker", "run", "-d", "--name", agent, "--network", NETWORK,
            "-e", "HUB_URL=" + hub, "-e", "KEY=" + key, "-e", "TOKEN=" + env["AGENT_TOKEN"], "-e", "DISABLE_SSH=true",
            hub_image.replace("/beszel:", "/beszel-agent:"))
        for _ in range(30):
            systems = json.loads(curl("-H", "Authorization: " + admin, hub + "/api/collections/systems/records") or "{}")
            if systems.get("totalItems"):
                return
            time.sleep(2)
        logs = run("docker", "logs", "--tail", "20", agent, check=False)
        raise SystemExit(f"beszel: an agent with the agent token wasn't added\n{logs.stdout}{logs.stderr}")
    finally:
        run("docker", "rm", "-fv", agent, check=False)


def check_fail2ban():
    """A ban must really reach the host's firewall: looking active isn't enough."""
    address = "203.0.113.9"  # TEST-NET-3, nobody's
    c = stack_name("fail2ban") + "-fail2ban-1"
    run("docker", "exec", c, "fail2ban-client", "set", "sshd", "banip", address)
    rules = run("sudo", "-n", "iptables", "-S").stdout
    if "-A INPUT -p tcp" not in rules or "f2b-sshd" not in rules or address not in rules:
        raise SystemExit(f"fail2ban: the ban is not in the host's firewall:\n{rules}")
    run("docker", "exec", c, "fail2ban-client", "set", "sshd", "unbanip", address)
    if address in run("sudo", "-n", "iptables", "-S").stdout:
        raise SystemExit("fail2ban: unbanning did not remove the rule")


def check_dozzle():
    """Dozzle stays healthy with its logs refused: its proxy must let them through."""
    prefix = stack_name("dozzle")
    proxy = prefix + "-socket-proxy-1"
    run("docker", "exec", proxy, "wget", "-q", "-O", "/dev/null",
        f"http://127.0.0.1:2375/containers/{prefix}-dozzle-1/logs?stdout=1&tail=1")
    # And it stays read-only.
    stop = run("docker", "exec", proxy, "wget", "-q", "-O", "/dev/null", "--post-data=",
               f"http://127.0.0.1:2375/containers/{prefix}-dozzle-1/stop", check=False)
    if stop.returncode == 0:
        raise SystemExit("dozzle: its proxy let a container be stopped")
    # A log line with "panic" must reach "NepFleet's API" (a stand-in that
    # prints requests) in NepFleet's alert format, with the token.
    recv, emitter = prefix + "-recv", prefix + "-emitter"
    for c in (recv, emitter):
        run("docker", "rm", "-f", c, check=False)
    try:
        run("docker", "run", "-d", "--name", recv, "--network", NETWORK, ALPINE, "sh", "-c",
            r'while true; do printf "HTTP/1.1 202 Accepted\r\nContent-Length: 0\r\nConnection: close\r\n\r\n" | nc -l -p 8080; echo; done')
        run("docker", "run", "-d", "--name", emitter, ALPINE, "sh", "-c",
            # Again and again: Dozzle may start following it after the first.
            "while :; do sleep 10; echo 'panic: ci test line'; done")
        got = ""
        for _ in range(24):
            time.sleep(5)
            got = run("docker", "logs", recv, check=False).stdout
            if '"rule":"Fatal log lines"' in got:
                break
        token = OVERRIDES["dozzle"]["ALERTS_TOKEN"]
        for want in ("POST /api/v1/alerts", f"Authorization: Bearer {token}", '"source":"dozzle"',
                     f'"container":"{emitter}"', "panic: ci test line"):
            if want not in got:
                raise SystemExit(f"dozzle: the alert lacks {want!r}:\n{got[-1500:]}")
    finally:
        for c in (recv, emitter):
            run("docker", "rm", "-f", c, check=False)


def check_stays_up(name, settle=10):
    """A container without a healthcheck counts as healthy while it runs, even
    in a restart loop (rclone 1.76 refusing its flags did that). After a short
    wait, none may have restarted, be restarting, or have exited with an error;
    one-shot jobs that finished with 0 are fine."""
    time.sleep(settle)
    ids = run("docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={stack_name(name)}").stdout.split()
    bad = []
    for cid in ids:
        out = run("docker", "inspect", "-f",
                  "{{.Name}} {{.RestartCount}} {{.State.Status}} {{.State.ExitCode}}", cid).stdout.split()
        cname, restarts, status, code = out[0].lstrip("/"), int(out[1]), out[2], int(out[3])
        if restarts > 0 or status == "restarting" or (status == "exited" and code != 0):
            logs = run("docker", "logs", "--tail", "20", cid, check=False)
            bad.append(f"{cname}: {status}, exit code {code}, {restarts} restart(s)\n{logs.stdout}{logs.stderr}")
    if bad:
        raise SystemExit(f"{name}: containers don't stay up:\n" + "\n".join(bad))
    print(f"ok   {name} stays up ({len(ids)} containers)")


def check_metrics(name):
    """Every nepfleet.metrics label must lead to metrics, from the ingress network."""
    ids = run("docker", "ps", "-q", "--filter", f"label=com.docker.compose.project={stack_name(name)}",
              "--filter", "label=nepfleet.metrics.port").stdout.split()
    for cid in ids:
        fmt = ('{{index .Config.Labels "com.docker.compose.service"}} '
               '{{index .Config.Labels "nepfleet.metrics.port"}} '
               '{{index .Config.Labels "nepfleet.metrics.path"}}')
        service, port, *path = run("docker", "inspect", "--format", fmt, cid).stdout.split() + [""]
        url = f"http://{stack_name(name)}-{service}-1:{port}{path[0] or '/metrics'}"
        for _ in range(12):
            p = run("docker", "run", "--rm", "--network", NETWORK, ALPINE, "wget", "-qO-", url, check=False)
            out = p.stdout
            # An app with nothing counted yet may answer empty: still a valid scrape.
            if "# TYPE" in out or "# HELP" in out or (p.returncode == 0 and not out.strip()):
                break
            time.sleep(5)
        else:
            raise SystemExit(f"{name}: no metrics at {url}")
        print(f"ok   {name} metrics at {url}")


def check_bot_check(name):
    """Behind Anubis, a browser gets the check, and an allowed path reaches the app."""
    if name not in BOT_CHECK:
        return
    ids = run("docker", "ps", "-q", "--filter", f"label=com.docker.compose.project={stack_name(name)}").stdout.split()
    services = [run("docker", "inspect", "--format", '{{index .Config.Labels "com.docker.compose.service"}}', c).stdout.strip()
                for c in ids]
    anubis = [s for s in services if s.endswith("-anubis")]
    if not anubis:
        raise SystemExit(f"{name}: botCheck is on, but no Anubis service runs: {services}")
    base = f"http://{stack_name(name)}-{anubis[0]}-1:8923"
    marker = ".within.website/x/"  # the check page's own assets

    def get(path):
        p = run("docker", "run", "--rm", "--network", NETWORK, ALPINE, "wget", "-S", "-O", "-",
                "-U", "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0",
                "--header", "X-Real-Ip: 203.0.113.7", base + path, check=False)
        return p.stdout, p.stderr

    for _ in range(12):
        body, head = get("/")
        if marker in body:
            break
        time.sleep(5)
    else:
        raise SystemExit(f"{name}: a browser on / didn't get Anubis's check:\n{head}\n{body[:500]}")
    for _ in range(12):  # healthy isn't always answering yet: a 502 may pass
        body, head = get(BOT_CHECK[name])
        if marker in body:
            break  # the check itself: no point waiting
        if "HTTP/1.1 502" not in head and "HTTP/" in head:
            break
        time.sleep(5)
    if marker in body or "HTTP/1.1 502" in head or "HTTP/" not in head:
        raise SystemExit(f"{name}: {BOT_CHECK[name]} must reach the app past Anubis:\n{head}\n{body[:500]}")
    print(f"ok   {name} behind Anubis: / is checked, {BOT_CHECK[name]} passes")


def check_forgejo():
    """The identity provider from the test values is a sign-in option, and the
    runner runs with its rendered config."""
    c = stack_name("forgejo")
    auths = run("docker", "exec", "-u", "1000", f"{c}-forgejo-1", "forgejo", "admin", "auth", "list").stdout
    if not any(line.split()[1:3] == ["SSO", "OAuth2"] for line in auths.splitlines() if len(line.split()) >= 3):
        raise SystemExit(f"forgejo: no identity provider named SSO:\n{auths}")
    state = run("docker", "inspect", "--format", "{{.State.Status}} {{.RestartCount}}", f"{c}-runner-1").stdout.split()
    logs = run("docker", "logs", "--tail", "40", f"{c}-runner-1", check=False)
    if state != ["running", "0"]:
        raise SystemExit(f"forgejo: the runner isn't running steadily ({state}):\n{logs.stdout}{logs.stderr}")
    # Connected with the UUID and token from its config: Forgejo accepted it.
    if "declared successfully" not in logs.stdout + logs.stderr:
        raise SystemExit(f"forgejo: the runner didn't declare itself to Forgejo:\n{logs.stdout}{logs.stderr}")


def bookstack_login(container, email, password):
    """Signs in to BookStack through its form; returns where it sent us."""
    def curl(*args):
        out = run("docker", "exec", container, "curl", "-s", "-i", *args).stdout
        head, _, body = out.replace("\r\n", "\n").partition("\n\n")
        return head.splitlines(), body
    head, body = curl("http://localhost/login")
    # Secure cookies (APP_URL is https): pass them by hand, curl's jar would hold them back on http.
    cookies = "; ".join(h.split(":", 1)[1].split(";")[0].strip() for h in head if h.lower().startswith("set-cookie:"))
    token = body.split('name="_token" value="', 1)[1].split('"', 1)[0]
    head, _ = curl("-b", cookies, "--data-urlencode", f"_token={token}", "--data-urlencode", f"email={email}",
                   "--data-urlencode", f"password={password}", "http://localhost/login")
    return next((h.split(":", 1)[1].strip() for h in head if h.lower().startswith("location:")), "")


def check_bookstack():
    """The admin from the inputs signs in, the default admin@admin.com / password
    no longer does, and nobody can register."""
    c = stack_name("bookstack") + "-bookstack-1"
    v = OVERRIDES["bookstack"]
    # Every later start runs the one-shot again: it must find the admin done and succeed.
    again = run("docker", "start", "-a", stack_name("bookstack") + "-setup-1", check=False)
    if again.returncode != 0:
        raise SystemExit(f"bookstack: the setup one-shot fails when run again:\n{again.stdout}{again.stderr}")
    print("     setup run again: " + (again.stdout + again.stderr).strip().splitlines()[-1])
    where = bookstack_login(c, v["ADMIN_EMAIL"], v["ADMIN_PASSWORD"])
    if not where or where.endswith("/login"):
        raise SystemExit(f"bookstack: the admin from the inputs can't sign in (sent to {where!r})")
    print(f"     {v['ADMIN_EMAIL']} signs in: sent to {where}")
    where = bookstack_login(c, "admin@admin.com", "password")
    if not where.endswith("/login"):
        raise SystemExit(f"bookstack: the default admin@admin.com / password still signs in (sent to {where!r})")
    print(f"     admin@admin.com / password is refused: sent back to {where}")
    code = run("docker", "exec", c, "curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "http://localhost/register").stdout
    if code == "200":
        raise SystemExit("bookstack: the sign-up page is open")
    print(f"     /register answers {code}")


HOMEASSISTANT_CHECK = r"""
import json, os, time, urllib.error, urllib.parse, urllib.request
base, client = "http://host.docker.internal:8123", "http://host.docker.internal:8123/"
proxy = {"X-Forwarded-For": "203.0.113.7", "X-Forwarded-Proto": "https"}  # as Caddy sends them
def call(path, data=None, form=False, token=None):
    h = dict(proxy)
    if data is not None:
        h["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
        data = (urllib.parse.urlencode(data) if form else json.dumps(data)).encode()
    if token:
        h["Authorization"] = "Bearer " + token
    with urllib.request.urlopen(urllib.request.Request(base + path, data, h), timeout=30) as r:
        return r.status, r.read()
status, _ = call("/")
assert status == 200, f"/ through the proxy answered {status}"
for _ in range(30):  # healthy once the owner exists; the other steps follow at once
    steps = json.loads(call("/api/onboarding")[1])
    if all(s["done"] for s in steps):
        break
    time.sleep(2)
assert all(s["done"] for s in steps), f"onboarding not done: {steps}"
try:
    call("/api/onboarding/users", {"client_id": client, "name": "x", "username": "x", "password": "x", "language": "en"})
    raise AssertionError("the onboarding wizard still creates owners")
except urllib.error.HTTPError as e:
    # 403: step done; 404 after a restart, once onboarding is no longer served
    assert e.code in (403, 404), f"onboarding user step answered {e.code}"
flow = json.loads(call("/auth/login_flow", {"client_id": client, "handler": ["homeassistant", None], "redirect_uri": client})[1])
res = json.loads(call(f"/auth/login_flow/{flow['flow_id']}", {"client_id": client, "username": os.environ["ADMIN_USER"], "password": os.environ["ADMIN_PASSWORD"]})[1])
assert res.get("type") == "create_entry", f"sign-in refused: {res}"
token = json.loads(call("/auth/token", {"grant_type": "authorization_code", "code": res["result"], "client_id": client}, form=True)[1])["access_token"]
status, body = call("/api/", token=token)
assert status == 200, f"/api/ with the token answered {status}"
print("signed in as", os.environ["ADMIN_USER"], body.decode())
"""


def check_homeassistant():
    """Requests through a proxy on the ingress network (as Caddy sends them)
    are accepted, onboarding is done and closed, and the owner from the
    stack's inputs signs in."""
    c = f"{stack_name('homeassistant')}-homeassistant-1"
    env = dict(line.split("=", 1) for line in run("docker", "exec", c, "env").stdout.splitlines() if "=" in line)
    image = run("docker", "inspect", "--format", "{{.Config.Image}}", c).stdout.strip()
    p = run("docker", "run", "--rm", "--network", NETWORK, "--add-host", "host.docker.internal:host-gateway",
            "-e", "ADMIN_USER=" + env["ADMIN_USER"], "-e", "ADMIN_PASSWORD=" + env["ADMIN_PASSWORD"],
            "--entrypoint", "python3", image, "-c", HOMEASSISTANT_CHECK, check=False)
    print(p.stdout.strip())
    if p.returncode != 0:
        logs = run("docker", "logs", "--tail", "40", c, check=False)
        raise SystemExit(f"homeassistant: {p.stderr.strip()[-800:]}\n{logs.stdout}{logs.stderr}")


def check_authelia():
    """The admin from the inputs passes the first factor, a wrong password doesn't,
    and with no mail server the one-time code to register a second factor shows in
    the notifications service's logs and unlocks TOTP registration."""
    c = stack_name("authelia")
    v = OVERRIDES["authelia"]
    config = run("docker", "exec", f"{c}-authelia-1", "cat", "/config/configuration.yml").stdout
    host = config.split("authelia_url:", 1)[1].split("//", 1)[1].split('"', 1)[0]

    jar = {}

    def api(method, path, body=None):
        # Its session cookie is Secure: pass it by hand over plain http, and
        # keep the newest one (Authelia renews the session as it goes).
        args = ["docker", "exec", f"{c}-authelia-1", "wget", "-q", "-S", "-O", "-", "--content-on-error",
                f"--method={method}", "--header", f"Host: {host}", "--header", "X-Forwarded-Proto: https",
                "--header", "Content-Type: application/json"]
        if jar:
            args += ["--header", "Cookie: " + "; ".join(f"{k}={v}" for k, v in jar.items())]
        if body is not None:
            args += ["--body-data", json.dumps(body)]
        p = run(*args, "http://localhost:9091" + path, check=False)
        for h in p.stderr.splitlines():
            if h.strip().lower().startswith("set-cookie:"):
                k, _, val = h.split(":", 1)[1].split(";")[0].strip().partition("=")
                jar[k] = val
        return p.stdout or p.stderr

    out = api("POST", "/api/firstfactor", {"username": "admin", "password": "wrong"})
    if '"OK"' in out:
        raise SystemExit(f"authelia: a wrong password passes the first factor: {out}")
    jar.clear()
    out = api("POST", "/api/firstfactor", {"username": "admin", "password": v["ADMIN_PASSWORD"]})
    if '"OK"' not in out or not jar:
        raise SystemExit(f"authelia: the admin from the inputs can't sign in: {out}")
    print(f"     admin passes the first factor: {out.strip()}")
    out = api("POST", "/api/user/session/elevation")
    if '"OK"' not in out:
        raise SystemExit(f"authelia: asking for the one-time code failed: {out}")
    code = ""
    for _ in range(10):
        logs = run("docker", "logs", f"{c}-notifications-1", check=False).stdout
        lines = [line.strip() for line in logs.splitlines()]
        found = [b for a, b in zip(lines, lines[1:] + [""]) if a == "" and b.isalnum() and b.isupper() and len(b) >= 6]
        if found:
            code = found[-1]
            break
        time.sleep(1)
    if not code:
        raise SystemExit(f"authelia: no one-time code in the notifications service's logs:\n{logs}")
    print(f"     the one-time code shows in the stack's logs ({len(code)} characters)")
    out = api("PUT", "/api/user/session/elevation", {"otc": code})
    if '"OK"' not in out:
        raise SystemExit(f"authelia: the one-time code from the logs was refused: {out}")
    out = api("PUT", "/api/secondfactor/totp/register", {"algorithm": "SHA1", "length": 6, "period": 30})
    if '"OK"' not in out or "otpauth://" not in out:
        raise SystemExit(f"authelia: TOTP registration didn't start after the one-time code: {out}")
    print("     with it, TOTP registration starts (an otpauth:// secret is offered)")


def check_opencloud():
    """With the office profile, Euro-Office answers WOPI discovery on the ingress
    network. (OpenCloud registers it by its domain, which doesn't resolve here, so
    that part can only be seen on a real host.)"""
    c = stack_name("opencloud")
    checks = {f"http://{c}-euro-office-1/hosting/discovery": "wopi-discovery"}
    for url, want in checks.items():
        out = ""
        for _ in range(24):
            out = run("docker", "run", "--rm", "--network", NETWORK, ALPINE, "wget", "-qO-", url, check=False).stdout
            if want in out:
                break
            time.sleep(5)
        else:
            raise SystemExit(f"opencloud: {url} lacks {want!r}:\n{out[:500]}")


def check_sweetcaptcha():
    """The widget's script and the health check answer, from the ingress network."""
    base = f"http://{stack_name('sweetcaptcha')}-sweetcaptcha-1:8080"
    for path, want in (("/healthz", ""), ("/v1/api.js", "sweetcaptcha")):
        p = run("docker", "run", "--rm", "--network", NETWORK, ALPINE, "wget", "-qO-", base + path, check=False)
        if p.returncode != 0 or want not in p.stdout.lower():
            raise SystemExit(f"sweetcaptcha: {path} didn't answer as expected:\n{p.stdout[:300]}{p.stderr}")


def check_homebox():
    """The admin from the inputs signs in, and registration is closed to others."""
    c = f"{stack_name('homebox')}-homebox-1"
    env = {k: run("docker", "exec", c, "printenv", k).stdout.rstrip("\n") for k in ("ADMIN_EMAIL", "ADMIN_PASSWORD")}

    def post(path, body):
        return run("docker", "exec", c, "wget", "-q", "-O-", "--header", "Content-Type: application/json",
                   "--post-data", json.dumps(body), f"http://127.0.0.1:7745/api/v1/users/{path}", check=False)

    p = post("login", {"username": env["ADMIN_EMAIL"], "password": env["ADMIN_PASSWORD"]})
    if p.returncode != 0 or "token" not in p.stdout:
        raise SystemExit(f"homebox: the admin can't sign in:\n{p.stdout}{p.stderr}")
    if post("register", {"name": "x", "email": "other@example.test", "password": "other-password"}).returncode == 0:
        raise SystemExit("homebox: anyone can register")
    status = json.loads(run("docker", "exec", c, "wget", "-q", "-O-", "http://127.0.0.1:7745/api/v1/status").stdout)
    if status.get("allowRegistration") is not False:
        raise SystemExit(f"homebox: the sign-in page offers registration: {status}")


def check_homepage(container, server, start_probe, stop_probe):
    """Homepage lists a labelled probe from the server it lives on ("local"
    for a container, "swarm" for a swarm service), with its status."""
    probe = stack_name("homepage") + "-probe"
    stop_probe(probe)
    try:
        start_probe(probe, ["homepage.group=CI", f"homepage.name={probe}", "homepage.href=http://example.test"])

        def get(path):
            p = run("docker", "exec", container, "wget", "-q", "-O-", f"http://127.0.0.1:3000{path}", check=False)
            return json.loads(p.stdout) if p.returncode == 0 and p.stdout.strip() else None

        found, status = None, None
        for _ in range(30):
            groups = get("/api/services") or []
            found = next((s for g in groups for s in g.get("services", []) if s.get("name") == probe), None)
            if found:
                status = ((get(f"/api/docker/statuses?server={server}") or {}).get("statuses") or {}).get(found.get("container"))
                if status:
                    break
            time.sleep(2)
        if not found:
            raise SystemExit(f"homepage: the labelled {probe} is not on the dashboard: {groups}")
        if found.get("server") != server:
            raise SystemExit(f"homepage: {probe} came from server {found.get('server')!r}, not {server!r}")
        if not status or "running" not in status.get("status", ""):
            raise SystemExit(f"homepage: no running status for {probe}: {status}")
    finally:
        stop_probe(probe)


def check_homepage_compose():
    check_homepage(
        f"{stack_name('homepage')}-homepage-1", "local",
        lambda name, labels: run("docker", "run", "-d", "--name", name, *[a for l in labels for a in ("--label", l)],
                                 ALPINE, "sleep", "300"),
        lambda name: run("docker", "rm", "-f", name, check=False))


def check_homepage_swarm():
    stack = stack_name("homepage")
    container = run("docker", "ps", "-q", "--filter", f"label=com.docker.swarm.service.name={stack}_homepage").stdout.split()[0]
    check_homepage(
        container, "swarm",
        lambda name, labels: run("docker", "service", "create", "--detach", "--name", name,
                                 *[a for l in labels for a in ("--label", l)], ALPINE, "sleep", "300"),
        lambda name: run("docker", "service", "rm", name, check=False))


def check_garage():
    """The bucket and key Garage made on first start must store and return an object."""
    c = stack_name("garage") + "-garage-1"
    env = dict(line.split("=", 1) for line in run(
        "docker", "inspect", "--format", "{{range .Config.Env}}{{println .}}{{end}}", c).stdout.split() if "=" in line)
    s3 = ["-e", "RCLONE_CONFIG_G_TYPE=s3", "-e", "RCLONE_CONFIG_G_PROVIDER=Other",
          "-e", f"RCLONE_CONFIG_G_ACCESS_KEY_ID={env['GARAGE_DEFAULT_ACCESS_KEY']}",
          "-e", f"RCLONE_CONFIG_G_SECRET_ACCESS_KEY={env['GARAGE_DEFAULT_SECRET_KEY']}",
          "-e", f"RCLONE_CONFIG_G_ENDPOINT=http://{c}:3900", "-e", "RCLONE_CONFIG_G_REGION=garage",
          "-e", "RCLONE_CONFIG_G_FORCE_PATH_STYLE=true"]
    bucket = env["GARAGE_DEFAULT_BUCKET"]
    out = run("docker", "run", "--rm", "--network", NETWORK, *s3, "--entrypoint", "sh", RCLONE, "-c",
              f"echo stored-by-ci | rclone rcat g:{bucket}/ci.txt && rclone cat g:{bucket}/ci.txt", check=False)
    if out.stdout.strip() != "stored-by-ci":
        raise SystemExit(f"garage: an object didn't round-trip:\n{out.stdout}{out.stderr}")


def check_prometheus():
    """Ready says little: it must really scrape this host, and find services by label."""
    c = stack_name("prometheus") + "-prometheus-1"
    for _ in range(30):
        out = run("docker", "exec", c, "wget", "-qO-", "http://localhost:9090/api/v1/targets").stdout
        targets = json.loads(out)["data"]["activeTargets"]
        up = {t["labels"]["job"] for t in targets if t["health"] == "up"}
        if "node" in up and "prometheus" in up:
            break
        time.sleep(5)
    else:
        raise SystemExit(f"prometheus: not scraping this host: {out[:800]}")


def check_adguard_home():
    """Set up from the start: no wizard is offered, and the admin from the
    inputs signs in."""
    v = OVERRIDES["adguard-home"]
    base = f"http://{stack_name('adguard-home')}-adguard-home-1:3000"

    def wget(path, *args):
        return run("docker", "run", "--rm", "--network", NETWORK, ALPINE, "wget", "-S", "-O", "-", *args,
                   base + path, check=False)

    p = wget("/", "--max-redirect=0")
    if "/install.html" in p.stderr:
        raise SystemExit(f"adguard-home: / still leads to the setup wizard:\n{p.stderr}")
    p = wget("/control/install/get_addresses")
    if p.returncode == 0:
        raise SystemExit(f"adguard-home: the setup API still answers:\n{p.stdout[:300]}")
    login = json.dumps({"name": v["ADMIN_USER"], "password": v["ADMIN_PASSWORD"]})
    p = wget("/control/login", "--header", "Content-Type: application/json", "--post-data", login)
    if "HTTP/1.1 200" not in p.stderr or "agh_session=" not in p.stderr:
        raise SystemExit(f"adguard-home: the admin from the inputs can't sign in:\n{p.stderr}{p.stdout[:300]}")
    p = wget("/control/login", "--header", "Content-Type: application/json",
             "--post-data", json.dumps({"name": v["ADMIN_USER"], "password": "wrong-password"}))
    if "HTTP/1.1 200" in p.stderr:
        raise SystemExit("adguard-home: a wrong password signs in")



def check_backrest():
    """Set up from the start: the API refuses anonymous calls, the admin from
    the inputs signs in, and the config has the instance and that user, so the
    UI doesn't open its first-run setup."""
    v = OVERRIDES["backrest"]
    base = f"http://{stack_name('backrest')}-backrest-1:9898"

    def rpc(method, body, *headers):
        args = []
        for h in ("Content-Type: application/json", *headers):
            args += ["--header", h]
        return run("docker", "run", "--rm", "--network", NETWORK, ALPINE, "wget", "-S", "-O", "-", *args,
                   "--post-data", json.dumps(body), base + method, check=False)

    p = rpc("/v1.Backrest/GetConfig", {})
    if p.returncode == 0:
        raise SystemExit(f"backrest: the API answers without signing in:\n{p.stdout[:300]}")
    p = rpc("/v1.Authentication/Login", {"username": v["BACKREST_USERNAME"], "password": "wrong-password"})
    if p.returncode == 0:
        raise SystemExit("backrest: a wrong password signs in")
    p = rpc("/v1.Authentication/Login", {"username": v["BACKREST_USERNAME"], "password": v["BACKREST_PASSWORD"]})
    if p.returncode != 0:
        raise SystemExit(f"backrest: the admin from the inputs can't sign in:\n{p.stderr}{p.stdout[:300]}")
    token = json.loads(p.stdout)["token"]
    p = rpc("/v1.Backrest/GetConfig", {}, f"Authorization: Bearer {token}")
    cfg = json.loads(p.stdout) if p.returncode == 0 else {}
    users = [u.get("name") for u in cfg.get("auth", {}).get("users", [])]
    if not cfg.get("instance") or users != [v["BACKREST_USERNAME"]]:
        raise SystemExit(f"backrest: the config isn't seeded (instance, users {users}):\n{p.stderr}{p.stdout[:300]}")



def check_openbao():
    """Initialised and unsealed with nobody's help, the admin from the inputs
    signs in, and after a restart (an image update) it is unsealed again."""
    c = stack_name("openbao") + "-openbao-1"
    password = OVERRIDES["openbao"]["ADMIN_PASSWORD"]

    def status():
        for _ in range(30):
            p = run("docker", "exec", c, "bao", "status", "-format=json", check=False)
            if p.stdout.strip().startswith("{"):
                s = json.loads(p.stdout)
                if s["initialized"] and not s["sealed"]:
                    return s
            time.sleep(2)
        raise SystemExit(f"openbao: not initialised and unsealed:\n{p.stdout}{p.stderr}")

    def login(pw):
        return run("docker", "exec", c, "bao", "login", "-method=userpass", "-format=json",
                   "username=admin", f"password={pw}", check=False)

    s = status()
    print(f"     initialized={s['initialized']} sealed={s['sealed']} seal={s['type']}")
    p = login(password)
    if p.returncode != 0 or "admin" not in json.loads(p.stdout)["auth"]["policies"]:
        raise SystemExit(f"openbao: the admin from the inputs can't sign in:\n{p.stdout}{p.stderr}")
    print("     admin signs in with policy admin")
    if login("wrong-password").returncode == 0:
        raise SystemExit("openbao: a wrong password signs in")
    run("docker", "restart", c)
    s = status()
    print(f"     after a restart: initialized={s['initialized']} sealed={s['sealed']}")
    if login(password).returncode != 0:
        raise SystemExit("openbao: the admin can't sign in after a restart")


# Checks beyond "healthy", for templates where that proves little.
AFTER_DEPLOY = {"homepage": check_homepage_compose, "open-webui": check_open_webui, "authelia": check_authelia, "openbao": check_openbao, "homeassistant": check_homeassistant, "backrest": check_backrest, "adguard-home": check_adguard_home, "bookstack": check_bookstack, "immich": check_immich, "sweetcaptcha": check_sweetcaptcha, "opencloud": check_opencloud, "forgejo": check_forgejo, "homebox": check_homebox, "mealie": check_mealie, "garage": check_garage, "fail2ban": check_fail2ban, "dozzle": check_dozzle, "prometheus": check_prometheus, "pihole": check_pihole, "sure": check_sure, "beszel": check_beszel}
# The same for swarm stacks, run by deploy-swarm.
AFTER_DEPLOY_SWARM = {"homepage": check_homepage_swarm}


# A template's own checks, beyond the shared ones: scripts/checks/<name>.py
# defines after_deploy() and, for swarm, after_deploy_swarm(). It runs with
# this script's helpers. Changing it tests that template only, unlike a
# change to this script. The tables above are what hasn't moved there yet.
CHECKS = ROOT / "scripts" / "checks"


def template_check(name, swarm=False):
    """The check for a deployed template, or None."""
    path = CHECKS / f"{name}.py"
    if path.is_file():
        scope = dict(globals())
        exec(compile(path.read_text(), str(path), "exec"), scope)  # noqa: S102 # this repository's own file
        return scope.get("after_deploy_swarm" if swarm else "after_deploy")
    return (AFTER_DEPLOY_SWARM if swarm else AFTER_DEPLOY).get(name)


# Changing these can affect every template, so all of them are tested again.
SHARED = ("scripts/test-templates.py", ".github/workflows/validate.yml")


def changed_templates(base):
    """The templates a change since base touches, or None for all of them: no
    base (a scheduled run), an unknown one (a new branch), or shared files."""
    if not base or set(base) == {"0"}:
        return None
    diff = run("git", "diff", "--name-only", f"{base}...HEAD", cwd=ROOT, check=False)
    if diff.returncode != 0:
        return None
    files = diff.stdout.split()
    if any(f in SHARED for f in files):
        return None
    names = {f.split("/")[1] for f in files if f.split("/")[0] in ("apps", "system") and f.count("/") >= 2}
    names |= {Path(f).stem for f in files if f.startswith("scripts/checks/") and f.endswith(".py")}
    if "scripts/test-values.json" in files:
        before = run("git", "show", f"{base}:scripts/test-values.json", cwd=ROOT, check=False)
        if before.returncode != 0:
            return None
        old = json.loads(before.stdout)
        keys = set(old) | set(OVERRIDES)
        changed = {k for k in keys if old.get(k) != OVERRIDES.get(k)}
        # Skipping a template, or no longer skipping it, concerns that one only.
        if "_skip_deploy" in changed:
            changed.discard("_skip_deploy")
            changed |= set(old.get("_skip_deploy", {})) ^ set(OVERRIDES.get("_skip_deploy", {}))
        if any(k.startswith("_") for k in changed):
            return None  # other shared settings: test everything
        names |= changed
    return names


def main():
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "list":
        skip = set(OVERRIDES.get("_skip_deploy", {}))
        names = [p.parent.name for tier in ("system", "apps") for p in sorted((ROOT / tier).glob("*/template.yaml"))]
        if "--deploy" in args:
            names = [n for n in names if n not in skip]
        if "--swarm" in args:
            names = [n for n in names if supports_swarm(n)]
        if "--changed" in args:
            only = changed_templates(args[args.index("--changed") + 1])
            if only is not None:
                names = [n for n in names if n in only]
        print(json.dumps(names))
    elif cmd == "deploy":
        deploy(args[0], args[1:])
    elif cmd == "deploy-swarm":
        deploy_swarm(args[0], args[1:])
    elif cmd == "soak":
        soak(args[0], args[1], args[2:])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
