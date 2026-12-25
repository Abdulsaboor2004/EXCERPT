"""Identity resolution, contact quality, provenance and score calculation."""

import hashlib
from datetime import date

from sqlalchemy import delete, or_, select, text

from .contracts import PRIVATE, PUBLIC, Event, Profile, Verification, normalize
from .schema import (
    Block,
    Branch,
    Company,
    Contact,
    Employment,
    Evidence,
    Need,
    Person,
    RoleNeed,
    Signal,
    StaffIdentity,
    StaffProof,
)

DAY = 86400


def key(*fields):
    return hashlib.sha256("\0".join(fields).encode()).hexdigest()


def lock(db, *keys):
    # Serialize conflicting imports and deletion across workers, without a global mutex.
    if db.bind.dialect.name == "postgresql":
        for k in sorted(set(keys)):
            db.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": k}
            )


def fresh_proof(at):
    return (
        select(StaffProof.person)
        .where(
            StaffProof.person == Employment.person,
            StaffProof.company == Employment.company,
            StaffProof.title == Employment.title,
            StaffProof.observed == Employment.observed,
            StaffProof.observed > at - 7 * DAY,
        )
        .exists()
    )


def current(db, person, at=None):
    query = select(Employment).where(
        Employment.person == person, Employment.ended.is_(None)
    )
    if at is not None and person.startswith("bio:"):
        query = query.where(fresh_proof(at))
    return db.scalar(
        query.order_by(
            Employment.started.desc(),
            Employment.authority.desc(),
            Employment.observed.desc(),
            Employment.id,
        ).limit(1)
    )


def suppress(db, person, now):
    db.execute(delete(RoleNeed).where(RoleNeed.local_id == person))
    alias = db.get(StaffIdentity, person)
    if alias:
        person = alias.person
    lock(db, "p:" + person)
    for entry in db.scalars(
        select(StaffIdentity).where(StaffIdentity.person == person)
    ):
        db.execute(delete(RoleNeed).where(RoleNeed.local_id == entry.local_id))
        db.merge(Block(digest=key("person", entry.local_id), added=now))
        if entry.reference:
            db.merge(Block(digest=key("staff-reference", entry.reference), added=now))
    db.merge(Block(digest=key("person", person), added=now))
    row = db.get(Person, person)
    if row:
        db.delete(row)


def wins(ts, authority, prior):
    # One point of publisher authority offsets one day of recency.
    return not prior or (ts + authority * DAY, ts) > (
        prior.observed + prior.authority * DAY,
        prior.observed,
    )


