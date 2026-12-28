"""Opt-in staff ordering. Only rearrange already due, free, comparable jobs."""

from sqlalchemy import func, select, tuple_

from .schema import TrialAttempt as Attempt
from .schema import TrialPerson


def cohort(source):
    """Keep measured and exploratory slots inside the same campaign and budget."""
    if source.driver != "staff" or not source.trial or source.estimated_api_usd:
        return None
    return (
        source.trial.campaign,
        source.every_seconds,
        source.organization.get("max_bios", 6),
    )


def priorities(db, jobs, sources, now):
    """Keep nontrial jobs and lease recovery in place. Caller still locks the chosen job."""
    order = {job.id: i for i, job in enumerate(jobs)}
    if not jobs:
        return order
    group = cohort(sources[jobs[0].id])
    if group is None:
        return order
    campaign, cadence, _ = group
    pool = [
        j.id
        for j in jobs
        if cohort(sources[j.id]) == group
        and not j.token
        and (j.last_ok is None or now - j.due < cadence)
    ]
    if len(pool) < 2 or jobs[0].id not in pool:
        return order
    window = (
        Attempt.campaign == campaign,
        Attempt.started.between(now - 30 * 86400, now),
    )
    launches = db.scalar(select(func.count()).select_from(Attempt).where(*window))
    if launches % 4 == 3:
        # The oldest due job keeps this slot, including publishers with no history.
        return order
    metadata = [
        (
            key,
            sources[key].organization["domain"].removeprefix("www."),
            sources[key].trial.source,
            sources[key].trial.region,
            sources[key].trial.sector,
        )
        for key in pool
    ]
    filters = (
        *window,
        tuple_(
            Attempt.publisher,
            Attempt.domain,
            Attempt.source,
            Attempt.region,
            Attempt.sector,
        ).in_(metadata),
    )
    # Aggregate separately so a roster with many acceptances pays its cost once.
    history = db.execute(
        select(
            Attempt.publisher,
            func.sum(Attempt.seconds),
            func.sum(Attempt.api_usd),
            func.count().filter(Attempt.status == "complete"),
            func.count().filter(Attempt.status == "interrupted"),
        )
        .where(*filters, Attempt.status != "running")
        .group_by(Attempt.publisher)
    )
    costs = {
        key: seconds + 30
        for key, seconds, usd, completed, interrupted in history
        if completed >= 2 and not usd and not interrupted
    }
    if not costs:
        return order
    accepted = db.execute(
        select(Attempt.publisher, func.count(func.distinct(TrialPerson.person)))
        .join(TrialPerson, TrialPerson.attempt == Attempt.id)
        .where(*filters, Attempt.status == "complete")
        .group_by(Attempt.publisher)
    )
    scores = {key: people / costs[key] for key, people in accepted if key in costs}
    slots = [order[key] for key in pool]
    ranked = sorted(pool, key=lambda key: -scores.get(key, 0))
    order.update(zip(ranked, slots, strict=True))
    return order
