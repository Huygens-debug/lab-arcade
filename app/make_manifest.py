"""Stage site/ for the installer and the web version.

Keeps your own file names in the repository. In the staged copy each tool gets a
stable name without the version number (Ray_Bench_V66.html -> ray-bench.html), so
favorites and bookmarks survive updates. If two versions of a tool are present,
the highest one wins.

Web fonts and three.js links are swapped for the built-in copies in app/vendor, so
the staged tools work offline. The files in site/tools are never changed.

A tool with many pictures keeps them in a folder beside it, named after the tool without
its version: kosmos-art for Kosmos_V1.0.html. That folder is copied as it is.

Each tool's category comes from site/categories.json, or from a menu:category meta
tag in the tool, which wins. The menu shows categories in the order of that file.

With --web it also makes the website installable and usable offline: a web app
manifest, icons and a service worker (sw.js). The Windows app gets none of these.
"""
import argparse, base64, hashlib, html, json, os, re, shutil
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

VERSION_TAIL = re.compile(r"[ _-]+[vV](\d+(?:\.\d+)*)$")
IMAGE_EXT = (".webp", ".png", ".jpg", ".jpeg")
VENDOR = Path(__file__).resolve().parent / "vendor"
WEB = Path(__file__).resolve().parent / "web"

FONT_LINK = re.compile(r"""<link\b[^>]*\bhref=["'](https://fonts\.(?:googleapis|gstatic)\.com[^"']*)["'][^>]*>[ \t]*\n?""", re.I)
# The same links inside a tool's own "save a copy" text, where the quotes are escaped.
SAVED_LINK = re.compile(r"""<link\b[^>]*?\bhref=\\"(https://fonts\.(?:googleapis|gstatic)\.com[^"\\]*)\\"[^>]*>(?:\\n)?""", re.I)
SAVED_FONTS = '" + ((document.getElementById("la-fonts") || {}).outerHTML || "") + "'
THREE_TAG = re.compile(r"""<script\b[^>]*\bsrc=["']https://[^"']*/(?:three\.js/r128|three@0\.128(?:\.0)?/build)/three(?:\.min)?\.js["'][^>]*>\s*</script>""", re.I)
# Things a page fetches by itself. Ordinary <a href> links and quoted sources are fine.
LOADS = [re.compile(p, re.I) for p in (
    r"""<(?:script|img|iframe|audio|video|source|embed)\b[^>]*\bsrc=["']?((?:https?:)?//[^"'\s>]+)""",
    r"""<link\b[^>]*\bhref=["']?((?:https?:)?//[^"'\s>]+)""",
    r"""url\(\s*["']?((?:https?:)?//[^"')\s]+)""",
    r"""@import\s+["']((?:https?:)?//[^"']+)""",
    r"""\b(?:fetch|import|importScripts|Worker)\s*\(\s*["'`]((?:https?:)?//[^"'`]+)""",
    r"""\b(?:from|import)\s+["']((?:https?:)?//[^"']+)""",
    r"""\.src\s*=\s*["'`]((?:https?:)?//[^"'`]+)""",
    r"""(https?://(?:cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com|esm\.sh|cdn\.skypack\.dev|fonts\.googleapis\.com|fonts\.gstatic\.com|ajax\.googleapis\.com)[^"'`\s<>)]*)""",
)]


def warn(text):
    # The "::warning::" form also lists it on the GitHub run summary page.
    print(("::warning::" if os.environ.get("GITHUB_ACTIONS") else "WARNING: ") + text)


def characters(text):
    """Code points a page can show, including \\u03bc escapes and &mu; entities."""
    found = {ord(c) for c in html.unescape(text)}
    for a, b in re.findall(r"\\u(?:\{([0-9a-fA-F]{1,6})\}|([0-9a-fA-F]{4}))", text):
        found.add(int(a or b, 16))
    return found


def in_range(points, unicode_range):
    for part in unicode_range.split(","):
        low, _, high = part.strip()[2:].partition("-")
        low, high = int(low, 16), int(high or low, 16)
        if any(low <= p <= high for p in points):
            return True
    return False


def built_in_fonts():
    faces = []
    for rule in re.findall(r"@font-face \{.*?\}", (VENDOR / "fonts/fonts.css").read_text(encoding="utf-8")):
        def value(name):
            return re.search(name + r": ([^;]+);", rule).group(1)
        faces.append({"rule": rule, "family": value("font-family").strip("'"),
                      "italic": value("font-style") == "italic", "weight": value("font-weight"),
                      "range": value("unicode-range"), "file": re.search(r"url\(([^)]+)\)", rule).group(1)})
    return faces


