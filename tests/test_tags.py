import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
HUGO = os.environ.get("HUGO") or shutil.which("hugo")
DRIVER = os.environ.get("GECKODRIVER") or shutil.which("geckodriver")
ELEMENT = "element-6066-11e4-a52e-4f735466cecf"


class TagTiles(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tiles = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and "tag-tile" in attrs.get("class", "").split():
            self.tiles.append(attrs)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class TagsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HUGO:
            raise unittest.SkipTest("Hugo is required")
        temp_root = "/tmp/opencode" if Path("/tmp/opencode").is_dir() else None
        cls.output = tempfile.TemporaryDirectory(dir=temp_root)
        cls.addClassCleanup(cls.output.cleanup)
        subprocess.run(
            [HUGO, "--source", str(ROOT / "blog"), "--destination", cls.output.name],
            check=True, capture_output=True, text=True,
        )
        handler = partial(QuietHandler, directory=cls.output.name)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    def test_grid_contains_all_linked_tags(self):
        page = (Path(self.output.name) / "tags" / "index.html").read_text()
        parser = TagTiles()
        parser.feed(page)
        tiles = parser.tiles
        names = [tile["data-tag"] for tile in tiles]
        self.assertIn("homelab", names)
        self.assertIn("ai", names)
        self.assertEqual(len(names), len(set(names)))
        for tile in tiles:
            self.assertTrue((Path(self.output.name) / tile["href"].lstrip("/") / "index.html").is_file(), tile)
        self.assertIn('id="query"', page)

    def test_other_pages_do_not_load_grid_assets(self):
        for file in ("index.html", "tags/homelab/index.html"):
            page = (Path(self.output.name) / file).read_text()
            self.assertNotIn("/js/tags.js", page)
            self.assertNotIn("/css/tags.css", page)

    def test_pages_offer_a_persistent_theme_preference(self):
        page = (Path(self.output.name) / "index.html").read_text()
        self.assertIn('id="theme-preference"', page)
        self.assertIn('<option value="system">System</option>', page)
        self.assertIn('<option value="light">Light</option>', page)
        self.assertIn('<option value="dark">Dark</option>', page)
        self.assertIn('/css/dark-mode.css', page)
        self.assertIn('/js/theme-preference.js', page)


@unittest.skipUnless(DRIVER, "geckodriver is required for browser tests")
class TagsBrowserTest(TagsTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            cls.driver_port = sock.getsockname()[1]
        cls.logs = tempfile.TemporaryFile(mode="w+")
        cls.addClassCleanup(cls.logs.close)
        cls.driver = subprocess.Popen(
            [DRIVER, "--port", str(cls.driver_port)],
            stdout=cls.logs, stderr=subprocess.STDOUT,
        )
        cls.addClassCleanup(cls.stop_driver)
        deadline = time.monotonic() + 10
        while True:
            if cls.driver.poll() is not None:
                raise RuntimeError(f"geckodriver exited with status {cls.driver.returncode}")
            try:
                with socket.create_connection(("127.0.0.1", cls.driver_port), timeout=0.2):
                    break
            except OSError:
                if time.monotonic() >= deadline:
                    raise RuntimeError("geckodriver did not start")
                time.sleep(0.05)

    @classmethod
    def stop_driver(cls):
        cls.driver.terminate()
        cls.driver.wait(timeout=10)

    @classmethod
    def request(cls, method, endpoint, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = Request(
            f"http://127.0.0.1:{cls.driver_port}{endpoint}",
            data=data, method=method, headers={"Content-Type": "application/json"},
        )
        with urlopen(request, timeout=30) as response:
            return json.load(response)["value"]

    def start_browser(self, javascript=True):
        session = self.request("POST", "/session", {
            "capabilities": {"alwaysMatch": {
                "browserName": "firefox",
                "moz:firefoxOptions": {"args": ["-headless"], "prefs": {"javascript.enabled": javascript}},
            }}
        })
        self.session = session["sessionId"]
        self.addCleanup(self.request, "DELETE", f"/session/{self.session}")

    def command(self, method, endpoint, payload=None):
        return self.request(method, f"/session/{self.session}{endpoint}", payload)

    def element(self, selector):
        return self.command("POST", "/element", {"using": "css selector", "value": selector})[ELEMENT]

    def displayed(self, element):
        return self.command("GET", f"/element/{element}/displayed")

    def test_live_filter_and_mobile_layout(self):
        self.start_browser()
        self.command("POST", "/window/rect", {"width": 390, "height": 844})
        url = f"{self.base}/tags/"
        self.command("POST", "/url", {"url": url})
        field = self.element("#query")
        homelab = self.element('[data-tag="homelab"]')
        adguard = self.element('[data-tag="adguard"]')
        self.command("POST", f"/element/{field}/value", {"text": "HOME"})
        self.assertTrue(self.displayed(homelab))
        self.assertFalse(self.displayed(adguard))
        self.assertEqual(self.command("GET", "/url"), url)
        self.command("POST", f"/element/{field}/value", {"text": "\ue009a\ue003"})
        self.assertTrue(self.displayed(adguard))
        self.command("POST", f"/element/{field}/value", {"text": "no-such-tag"})
        self.assertFalse(self.displayed(homelab))
        self.assertIn("No tags match", self.command("GET", f"/element/{self.element('.empty')}/text"))
        self.command("POST", f"/element/{field}/value", {"text": "\ue009a\ue003"})
        self.assertTrue(self.displayed(homelab))
        self.assertEqual(self.command("GET", f"/element/{self.element('.empty')}/text"), "")
        fits = self.command("POST", "/execute/sync", {
            "script": "return document.documentElement.scrollWidth <= document.documentElement.clientWidth;",
            "args": [],
        })
        self.assertTrue(fits, "mobile layout overflows horizontally")

    def test_all_tags_browsable_without_javascript(self):
        self.start_browser(javascript=False)
        self.command("POST", "/url", {"url": f"{self.base}/tags/"})
        self.assertTrue(self.displayed(self.element('[data-tag="homelab"]')))
        self.assertTrue(self.displayed(self.element('[data-tag="adguard"]')))
        self.assertFalse(self.displayed(self.element("#query")))

    def test_theme_preference_can_be_selected_and_cleared(self):
        self.start_browser()
        self.command("POST", "/url", {"url": self.base})
        preference = self.element("#theme-preference")
        self.command("POST", f"/element/{preference}/value", {"text": "dark"})
        self.assertEqual(
            self.command("POST", "/execute/sync", {
                "script": "return document.documentElement.dataset.theme;",
                "args": [],
            }),
            "dark",
        )
        self.assertEqual(
            self.command("POST", "/execute/sync", {
                "script": "return localStorage.getItem('theme-preference');",
                "args": [],
            }),
            "dark",
        )
        self.assertEqual(
            self.command("POST", "/execute/sync", {
                "script": "return getComputedStyle(document.body).backgroundColor;",
                "args": [],
            }),
            "rgb(26, 26, 26)",
        )
        self.command("POST", f"/element/{preference}/value", {"text": "\ue011"})
        self.assertEqual(
            self.command("POST", "/execute/sync", {
                "script": "return document.documentElement.dataset.theme;",
                "args": [],
            }),
            None,
        )
        self.assertEqual(
            self.command("POST", "/execute/sync", {
                "script": "return localStorage.getItem('theme-preference');",
                "args": [],
            }),
            None,
        )


if __name__ == "__main__":
    unittest.main()