class Pipeline:
    def __init__(self, settings):
        self.config = settings
        self.discovery_sources = {
            s.id: s for s in settings.sources if s.driver == "discovery"
        }
        self.approved = {}

    def apply(self, db, r, s, now):
        ts = int(r.observed.timestamp())
        pid = r.person
        lock(db, "c:" + r.company, *(["p:" + pid] if pid else []))
        if pid and db.get(Block, key("person", pid)):
            return "suppressed"
        if isinstance(r, Event):
            return self.event(db, r, s, ts)
        profile = isinstance(r, Profile)
        required = (
            "verification"
            if isinstance(r, Verification)
            else ("profiles" if profile else "enrichment")
        )
        if s.scope != required:
            return "scope"

        def cite(attr):
            old = db.get(Evidence, (pid, attr))
            if not wins(ts, s.authority, old):
                return False
            db.merge(
                Evidence(
                    person=pid,
                    attribute=attr,
                    url=str(r.url),
                    observed=ts,
                    source=s.id,
                    authority=s.authority,
                )
            )
            return True

        prev = current(db, pid)
        if isinstance(r, Verification):
            if not prev or prev.company != r.company:
                return "unmatched"
            contact = db.get(Contact, (prev.id, r.channel))
            value = normalize(r.channel, r.value, prev.country)
            if (
                not contact
                or contact.value != value
                or ts < contact.observed
                or ts < (contact.verified_at or 0)
            ):
                return "unmatched"
            if r.result == "bounced":
                db.merge(
                    Block(
                        digest=key("bounce", pid, r.channel, value.casefold()), added=ts
                    )
                )
                db.delete(contact)
                for suffix in (r.channel, r.channel + ":verified"):
                    item = db.get(Evidence, (pid, prev.id + ":" + suffix))
                    if item:
                        db.delete(item)
                self.schedule(db, pid, prev, now, True)
            else:
                contact.status = "verified"
                contact.verified_at = ts
                cite(prev.id + ":" + r.channel + ":verified")
            return "accepted"
        if profile:
            incidental = (
                r.country in ("PK", "IN")
                and r.company in self.config.incidental_companies
            )
            if r.sector != "business" or (
                r.country not in self.config.countries and not incidental
            ):
                return "filtered"
            org = db.get(Company, r.company)
            if not org:
                db.add(
                    Company(
                        id=r.company,
                        name=r.company_name,
                        domain=r.domain,
                        industry=r.industry,
                        updated=ts,
                    )
                )
                db.flush()
            elif ts > org.updated:
                org.name, org.domain, org.industry, org.updated = (
                    r.company_name,
                    r.domain,
                    r.industry or org.industry,
                    ts,
                )
            if not db.get(Branch, (r.company, r.country)):
                db.add(Branch(company=r.company, country=r.country))
            person = db.get(Person, pid)
            if not person:
                person = Person(id=pid, name=r.name, updated=ts)
                db.add(person)
                db.flush()
            if cite("name"):
                person.name = r.name
            if r.location and cite("location"):
                person.location = r.location
            person.updated = max(person.updated, ts)
            start = r.started.isoformat() if r.started else ""
            eid = key(pid, r.company, start)
            role = db.get(Employment, eid)
            if not role and start:
                # Resolve an undated placeholder in place. Keep contact/evidence foreign keys stable.
                placeholder = db.get(Employment, key(pid, r.company, ""))
                if (
                    placeholder
                    and not placeholder.started
                    and not placeholder.ended
                    and not r.ended
                ):
                    role = placeholder
                    role.started = start
                    eid = role.id
                else:
                    role = db.scalar(
                        select(Employment).filter_by(
                            person=pid, company=r.company, started=start
                        )
                    )
                    if role:
                        eid = role.id
            if not start:
                role = db.scalar(
                    select(Employment)
                    .filter_by(person=pid, company=r.company, ended=None)
                    .order_by(Employment.started.desc())
                    .limit(1)
                )
                if role:
                    eid = role.id
                elif db.get(Employment, eid):
                    return "ambiguous"
            if wins(ts, s.authority, role):
                if not role:
                    role = Employment(
                        id=eid, person=pid, company=r.company, started=start
                    )
                    db.add(role)
                role.title, role.country, role.seniority = (
                    r.title,
                    r.country,
                    r.seniority,
                )
                role.ended = r.ended.isoformat() if r.ended else None
                role.observed, role.authority = ts, s.authority
                db.flush()
                cite(eid + ":role")
            active = current(db, pid)
            if active:
                self.job_change(db, active)
        else:
            active = role = prev
            if not role or role.company != r.company or not db.get(Need, pid):
                return "not_due"
            if db.get(Need, pid).due > now:
                return "not_due"
        bad = False
        if active and role.id == active.id:
            for kind in ["email", "phone"]:
                raw = getattr(r, kind)
                value = normalize(kind, raw, role.country)
                if not value:
                    if raw:
                        bad = True
                    continue
                if db.get(Block, key("bounce", pid, kind, value.casefold())):
                    continue
                old = db.get(Contact, (role.id, kind))
                if not profile and old:
                    continue
                if wins(ts, s.authority, old):
                    if old and old.value == value:
                        old.observed, old.authority = ts, s.authority
                    else:
                        proof = db.get(
                            Evidence, (pid, role.id + ":" + kind + ":verified")
                        )
                        if proof:
                            db.delete(proof)
                        db.merge(
                            Contact(
                                employment=role.id,
                                kind=kind,
                                value=value,
                                status="valid",
                                observed=ts,
                                authority=s.authority,
                                verified_at=None,
                            )
                        )
                    cite(role.id + ":" + kind)
        self.schedule(
            db,
            pid,
            active,
            now,
            prev is not None and active is not None and prev.id != active.id,
        )
        return "invalid_contact" if bad else "accepted"

    def job_change(self, db, active):
        """Use chronological history including closed roles, even if imported out of order."""
        previous = db.scalar(
            select(Employment)
            .where(
                Employment.person == active.person,
                Employment.started != "",
                Employment.started < active.started,
            )
            .order_by(
                Employment.started.desc(),
                Employment.authority.desc(),
                Employment.observed.desc(),
                Employment.id,
            )
            .limit(1)
        )
        sid = key("job_change", active.id)
        existing = db.get(Signal, sid)
        if not previous or previous.company == active.company:
            if existing:
                db.delete(existing)
            return
        if existing:
            return
        evidence = db.get(Evidence, (active.person, active.id + ":role"))
        db.add(
            Signal(
                id=sid,
                company=active.company,
                person=active.person,
                kind="job_change",
                occurred=(date.fromisoformat(active.started) - date(1970, 1, 1)).days
                * DAY,
                url=evidence.url,
                source=evidence.source,
            )
        )

    def schedule(self, db, pid, active, now, changed):
        need = db.get(Need, pid)
        missing = [
            k
            for k in ("email", "phone")
            if active and not db.get(Contact, (active.id, k))
        ]
        if not missing:
            if need:
                db.delete(need)
        elif not need:
            db.add(Need(person=pid, missing=",".join(missing), due=now))
        else:
            need.missing = ",".join(missing)
            if changed:
                need.due, need.attempts = now, 0

    def event(self, db, r, s, ts):
        if s.scope == "intent":
            if (
                not self.config.intent_connected
                or not r.person
                or r.signal not in PRIVATE
            ):
                return "scope"
        elif s.scope != "signals" or r.signal not in PUBLIC:
            return "scope"
        if not db.get(Company, r.company):
            return "unmatched"
        if r.person:
            role = current(db, r.person)
            if (
                not role
                or role.company != r.company
                or role.started > r.observed.date().isoformat()
            ):
                return "unmatched"
        if (
            r.signal in {"promotion", "publication", "conference", "appointment"}
            and not r.person
        ):
            return "unmatched"
        sid = key("event", s.id, r.event_id)
        if not db.get(Signal, sid):
            db.add(
                Signal(
                    id=sid,
                    company=r.company,
                    person=r.person,
                    kind=r.signal,
                    occurred=ts,
                    url=str(r.url),
                    source=s.id,
                )
            )
        return "accepted"

    def describe(self, db, pid, now):
        role = current(db, pid, now)
        if not role:
            return None
        evidence = db.get(Evidence, (pid, role.id + ":role"))
        proof_data = {}
        if pid.startswith("bio:"):
            if not evidence:
                return None
            proof = db.get(StaffProof, (evidence.source, pid))
            if (
                not proof
                or proof.observed <= now - 7 * DAY
                or (proof.company, proof.title, proof.bio, proof.observed)
                != (role.company, role.title, evidence.url, role.observed)
            ):
                return None
            proof_data = {
                "roster_source": proof.roster,
                "verification_basis": "employer_roster_and_bio",
            }
        if evidence and evidence.source in self.discovery_sources:
            from .discovery import active_reviews

            if evidence.source not in self.approved:
                self.approved[evidence.source] = active_reviews(
                    self.discovery_sources[evidence.source]
                )
            role_key = (
                role.company,
                pid,
                role.country,
                role.title,
                evidence.url,
                evidence.observed,
            )
            if role_key not in self.approved[evidence.source]:
                return None
        who = db.get(Person, pid)
        org = db.get(Company, role.company)
        contacts = {
            c.kind: {
                "value": c.value,
                "status": "verified"
                if c.verified_at
                and now - c.verified_at <= self.config.verification_days * DAY
                else "valid",
            }
            for c in db.scalars(select(Contact).where(Contact.employment == role.id))
        }
        cfg = self.config
        factors = {
            "profile": round(
                cfg.weights.get("profile", 20) * (2 + len(contacts)) / 4, 2
            )
        }
        if (role.seniority or "").lower() in (
            "founder",
            "c-suite",
            "executive",
            "director",
            "head",
            "manager",
        ):
            factors["role"] = cfg.weights.get("role", 15)
        events = db.scalars(
            select(Signal).where(
                Signal.company == role.company,
                or_(Signal.person == pid, Signal.person.is_(None)),
                Signal.occurred >= now - 10 * cfg.half_life_days * DAY,
                Signal.occurred <= now,
            )
        )
        for e in events:
            if e.kind in PRIVATE and not cfg.intent_connected:
                continue
            value = cfg.weights.get(e.kind, 15) * 2 ** (
                -(now - e.occurred) / (DAY * cfg.half_life_days)
            )
            # Repeated clicks or duplicate news must not artificially inflate the score.
            factors[e.kind] = max(factors.get(e.kind, 0), round(value, 2))
        return {
            "person": pid,
            "name": who.name,
            "location": who.location,
            "company": org.id,
            "company_name": org.name,
            "domain": org.domain,
            "industry": org.industry,
            "country": role.country,
            "title": role.title,
            "seniority": role.seniority,
            "started": role.started or None,
            "contacts": contacts,
            "role_source": evidence.url if evidence else None,
            **proof_data,
            "role_observed_at": role.observed,
            "score": min(100, round(sum(factors.values()), 2)),
            "factors": factors,
        }
