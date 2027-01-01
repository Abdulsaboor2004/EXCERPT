"""Replay a single employer response after PublicSite and static extraction."""

import base64
import gzip
import json
import os
import re
import shutil
import subprocess
import time
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from lxml import etree, html
from sqlalchemy import delete

from .biographies import roster_labels
from .compare import compare_pages
from .languages import ABOUT, TEAM, fold
from .navigation import destination
from .pipeline import lock
from .render import replay, sandbox
from .schema import RenderObservation
from .sources import Denied, challenged

DAY = 86400
WALL = re.compile(
    r"access denied|forbidden|(?:sign|log) in to (?:view|continue|read|access)|"
    r"subscribe to (?:read|continue|access)|members only|authentication required|"
    r"paywall|login required|please (?:sign|log) in|subscription required",
    re.IGNORECASE,
)
SKIP = re.compile(
    r"\b(?:blog|jobs|careers|login|auth|admin|private|account|members|customers|news)\b"
)


def guard(page, limit):
    if len(page.encode()) > limit:
        raise Denied("size limit")
    if challenged(page):
        raise Denied("challenge")
    if not page.strip():
        raise Denied("blocked")
    doc = html.document_fromstring(page)
    if doc.xpath(
        '//input[translate(@type,"PASSWORD","password")="password"]|//meta[translate(@http-equiv,"REFSH","refsh")="refresh"]'
    ):
        raise Denied("blocked")
    if any(
        fold(h.text_content()) in {"login", "log in", "sign in"}
        for h in doc.xpath("//title|//h1|//h2")
    ):
        raise Denied("blocked")
    for field in doc.xpath("//form/@action"):
        if re.search(r"login|sign[-_]?in|paywall", field, re.IGNORECASE):
            raise Denied("blocked")
    for tag in doc.xpath("//script|//style|//template"):
        tag.drop_tree()
    text = " ".join(doc.text_content().split())
    if WALL.search(text) or fold(text) in {"login", "log in", "sign in"}:
        raise Denied("blocked")


def shell(page, url, company):
    parts = urlsplit(url)
    if destination(url, url, {parts.netloc}) != url or SKIP.search(fold(parts.path)):
        return False
    last = fold(parts.path.rstrip("/").split("/")[-1])
    if last not in ABOUT and not TEAM.fullmatch(last):
        return False
    doc = html.document_fromstring(page)
    if not any(
        (s.get("src") or (s.text or "").strip())
        for s in doc.xpath(
            '//script[not(@type) or @type="module" or @type="text/javascript" or @type="application/javascript"]'
        )
    ):
        return False
    if roster_labels(page, company, include_embedded=True)[0]:
        return False
    for tag in doc.xpath(
        "//script|//style|//template|//noscript|//header|//footer|//nav|//title"
    ):
        tag.drop_tree()
    text = fold(doc.text_content())
    return len(text) <= 200 and (
        not text
        or text in ABOUT
        or TEAM.fullmatch(text)
        or bool(
            doc.xpath(
                '//*[@id="app" or @id="root" or @id="__next" or @id="__nuxt" or @aria-busy="true"]'
            )
        )
        or bool(re.search(r"\b(?:loading|enable javascript)\b", text))
    )


