"""Lab Arcade desktop window: serves the bundled menu and tools, keeps saved data safe,
and installs updates from the GitHub releases page."""
import ctypes, datetime, functools, json, os, sys, threading, time, urllib.request, uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import velopack
import webview

from make_manifest import my_tools, sort_key

# NEVER change PORT once people have installed the app: saved data belongs to
# the address http://127.0.0.1:PORT, and a new port would look like a new, empty browser.
PORT = 47613
HOME = f"http://127.0.0.1:{PORT}/menu.html?app=1"

FROZEN = getattr(sys, "frozen", False)
ROOT = Path(getattr(sys, "_MEIPASS", "")) if FROZEN else Path(__file__).resolve().parent.parent / "build"
SITE = ROOT / "site"


def documents():
    if os.name == "nt":   # follows OneDrive or a moved Documents folder
        guid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("FDD39AD0-238F-46AF-ADB4-6C85480369C7").bytes_le)
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) == 0:
            path = Path(out.value)
            ctypes.windll.ole32.CoTaskMemFree(out)
            return path
    return Path.home() / "Documents"


WORK = documents() / "Lab Arcade"
BACKUPS = WORK / "Backups"
MY_TOOLS = WORK / "My Tools"
# Outside the install folder, so updates and reinstalls leave it alone.
BROWSER_DATA = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "LabArcade-data"


def build_info():
    try:
        return json.loads((ROOT / "build_info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"repo": "", "version": "dev"}


# ---------------------------------------------------------------- local web server
class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".webp": "image/webp",
                      ".html": "text/html; charset=utf-8"}

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")   # never show a pre-update page
        super().end_headers()

    def translate_path(self, path):
        clean = unquote(urlsplit(path).path)
        if clean.startswith("/mytools/"):
            # Tools may keep pictures in a subfolder; nothing outside My Tools is ever served.
            target = (MY_TOOLS / clean[len("/mytools/"):]).resolve()
            return str(target if target.is_relative_to(MY_TOOLS.resolve()) else MY_TOOLS / "not-found")
        return super().translate_path(path)

    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{PORT}":
            return self.send_error(403)
        if urlsplit(self.path).path != "/tools.json":
            return super().do_GET()
        data = json.loads((SITE / "tools.json").read_text(encoding="utf-8"))
        data["tools"] = sorted(data["tools"] + my_tools(MY_TOOLS), key=sort_key)
        body = json.dumps(data).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Server(ThreadingHTTPServer):
    # On Windows, True would let a second copy share the port. Elsewhere it only allows a quick reopen.
    allow_reuse_address = os.name != "nt"
    daemon_threads = True


def start_server(tries=10):
    for attempt in range(tries):   # an update restart can find the old copy still closing
        try:
            server = Server(("127.0.0.1", PORT), functools.partial(Handler, directory=str(SITE)))
            break
        except OSError:
            if attempt == tries - 1:
                raise
            time.sleep(0.5)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ---------------------------------------------------------------- saved-data safety net
READ_JS = """(() => { const d = {}; for (let i = 0; i < localStorage.length; i++) {
  const k = localStorage.key(i); d[k] = localStorage.getItem(k); } return JSON.stringify(d); })()"""


def write_backup(data):
    if not any(not k.startswith(("la.", "toolshelf.")) for k in data):
        return   # nothing from the tools yet: never overwrite a good backup with an empty one
    BACKUPS.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"format": "lab-arcade-backup", "version": 1,
                       "saved": datetime.datetime.now().isoformat(timespec="seconds"), "data": data})
    today = BACKUPS / f"backup-{datetime.date.today():%Y-%m-%d}.json"
    for target in (BACKUPS / "latest.json", today):
        temp = target.with_suffix(".tmp")
        temp.write_text(text, encoding="utf-8")
        os.replace(temp, target)
    for old in sorted(BACKUPS.glob("backup-*.json"))[:-14]:
        old.unlink()


def restore_if_new(window):
    """A fresh browser profile gets the last backup back. Existing values are never overwritten."""
    if window.evaluate_js("localStorage.getItem('la.stamp')"):
        return False
    try:
        data = json.loads((BACKUPS / "latest.json").read_text(encoding="utf-8"))["data"]
    except (OSError, ValueError, KeyError):
        data = {}
    window.evaluate_js(
        "(() => { const d = %s; for (const k in d) if (localStorage.getItem(k) === null) "
        "localStorage.setItem(k, d[k]); localStorage.setItem('la.stamp', '1'); })()" % json.dumps(data))
    return bool(data)


