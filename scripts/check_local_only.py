#!/usr/bin/env python3
"""Check the built Kassiter bundle for external runtime origins.

Every absolute URL literal left in web/dist must be on the allowlist. The listed
strings are inert documentation links or XML namespace identifiers inside
dependency error messages. A new URL means a dependency or asset added an
external origin and must be reviewed before it ships.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "web" / "dist"

ALLOWED_URLS = {
    # React error message base; never fetched.
    "https://react.dev/errors/",
    # React Three Fiber error message documentation links.
    "https://docs.pmnd.rs/react-three-fiber/api/objects#using-3rd-party-objects-declaratively",
    "https://github.com/react-spring/react-use-measure/#resize-observer-polyfills",
    # XML namespaces used by SVG, MathML and xlink attributes.
    "http://www.w3.org/1998/Math/MathML",
    "http://www.w3.org/1999/xhtml",
    "http://www.w3.org/1999/xlink",
    "http://www.w3.org/2000/svg",
    "http://www.w3.org/XML/1998/namespace",
}

URL_RE = re.compile(r"https?://[A-Za-z0-9._~:/?#@!$&'()*+,;=%-]+")
TEXT_SUFFIXES = {".html", ".js", ".css", ".json", ".webmanifest", ".svg"}
REMOTE_RESOURCE_RE = re.compile(
    r"""(?:src|href)\s*=\s*["']\s*(?:https?:)?//""",
    re.IGNORECASE,
)
CSS_REMOTE_RE = re.compile(r"""(?:url\(\s*|@import\s+)["']?(?:https?:)?//""", re.IGNORECASE)


def main() -> int:
    if not DIST.is_dir():
        print(f"missing {DIST}; run: npm --prefix web run build", file=sys.stderr)
        return 1

    found: dict[str, set[str]] = {}
    problems: list[str] = []

    for path in sorted(DIST.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix not in TEXT_SUFFIXES:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        rel = path.relative_to(DIST).as_posix()

        for url in URL_RE.findall(text):
            found.setdefault(url, set()).add(rel)

        if path.suffix == ".html" and REMOTE_RESOURCE_RE.search(text):
            problems.append(f"{rel}: remote src/href attribute")
        if path.suffix == ".css" and CSS_REMOTE_RE.search(text):
            problems.append(f"{rel}: remote url() or @import")

    manifest = DIST / "manifest.webmanifest"
    if manifest.is_file():
        import json

        data = json.loads(manifest.read_text(encoding="utf-8"))
        for icon in data.get("icons", []):
            if str(icon.get("src", "")).startswith(("http://", "https://", "//")):
                problems.append(f"manifest icon points off-origin: {icon['src']}")

    unexpected = sorted(url for url in found if url not in ALLOWED_URLS)
    for url in unexpected:
        problems.append(f"external URL literal not on allowlist: {url} ({', '.join(sorted(found[url]))})")

    if problems:
        for problem in problems:
            print("FAIL", problem)
        return 1

    print(f"ok: {len(found)} permitted inert URL literal(s), no external runtime resources")
    for url in sorted(found):
        print(f"  inert: {url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
