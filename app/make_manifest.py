"""Stage site/ for the installer and the web version.

Keeps your own file names in the repository. In the staged copy each tool gets a
stable name without the version number (Ray_Bench_V66.html -> ray-bench.html), so
favorites and bookmarks survive updates. If two versions of a tool are present,
the highest one wins.
"""
import argparse, hashlib, json, re, shutil
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

VERSION_TAIL = re.compile(r"[ _-]+[vV](\d+(?:\.\d+)*)$")
IMAGE_EXT = (".webp", ".png", ".jpg", ".jpeg")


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
    tools = []
    for slug, (_, label, path) in pages.items():
        shutil.copy2(path, out / "tools" / f"{slug}.html")
        art = ""
        if slug in images:
            image = images[slug][2]
            name = slug + image.suffix.lower()
            shutil.copy2(image, out / "tools" / name)
            art = f"tools/{name}"
        tool = describe(path, f"tools/{slug}.html", art, f"{slug}.html", label)
        if not tool["desc"]:
            print(f"WARNING: {path.name} has no description meta tag")
        if not art:
            print(f"WARNING: {path.name} has no thumbnail")
        tools.append(tool)
    if not tools:
        raise SystemExit("No tools found in site/tools")
    data = {"version": version, "notes": notes, "tools": sorted(tools, key=sort_key)}
    (out / "tools.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Staged {len(tools)} tools for version {version}")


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
            tools.append(describe(path, "mytools/" + quote(path.name), art, f"my-{slug}.html", label))
        except OSError:
            continue
    return tools


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="site")
    ap.add_argument("--out", default="build/site")
    ap.add_argument("--repo", default="")
    a = ap.parse_args()
    ver = Path("version.txt").read_text(encoding="utf-8-sig").strip()
    stage(a.src, a.out, ver, Path("release_notes.md").read_text(encoding="utf-8-sig").strip())
    Path(a.out).parent.joinpath("build_info.json").write_text(
        json.dumps({"repo": a.repo, "version": ver}), encoding="utf-8")
