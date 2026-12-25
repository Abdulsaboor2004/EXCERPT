"""Prioritize role rechecks within the existing per-publisher request budget."""

from sqlalchemy import delete, select

from .pipeline import key
from .schema import Block, RoleNeed, StaffIdentity, StaffProof


def blocked_ids(db, ids):
    blocked = set()
    digests = {key("person", local): local for local in ids}
    keys = list(digests)
    for offset in range(0, len(keys), 400):
        blocked.update(
            digests[k]
            for k in db.scalars(
                select(Block.digest).where(
                    Block.digest.in_(keys[offset : offset + 400])
                )
            )
        )
    return blocked


class Backlog:
    def __init__(self, store, source, now):
        self.store = store
        self.source = source
        self.now = now
        self.previous = {}

    def plan(self, ids, budget):
        # Keep transactions short. No database connection stays open during a fetch.
        with self.store.transaction(write=False) as db:
            self.previous = {
                x.local_id: x
                for x in db.scalars(select(RoleNeed).filter_by(source=self.source.id))
            }
            blocked = blocked_ids(db, ids)
        ready = [
            local
            for local in ids
            if local not in blocked
            and (local not in self.previous or self.previous[local].due <= self.now)
        ]
        # Oldest due first. Stable sorting leaves the existing rotation in place for ties.
        ready.sort(
            key=lambda local: (
                self.previous[local].due if local in self.previous else self.now
            )
        )
        return ready[:budget]

    def replace(self, db, driver, now):
        db.execute(delete(RoleNeed).where(RoleNeed.source == self.source.id))
        aliases = {
            x.local_id: x.person
            for x in db.scalars(select(StaffIdentity).filter_by(source=self.source.id))
        }
        proved = set(
            db.scalars(select(StaffProof.person).filter_by(source=self.source.id))
        )
        blocked = blocked_ids(db, driver.pending)
        pending = 0
        for local, reason in driver.pending.items():
            if aliases.get(local, local) in proved or local in blocked:
                continue
            prior = self.previous.get(local)
            attempts = prior.attempts if prior else 0
            if reason == "deferred":
                due = prior.due if prior else now + self.source.every_seconds
                reason = prior.reason if prior else reason
            else:
                attempts += 1
                delay = min(14 * 86400, 86400 * 2 ** min(attempts - 1, 4))
                if reason in ("denied", "identity_conflict"):
                    delay = max(delay, 7 * 86400)
                due = now + max(self.source.every_seconds, delay)
            db.add(
                RoleNeed(
                    local_id=local,
                    source=self.source.id,
                    reason=reason,
                    attempts=attempts,
                    due=due,
                )
            )
            pending += 1
        return pending
