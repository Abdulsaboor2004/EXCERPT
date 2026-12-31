"""Source adapters yield (restart position, normalized row). Transport never follows redirects automatically."""

import hashlib
import json
import re
import socket
import ssl
import time
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from html.parser import HTMLParser
from http.client import HTTPSConnection
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

from protego import Protego

from .discovery import Discovery
from .wikidata import WikidataRoles

MAX_PAGE = 2_000_000
AGENT = "ExcerptBot"

# Conservative anti-bot interstitial markers. These stop collection; they never
# attempt to solve or bypass a publisher's challenge.
CHALLENGE = re.compile(
    r"captcha|just a moment\.\.\.|checking your browser|"
    r"verify you are human|are you a robot|attention required!\s*\|\s*cloudflare",
    re.IGNORECASE,
)


def challenged(page):
    return bool(CHALLENGE.search(page))


class Denied(Exception):
    pass


class Redirect(Denied):
    """A transport-level redirect. Only the qualification navigator can follow it."""

    def __init__(self, status, location):
        super().__init__(f"HTTP {status}")
        self.location = location


def dns_error(exc):
    """Report the resolver outcome without storing a name, address or message."""
    if exc.errno == socket.EAI_AGAIN:
        return "temporary"
    if exc.errno in {
        socket.EAI_NONAME,
        getattr(socket, "EAI_NODATA", socket.EAI_NONAME),
    }:
        return "no_address"
    return "other"


def resolve(host):
    try:
        answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        if exc.errno != socket.EAI_AGAIN:
            raise
        time.sleep(1)
        answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addresses = [ip_address(a[4][0]) for a in answers]
    if not addresses or any(
        not ip.is_global or ip.is_multicast or ip.is_unspecified or ip.is_reserved
        for ip in addresses
    ):
        raise Denied("nonpublic address")
    return str(addresses[0])


class JsonLines:
    def __init__(self, source):
        self.path = Path(source.path)
        info = self.path.stat()
        self.fingerprint = f"{info.st_size}:{info.st_mtime_ns}"

    def rows(self, start):
        with self.path.open("rb") as file:
            file.seek(start)
            while line := file.readline(65537):
                if len(line) > 65536:
                    while line and not line.endswith(b"\n"):
                        line = file.readline(65537)
                    yield file.tell(), None
                    continue
                try:
                    row = json.loads(line)
                except (ValueError, UnicodeError, RecursionError):
                    row = None
                yield file.tell(), row


class StructuredData(HTMLParser):
    def __init__(self):
        super().__init__()
        self.collect = False
        self.objects = []

    def handle_starttag(self, tag, attrs):
        self.collect = (
            tag == "script" and dict(attrs).get("type") == "application/ld+json"
        )

    def handle_endtag(self, tag):
        if tag == "script":
            self.collect = False

    def handle_data(self, data):
        if self.collect:
            try:
                objects = json.loads(data)
            except ValueError:
                return
            if isinstance(objects, dict):
                objects = objects.get("@graph", [objects])
            if isinstance(objects, list):
                self.objects.extend(x for x in objects if isinstance(x, dict))


_traffic = ContextVar("excerpt_traffic", default=None)


@contextmanager
def count_requests():
    """Count attempted HTTPS GETs, including robots, failures and redirects."""
    counts = Counter()
    token = _traffic.set(counts)
    try:
        yield counts
    finally:
        _traffic.reset(token)


def current_requests():
    counts = _traffic.get()
    return None if counts is None else counts["requests"]


def get(host, path, ip):
    # Use the validated peer address while keeping TLS certificate checks for the original hostname.
    connection = HTTPSConnection(host, timeout=10, context=ssl.create_default_context())
    connection._create_connection = lambda address, timeout, *args: (
        socket.create_connection((ip, 443), timeout)
    )
    try:
        counts = _traffic.get()
        if counts is not None:
            counts["requests"] += 1
        connection.request(
            "GET", path, headers={"User-Agent": AGENT, "Accept-Encoding": "identity"}
        )
        response = connection.getresponse()
        if response.status in {301, 302, 303, 307, 308}:
            locations = response.headers.get_all("Location", [])
            if len(locations) == 1:
                raise Redirect(response.status, locations[0])
        if (
            response.status != 200
            or response.headers.get("Content-Encoding", "identity") != "identity"
        ):
            raise Denied(f"HTTP {response.status}")
        data = response.read(MAX_PAGE + 1)
        if len(data) > MAX_PAGE:
            raise Denied("size limit")
        return data.decode("utf-8")
    finally:
        connection.close()