def wanted_fonts(url):
    """Google Fonts address -> {(family, italic, weight)}; weight is '400' or a range like '400..800'."""
    wanted = set()
    for family in parse_qs(urlsplit(html.unescape(url)).query).get("family", []):
        name, _, spec = family.partition(":")
        axes, _, values = spec.partition("@")
        axes = axes.split(",")
        for value in (values or "400").split(";"):
            picked = dict(zip(axes, value.split(","))) if values else {}
            wanted.add((name, picked.get("ital") == "1", picked.get("wght", "400")))
    return wanted


def covers(face, weight):
    have = [int(w) for w in face["weight"].split()]
    need = [int(w) for w in weight.split("..")]
    return have[0] <= need[0] and need[-1] <= have[-1]


def make_offline(text, name):
    """Replace known internet links with the built-in copies. Unknown ones stay, with a warning."""
    links = FONT_LINK.findall(text)
    sheets = [u for u in links if "googleapis.com/css" in u]
    faces, points, rules, missing = built_in_fonts(), characters(text), [], False
    for family, italic, weight in sorted(set().union(*map(wanted_fonts, sheets))) if sheets else []:
        match = [f for f in faces if f["family"] == family and f["italic"] == italic and covers(f, weight)]
        if not match:
            missing = True
            warn(f"{name} needs {family} {weight}{' italic' if italic else ''}, which is not in app/vendor/fonts")
        for f in match:
            if in_range(points, f["range"]):
                data = base64.b64encode((VENDOR / "fonts" / f["file"]).read_bytes()).decode("ascii")
                rule = f["rule"].replace(f"url({f['file']})", f"url(data:font/woff2;base64,{data})")
                if rule not in rules:
                    rules.append(rule)
    if sheets and not missing:
        style = '<style id="la-fonts">' "/* Built-in fonts, SIL Open Font License 1.1: see the licenses folder */\n" + "\n".join(rules) + "\n</style>\n"
        done = []

        def swap(match):   # the first stylesheet link becomes the fonts; the other links just go
            if "googleapis.com/css" in match.group(1) and not done:
                done.append(1)
                return style
            return ""
        text = FONT_LINK.sub(swap, text)
        text = SAVED_LINK.sub(lambda m: SAVED_FONTS if "googleapis.com/css" in m.group(1) else "", text)
    if THREE_TAG.search(text):
        three = (VENDOR / "three-r128.min.txt").read_text(encoding="utf-8")
        text = THREE_TAG.sub(lambda m: "<script>\n" + three + "\n</script>", text)
    for url in sorted({u for pattern in LOADS for u in pattern.findall(text)}):
        warn(f"{name} still loads from the internet: {url[:120]}")
    return text


def split_name(stem):
    """'Ray_Bench_V66' -> ('ray-bench', (66,), 'V66')"""
    m = VERSION_TAIL.search(stem)
    base = stem[: m.start()] if m else stem
    number = tuple(int(x) for x in m.group(1).split(".")) if m else ()
    slug = re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-") or "tool"
    return slug, number, ("V" + m.group(1)) if m else ""