def blood(config, page, url, timeout):
    # Pass the response via stdin. The publisher URL is only a document base.
    env = {"PATH": os.defpath, "HOME": "/nonexistent", "DOCKER_CONFIG": "/nonexistent"}
    limit = config.max_html_bytes
    name = None
    literal = config.mode in {"docker", "emulated"}
    if literal:
        if len(page.encode()) > limit or "\0" in page:
            raise Denied("size limit")
        # Check final location before the parser sees any markup.
        tool = [
            "eval",
            '"$1"',
            "--html",
            '"$(cat)"',
            "--block-private-networks",
            "--delay-ms",
            "300",
            "--script",
            "'[location.href,document.documentElement.outerHTML]'",
        ]
        data = page.encode()
        if len(data) > 120_000:
            # A single Linux argv string is bounded. Use Blood's stdin evaluator
            # on a blank, networkless document at the original HTTPS base.
            tool = [
                "eval",
                '"$1"',
                "--html",
                "'<html></html>'",
                "--block-private-networks",
                "--script",
                "@-",
            ]
            encoded = json.dumps(page, ensure_ascii=False)
            if len(encoded.encode()) > 1_040_000:
                payload = base64.b64encode(gzip.compress(data, compresslevel=3)).decode(
                    "ascii"
                )
                encoded = (
                    "await new Response(new Blob([Uint8Array.from(atob('"
                    + payload
                    + "'),c=>c.charCodeAt(0))]).stream().pipeThrough(new DecompressionStream('gzip'))).text()"
                )
            data = (
                "(async()=>{const markup="
                + encoded
                + ";document.open();document.write(markup);"
                "document.close();await new Promise(r=>setTimeout(r,300));return [location.href,document.documentElement.outerHTML]})()"
            ).encode()
            if len(data) > 1024**2:
                raise OverflowError("Blood stdin limit")
        command = " ".join(tool) + ' | head -c "$2"'
        wire_limit = limit * 2 + 2048
    else:
        wire_limit = limit
    if config.mode == "emulated":
        if not config.runtime:
            raise RuntimeError("No emulated runtime")
        root = config.runtime.resolve(strict=True)
        args = sandbox(timeout)
        for filename in ("qemu-x86_64", "blood-browser"):
            binary = root / filename
            if not binary.is_file() or binary.is_symlink():
                raise RuntimeError("Untrusted binary")
            args.extend(["--ro-bind", str(binary), "/app/" + filename])
        args.extend(
            [
                "--chdir",
                "/app",
                "--setenv",
                "HOME",
                "/tmp",
                "--setenv",
                "PATH",
                "/usr/bin",
                "/usr/bin/bash",
                "-o",
                "pipefail",
                "-c",
                "/app/qemu-x86_64 -cpu max /app/blood-browser " + command,
                "excerpt",
                url,
                str(wire_limit + 1),
            ]
        )
        # Only the host-side systemd client needs the user bus. bwrap clears its environment.
        env = {
            "PATH": os.defpath,
            **{
                k: os.environ[k]
                for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
                if k in os.environ
            },
        }
    elif config.mode == "docker":
        name = "excerpt-" + uuid4().hex
        args = [
            "docker",
            "run",
            "-i",
            "--rm",
            "--pull=never",
            "--name",
            name,
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "--memory=512m",
            "--cpus=1",
            "--pids-limit=96",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--no-healthcheck",
            "--user=65534:65534",
            "--entrypoint=/bin/bash",
            config.image,
            "-o",
            "pipefail",
            "-c",
            "blood-browser " + command,
            "excerpt",
            url,
            str(wire_limit + 1),
        ]
    elif config.cdp_sidecar:
        name = "excerpt-cdp-" + uuid4().hex
        args = [
            "docker",
            "run",
            "-i",
            "--rm",
            "--pull=never",
            "--name",
            name,
            "--network",
            "container:excerpt-blood",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--memory=256m",
            "--cpus=1",
            "--pids-limit=48",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=32m",
            "excerpt-cdp:local",
        ]
        data = json.dumps([url, page, "cdp", limit]).encode()
    else:
        node = shutil.which("node")
        if not node or not config.runtime:
            raise RuntimeError("CDP client unavailable")
        env["NODE_PATH"] = str(config.runtime.resolve(strict=True) / "node_modules")
        args = [node, str(Path(__file__).with_name("replay.cjs").resolve())]
        data = json.dumps([url, page, "cdp", limit]).encode()
    try:
        proc = subprocess.run(
            args,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        if name:
            try:
                cleanup = subprocess.run(
                    ["docker", "rm", "-f", name],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                    check=False,
                )
                if cleanup.returncode:
                    raise Denied("cleanup_failed")
            except (OSError, subprocess.TimeoutExpired):
                raise Denied("cleanup_failed") from None
        raise
    if len(proc.stdout) > wire_limit:
        raise Denied("size limit")
    if proc.returncode or not proc.stdout:
        raise RuntimeError("Renderer unavailable")
    if literal:
        result = json.loads(proc.stdout)
        if (
            not isinstance(result, list)
            or len(result) != 2
            or result[0] != url
            or not isinstance(result[1], str)
        ):
            raise Denied("blocked")
        if len(result[1].encode()) > limit:
            raise Denied("size limit")
        return result[1]
    return proc.stdout.decode()


def attempt(config, page, url, company, stats):
    deadline = time.monotonic() + config.timeout_seconds
    fallback = config.fallback
    if fallback == "rotate":
        fallback = ("playwright", "puppeteer", "selenium")[
            int(sha256(url.encode()).hexdigest(), 16) % 3
        ]
    engines = ["blood"]
    if config.runtime and fallback != "none":
        engines.append(fallback)
    for i, engine in enumerate(engines):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise Denied("render_timeout")
        timeout = remaining / (len(engines) - i)
        stats[engine + "_attempts"] = 1
        try:
            if engine == "blood":
                output = blood(config, page, url, timeout)
            else:
                output = replay(
                    page,
                    url,
                    config.runtime,
                    engine=engine,
                    timeout=timeout,
                    limit=config.max_html_bytes,
                )
            guard(output, config.max_html_bytes)
            diff = compare_pages(page, output, url, company, engine)
        except subprocess.TimeoutExpired:
            stats[engine + "_timeouts"] = 1
            if i + 1 == len(engines):
                raise Denied("render_timeout") from None
            continue
        except (OSError, RuntimeError, ValueError, OverflowError, etree.Error):
            stats[engine + "_failures"] = 1
            if i + 1 == len(engines):
                raise Denied("render_failed") from None
            continue
        if time.monotonic() > deadline:
            stats[engine + "_timeouts"] = 1
            raise Denied("render_timeout")
        stats[engine + "_labels"] = diff[engine + "_only"]
        stats[engine + "_links"] = diff[engine + "_only_links"]
        if stats[engine + "_labels"]:
            return output
    raise Denied("render_empty")


def enhance(config, page, url, org, backlog):
    """Only called for zero static labels, after the exact URL passed PublicSite.read."""
    if not shell(page, url, org["name"]):
        return None
    key = sha256(url.encode()).hexdigest()
    now = backlog.now
    stats = {"static_labels": 0, "static_links": 0}
    with backlog.store.transaction() as db:
        lock(db, "render:" + key)
        db.execute(
            delete(RenderObservation).where(RenderObservation.observed <= now - DAY)
        )
        if db.get(RenderObservation, key):
            raise Denied("render_cached")
        db.add(
            RenderObservation(
                key=key,
                source=backlog.source.id,
                observed=now,
                summary='{"status":"pending"}',
            )
        )
    started = time.monotonic()
    status = "render_failed"
    try:
        output = attempt(config, page, url, org["name"], stats)
        status = "rendered"
        return output, stats
    except Denied as exc:
        status = str(exc)
        raise
    finally:
        stats["render_ms"] = int((time.monotonic() - started) * 1000)
        with backlog.store.transaction() as db:
            row = db.get(RenderObservation, key)
            if row and row.observed == now:
                row.summary = json.dumps({"status": status, **stats})
