"""Private MongoDB read model of corroborated US employment, one installation per database."""

from datetime import UTC, datetime

from sqlalchemy import select

from .pipeline import DAY, key, lock
from .schema import Block, Company, Employment, Need, Person, StaffProof


def publish_person(db, collection, person, now):
    lock(db, "p:" + person)
    digest = key("person", person)
    if db.get(Block, digest):
        collection.delete_many({"person_key": digest})
        return 0
    query = (
        select(Employment, Person, Company, StaffProof, Need)
        .join(Person, Person.id == Employment.person)
        .join(Company, Company.id == Employment.company)
        .join(
            StaffProof,
            (StaffProof.person == Employment.person)
            & (StaffProof.company == Employment.company)
            & (StaffProof.title == Employment.title)
            & (StaffProof.observed == Employment.observed),
        )
        .outerjoin(Need, Need.person == Person.id)
        .where(
            Employment.person == person,
            Employment.country == "US",
            Employment.ended.is_(None),
            StaffProof.observed > now - 7 * DAY,
            StaffProof.observed <= now,
        )
    )
    live = []
    for job, profile, company, proof, need in db.execute(query):
        record = key("job", job.id, proof.source)
        live.append(record)
        doc = {
            "_id": record,
            "person_key": digest,
            "name": profile.name,
            "title": job.title,
            "country": "US",
            "company_name": company.name,
            "domain": company.domain,
            "stage": "corroborated",
            "source_url": proof.roster,
            "bio_url": proof.bio,
            "observed": proof.observed,
            "expires_at": datetime.fromtimestamp(proof.observed + 7 * DAY, UTC),
            "enrichment": {"missing": need.missing.split(","), "due": need.due}
            if need
            else None,
        }
        collection.replace_one({"_id": record}, doc, upsert=True)
    collection.delete_many({"person_key": digest, "_id": {"$nin": live}})
    return len(live)


def sync(store, collection, now):
    collection.create_index("expires_at", expireAfterSeconds=0)
    collection.create_index("person_key")
    count = 0
    with store.transaction(write=False) as db:
        for digest in db.scalars(select(Block.digest).execution_options(yield_per=500)):
            collection.delete_many({"person_key": digest})
        people = select(Employment.person).distinct().where(Employment.country == "US")
        for person in db.scalars(people.execution_options(yield_per=500)):
            with store.transaction() as unit:
                count += publish_person(unit, collection, person, now)
    return count