class Head(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta, self.title, self._in_title = {}, "", False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title" and not self.title:
            self._in_title = True
        elif tag == "meta" and a.get("name"):
            self.meta.setdefault(a["name"].strip().lower(), (a.get("content") or "").strip())

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def describe(path, href, art, file_name, file_version):
    raw = path.read_bytes()
    head = Head()
    head.feed(raw[:16384].decode("utf-8", "replace"))
    meta = head.meta
    try:
        order = float(meta["menu:order"])
    except (KeyError, ValueError):
        order = None
    return {
        "file": file_name, "href": href, "art": art,
        "title": " ".join(head.title.split()) or path.stem,
        "desc": meta.get("description", ""), "icon": meta.get("menu:icon", "")[:2],
        "category": " ".join(meta.get("menu:category", "").split()),
        "order": order, "version": meta.get("menu:version") or file_version,
        "hidden": meta.get("menu:hidden", "").lower() in ("true", "yes", "1"),
        # Changes whenever the file changes, which is what drives the "New" badge.
        "mtime": int(hashlib.sha256(raw).hexdigest()[:8], 16), "error": "",
    }


def newest(folder, extensions):
    """slug -> (version number, version label, path) for the highest version of each name."""
    found = {}
    for path in sorted(folder.iterdir()):
        if path.is_file() and path.suffix.lower() in extensions:
            slug, number, label = split_name(path.stem)
            if slug not in found or number > found[slug][0]:
                found[slug] = (number, label, path)
    return found


def sort_key(tool):
    return (tool["order"] is None, tool["order"] or 0, tool["title"].lower())


def stage(src, out, version, notes):
    src, out = Path(src), Path(out)
    if out.exists():
        shutil.rmtree(out)
    (out / "tools").mkdir(parents=True)
    shutil.copy2(src / "menu.html", out / "menu.html")
    shutil.copy2(src / "menu.html", out / "index.html")   # the web address opens this
    folder = next(p for p in src.iterdir() if p.is_dir() and p.name.lower() == "tools")
    pages, images = newest(folder, (".html", ".htm")), newest(folder, IMAGE_EXT)
    listed = json.loads((src / "categories.json").read_text(encoding="utf-8-sig"))
    for slug in sorted(set(listed) - set(pages)):
        warn(f"site/categories.json lists {slug}, but there is no such tool")
    tools = []
    for slug, (_, label, path) in pages.items():
        source = path.read_bytes().decode("utf-8")
        (out / "tools" / f"{slug}.html").write_bytes(make_offline(source, path.name).encode("utf-8"))
        art = ""
        if slug in images:
            image = images[slug][2]
            name = slug + image.suffix.lower()
            shutil.copy2(image, out / "tools" / name)
            art = f"tools/{name}"
        tool = describe(path, f"tools/{slug}.html", art, f"{slug}.html", label)
        tool["category"] = tool["category"] or listed.get(slug, "")
        if not tool["category"]:
            warn(f'{path.name} has no category. Add "{slug}" to site/categories.json')
            tool["category"] = "Other"
        if not tool["desc"]:
            warn(f"{path.name} has no description meta tag")
        if not art:
            warn(f"{path.name} has no thumbnail")
        tools.append(tool)
    if not tools:
        raise SystemExit("No tools found in site/tools")
    # A tool's pictures live beside it in a folder named after it, such as kosmos-art for kosmos.html.
    for art_folder in sorted(p for p in folder.iterdir() if p.is_dir()):
        if art_folder.name.endswith("-art") and art_folder.name[:-4] in pages:
            shutil.copytree(art_folder, out / "tools" / art_folder.name)
        else:
            warn(f"site/tools/{art_folder.name} matches no tool, so it is left out")
    shutil.copytree(VENDOR / "licenses", out / "licenses")
    data = {"version": version, "notes": notes, "categories": list(dict.fromkeys(listed.values())), "tools": sorted(tools, key=sort_key)}
    (out / "tools.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Staged {len(tools)} tools for version {version}")


def add_web_app(out):
    """Website only: let browsers install the site and keep an offline copy."""
    out = Path(out)
    for icon in WEB.glob("*.png"):
        shutil.copy2(icon, out / icon.name)
    (out / "app.webmanifest").write_text(json.dumps({
        "name": "Lab Arcade", "short_name": "Lab Arcade",
        "description": "Interactive STEM tools and games.",
        "start_url": "./", "scope": "./", "display": "standalone",
        "background_color": "#04060c", "theme_color": "#04060c",
        "icons": [
            {"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ]}, indent=1), encoding="utf-8")
    tags = ('<link rel="manifest" href="app.webmanifest">\n<link rel="apple-touch-icon" href="icon-apple-180.png">\n'
            '<meta name="theme-color" content="#04060c">\n</head>')
    for name in ("index.html", "menu.html"):
        page = (out / name).read_bytes().decode("utf-8")
        if page.count("</head>") != 1:
            raise SystemExit("site/menu.html needs exactly one </head>")
        (out / name).write_bytes(page.replace("</head>", tags).encode("utf-8"))
    files = {p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()[:16]
             for p in sorted(out.rglob("*")) if p.is_file()}
    worker = (WEB / "service-worker.txt").read_text(encoding="utf-8")
    (out / "sw.js").write_text(worker.replace("__FILES__", json.dumps(files, indent=1)), encoding="utf-8")
    print(f"Added the installable web app: {len(files)} files for offline use")


def my_tools(folder):
    """Tools a user added themselves (installed app only)."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    images = newest(folder, IMAGE_EXT)
    tools = []
    for slug, (_, label, path) in newest(folder, (".html", ".htm")).items():
        art = "mytools/" + quote(images[slug][2].name) if slug in images else ""
        try:
            tool = describe(path, "mytools/" + quote(path.name), art, f"my-{slug}.html", label)
        except OSError:
            continue
        tool["category"] = tool["category"] or "My Tools"
        tools.append(tool)
    return tools


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="site")
    ap.add_argument("--out", default="build/site")
    ap.add_argument("--repo", default="")
    ap.add_argument("--web", action="store_true", help="also make the site installable (website only)")
    a = ap.parse_args()
    ver = Path("version.txt").read_text(encoding="utf-8-sig").strip()
    stage(a.src, a.out, ver, Path("release_notes.md").read_text(encoding="utf-8-sig").strip())
    if a.web:
        add_web_app(a.out)
    Path(a.out).parent.joinpath("build_info.json").write_text(
        json.dumps({"repo": a.repo, "version": ver}), encoding="utf-8")
