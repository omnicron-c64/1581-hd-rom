"""Publish a tested alpha prerelease from GitHub Actions.

The repository token is read from the environment and is never logged or saved.
Assets are uploaded to a draft; the draft is published only after all succeed.
Existing published releases and different existing tags are not overwritten.
"""
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def main():
    version = (ROOT / "VERSION").read_text(encoding="ascii").strip()
    if not re.fullmatch(r"v\d+\.\d+\.\d+-alpha\.\d+", version):
        raise SystemExit("Only explicit vX.Y.Z-alpha.N prereleases are supported")
    repository = os.environ["GITHUB_REPOSITORY"]
    commit = os.environ["GITHUB_SHA"]
    token = os.environ["GH_TOKEN"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise SystemExit("Invalid repository identifier")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise SystemExit("Invalid source commit")
    api = f"https://api.github.com/repos/{repository}"
    notes = (ROOT / "release-notes" / f"{version}.md").read_text(encoding="utf-8")
    report = json.loads((ROOT / "build/test-report.json").read_text())
    rom = (ROOT / "eprom/1581-HD-REV02-27C256-32K.bin").read_bytes()
    if not report["passed"] or report["rom_sha256"] != hashlib.sha256(rom).hexdigest():
        raise SystemExit("The ROM does not match a passing test report")

    def request(method, url, body=None, content_type="application/json", missing_ok=False):
        if not url.startswith((api+"/", f"https://uploads.github.com/repos/{repository}/")):
            raise ValueError("Unexpected API destination")
        payload = json.dumps(body).encode("utf-8") if isinstance(body, dict) else body
        req = Request(url, data=payload, method=method, headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": content_type,
            "User-Agent": "1581-hd-rom-prerelease",
        })
        try:
            with urlopen(req, timeout=120) as response:
                return json.load(response)
        except HTTPError as error:
            if missing_ok and error.code == 404:
                return None
            raise RuntimeError(f"GitHub API {method} failed with HTTP {error.code}") from None

    tag = request("GET", api+f"/git/ref/tags/{version}", missing_ok=True)
    if tag:
        target = tag["object"]
        if target["type"] == "tag":
            target = request("GET", api+"/git/tags/"+target["sha"])["object"]
        if target["type"] != "commit" or target["sha"] != commit:
            raise SystemExit("Existing tag does not identify this source commit; refusing to move it")
    release = request("GET", api+f"/releases/tags/{version}", missing_ok=True)
    if release:
        if not release["draft"] or release["target_commitish"] != commit:
            raise SystemExit("Existing release is already published or belongs to another commit")
    else:
        release = request("POST", api+"/releases", {
            "tag_name": version,
            "target_commitish": commit,
            "name": f"1581 HD ROM {version} (experimental)",
            "body": notes,
            "draft": True,
            "prerelease": True,
        })
    upload = release["upload_url"].split("{", 1)[0]
    assets = [
        ROOT / "1581-HD-EPROM-experimental.zip",
        ROOT / "eprom/1581-HD-REV02-27C256-32K.bin",
        ROOT / "eprom/1581-HD-REV02-MIRRORED-64K.bin",
        ROOT / "eprom/STOCK-318045-02-32K.bin",
        ROOT / "eprom/JIFFYDOS-1581-6.01-HD.ips",
        ROOT / "eprom/SHA256SUMS.txt",
        ROOT / "eprom/PROGRAMMING.txt",
        ROOT / "build/build-report.json",
        ROOT / "build/test-report.json",
    ]
    existing = {asset["name"]: asset for asset in release.get("assets", [])}
    for path in assets:
        data = path.read_bytes()
        digest = "sha256:"+hashlib.sha256(data).hexdigest()
        if path.name in existing:
            if existing[path.name].get("digest") != digest:
                raise SystemExit(f"Existing draft asset differs: {path.name}")
            continue
        asset = request("POST", upload+"?name="+quote(path.name), data, "application/octet-stream")
        if asset["size"] != len(data) or (asset.get("digest") and asset["digest"] != digest):
            raise SystemExit(f"Uploaded asset failed integrity check: {path.name}")
        print(f"Uploaded {path.name}: {len(data)} bytes; {digest}")
    release = request("PATCH", api+f"/releases/{release['id']}", {"draft": False, "prerelease": True})
    print("Published experimental prerelease: "+release["html_url"])


if __name__ == "__main__":
    main()
