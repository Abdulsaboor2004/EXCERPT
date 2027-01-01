"""Optional Linux replay of an already permitted HTML response. No live browser requests."""

import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

from lxml import html

from .biographies import roster_labels
from .compare import compare_pages, read
from .discovery import host as employer_domain
from .languages import ABOUT, TEAM, fold
from .navigation import destination
from .qualify import PARKED
from .sources import MAX_PAGE, challenged
from .staff import linked_roles


def review_reason(page, url, company):
    host = urlsplit(url).hostname
    if not host or url != destination(url, url, {host}):
        raise ValueError("Expected a canonical employer URL")
    if (
        not page.strip()
        or len(page.encode()) > MAX_PAGE
        or challenged(page)
        or PARKED.search(page)
    ):
        return "unsupported"
    doc = html.document_fromstring(page)
    if doc.xpath(
        '//input[@type="password"]|//meta[translate(@http-equiv,"REFSH","refsh")="refresh"]'
    ):
        return "unsupported"
    segment = fold(urlsplit(url).path.rstrip("/").split("/")[-1])
    if (
        segment not in ABOUT
        and not TEAM.fullmatch(segment)
        and not any(
            TEAM.fullmatch(fold(h.text_content())) for h in doc.xpath("//h1|//h2|//h3")
        )
    ):
        return "not_roster_page"
    scripts = doc.xpath(
        '//script[not(@src) and (not(@type) or @type="text/javascript" or @type="module" or @type="application/javascript")]/text()'
    )
    if not any(t.strip() for t in scripts):
        return "no_inline_script"
    rows, _ = roster_labels(page, company, include_embedded=True)
    if any(
        linked_roles(
            page, {"name": company, "domain": employer_domain(url)}, url, labels=rows
        )
    ):
        return "already_linked"
    return "candidate"


def sandbox(timeout):
    """A short-lived systemd unit with no external network or home directory."""
    if not shutil.which("bwrap") or not shutil.which("systemd-run"):
        raise RuntimeError("Isolated runtime unavailable")
    return [
        "systemd-run",
        "--user",
        "--quiet",
        "--pipe",
        "--wait",
        "--collect",
        "-p",
        f"RuntimeMaxSec={min(timeout, 12)}s",
        "-p",
        "MemoryMax=768M",
        "-p",
        "CPUQuota=100%",
        "-p",
        "TasksMax=128",
        shutil.which("bwrap"),
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--clearenv",
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--ro-bind",
        "/etc/fonts",
        "/etc/fonts",
        "--ro-bind",
        "/etc/ld.so.cache",
        "/etc/ld.so.cache",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--tmpfs",
        "/tmp",
    ]


def replay(page, url, runtime, *, engine="playwright", timeout=18, limit=MAX_PAGE):
    """Run the local browser with no host network or writable persistent storage."""
    node = shutil.which("node")
    if not node or not shutil.which("bwrap") or not shutil.which("systemd-run"):
        raise RuntimeError(
            "Local replay requires Linux, Node, Bubblewrap and systemd user services"
        )
    runtime = runtime.resolve(strict=True)
    for folder in ("node_modules", "browsers"):
        if not (runtime / folder).is_dir() or (runtime / folder).is_symlink():
            raise ValueError("Expected a dedicated trusted Playwright runtime")
    cmd = sandbox(timeout) + [
        "--ro-bind",
        str(runtime / "node_modules"),
        "/app/node_modules",
        "--ro-bind",
        str(runtime / "browsers"),
        "/browsers",
        "--ro-bind",
        str(Path(__file__).with_name("replay.cjs").resolve()),
        "/app/replay.cjs",
        "--ro-bind",
        str(Path(node).resolve()),
        "/app/node",
        "--chdir",
        "/app",
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "PATH",
        "/usr/bin",
        "--setenv",
        "PLAYWRIGHT_BROWSERS_PATH",
        "/browsers",
        "/app/node",
        "replay.cjs",
    ]
    result = subprocess.run(
        cmd,
        check=False,
        input=json.dumps([url, page, engine, limit]).encode(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
    )
    if result.returncode or not 0 < len(result.stdout) <= limit:
        raise RuntimeError("Isolated replay failed")
    return result.stdout.decode()


def evaluate(page, url, company, runtime):
    reason = review_reason(page, url, company)
    if reason != "candidate":
        return {"status": reason}
    start = time.monotonic()
    rendered = replay(page, url, runtime)
    if PARKED.search(rendered):
        raise ValueError("Unsupported render")
    result = compare_pages(page, rendered, url, company, "rendered")
    return {
        "status": "compared",
        "seconds": round(time.monotonic() - start, 3),
        **result,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--static", required=True, type=Path)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--url", required=True)
    parser.add_argument("--company", required=True)
    args = parser.parse_args()
    print(
        json.dumps(
            evaluate(read(args.static, MAX_PAGE), args.url, args.company, args.runtime)
        )
    )
