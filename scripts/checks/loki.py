# SPDX-License-Identifier: AGPL-3.0-or-later
# Run by test-templates.py, with its helpers (run, stack_name, NETWORK, …).


def after_deploy():
    """Logs from this host's containers must arrive in Loki, labelled by stack."""
    url = f"http://{stack_name('loki')}-loki-1:3100/loki/api/v1/query_range?limit=5&query=%7Bstack%3D~%22.%2B%22%7D"
    out = ""
    for _ in range(24):
        out = run("docker", "run", "--rm", "--network", NETWORK, ALPINE, "wget", "-qO-", url, check=False).stdout
        if '"values":[[' in out:
            return
        time.sleep(5)
    logs = run("docker", "logs", "--tail", "30", stack_name("loki") + "-alloy-1", check=False)
    raise SystemExit(f"loki: no logs arrived:\n{out[:500]}\n{logs.stdout}{logs.stderr}")
