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
    """Blend sector and local results and interleave regions. Retain one job per host."""
    # Native expressions avoid per-row Python calls during directory ranking.
    db.execute(
        """
    CREATE OR REPLACE TEMP MACRO brand_words(n) AS
    list_filter(regexp_extract_all(strip_accents(replace(replace(lower(n),'ł','l'),'ß','ss')), '[a-z0-9]+'),
        lambda w: length(w)>1 AND w NOT IN ("""
        + ",".join(repr(w) for w in sorted(GENERIC))
        + """));
    CREATE OR REPLACE TEMP MACRO host_parts(d) AS
        list_transform(string_split(d,'.')[:-2],lambda part: regexp_replace(part,'[^a-z0-9]','','g'));
    CREATE OR REPLACE TEMP MACRO affinity(n,d) AS
        CASE WHEN length(array_to_string(brand_words(n),''))<3 THEN -25
        WHEN list_contains(host_parts(d),array_to_string(brand_words(n),'')) THEN 25
        WHEN len(list_filter(brand_words(n), lambda w: length(w)>=4 AND
            len(list_filter(host_parts(d), lambda part: contains(part,w)))>0))>0 THEN 12
        ELSE 0 END;
    """
    )
    rows = db.execute(
        """
        WITH recent AS (
          SELECT q.domain,q.country,q.region,q.name,
            CASE WHEN q.team IS NULL THEN 0
                 WHEN json_valid(q.details) AND json_extract(q.details,'$.eligible_links')=0 THEN 1
                 ELSE 4 END AS units,
            CASE WHEN q.team IS NOT NULL AND json_valid(q.details)
                      AND json_extract(q.details,'$.eligible_links')>0 THEN 12 ELSE 0 END AS link_points
          FROM qualification q WHERE q.checked BETWEEN $month AND $now
        ), observed AS (
          SELECT c.sector,c.country,r.units
          FROM recent r JOIN candidates c USING(domain,country,region,name)
        ), outcomes AS (
          SELECT sector,least(20,50*sum(units)//(4*(count(*)+8))) AS points
          FROM observed GROUP BY sector HAVING count(*)>=8
        ), markets AS (
          SELECT sector,country,least(20,50*sum(units)//(4*(count(*)+8))) AS points
          FROM observed GROUP BY sector,country HAVING count(*)>=8
        ), eligible AS (
          SELECT c.*,o.hostname,
            CASE WHEN c.sector IN ('software','it','engineer') THEN 25
                 WHEN c.sector IN ('consulting','advertising_agency','telecommunication',
                    'management_consultancy','architect','accountant') THEN 15
                 ELSE 5 END AS sector_points,
            affinity(c.name,c.domain) AS brand_points,
            coalesce((h.points+m.points)//2,h.points,0) AS history_points,
            CASE r.units WHEN 4 THEN 15 WHEN 1 THEN -3 ELSE 0 END AS previous_points,
            coalesce(r.link_points,0) AS link_points
          FROM candidates c JOIN origins o USING(domain,region)
          LEFT JOIN recent r USING(domain,country,region,name)
          LEFT JOIN qualification q ON c.domain=q.domain
          LEFT JOIN outcomes h ON c.sector=h.sector
          LEFT JOIN markets m ON c.sector=m.sector AND c.country=m.country
          WHERE q.checked IS NULL OR q.checked <= $week
        ), scored AS (
          SELECT *,sector_points+brand_points+history_points+previous_points+link_points AS priority FROM eligible
        ), unique_hosts AS (
          SELECT *,row_number() OVER(PARTITION BY domain ORDER BY priority DESC,region) AS first_host
          FROM scored
        ), ranked AS (
          SELECT *,row_number() OVER(PARTITION BY region ORDER BY priority DESC,domain) AS within_region
          FROM unique_hosts WHERE first_host=1
        )
        SELECT * FROM ranked ORDER BY within_region,priority DESC,region LIMIT $count
        """,
        {
            "now": now,
            "month": now - 30 * 86400,
            "week": now - 7 * 86400,
            "count": limit,
        },
    )
    return [dict(r) for r in rows]
