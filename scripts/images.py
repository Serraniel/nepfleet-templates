#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check template images against their registries. Standard library only.

  images.py tags <image>       list tags of an image
  images.py check [--strict]   verify every pinned tag exists, report newer
                               releases beyond each image's `track`; writes
                               JSON to stdout. --strict fails on missing tags.
"""
import functools
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = "nepfleet-templates-image-check"
ACCEPT = ", ".join([
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.docker.distribution.manifest.v2+json",
])
_tokens = {}
# Registries rate-limit (lscr.io answers 429 when several templates share an
# image). Retry 429 and 5xx a few times, waiting what Retry-After asks for,
# and requests that got no answer at all.
RETRIES = 4
MAX_WAIT = 60
_sleep = time.sleep


def _wait(e, attempt):
    """Seconds to wait before retrying e, or None if it is not worth a retry."""
    if attempt >= RETRIES:
        return None
    if not isinstance(e, urllib.error.HTTPError):
        return 2 ** attempt  # no answer at all: DNS, connection, timeout
    if not (e.code == 429 or 500 <= e.code < 600):
        return None
    after = (e.headers or {}).get("Retry-After", "")
    wait = int(after) if after.strip().isdigit() else 2 ** attempt
    return min(wait, MAX_WAIT)


def _open(req):
    for attempt in range(1, RETRIES + 1):
        try:
            return urllib.request.urlopen(req, timeout=30)
        except (urllib.error.URLError, TimeoutError) as e:
            wait = _wait(e, attempt)
            if wait is None:
                raise
            print(f"{req.full_url}: {e}, retrying in {wait}s", file=sys.stderr)
            _sleep(wait)


def parse_ref(ref):
    name, _, digest = ref.partition("@")
    last = name.rsplit("/", 1)[-1]
    tag = None
    if ":" in last:
        name, tag = name.rsplit(":", 1)
    first = name.split("/", 1)[0]
    if "/" in name and ("." in first or ":" in first or first == "localhost"):
        registry, repo = name.split("/", 1)
    else:
        registry, repo = "registry-1.docker.io", name
        if "/" not in repo:
            repo = "library/" + repo
    return registry, repo, tag, digest or None


def _request(url, registry, repo, method="GET"):
    headers = {"User-Agent": UA, "Accept": ACCEPT}
    key = (registry, repo)
    if key in _tokens:
        headers["Authorization"] = "Bearer " + _tokens[key]
    req = urllib.request.Request(url, headers=headers, method=method)
    try:
        return _open(req)
    except urllib.error.HTTPError as e:
        if e.code != 401 or key in _tokens:
            raise
        challenge = e.headers.get("WWW-Authenticate", "")
        params = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
        if "realm" not in params:
            raise
        q = {"service": params.get("service", ""), "scope": f"repository:{repo}:pull"}
        treq = urllib.request.Request(params["realm"] + "?" + urllib.parse.urlencode(q), headers={"User-Agent": UA})
        with _open(treq) as r:
            body = json.load(r)
        _tokens[key] = body.get("token") or body.get("access_token")
        return _request(url, registry, repo, method)


def list_tags(image):
    registry, repo, _, _ = parse_ref(image)
    url = f"https://{registry}/v2/{repo}/tags/list?n=1000"
    tags = []
    while url:
        with _request(url, registry, repo) as r:
            tags += json.load(r).get("tags") or []
            link = r.headers.get("Link", "")
        m = re.search(r"<([^>]+)>", link)
        url = urllib.parse.urljoin(f"https://{registry}", m.group(1)) if m else None
    return tags


def exists(ref):
    registry, repo, tag, digest = parse_ref(ref)
    url = f"https://{registry}/v2/{repo}/manifests/{digest or tag}"
    try:
        with _request(url, registry, repo, method="HEAD"):
            return True
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        raise


VERSION = re.compile(r"^(?P<prefix>[^\d]*)(?P<num>\d+(?:\.\d+)*)(?P<suffix>.*)$")


def version_of(tag, prefix, suffix):
    m = VERSION.match(tag)
    if not m or m["prefix"] != prefix or m["suffix"] != suffix:
        return None
    return tuple(int(x) for x in m["num"].split("."))


# Images whose releases between long-term lines get no patches once the next
# one is out: only these lines are updates to make. MariaDB's release model:
# https://mariadb.com/docs/release-notes/community-server/about/release-model
# (13.3 is the announced next long-term release). Add a line when one is named.
LONG_TERM = {
    "library/mariadb": {(10, 6), (10, 11), (11, 4), (11, 8), (12, 3), (13, 3)},
}


# Images without version tags, pinned by the tag of one commit: an update is
# there when the named tag no longer points at the pinned image.
COMMIT_TAGGED = {"umbrella-it-group/metamcp": "latest"}


def digest_of(registry, repo, reference):
    """The digest a tag points at."""
    with _request(f"https://{registry}/v2/{repo}/manifests/{reference}", registry, repo, method="HEAD") as r:
        digest = r.headers.get("Docker-Content-Digest")
    if not digest:
        raise ValueError(f"{repo}:{reference}: the registry sent no digest")
    return digest


def newer_build(ref, digest=digest_of):
    """For a commit-tagged image: True when a newer build than ref is out."""
    registry, repo, tag, pinned = parse_ref(ref)
    return digest(registry, repo, COMMIT_TAGGED[repo]) != (pinned or digest(registry, repo, tag))


def newer_versions(tags, tag, repo):
    """Versions among tags newer than the pinned tag, in its scheme."""
    m = VERSION.match(tag or "")
    if not m:
        return None, []
    cur = tuple(int(x) for x in m["num"].split("."))
    lines = LONG_TERM.get(repo)
    # Fewer components than the pinned tag means another scheme
    # (e.g. Jellyfin's 2026110213 date tags next to 10.11.11).
    # Compared at the pinned tag's own precision: a floating
    # tag (postgres:18) already follows 18.7, which comes as a
    # rebuilt digest, not as an update to make. A year next to a
    # small major is a calendar tag from another scheme too
    # (hermes-agent's v2026.9.24, from before it moved to SemVer
    # with v0.21.6), not a newer release.
    newer = [v for t in tags
             if (v := version_of(t, m["prefix"], m["suffix"])) and len(v) >= len(cur)
             and (v[0] >= 1000) == (cur[0] >= 1000)
             and (lines is None or v[:2] in lines)
             and v[:len(cur)] > cur]
    return cur, newer


def beyond_track(current, candidate, track):
    """True if candidate is newer than what `track` lets NepFleet apply alone."""
    width = {"major": 0, "minor": 1, "patch": 2}[track]
    if width == 0:
        return False
    return candidate[:width] > current[:width]


# Images from our own product repos that may not be published yet.
OWN_PRODUCTS = {"serraniel/neptide", "serraniel/nepfleet", "serraniel/nepfleet-ui"}


def built_here(ref):
    """Images under images/<name>/ (published as ghcr.io/<owner>/nepfleet-<name>)
    or by one of our product repos; checked by their own release pipelines."""
    registry, repo, _, _ = parse_ref(ref)
    owner, _, name = repo.partition("/")
    if registry == "ghcr.io" and repo in OWN_PRODUCTS:
        return True
    return name.startswith("nepfleet-") and (ROOT / "images" / name.removeprefix("nepfleet-")).is_dir()


def templates():
    for path in sorted(ROOT.glob("*/*/template.yaml")):
        yield path.parent, path.read_text()


def images_of(tdir, text):
    """(ref, track) for each image in the compose file. Tags live only there;
    template.yaml maps image names to a track. No YAML library needed."""
    tracks = dict(re.findall(r"-\s*name:\s*(\S+)\s*\n\s*track:\s*(\w+)", text))
    compose = (tdir / "compose.yaml").read_text()
    out = []
    for ref in sorted(set(re.findall(r"^\s*image:\s*[\"']?([^\s\"']+)", compose, re.M))):
        name = ref.split("@")[0]
        if name.rfind(":") > name.rfind("/"):
            name = name[: name.rfind(":")]
        out.append((ref, tracks.get(name, "patch")))
    return out


@functools.cache
def inspect(ref):
    """Registry facts for ref, queried once per run: several templates pin the
    same image (socket-proxy), and asking again only invites a 429."""
    try:
        if not exists(ref):
            return {"missing": True}
        _, repo, tag, _ = parse_ref(ref)
        if repo in COMMIT_TAGGED:
            return {"newerBuild": newer_build(ref)}
        m = VERSION.match(tag or "")
        if not m:
            return {}
        cur, newer = newer_versions(list_tags(ref), tag, repo)
        if not newer:
            return {}
        latest = max(newer)
        return {"cur": cur, "latest": latest,
                "latestTag": m["prefix"] + ".".join(map(str, latest)) + m["suffix"]}
    except Exception as e:  # report, keep going
        return {"error": f"{type(e).__name__}: {e}"}


def check(strict):
    report, missing = [], []
    for tdir, text in templates():
        for ref, track in images_of(tdir, text):
            entry = {"template": str(tdir.relative_to(ROOT)), "ref": ref, "track": track}
            if built_here(ref):
                entry["builtHere"] = True  # published by this repo's images workflow
                report.append(entry)
                continue
            info = inspect(ref)
            if info.get("missing"):
                missing.append(ref)
                entry["error"] = "tag not found"
            elif "error" in info:
                entry["error"] = info["error"]
            elif info.get("newerBuild"):
                # No version to name, so one open issue stands for all of them.
                entry.update(latest="newer build", beyondTrack=True, commitTagged=True)
            elif "latest" in info:
                entry["latest"] = info["latestTag"]
                entry["beyondTrack"] = beyond_track(info["cur"], info["latest"], track)
            report.append(entry)
    json.dump(report, sys.stdout, indent=2)
    print()
    if strict and missing:
        print(f"missing tags: {', '.join(missing)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "tags":
        print("\n".join(list_tags(sys.argv[2])))
    elif len(sys.argv) >= 2 and sys.argv[1] == "check":
        sys.exit(check("--strict" in sys.argv))
    else:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
