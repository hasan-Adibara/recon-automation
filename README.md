# Recon automation: a run you cannot diff against is a snapshot, and snapshots do not win engagements

Week two of an engagement. The client's security manager asks the one question a day-one report cannot answer: what changed on our perimeter since you started? That question is the entire reason this pipeline exists. Recon performed once, on day one, as a formality, is stale before the first real finding lands. Certificates rotate. Subdomains appear for a marketing campaign and never leave. Cloud assets get provisioned on Friday and forgotten by Monday. I got this wrong for years -- I used to deliver recon as a beautifully formatted day-one artifact, and watched it age like milk. A recon run you can repeat and diff against last week is not inventory. It is situational awareness, and it is the property that makes recon worth something in week four instead of hour one.

## The scope filter is not configurable

The first stage after discovery is a scope filter that is not optional and not skippable: out-of-scope hosts are dropped at this stage and logged as dropped. This is deliberate engineering, not bureaucracy. Recon automation touches hundreds of hosts per run, and the failure mode that ends engagements is not a missed subdomain -- it is an automated scan landing on a host the contract does not cover, launched by a pipeline running unattended. Policy documents do not prevent that; a filter that physically drops out-of-scope assets before resolution does. The same discipline governs the DNS layer: resolvers are pinned to authorized infrastructure, wildcard domains are detected and normalized (a wildcard record fabricates infinite "live" subdomains, and every naive pipeline I have reviewed reports them as real hosts), and a scope-state file is written per run so the pipeline can later prove what it touched. The deeper lesson drives all of my tooling generally: authorization has to be an engineering constraint, baked into the path of execution, because attention fails exactly when automation does not. A pipeline you cannot accidentally point out of scope is the only kind I will run overnight. The gate itself is boring on purpose:

```
$ recon-pipeline run --scope scope.txt --state run-2026-12-09/
[scope] loaded 4 authorized CIDRs, 2 exclusions
[scope] DROPPED 10.44.9.7             no matching authorized range
[scope] DROPPED promo.partner.corp.lan resolves outside scope: 172.20.4.10
[scope] wildcard detected: *.corp-assets.com -- normalized, 1 candidate
[scope] passed 1821 targets; scope-state written
```

## Dangling records are findings, not footnotes

The resolution stage checks live-host status and captures IP addresses and CNAME chains, and dangling records get flagged immediately as takeover candidates. A CNAME pointing at a deprovisioned service is a finding in itself -- an attacker who registers the freed resource on the provider side claims the subdomain and inherits its cookies, its OAuth redirect trust, and its mail reputation depending on the record type. The fingerprints matter at the record level: `*.cloudapp.azure.com` (regional-pool re-issue risk), `*.vercel-dns.com` (deleted project), `*.herokudns.com`, `*.elasticbeanstalk.com`, `*.azurewebsites.net`, plus the generic check of a NXDOMAIN at the provider's own endpoint while the CNAME persists. Most recon tooling reports the CNAME and moves on; this pipeline treats it as a first-class output because, in practice, it is one of the highest-value things passive recon can surface. And where does the low-hanging fruit actually live? Not in clever exploitation. It lives in the gap between what an organization provisioned and what it remembers provisioning -- a gap that only shows up if your tooling looks for it by name.

The same resolution stage is where forgotten infrastructure surfaces generally: hosts that resolve but serve nothing, certificates issued for internal naming conventions on public-facing addresses (the `vpn-int.corp` class of SAN entries), TXT and SRV records that name collaboration tools nobody inventoried. Passive DNS history deepens this -- a record that changed hands repeatedly is a tenant-rotation pattern worth flagging, because each rotation is a chance for a deprovisioning mistake. None of this requires an exploit. It requires the pipeline to record enough context that a human can ask what a host is for and get an answer.

## Fingerprints without timestamps are trivia

