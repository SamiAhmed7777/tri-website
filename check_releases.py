"""Read-only release audit shared by pre-deploy validation and scheduled CI."""
from collections import Counter
from datetime import date
from email.utils import parsedate_to_datetime
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent
CLIENTS = {"triangles_v5": "classic", "tri7": "tri7"}
BASE = "https://github.com/SamiAhmed7777/"


def latest(repo):
    url = f"https://api.github.com/repos/SamiAhmed7777/{repo}/releases/latest"
    with urlopen(Request(url, headers={"User-Agent": "tri-site-validate"}), timeout=30) as r:
        return json.load(r)


def audit(html, llms, feed, fetch=latest):
    items = ElementTree.fromstring(feed).findall("channel/item")
    errors = []
    expected_links, rows, hashes, pairs = [], [], [], []
    for repo, client in CLIENTS.items():
        release = fetch(repo)
        tag = release["tag_name"]
        label = f"{repo} {tag}"
        if (release["draft"] or release["prerelease"] or
                not re.fullmatch(r"v\d+(?:\.\d+)+", tag)):
            raise ValueError(f"{label}: expected a published desktop release")
        day = date.fromisoformat(release["published_at"][:10])
        long_date = f"{day:%B} {day.day}, {day.year}"
        prefix = f"{BASE}{repo}/releases/"
        item = next((i for i in items if i.findtext("link", "").startswith(prefix + "tag/")), None)
        if (item is None or item.findtext("link") != prefix + "tag/" + tag or
                parsedate_to_datetime(item.findtext("pubDate")).date() != day):
            errors.append(f"{label}: releases.xml latest item or date differs")

        heading = "Classic Qt wallet" if client == "classic" else client
        section = html.partition(f'id="{client}-downloads"')[2].split("</details>", 1)[0]
        for fragment in (f'{heading} {tag} <span class="chip">released {long_date}</span>',
                         f"SHA-256 checksums ({client} {tag})"):
            if fragment not in section:
                errors.append(f"{label}: index.html expected {fragment}")
        for fragment in (f">{tag} &middot; {day:%b %Y}</span>", prefix + "tag/" + tag,
                         f"{client + ' wallet' if client == 'classic' else client} {tag} shipped {long_date}"):
            if fragment not in " ".join(html.split()):
                errors.append(f"{label}: index.html expected {fragment}")
        title = "Classic wallet" if client == "classic" else "tri7"
        downloads = f"## Classic wallet {tag} downloads" if client == "classic" else f"## Current downloads ({tag},"
        if not re.search(rf"^### {title} .*current release {re.escape(tag)} \({day}\)$", llms, re.M):
            errors.append(f"{label}: llms.txt current release or date differs")
        if downloads not in llms or f"{tag} is the current {client} release" not in llms:
            errors.append(f"{label}: llms.txt downloads or summary differs")

        binaries = 0
        for asset in release["assets"]:
            name, url, size = asset["name"], asset["browser_download_url"], asset["size"]
            if (asset["state"] != "uploaded" or size <= 0 or
                    url != f"{prefix}download/{tag}/{name}"):
                raise ValueError(f"{label}: incomplete or unexpected asset {name}")
            expected_links.append(url)
            if name == "SHA256SUMS":  # linked manifest, no binary row
                continue
            digest = asset.get("digest") or ""
            if not re.fullmatch("sha256:[0-9a-f]{64}", digest):
                raise ValueError(f"{label}: missing or invalid SHA-256 for {name}")
            sha = digest[7:]
            if name.endswith("setup.exe") and item is not None:
                description = item.findtext("description", "")
                if f'href="{url}"' not in description or f"<code>{sha}</code>" not in description:
                    errors.append(f"{label}: RSS installer URL or SHA-256 differs")
            binaries += 1
            rows.append((url, name, f"{size / 1048576:.1f} MiB"))
            hashes.append((sha, name, sha))
            pairs.append((url, sha))
            if url not in section:
                errors.append(f"{label}: {name} missing from {client} table")
        if not binaries:
            raise ValueError(f"{label}: no downloadable binaries")

    def compare(field, expected, actual):
        missing = Counter(expected) - Counter(actual)
        extra = Counter(actual) - Counter(expected)
        if missing or extra:
            errors.append(f"{field}: missing {list(missing)[:2]}, unexpected {list(extra)[:2]}")

    # Compare complete multisets so missing, duplicate and swapped entries all fail.
    link = r'https://github\.com/SamiAhmed7777/[^/\s]+/releases/download/[^"\s`<]+'
    compare("index.html links", expected_links, re.findall(link, html))
    compare("index.html filenames/sizes", rows, re.findall(
        rf'href="({link})">([^<]+)</a></td><td class="num">([^<]+)</td>', html))
    compare("index.html hashes/copy buttons", hashes, re.findall(
        r'<code>(\w+)&ensp;([^<]+)</code>\s*<button class="copy-btn" data-copy="([^"]+)"', html))
    compare("llms.txt links", [url for url, _ in pairs], re.findall(link, llms))
    compare("llms.txt hashes", pairs, re.findall(rf'({link})\s+`([a-f0-9]+)`', llms))
    return errors


if __name__ == "__main__":
    problems = audit(*(ROOT.joinpath(p).read_text(encoding="utf-8")
                       for p in ("index.html", "llms.txt", "releases.xml")))
    if problems:
        raise SystemExit("\n".join(problems))
    print("Both clients match GitHub latest, RSS and published asset metadata.")
