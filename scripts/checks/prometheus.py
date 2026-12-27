# SPDX-License-Identifier: AGPL-3.0-or-later
# Run by test-templates.py, with its helpers (run, stack_name, NETWORK, …).

# Stands in for NepFleet's API on its network, as `nepfleet`: answers
# /metrics with one sample and prints the Authorization header it got.
FAKE_API = """
import http.server
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        print("AUTH", self.path, self.headers.get("Authorization", "-")[:11], flush=True)
        body = b"nepfleet_info{name=\\"it\\",version=\\"test\\"} 1\\n"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass
http.server.HTTPServer(("", 7480), H).serve_forever()
"""


def after_deploy():
    """Prometheus scrapes NepFleet's /metrics on the API network, with its metrics token."""
    fake = stack_name("prometheus") + "-fake-api"
    run("docker", "rm", "-f", fake, check=False)
    run("docker", "run", "-d", "--name", fake, "--network", "nepfleet_api", "--network-alias", "nepfleet",
        "python:3.13-alpine", "python", "-u", "-c", FAKE_API)
    try:
        prom = f"http://{stack_name('prometheus')}-prometheus-1:9090/api/v1/targets?scrapePool=nepfleet-server"
        out = ""
        for _ in range(30):
            out = run("docker", "run", "--rm", "--network", NETWORK, ALPINE, "wget", "-qO-", prom, check=False).stdout
            if '"health":"up"' in out:
                break
            time.sleep(5)
        else:
            raise SystemExit(f"prometheus: NepFleet's /metrics wasn't scraped:\n{out[:800]}")
        seen = run("docker", "logs", fake, check=False).stdout
        if "AUTH /metrics Bearer nft_" not in seen:
            raise SystemExit(f"prometheus: scraped NepFleet without its token:\n{seen[:500]}")
    finally:
        run("docker", "rm", "-f", fake, check=False)