Fingerprinting captures web technology, headers, and certificates per host with timestamps, and the timestamps are the feature. A fingerprint is a claim about a host at a moment, and the interesting question is never "what does this host run" but "what changed since the last look" -- a new Jenkins appearing on an internal-naming convention, a certificate issued for a hostname nobody recognized, a header set that shifts when a migration half-finishes (the `Server` header flipping between nginx and IIS across a run is a load-balanced pair with divergent configs, which is itself a finding). Diffing fingerprints over time converts recon from inventory into surveillance of the target's own change management, and the gaps in that change management are where exposed test systems live. The diff view is also the report's most persuasive artifact: a new exposed service with a provisioning date is an argument no one can wave off as theoretical.

## Rate limits are engineering, not etiquette

Every module carries a rate budget enforced in config rather than by operator discipline, and the defaults are conservative on purpose: the pipeline runs unattended, and unattended plus aggressive is how production incidents happen on the client's side. Recon that hurts the target is a finding against the operator, not the target, and the industry's habit of treating rate limiting as an afterthought is why. Content discovery is where recon becomes load -- endpoint extraction from JavaScript, robots and archive paths, directory brute-forcing -- and it is bounded hardest here:

```
# module config: the rate budget is part of the run state, not a CLI afterthought
[http]
max_concurrency   = 8
requests_per_host = 40        # per host per minute, enforced in the request loop
respect_robots    = true
body_limit_bytes  = 2000000   # stop reading after 2 MB -- huge responses are not recon

[dns]
queries_per_second = 25
resolver_pool      = ["10.0.0.53", "10.0.0.54"]   # client-approved resolvers only
```

The budgets also carry an evidentiary function. Because every module's concurrency and rate are logged per run, the pipeline can answer, after the fact, exactly what load it generated against which hosts at which times. When a client blames recon for a service disruption -- and one eventually will -- that record is the difference between a defensible position and an argument. Operational discipline that leaves no record is indistinguishable from luck, and luck is not a reportable control.

## Diffing is the whole point of running twice

The diffing stage converts everything upstream into value. What changed since the last run, ranked by attack-surface relevance: a new host on a management domain outranks a changed page title, a certificate reissued for an unrecognized hostname outranks a header shift, a subdomain that appeared and immediately got an A record on a cloud provider outranks most everything else. The ranking table that decides what a human reads:

| Change class | Example | Attack relevance | Escalation |
|---|---|---|---|
| New subdomain, cloud IP | `staging-billing.corp.com` -> A to AWS | Likely shadow deploy | Same-day review |
| New cert, unknown SAN | cert for `grafana-int.corp.com` on public IP | Internal tool exposed | Same-day review |
| CNAME now dangling | `support.corp.com` -> dead zendesk | Takeover candidate | Immediate |
| Header set divergence | LB pair serving different `X-Powered-By` | Config drift, half-migration | Weekly |
| Page title / version bump | `Apache Tomcat/9.0.x` -> `8.5.x` on one node | Patch regression | Weekly |
| robots.txt new disallow | `/admin-v2/` appears | New surface to scope | Add to tests |

Ranking matters because raw diffs grow quickly, and an unranked diff is a changelog nobody reads. The effect on the engagement itself is the real argument: a diff-driven recon pipeline keeps producing findings in week four that day-one recon structurally cannot, because the target keeps changing and the pipeline is the only party watching continuously.

## What repeats

One pattern across the telecom and enterprise work I have done: the single most reliable diff finding is the staging environment someone stood up for a launch and never decommissioned -- same naming convention as production, same certificate authority, weaker authentication, and invisible to every asset inventory because it was provisioned outside the standard process. Day-one recon found it in maybe one engagement out of five. The pipeline watching weekly found it in nearly all of them, usually within two weeks of standing up. The most valuable finding of many engagements did not exist on day one.

Recon is not a phase you complete. It is a diff you maintain -- and the moment your surface map can answer "what changed since last week," you stop doing inventory and start doing surveillance.

---

**Hasan Adibara** -- Pentest Team Lead (MTN Irancell), Red Team Operations, Web & Network Penetration Testing. PTES / OWASP / MITRE ATT&CK.
