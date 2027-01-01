"""Review directory domains in a permitted local PDF. Never follow its links."""

import re
import subprocess
from tempfile import TemporaryFile
from urllib.parse import urlsplit

from .companies import DOMAIN

LIMIT = 8 * 1024**2


def extract(raw, command):
    # Both poppler tools get stdin only. No user files, credentials or network.
    args = [
        "prlimit",
        "--as=536870912",
        "--cpu=6",
        "--fsize=" + str(LIMIT),
        "--",
        "bwrap",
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
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--chdir",
        "/tmp",
        *command,
    ]
    with TemporaryFile() as output:
        try:
            result = subprocess.run(
                args,
                input=raw,
                stdout=output,
                stderr=subprocess.DEVNULL,
                timeout=9,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError("Isolated PDF reader unavailable or timed out") from exc
        if result.returncode or output.tell() >= LIMIT:
            raise ValueError("Failed or oversized PDF extraction")
        output.seek(0)
        return output.read().decode("utf8", "replace")


def domains(path):
    if not path.is_file() or path.stat().st_size > LIMIT:
        raise ValueError("Provide a local PDF up to 8 MiB")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if not raw.startswith(b"%PDF-") or len(raw) > LIMIT:
        raise ValueError("Invalid or oversized PDF")
    hosts = set()
    for command in (
        ["/usr/bin/pdfinfo", "-url", "-"],
        ["/usr/bin/pdftotext", "-enc", "UTF-8", "-", "-"],
    ):
        for value in re.findall(r'https://[^\s<>"]+', extract(raw, command)):
            try:
                parts = urlsplit(value.rstrip(".,);"))
            except ValueError:
                continue
            domain = parts.netloc.lower().removeprefix("www.")
            if (
                len(domain) <= 253
                and DOMAIN.fullmatch(domain)
                and not domain.endswith((".internal", ".onion", ".localhost", ".local"))
            ):
                hosts.add(domain)
                if len(hosts) > 500:
                    raise ValueError("Too many PDF domains for one review")
    return sorted(hosts)
