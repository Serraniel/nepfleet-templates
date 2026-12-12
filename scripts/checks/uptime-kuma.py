# SPDX-License-Identifier: AGPL-3.0-or-later
# Run by test-templates.py, with its helpers (run, stack_name, OVERRIDES, …).


def after_deploy():
    """A container with a monitor as NepFleet renders it (AutoKuma labels and
    the nepfleet-id tag) gets a monitor through AutoKuma, and shows on the
    status page in a group named after its stack. When the container goes,
    AutoKuma deletes the monitor and the group leaves the page."""
    c = stack_name("uptime-kuma")
    probe = f"{c}-ci-probe"
    slug = run("docker", "exec", f"{c}-status-page-1", "printenv", "STATUS_PAGE").stdout.strip()

    def page():
        out = run("docker", "exec", f"{c}-uptime-kuma-1", "node", "-e",
                  f"fetch('http://localhost:3001/api/status-page/{slug}').then(r => r.text()).then(t => console.log(t))",
                  check=False).stdout
        try:
            return {g["name"]: [m["name"] for m in g.get("monitorList", [])] for g in json.loads(out).get("publicGroupList", [])}
        except ValueError:
            return {}

    def wait(what, ok, minutes):
        groups = {}
        for _ in range(minutes * 12):
            groups = page()
            if ok(groups):
                return groups
            time.sleep(5)
        logs = run("docker", "logs", "--tail", "20", f"{c}-status-page-1", check=False)
        raise SystemExit(f"uptime-kuma: {what}; the page has {groups}\n{logs.stdout}{logs.stderr}")

    run("docker", "run", "-d", "--name", probe, "--network", NETWORK,
        "--label", "kuma.ciprobe.http.name=CI probe",
        "--label", "kuma.ciprobe.http.url=http://localhost",
        "--label", 'kuma.ciprobe.http.tag_names=[{"name":"nepfleet-id","value":"ci-host/ci-shop/ciprobe"}]',
        "--label", "kuma.nepfleet-id.tag.name=nepfleet-id",
        "--label", "kuma.nepfleet-id.tag.color=#2563eb",
        ALPINE, "sleep", "600")
    try:
        groups = wait("the probe's monitor didn't show on the status page", lambda g: g.get("ci-shop") == ["CI probe"], 4)
    finally:
        run("docker", "rm", "-fv", probe, check=False)
    wait("the removed probe's group stayed on the status page", lambda g: "ci-shop" not in g, 5)
    print(f"     /status/{slug} listed the probe in its stack's group {groups}, and dropped it once the container went")
