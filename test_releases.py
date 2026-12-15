"""Offline regression tests. Synthetic versions keep the fixtures independent of the site."""
import unittest

from check_releases import BASE, CLIENTS, audit


class ReleaseAudit(unittest.TestCase):
    def setUp(self):
        self.html = self.llms = self.items = ""
        self.releases = {}
        for i, (repo, client) in enumerate(CLIENTS.items(), 1):
            tag = f"v{i}.0.0"
            prefix = BASE + repo + "/releases/"
            url = prefix + "download/" + tag + "/" + client + ".deb"
            sha = str(i) * 64
            asset = dict(name=client + ".deb", browser_download_url=url, state="uploaded",
                         digest="sha256:" + sha, size=1048576)
            self.releases[repo] = dict(tag_name=tag, draft=False, prerelease=False,
                                       published_at="2026-01-01T00:00:00Z", assets=[asset])
            self.items += (f'<item><link>{prefix}tag/{tag}</link>'
                           '<pubDate>Thu, 01 Jan 2026 00:00:00 +0000</pubDate></item>')
            title = "Classic wallet" if i == 1 else client
            heading = "Classic Qt wallet" if i == 1 else client
            self.html += f'''
<span>{tag} &middot; Jan 2026</span>
<h3 id="{client}-downloads">{heading} {tag} <span class="chip">released January 1, 2026</span></h3>
<td><a href="{url}">{client}.deb</a></td><td class="num">1.0 MiB</td>
<details>SHA-256 checksums ({client} {tag})
<code>{sha}&ensp;{client}.deb</code> <button class="copy-btn" data-copy="{sha}"></button></details>
<a href="{prefix}tag/{tag}">Notes</a> {title.lower()} {tag} shipped January 1, 2026
'''
            downloads = f"## Classic wallet {tag} downloads" if i == 1 else f"## Current downloads ({tag}, SHA)"
            self.llms += f'''### {title} (test) — current release {tag} (2026-01-01)
{downloads}
{url}
`{sha}`
{tag} is the current {client} release
'''

    def check(self):
        return audit(self.html, self.llms, f"<rss><channel>{self.items}</channel></rss>",
                     self.releases.__getitem__)

    def test_matching(self):
        self.assertEqual(self.check(), [])

    def test_new_release(self):
        self.releases["tri7"]["tag_name"] = "v2.1.0"
        self.releases["tri7"]["assets"][0]["browser_download_url"] = (
            self.releases["tri7"]["assets"][0]["browser_download_url"].replace("v2.0", "v2.1"))
        self.assertTrue(self.check())

    def test_stale_feed(self):
        self.items = self.items.replace("v1.0", "v1.1")
        self.assertTrue(self.check())

    def test_old_heading_despite_history(self):
        self.llms = self.llms.replace("current release v1", "current release v0")
        self.assertTrue(self.check())

    def test_asset_drift(self):
        for field, before, after in [
            ("html", "1.0 MiB", "1.1 MiB"),
            ("html", "data-copy=\"1", "data-copy=\"2"),
            ("html", "classic.deb", "other.deb"),
            ("html", "Jan 2026", "Dec 2025"),
            ("llms", "1" * 64, "2" * 64),
        ]:
            with self.subTest(before=before):
                original = getattr(self, field)
                setattr(self, field, original.replace(before, after, 1))
                self.assertTrue(self.check())
                setattr(self, field, original)

    def test_missing_digest(self):
        self.releases["tri7"]["assets"][0]["digest"] = None
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.check()
