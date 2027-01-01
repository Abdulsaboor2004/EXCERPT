"""The public ingestion contract. Source authority is set by the operator, never by a row."""

import re
import tomllib
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Literal

import phonenumbers as phones
from email_validator import EmailNotValidError, validate_email
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    TypeAdapter,
    model_validator,
)

Key = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.:-]{1,120}$")]
Country = Annotated[str, Field(pattern=r"^[A-Z]{2}$")]
Text = Annotated[str, Field(min_length=1, max_length=256, pattern=r"^[^\x00-\x1f]+$")]
EUROPE = {
    "AL",
    "AD",
    "AM",
    "AT",
    "AZ",
    "BY",
    "BE",
    "BA",
    "BG",
    "HR",
    "CY",
    "CZ",
    "DK",
    "EE",
    "FI",
    "FR",
    "GE",
    "DE",
    "GR",
    "HU",
    "IS",
    "IE",
    "IT",
    "KZ",
    "XK",
    "LV",
    "LI",
    "LT",
    "LU",
    "MT",
    "MD",
    "MC",
    "ME",
    "NL",
    "MK",
    "NO",
    "PL",
    "PT",
    "RO",
    "RU",
    "SM",
    "RS",
    "SK",
    "SI",
    "ES",
    "SE",
    "CH",
    "TR",
    "UA",
    "GB",
    "VA",
}
PRIMARY = EUROPE | {"US", "CA", "AE", "AU", "NZ"}
PUBLIC = {
    "hiring",
    "funding",
    "expansion",
    "layoffs",
    "launch",
    "technology",
    "leadership",
    "partnership",
    "acquisition",
    "rebrand",
    "procurement",
    "news",
    "promotion",
    "publication",
    "conference",
    "appointment",
}
PRIVATE = {
    "visit",
    "click",
    "reply",
    "demo",
    "webinar",
    "form",
    "meeting",
    "email_open",
    "crm_activity",
}


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, allow_inf_nan=False
    )


class Observation(Strict):
    url: HttpUrl
    observed: AwareDatetime
    company: Key

    @model_validator(mode="after")
    def check(self):
        if (
            self.observed > datetime.now(UTC)
            or self.observed.year < 1970
            or self.url.username
            or self.url.password
        ):
            raise ValueError("invalid source or observation time")
        return self


class Profile(Observation):
    kind: Literal["profile"]
    person: Key
    name: Text
    company_name: Text
    domain: Text
    sector: Literal["business", "government", "nonprofit", "education"]
    country: Country
    title: Text
    started: date | None = None
    ended: date | None = None
    location: Text | None = None
    seniority: Text | None = None
    industry: Text | None = None
    email: Text | None = None
    phone: Text | None = None

    @model_validator(mode="after")
    def valid_role(self):
        if (self.started and self.started > self.observed.date()) or (
            self.ended
            and not (self.started or date.min) <= self.ended <= self.observed.date()
        ):
            raise ValueError("invalid employment dates")
        self.domain = self.domain.encode("idna").decode().lower().rstrip(".")
        if not re.fullmatch(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", self.domain
        ):
            raise ValueError("invalid domain")
        return self


class Event(Observation):
    kind: Literal["event"]
    event_id: Key
    signal: Key
    person: Key | None = None


class Enrichment(Observation):
    kind: Literal["enrichment"]
    person: Key
    email: Text | None = None
    phone: Text | None = None


class Verification(Observation):
    kind: Literal["verification"]
    person: Key
    channel: Literal["email", "phone"]
    value: Text
    result: Literal["verified", "bounced"]


parse = TypeAdapter(
    Annotated[Profile | Event | Enrichment | Verification, Field(discriminator="kind")]
).validate_python


def normalize(kind, value, country):
    if not value:
        return None
    try:
        if kind == "email":
            return validate_email(value, check_deliverability=False).normalized
        if not re.fullmatch(r"[+0-9 ().-]+", value):
            return None
        n = phones.parse(value, country)
        if phones.is_valid_number(n):
            return phones.format_number(n, phones.PhoneNumberFormat.E164)
    except (EmailNotValidError, phones.NumberParseException):
        pass
    return None


