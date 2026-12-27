# SPDX-License-Identifier: AGPL-3.0-or-later
# Run by test-templates.py, with its helpers (run, stack_name, NETWORK, …).

# The test password from scripts/test-values.json.
ADMIN = "admin:ci-grafana-password"


def after_deploy():
    """The NepFleet dashboard is provisioned, in its folder, with its panels."""
    url = f"http://{ADMIN}@{stack_name('grafana')}-grafana-1:3000/api/dashboards/uid/nepfleet-fleet"
    out = ""
    for _ in range(24):
        out = run("docker", "run", "--rm", "--network", NETWORK, ALPINE, "wget", "-qO-", url, check=False).stdout
        if '"uid":"nepfleet-fleet"' in out:
            break
        time.sleep(5)
    else:
        logs = run("docker", "logs", "--tail", "40", stack_name("grafana") + "-grafana-1", check=False)
        raise SystemExit(f"grafana: no NepFleet dashboard:\n{out[:500]}\n{logs.stdout}{logs.stderr}")
    for want in ('"folderTitle":"NepFleet"', '"title":"Last event per stack"', '"title":"This host: disks used"'):
        if want not in out:
            raise SystemExit(f"grafana: the dashboard has no {want}:\n{out[:800]}")
