"""Opt-in canonical navigation for directory qualification only."""

import re
import time
from urllib.parse import urljoin, urlsplit

from . import sources
from .sources import Denied, Redirect


def destination(base, raw, allowed):
    """Allow a small URL subset shared by navigation links and redirect targets."""
    if (
        not raw
        or not raw.isascii()
        or len(raw) > 512
        or re.search(r"[\x00-\x20\x7f\\%?#@]", raw)
        or raw.startswith("///")
        or re.search(r"(?:^|/)\.{1,2}(?:/|$)", raw)
    ):
        raise Denied("unsafe destination")
    try:
        url = urlsplit(urljoin(base, raw))
        if (
            url.scheme != "https"
            or url.netloc.lower() not in allowed
            or not re.fullmatch(r"/[a-zA-Z0-9_./-]{0,240}", url.path or "/")
            or "//" in url.path
        ):
            raise Denied("unsafe destination")
    except ValueError as exc:
        raise Denied("unsafe destination") from exc
    return "https://" + url.netloc.lower() + (url.path or "/")


class Navigator:
    def __init__(self, domain, site_factory):
        self.allowed = {domain, "www." + domain}
        self.site_factory = site_factory
        self.sites = {}
        self.pins = {}
        self.policies = {}
        self.visited = set()
        self.hops = 0
        self.policy_hops = 0

    def policy(self, host):
        """Allow one canonical /robots.txt alias and apply its rules to the requesting host."""
        if host in self.policies:
            return self.policies[host]
        try:
            body = sources.get(host, "/robots.txt", self.pins[host])
        except Redirect as change:
            url = destination(
                "https://" + host + "/robots.txt", change.location, self.allowed
            )
            dest = urlsplit(url)
            if dest.path != "/robots.txt" or dest.netloc == host or self.policy_hops:
                raise Denied("robots redirect")
            self.policy_hops += 1
            if dest.netloc not in self.policies:
                if dest.netloc not in self.pins:
                    self.pins[dest.netloc] = sources.resolve(dest.netloc)
                time.sleep(2)
                self.policies[dest.netloc] = sources.get(
                    dest.netloc, "/robots.txt", self.pins[dest.netloc]
                )
            body = self.policies[dest.netloc]
        self.policies[host] = body
        return body

    def read(self, address):
        url = destination(address, address, self.allowed)
        while True:
            if url in self.visited:
                raise Denied("redirect loop")
            self.visited.add(url)
            host = urlsplit(url).netloc
            if host not in self.sites:
                self.sites[host] = self.site_factory(
                    url, policy_reader=self.policy, pins=self.pins
                )
            try:
                return self.sites[host].read(url), url
            except Redirect as change:
                if self.hops >= 2:
                    raise Denied("redirect limit")
                url = destination(url, change.location, self.allowed)
                self.hops += 1