TrialLabel = Annotated[str, Field(pattern=r"^[a-z0-9_-]{1,48}$")]


class TrialConfig(Strict):
    campaign: TrialLabel
    source: TrialLabel
    region: TrialLabel
    sector: TrialLabel


class Source(Strict):
    trial: TrialConfig | None = None
    id: Key
    driver: Key
    path: str
    permission: Text
    authority: int = Field(ge=1, le=100)
    estimated_api_usd: float = Field(default=0, ge=0)
    every_seconds: int = Field(default=86400, ge=60)
    scope: Literal["profiles", "signals", "intent", "enrichment", "verification"]
    # operator-reviewed organization mapping for a publisher's own staff page
    organization: dict = Field(default_factory=dict)


class Renderer(Strict):
    enabled: bool = False
    mode: Literal["docker", "cdp", "emulated"] = "docker"
    cdp_sidecar: bool = False
    image: str = Field(
        default="ghcr.io/context-dot-dev/blood-browser",
        pattern=r"^ghcr\.io/context-dot-dev/blood-browser(?::[a-zA-Z0-9_.-]+|@sha256:[0-9a-f]{64})?$",
    )
    timeout_seconds: int = Field(default=15, ge=1, le=30)
    max_html_bytes: int = Field(default=2_000_000, ge=1, le=2_000_000)
    runtime: Path | None = None
    fallback: Literal["playwright", "puppeteer", "selenium", "rotate", "none"] = (
        "playwright"
    )


class Settings(Strict):
    renderer: Renderer = Field(default_factory=Renderer)
    sources: list[Source] = Field(min_length=1)
    power: Literal["low", "balanced", "high"] = "low"
    adaptive_staff: bool = False
    intent_connected: bool = False
    countries: set[Country] = Field(default_factory=lambda: PRIMARY.copy())
    incidental_companies: set[Key] = Field(default_factory=set)
    weights: dict[Key, Annotated[float, Field(ge=0, le=100)]] = Field(
        default_factory=dict
    )
    verification_days: int = Field(default=90, ge=1, le=365)
    half_life_days: float = Field(default=14, gt=0, le=365)

    @model_validator(mode="after")
    def check(self):
        if len({s.id for s in self.sources}) != len(self.sources):
            raise ValueError("duplicate source id")
        from urllib.parse import urlsplit

        hosts = [
            urlsplit(s.path).hostname
            for s in self.sources
            if s.driver in ("https", "staff")
        ]
        for s in self.sources:
            if s.trial:
                if s.driver != "staff":
                    raise ValueError("Trials require a reviewed staff source")
                from .leadership import target

                target(s.path, s.organization.get("domain", ""))
            if s.driver == "staff":
                org = s.organization
                if (
                    s.scope != "profiles"
                    or s.every_seconds < 86400
                    or org.get("country") not in self.countries
                ):
                    raise ValueError(
                        "Staff requires daily or slower profile refresh in a configured market"
                    )
                for k in ("name", "domain", "id"):
                    TypeAdapter(Key if k == "id" else Text).validate_python(org.get(k))
        if len(hosts) != len(set(hosts)):
            raise ValueError("only one scheduled staff page per host")
        if not self.intent_connected and any(s.scope == "intent" for s in self.sources):
            raise ValueError("intent requires an authorized CRM connection")
        if self.weights.keys() - (PUBLIC | PRIVATE | {"job_change", "role", "profile"}):
            raise ValueError("unknown score factor")
        return self

    @classmethod
    def read(cls, path):
        file = Path(path).resolve()
        settings = cls.model_validate(tomllib.loads(file.read_text(encoding="utf8")))
        if settings.renderer.runtime:
            settings.renderer.runtime = (
                file.parent / settings.renderer.runtime
            ).resolve()
        for source in settings.sources:
            if source.driver in ("jsonl", "html", "wikidata", "discovery"):
                source.path = str((file.parent / source.path).resolve())
            if source.driver == "discovery":
                if source.scope != "profiles":
                    raise ValueError("Discovery sources require profiles scope")
                source.organization["markets"] = sorted(settings.countries)
        return settings
