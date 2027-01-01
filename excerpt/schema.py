"""One database per installation/customer. All event times use UTC epoch seconds."""

from contextlib import contextmanager

from sqlalchemy import ForeignKey, Index, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session
from sqlalchemy.orm import Mapped as M
from sqlalchemy.orm import mapped_column as field


class Base(DeclarativeBase):
    pass


class Company(Base):
    __tablename__ = "companies"
    id: M[str] = field(primary_key=True)
    name: M[str]
    domain: M[str] = field(index=True)
    industry: M[str | None]
    updated: M[int]


class Branch(Base):
    __tablename__ = "company_countries"
    company: M[str] = field(ForeignKey("companies.id"), primary_key=True)
    country: M[str] = field(primary_key=True)


class Person(Base):
    __tablename__ = "people"
    id: M[str] = field(primary_key=True)
    name: M[str]
    location: M[str | None]
    updated: M[int]


class Employment(Base):
    __tablename__ = "employments"
    id: M[str] = field(primary_key=True)
    person: M[str] = field(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    company: M[str] = field(ForeignKey("companies.id"), index=True)
    country: M[str]
    title: M[str]
    seniority: M[str | None]
    started: M[str]
    ended: M[str | None]
    observed: M[int]
    authority: M[int]


class Contact(Base):
    __tablename__ = "contact_points"
    employment: M[str] = field(
        ForeignKey("employments.id", ondelete="CASCADE"), primary_key=True
    )
    kind: M[str] = field(primary_key=True)
    value: M[str] = field(index=True)
    status: M[str]
    observed: M[int]
    authority: M[int]
    verified_at: M[int | None]


class Evidence(Base):
    """A single compact citation per accepted field, with shared source metadata."""

    __tablename__ = "evidence"
    person: M[str] = field(
        ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    attribute: M[str] = field(primary_key=True)
    url: M[str]
    source: M[str]
    observed: M[int]
    authority: M[int]


class Signal(Base):
    __tablename__ = "signals"
    id: M[str] = field(primary_key=True)
    company: M[str] = field(ForeignKey("companies.id"))
    person: M[str | None] = field(ForeignKey("people.id", ondelete="CASCADE"))
    kind: M[str]
    occurred: M[int]
    url: M[str]
    source: M[str]
    __table_args__ = (
        Index("signal_org_time", "company", "occurred"),
        Index("signal_person_time", "person", "occurred"),
    )


class Block(Base):
    __tablename__ = "suppression"
    digest: M[str] = field(primary_key=True)
    added: M[int]


class Need(Base):
    __tablename__ = "enrichment_queue"
    person: M[str] = field(
        ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    missing: M[str]
    due: M[int] = field(index=True)
    attempts: M[int] = field(default=0)


class Job(Base):
    __tablename__ = "source_jobs"
    id: M[str] = field(primary_key=True)
    due: M[int] = field(index=True)
    token: M[str | None]
    failures: M[int] = field(default=0)
    last_error: M[str | None]
    last_ok: M[int | None]
    progress: M[int] = field(default=0)
    fingerprint: M[str | None]
    accepted: M[int] = field(default=0)
    rejected: M[int] = field(default=0)


class Store:
    def __init__(self, url):
        if url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+psycopg://", 1)
        self.engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
        self.local = self.engine.dialect.name == "sqlite"
        if self.local:

            @event.listens_for(self.engine, "connect")
            def configure(db, _):
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA busy_timeout=15000")
                db.execute("PRAGMA journal_mode=WAL")
        elif self.engine.dialect.name != "postgresql":
            raise ValueError("Choose SQLite or PostgreSQL")
        Base.metadata.create_all(self.engine)

    @contextmanager
    def transaction(self, write=True):
        with Session(self.engine, expire_on_commit=False) as db, db.begin():
            if self.local and write:
                db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            yield db


class RenderObservation(Base):
    """Most recent render attempt per employer URL. No markup or names."""

    __tablename__ = "render_observations"
    key: M[str] = field(primary_key=True)
    source: M[str] = field(index=True)
    observed: M[int] = field(index=True)
    summary: M[str]


class StaffProof(Base):
    __tablename__ = "staff_proofs"
    source: M[str] = field(primary_key=True)
    person: M[str] = field(
        ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    company: M[str]
    title: M[str]
    observed: M[int]
    roster: M[str]
    bio: M[str]


class CompanyChannel(Base):
    __tablename__ = "company_channels"
    source: M[str] = field(primary_key=True)
    kind: M[str] = field(primary_key=True)
    value: M[str] = field(primary_key=True)
    company: M[str]
    country: M[str]
    url: M[str]
    observed: M[int]


class SourcePerson(Base):
    """One membership per source, irrespective of refresh count."""

    __tablename__ = "source_people"
    source: M[str] = field(primary_key=True)
    person: M[str] = field(
        ForeignKey("people.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class SourceRun(Base):
    __tablename__ = "source_runs"
    id: M[str] = field(primary_key=True)
    source: M[str] = field(index=True)
    started: M[int]
    status: M[str]
    elapsed_seconds: M[float]
    api_usd: M[float]
    min_batch: M[int]


class StaffIdentity(Base):
    """Local biography IDs retain their original employer provenance."""

    __tablename__ = "staff_identities"
    local_id: M[str] = field(primary_key=True)
    person: M[str] = field(ForeignKey("people.id", ondelete="CASCADE"), index=True)
    source: M[str]
    company: M[str]
    reference: M[str | None] = field(index=True)


class RosterDigest(Base):
    """Detect large rosters republished on several domains."""

    __tablename__ = "roster_digests"
    source: M[str] = field(primary_key=True)
    digest: M[str] = field(index=True)
    observed: M[int]


class RoleNeed(Base):
    """Missing roster evidence. The source must still list this local biography ID."""

    __tablename__ = "role_queue"
    source: M[str] = field(primary_key=True)
    local_id: M[str] = field(primary_key=True)
    reason: M[str]
    attempts: M[int]
    due: M[int] = field(index=True)


class TrialAttempt(Base):
    """One staff lease, recorded independently of mutable job counters."""

    __tablename__ = "trial_attempts"
    id: M[str] = field(primary_key=True)
    campaign: M[str] = field(index=True)
    publisher: M[str]
    source: M[str]
    region: M[str]
    sector: M[str]
    domain: M[str]
    started: M[int]
    status: M[str]
    seconds: M[float] = field(default=0)
    api_usd: M[float]
    labels: M[int] = field(default=0)
    linked: M[int] = field(default=0)
    checked: M[int] = field(default=0)
    corroborated: M[int] = field(default=0)
    disagreements: M[int] = field(default=0)
    denied: M[int] = field(default=0)
    unavailable: M[int] = field(default=0)


class TrialPerson(Base):
    __tablename__ = "trial_people"
    attempt: M[str] = field(
        ForeignKey("trial_attempts.id", ondelete="CASCADE"), primary_key=True
    )
    person: M[str] = field(
        ForeignKey("people.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    method: M[str]


class TrialTraffic(Base):
    """Separate table keeps historical unmetered trials readable without ALTER."""

    __tablename__ = "trial_traffic"
    attempt: M[str] = field(
        ForeignKey("trial_attempts.id", ondelete="CASCADE"), primary_key=True
    )
    http_requests: M[int]
