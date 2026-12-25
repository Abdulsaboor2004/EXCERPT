"""Rank directory candidates before spending any HTTP requests."""

import re

from .languages import fold

GENERIC = {
    "the",
    "of",
    "and",
    "company",
    "inc",
    "corporation",
    "co",
    "ltd",
    "limited",
    "llc",
    "plc",
    "ag",
    "de",
    "sa",
    "sarl",
    "gmbh",
    "group",
    "consulting",
    "services",
    "technologies",
    "software",
    "solutions",
    "international",
    "holding",
    "management",
    "partners",
    "global",
    "design",
    "insurance",
}


def distinctive(name):
    return [w for w in fold(name).split() if w not in GENERIC and len(w) > 1]


def affinity(name, domain):
    """Prioritize a distinctive brand in the recorded host. Never infer a host."""
    words = distinctive(name)
    brand = "".join(words)
    if len(brand) < 3:
        return -25
    labels = [re.sub("[^a-z0-9]", "", label) for label in domain.split(".")[:-1]]
    if brand in labels:
        return 25
    if any(len(w) >= 4 and w in label for w in words for label in labels):
        return 12
    return 0


def candidates(db, limit, now):
    """Use a rolling sector prior and interleave regions. Retain one job per host."""
    db.create_function("affinity", 2, affinity, deterministic=True)
    rows = db.execute(
        """
        WITH outcomes AS (
          SELECT c.sector, count(*) AS checks, count(q.team) AS hits
          FROM qualification q JOIN candidates c USING(domain,country,region,name)
          WHERE q.checked BETWEEN :month AND :now GROUP BY c.sector
        ), eligible AS (
          SELECT c.*,o.hostname,
            CASE WHEN c.sector IN ('software','it','engineer') THEN 25
                 WHEN c.sector IN ('consulting','advertising_agency','telecommunication',
                    'management_consultancy','architect','accountant') THEN 15
                 ELSE 5 END AS sector_points,
            affinity(c.name,c.domain) AS brand_points,
            CASE WHEN h.checks >= 8 THEN min(20, 50*h.hits/(h.checks+8)) ELSE 0 END AS history_points,
            CASE WHEN q.team IS NOT NULL AND q.checked >= :month AND q.name=c.name
                 THEN 15 ELSE 0 END AS previous_points
          FROM candidates c JOIN origins o USING(domain,region)
          LEFT JOIN qualification q ON c.domain=q.domain
          LEFT JOIN outcomes h ON c.sector=h.sector
          WHERE q.checked IS NULL OR q.checked <= :week
        ), scored AS (
          SELECT *,sector_points+brand_points+history_points+previous_points AS priority FROM eligible
        ), unique_hosts AS (
          SELECT *,row_number() OVER(PARTITION BY domain ORDER BY priority DESC,region) AS first_host
          FROM scored
        ), ranked AS (
          SELECT *,row_number() OVER(PARTITION BY region ORDER BY priority DESC,domain) AS within_region
          FROM unique_hosts WHERE first_host=1
        )
        SELECT * FROM ranked ORDER BY within_region,priority DESC,region LIMIT :count
        """,
        {
            "now": now,
            "month": now - 30 * 86400,
            "week": now - 7 * 86400,
            "count": limit,
        },
    )
    return [dict(r) for r in rows]
