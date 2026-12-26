"""Project organization fields from one bounded Overture Places GeoParquet slice."""

import json
import math
import re
from datetime import UTC, datetime
from urllib.request import Request, build_opener

import duckdb
from fsspec.spec import AbstractBufferedFile, AbstractFileSystem

from .directory import Listing
from .discovery import AGENT, NoRedirect

CATALOG = "https://stac.overturemaps.org"
BUCKET = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/release"
MAX_BYTES = 64 * 1024**2
MAX_CALLS = 80
LICENSES = {
    key: "CDLA-Permissive-2.0"
    for key in (
        "Overture",
        "Birdeye",
        "BrightQuery",
        "DAC",
        "Krick",
        "Microsoft",
        "OpenTravel",
        "PinMeTo",
        "RenderSEO",
        "Uberall",
        "meta",
    )
}
LICENSES.update(AllThePlaces="CC0-1.0", Foursquare="Apache-2.0")
SECTORS = {
    "corporate_or_business_office": "company",
    "information_technology_company": "it",
    "software_development": "software",
    "engineering_service": "engineer",
    "it_consultant": "consulting",
    "business_consulting": "consulting",
    "b2b_business_management_service": "management_consultancy",
    "advertising_agency": "advertising_agency",
    "marketing_agency": "advertising_agency",
    "internet_service_provider": "telecommunication",
}


def listing(record, release):
    key, name, category, sites, country, status, confidence, sources, lon, lat = record
    if (
        status != "open"
        or not confidence
        or not 0.7 <= confidence <= 1
        or category not in SECTORS
        or not sources
    ):
        return None
    credits = set()
    for entry in sources:
        if (
            not entry
            or entry["dataset"] not in LICENSES
            or LICENSES[entry["dataset"]] != entry["license"]
        ):
            return None
        credits.add(entry["dataset"] + " " + entry["license"])
    if not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", key):
        raise ValueError("Invalid place identifier")
    return Listing(
        f"{CATALOG}/{release}/places/place/collection.json#{key}",
        name,
        SECTORS[category],
        sites,
        country,
        float(lon),
        float(lat),
        tuple(sorted(credits)),
    )


class Budget:
    """One metadata call and all ranges share a ceiling. Stop permanently on error."""

    def __init__(self, usage):
        self.usage = usage
        usage.update(requests=0, download_bytes=0)
        self.opener = build_opener(NoRedirect())
        self.stopped = False

    def read(self, url, limit, span=None):
        if (
            self.stopped
            or self.usage["requests"] >= MAX_CALLS
            or self.usage["download_bytes"] + limit + 1 > MAX_BYTES
        ):
            self.stopped = True
            raise ValueError("Stopped or over budget")
        self.stopped = True
        headers = {"User-Agent": AGENT, "Accept-Encoding": "identity"}
        if span:
            headers["Range"] = "bytes=" + span.split("/")[0]
        request = Request(url, headers=headers)
        self.usage["requests"] += 1
        with self.opener.open(request, timeout=30) as response:
            if response.status != (206 if span else 200) or (
                span and response.headers.get("Content-Range") != "bytes " + span
            ):
                raise ValueError("Unexpected response or range")
            data = response.read(limit + 1)
            if len(data) > limit or (span and len(data) != limit):
                raise ValueError("Invalid response size")
        self.usage["download_bytes"] += len(data)
        self.stopped = False
        return data


class RangeReader(AbstractBufferedFile):
    def _fetch_range(self, start, end):
        end = min(end, self.size)
        if start < 0:
            raise ValueError("Invalid range")
        if end <= start:
            return b""
        return self.fs.budget.read(
            self.fs.url, end - start, f"{start}-{end - 1}/{self.size}"
        )


class Shard(AbstractFileSystem):
    # This virtual filesystem exposes exactly one validated public object.
    protocol = "excerptplaces"
    cachable = False

    def __init__(self, release, item, bounds, budget):
        super().__init__()
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.[0-9]+", release):
            raise ValueError("Invalid Overture release")
        if not re.fullmatch(r"[0-9]{5}", item):
            raise ValueError("Expected five-digit STAC item")
        self.date = datetime.strptime(release[:10], "%Y-%m-%d").replace(tzinfo=UTC)
        self.budget = budget
        url = f"{CATALOG}/{release}/places/place/{item}/{item}.json"
        entry = json.loads(budget.read(url, 128 * 1024))
        asset = entry["assets"]["aws"]
        self.url = asset["href"]
        self.size_bytes = asset["file:size"]
        prefix = f"{BUCKET}/{release}/theme=places/type=place/part-{item}-"
        if (
            entry["id"] != item
            or entry["collection"] != "place"
            or not re.fullmatch(
                re.escape(prefix) + r"[0-9a-f-]{36}-c[0-9]+\.zstd\.parquet", self.url
            )
            or type(self.size_bytes) is not int
            or not 0 < self.size_bytes < 2**40
        ):
            raise ValueError("Unexpected Places shard")
        w, s, e, n = entry["bbox"]
        if not (w <= bounds[0] < bounds[2] <= e and s <= bounds[1] < bounds[3] <= n):
            raise ValueError("Bounds outside shard extent")

    def modified(self, path):
        return self.date

    def info(self, path, **kwargs):
        return {"size": self.size_bytes, "type": "file", "name": path}

    def _open(self, path, mode="rb", **kwargs):
        if mode != "rb":
            raise ValueError("Read only")
        return RangeReader(
            self,
            path,
            mode,
            size=self.size_bytes,
            block_size=262144,
            cache_type="bytes",
        )


QUERY = """
SELECT id,names.primary,taxonomy.primary,websites,addresses[1].country,operating_status,confidence,
       list_transform(sources,x->struct_pack(dataset:=x.dataset,license:=x.license)),
       bbox.xmin,bbox.ymin FROM read_parquet(?,hive_partitioning=false)
WHERE bbox.xmin BETWEEN ? AND ? AND bbox.ymin BETWEEN ? AND ?
LIMIT 250001
"""


def places(path, item, release, bounds, usage):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.[0-9]+", release):
        raise ValueError("Invalid Overture release")
    w, s, e, n = bounds
    if not all(map(math.isfinite, bounds)) or not (
        0 < e - w <= 0.25 and 0 < n - s <= 0.25
    ):
        raise ValueError("Use a slice up to 0.25 degrees per side")
    with duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "384MB",
            "max_temp_directory_size": "0B",
            "autoinstall_known_extensions": False,
            "autoload_known_extensions": False,
        }
    ) as db:
        if path:
            path = path.resolve(strict=True)
            if (
                not path.is_file()
                or path.suffix != ".parquet"
                or any(c in str(path) for c in "*?[]")
            ):
                raise ValueError("Expected one local Parquet file")
            filename = str(path)
        else:
            db.register_filesystem(Shard(release, item, bounds, Budget(usage)))
            filename = "excerptplaces://places.parquet"
        result = db.execute(QUERY, [filename, w, e, s, n])
        count = 0
        while batch := result.fetchmany(512):
            count += len(batch)
            if count > 250000:
                raise ValueError("Too many places, reduce bounds")
            for row in batch:
                yield listing(row, release)
