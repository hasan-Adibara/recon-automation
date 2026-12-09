# Recon Automation

An automated external reconnaissance pipeline for authorized assessments, built for the property that matters most in recon: completeness that is repeatable and diffable. A recon run you cannot repeat is a snapshot; a recon run you can diff against last week is situational awareness, and the difference is what makes recon valuable over an engagement's lifetime rather than a first-day formality.

## Pipeline stages

Discovery is passive-first: subdomain collection from multiple sources, deduplicated, and scope-filtered before anything else happens. The scope filter is not optional and is not configurable to be skipped; out-of-scope hosts are dropped at this stage and logged as dropped, because touching them is not a mistake you explain, it is a violation you committed. Resolution checks live-host status with capture of IP addresses and CNAME chains, and dangling records get flagged immediately as takeover candidates, since a CNAME to a deprovisioned service is a finding in itself. Fingerprinting captures web technology, headers, and certificates per host with timestamps, because fingerprints without timestamps cannot answer the only interesting question, which is what changed. Content discovery extracts endpoints from JavaScript and pulls robots and archive paths, bounded by rate limits, because content discovery is where recon becomes load. Diffing is the stage that makes the pipeline worth running twice: what changed since the last run, ranked by attack-surface relevance, so a new host on a management domain outranks a changed page title.

## Rate limiting philosophy

Every module carries a rate budget, enforced in config rather than by operator discipline. Recon that hurts the target is a finding against the operator, not the target, and the default concurrency is conservative on purpose: the pipeline runs unattended, and unattended plus aggressive is how production incidents happen. The budgets are configurable per engagement, with the config file recording what was set, which matters later when the client asks what your tooling did.

## Output

SQLite per engagement plus a markdown summary, with the diff report as the deliverable: new hosts, new services, new technology, exactly what changed and nothing else. The SQLite choice is deliberate: recon data wants ad-hoc queries ("which hosts added this header since last week"), and a database you can query beats exports you can re-parse. The markdown summary is for the report and the daily standup; the database is for the actual work.

## Structure

Python 3.10 and later, stdlib-first, with per-stage modules so you can run exactly one stage, because re-running discovery when you only need diffing is waste. The config file drives scope and rates, and the scope section is the first thing reviewed in any reuse of the tooling on a new engagement, which is a workflow habit the tool enforces by making scope the required input rather than an optional flag.

## What this pipeline deliberately excludes

No exploitation, no fuzzing, no credential testing: recon ends where interaction with the target's application logic begins, and keeping that boundary is what lets the pipeline run with minimal supervision and minimal risk. No passive-only dogma either: the pipeline is honest that resolution and content discovery touch the target, and the rate budgets exist precisely to keep that touch proportionate.

## Scope and authorization

Run only against assets you are authorized to assess, with the scope file treated as the contract it represents. The pipeline is built for the engagement model where scope can change mid-test: update the file, re-run the filter, and the pipeline never touches what the updated scope excludes.