HOME_BUTTON_JS = """(() => {
  if (document.getElementById('la-home')) return;
  const b = document.createElement('button');
  b.id = 'la-home'; b.type = 'button'; b.textContent = '\\u2302 Arcade';
  b.title = 'Back to Lab Arcade (Alt+Home). Drag to move.';
  b.style.cssText = 'position:fixed;left:8px;bottom:8px;z-index:2147483647;font:600 12px system-ui;'
    + 'padding:5px 10px;border-radius:999px;border:1px solid #3ef2ff;background:#04060cdd;color:#eaffff;'
    + 'cursor:pointer;opacity:.6;touch-action:none';
  const place = (x, y) => { b.style.left = Math.max(0, Math.min(innerWidth - 80, x)) + 'px';
    b.style.top = Math.max(0, Math.min(innerHeight - 30, y)) + 'px'; b.style.bottom = 'auto'; };
  try { const p = JSON.parse(localStorage.getItem('la.home')); if (p) place(p[0], p[1]); } catch {}
  let from = null, moved = false;
  b.onpointerdown = e => { const r = b.getBoundingClientRect();
    from = [e.clientX - r.left, e.clientY - r.top, e.clientX, e.clientY]; moved = false; b.setPointerCapture(e.pointerId); };
  b.onpointermove = e => { if (!from) return;
    if (!moved && Math.hypot(e.clientX - from[2], e.clientY - from[3]) < 5) return;
    moved = true; place(e.clientX - from[0], e.clientY - from[1]); };
  b.onpointerup = () => { from = null; if (moved) { const r = b.getBoundingClientRect();
    localStorage.setItem('la.home', JSON.stringify([r.left, r.top])); } };
  b.onclick = () => { if (!moved) location.href = '/menu.html?app=1'; };
  b.onmouseenter = () => b.style.opacity = 1; b.onmouseleave = () => b.style.opacity = .6;
  addEventListener('keydown', e => { if (e.altKey && e.key === 'Home') location.href = '/menu.html?app=1'; });
  document.body.appendChild(b);
})()"""


class Keeper:
    """Adds the Home button to tool pages and copies saved data to Documents."""

    def __init__(self):
        self.window, self.restored, self.lock = None, False, threading.Lock()

    def on_loaded(self):
        with self.lock:
            if not self.restored:
                self.restored = True
                if restore_if_new(self.window):
                    self.window.load_url(HOME)
                    return
        if "/menu.html" not in (self.window.get_current_url() or ""):
            self.window.evaluate_js(HOME_BUTTON_JS)
        self.save()

    def save(self):
        with self.lock:
            if not self.restored:
                return
            try:
                raw = self.window.evaluate_js(READ_JS)
                if raw:
                    write_backup(json.loads(raw))
            except Exception as error:   # a page mid-navigation: try again next time
                print("backup skipped:", error)

    def run(self):
        while True:
            time.sleep(15)
            self.save()


# ---------------------------------------------------------------- called from the menu
class Api:
    def __init__(self):
        self._update = None

    def _manager(self):
        return velopack.UpdateManager(velopack.GithubSource(build_info()["repo"]))

    def check_updates(self):
        if not build_info()["repo"]:
            return {"error": "this copy was built without a releases address"}
        try:
            self._update = self._manager().check_for_updates()
        except BaseException as error:   # Velopack can raise a Rust panic, which is not an Exception
            return {"error": str(error)}
        if not self._update:
            return {"version": None}
        return {"version": self._update.TargetFullRelease.Version}

    def install_update(self):
        try:
            manager = self._manager()
            manager.download_updates(self._update)
            manager.apply_updates_and_restart(self._update)
        except BaseException as error:
            return {"error": str(error)}

    def open_folder(self):
        MY_TOOLS.mkdir(parents=True, exist_ok=True)
        os.startfile(WORK)


def smoke_test():
    """Used by the GitHub build: does the packaged app serve its menu and tools?"""
    start_server()
    for name in ("menu.html", "tools.json"):
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/{name}", timeout=20) as reply:
            body = reply.read()
    tools = json.loads(body)["tools"]
    for tool in tools:
        if not (SITE / tool["href"]).is_file():
            raise SystemExit(f"missing {tool['href']}")
    return 0 if tools else 1


def message(text):
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, text, "Lab Arcade", 0x40)
    else:
        print(text)


def main():
    velopack.App().run()   # must come first: handles install, update and uninstall
    if "--smoke-test" in sys.argv:
        sys.exit(smoke_test())
    try:
        start_server()
    except OSError:
        message("Lab Arcade is already open. If you can't find it, restart the computer.")
        return
    MY_TOOLS.mkdir(parents=True, exist_ok=True)
    webview.settings["ALLOW_DOWNLOADS"] = True   # export and download buttons in the tools
    keeper = Keeper()
    keeper.window = webview.create_window("Lab Arcade", HOME, js_api=Api(), width=1400, height=900,
                                          min_size=(800, 560), background_color="#04060c")
    keeper.window.events.loaded += keeper.on_loaded
    threading.Thread(target=keeper.run, daemon=True).start()
    webview.start(private_mode=False, storage_path=str(BROWSER_DATA))


if __name__ == "__main__":
    main()
