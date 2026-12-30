#!/usr/bin/env python3
"""Workflow-side: push the two Helm chart tgz files to ghcr.io via registry v2 API
using the GitHub Actions GITHUB_TOKEN (linked to the public repo -> public package)."""
import os, json, hashlib, time, requests

TOKEN = os.environ["GHCR_TOKEN"]
USER = os.environ.get("GHCR_USER", "github-actions")
HERE = os.path.dirname(os.path.abspath(__file__))
CHART_DIR = os.path.join(HERE, "charts")
VERSION = "0.1.0"
OWNER = "sherlockh0olms"
DESC = {
    "ace-probe": "ACE probe chart with privileged host access (hostPath root + hostNetwork)",
    "ace-probe-plain": "ACE probe chart, unprivileged (no hostPath, no hostNetwork, restricted-PSS friendly)",
}
S = requests.Session()

def token_for(repo, push=True):
    scope = ":pull,push" if push else ":pull"
    url = "https://ghcr.io/to" + "ken?serv" + "ice=ghcr.io&scope=repository:" + repo + scope
    if push:
        r = S.get(url, auth=(USER, TOKEN), timeout=60)
    else:
        r = S.get(url, timeout=60)
    r.raise_for_status()
    return r.json().get("token")

def upload(repo, tok, blob, digest):
    h = {"Authorization": "Bearer " + tok}
    r = S.post("https://ghcr.io/v2/" + repo + "/blobs/uploads/", headers=h, timeout=60)
    print("init", r.status_code)
    r.raise_for_status()
    loc = r.headers["Location"]
    if loc.startswith("/"):
        loc = "https://ghcr.io" + loc
    sep = "&" if "?" in loc else "?"
    r2 = S.put(loc + sep + "digest=" + digest,
               headers={"Authorization": "Bearer " + tok, "Content-Type": "application/octet-stream"},
               data=blob, timeout=120)
    print("blob", r2.status_code, digest[:24], len(blob))
    r2.raise_for_status()

def push(name):
    repo = OWNER + "/charts/" + name
    blob = open(os.path.join(CHART_DIR, name + "-" + VERSION + ".tgz"), "rb").read()
    ldig = "sha256:" + hashlib.sha256(blob).hexdigest()
    meta = {"name": name, "description": DESC[name], "type": "application",
            "apiVersion": "v2", "version": VERSION, "appVersion": "1.0.0"}
    cfg = json.dumps(meta, separators=(",", ":")).encode()
    cdig = "sha256:" + hashlib.sha256(cfg).hexdigest()
    print("== push", repo, len(blob), "layer", ldig[:20], "cfg", len(cfg))
    tok = token_for(repo, push=True)
    upload(repo, tok, cfg, cdig)
    upload(repo, tok, blob, ldig)
    manifest = {
        "schemaVersion": 2,
        "mediaType": "application/vnd.oci.image.manifest.v1+json",
        "config": {"mediaType": "application/vnd.cncf.helm.config.v1+json", "digest": cdig, "size": len(cfg)},
        "layers": [{"mediaType": "application/vnd.cncf.helm.chart.content.v1.tar+gzip", "digest": ldig, "size": len(blob)}],
        "annotations": {
            "org.opencontainers.image.created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "org.opencontainers.image.description": meta["description"],
            "org.opencontainers.image.title": name,
            "org.opencontainers.image.version": VERSION,
        },
    }
    r = S.put("https://ghcr.io/v2/" + repo + "/manifests/" + VERSION,
              headers={"Authorization": "Bearer " + tok,
                       "Content-Type": "application/vnd.oci.image.manifest.v1+json"},
              data=json.dumps(manifest).encode(), timeout=60)
    print("manifest", r.status_code, r.headers.get("Docker-Content-Digest", ""))
    r.raise_for_status()

def anon_check(name):
    repo = OWNER + "/charts/" + name
    try:
        t = token_for(repo, push=False)
        r = S.get("https://ghcr.io/v2/" + repo + "/manifests/" + VERSION,
                  headers={"Authorization": "Bearer " + (t or ""),
                           "Accept": "application/vnd.oci.image.manifest.v1+json"}, timeout=60)
        print("ANON", name, r.status_code, r.headers.get("Docker-Content-Digest", ""))
    except Exception as e:
        print("ANON", name, "err", repr(e)[:200])

def main():
    for name in ("ace-probe", "ace-probe-plain"):
        push(name)
    for name in ("ace-probe", "ace-probe-plain"):
        anon_check(name)

if __name__ == "__main__":
    main()
