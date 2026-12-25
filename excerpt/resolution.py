"""Conservative aliasing of corroborated staff profiles across employers."""

from sqlalchemy import select

from .leadership import identity
from .pipeline import key, lock
from .schema import Block, Person, StaffIdentity, StaffProof


def apply_staff(db, pipeline, row, source, now, reference):
    """Require a stable employer-published reference plus matching full name.
    Keep separate source IDs for replay, expiry and suppression.
    """
    local = row.person
    locks = ["staff:" + local]
    if reference:
        locks.append("reference:" + reference)
    lock(db, *locks)
    prior = db.get(StaffIdentity, local)
    if prior and prior.reference and reference and prior.reference != reference:
        return "identity_conflict"
    reference = reference or (prior.reference if prior else None)
    candidates = set()
    if prior:
        candidates.add(prior.person)
    if db.get(Person, local):
        candidates.add(local)
    if reference:
        candidates.update(
            db.scalars(
                select(StaffIdentity.person).where(StaffIdentity.reference == reference)
            )
        )
    if len(candidates) > 1:
        return "identity_conflict"
    primary = next(iter(candidates), local)
    lock(db, "p:" + primary)
    if (
        db.get(Block, key("person", local))
        or db.get(Block, key("person", primary))
        or (reference and db.get(Block, key("staff-reference", reference)))
    ):
        return "suppressed"
    person = db.get(Person, primary)
    if (person and identity(person.name) != identity(row.name)) or db.get(
        StaffProof, (source.id, primary)
    ):
        return "identity_conflict"
    if reference and db.scalar(
        select(StaffIdentity.local_id).where(
            StaffIdentity.person == primary,
            StaffIdentity.reference.is_not(None),
            StaffIdentity.reference != reference,
        )
    ):
        return "identity_conflict"
    row.person = primary
    result = pipeline.apply(db, row, source, now)
    if result == "accepted":
        if prior:
            prior.reference = reference
        else:
            db.add(
                StaffIdentity(
                    local_id=local,
                    person=primary,
                    source=source.id,
                    company=row.company,
                    reference=reference,
                )
            )
    return result