class PublicSite:
    """One DNS pin, robots policy and pacing interval per employer run."""

    def __init__(self, url, *, policy_reader=None, pins=None):
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.port not in (None, 443)
            or parts.username is not None
            or parts.password is not None
            or parts.fragment
            or parts.query
        ):
            raise Denied("invalid URL")
        self.origin = parts.netloc
        self.host = parts.hostname
        pins = {} if pins is None else pins
        if self.host not in pins:
            pins[self.host] = resolve(self.host)
        self.ip = pins[self.host]
        body = (
            policy_reader(self.host)
            if policy_reader
            else get(self.host, "/robots.txt", self.ip)
        )
        if len(body) > 512000 or "<html" in body.lower() or "<!doctype" in body.lower():
            raise Denied("invalid robots")
        self.robots = Protego.parse(body.lstrip("\ufeff"))
        rate = self.robots.request_rate(AGENT)
        if rate and (
            rate.start_time is not None
            or rate.end_time is not None
            or rate.requests <= 0
        ):
            raise Denied("robots")
        self.delay = max(
            2,
            self.robots.crawl_delay(AGENT) or 0,
            rate.seconds / max(rate.requests, 1) if rate else 0,
        )

    def read(self, address):
        dest = urlsplit(address)
        if (
            dest.scheme != "https"
            or dest.netloc != self.origin
            or dest.query
            or dest.fragment
            or not dest.path.startswith("/")
            or dest.path.startswith("//")
        ):
            raise Denied("invalid link")
        if not self.robots.can_fetch(address, AGENT) or self.delay > 30:
            raise Denied("robots")
        time.sleep(self.delay)
        page = get(self.host, dest.path, self.ip)
        if challenged(page):
            raise Denied("challenge")
        return page


def fetch(url, follow=None):
    site = PublicSite(url)
    page = site.read(url if urlsplit(url).path else url + "/")
    if follow:
        link = follow(page)
        if not link:
            raise Denied("no_team_link")
        return site.read(link)
    return page


class StaffPage:
    """Only publisher-provided stable IDs, explicit employer mapping, and dated roles."""

    def __init__(self, source):
        self.org = source.organization
        page = (
            fetch(source.path)
            if source.driver == "https"
            else Path(source.path).read_text(encoding="utf8")
        )
        self.fingerprint = hashlib.sha256(page.encode()).hexdigest()
        if source.driver == "html" and not self.org.get("observed"):
            raise ValueError("missing snapshot date")
        self.parser = StructuredData()
        self.parser.feed(page)
        self.url = source.path if source.driver == "https" else self.org["url"]

    def rows(self, start):
        for pos, obj in enumerate(self.parser.objects, 1):
            if pos <= start or obj.get("@type") != "Person":
                continue
            job = obj.get("worksFor")
            if not isinstance(job, dict) or job.get("@type") != "EmployeeRole":
                yield pos, None
                continue
            employer = job.get("worksFor")
            if (
                not isinstance(employer, dict)
                or employer.get("name") != self.org["name"]
            ):
                yield pos, None
                continue
            yield (
                pos,
                {
                    "kind": "profile",
                    "url": self.url,
                    "observed": self.org.get("observed")
                    or datetime.now(UTC).isoformat(),
                    "person": obj.get("identifier"),
                    "name": obj.get("name"),
                    "company": self.org["id"],
                    "company_name": self.org["name"],
                    "domain": self.org["domain"],
                    "sector": self.org["sector"],
                    "country": self.org["country"],
                    "title": job.get("roleName"),
                    "started": job.get("startDate"),
                    "ended": job.get("endDate"),
                    "email": obj.get("email"),
                    "phone": obj.get("telephone"),
                },
            )


DRIVERS = {
    "discovery": Discovery,
    "wikidata": WikidataRoles,
    "jsonl": JsonLines,
    "html": StaffPage,
    "https": StaffPage,
}
