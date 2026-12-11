# Recon automation: a run you cannot diff against is a snapshot, and snapshots do not win engagements

Week two of an engagement. The client's security manager asks the one question a day-one report cannot answer: what changed on our perimeter since you started? That question is the entire reason this pipeline exists. Recon performed once, on day one, as a formality, is stale before the first real finding lands. Certificates rotate. Subdomains appear for a marketing campaign and never leave. Cloud assets get provisioned on Friday and forgotten by Monday. I got this wrong for years -- I used to deliver recon as a beautifully formatted day-one artifact, and watched it age like milk. A recon run you can repeat and diff against last week is not inventory. It is situational awareness, and it is the property that makes recon worth something in week four instead of hour one.

## The scope filter is not configurable

The first stage after discovery is a scope filter that is not optional and not skippable: out-of-scope hosts are dropped here and logged as dropped. This is deliberate engineering. Recon automation touches hundreds of hosts per run, and the failure mode that ends engagementss is not a missed subdomain -- it is an automated scan landing on a host the contract does not cover, launched by a pipeline running unattended. Policy documents do not prevent that; a filter that physically drops out-of-scope assets before resolution does. The same discipline governs the DNS layer: resolvers are pinned to authorized infrastructure, wildcard domains are detected and normalized (a wildcard record fabricates infinite "live" subdomains, and every naive pipeline I have reviewed reports them as real hosts), and a scope-state file is written per run so the pipeline can later prove what it touched. The deeper lesson drives all of my tooling generally: authorization has to be an engineering constraint, baked into the path of execution, because attention fails exactly when automation does not. A pipeline you cannot accidentally point out of scope is the only kind I will run overnight. The gate itself is boring on purpose:

```
$ recon-pipeline run --scope scope.txt --state run-2026-12-09/
[scope] loaded 4 authorized CIDRs, 2 exclusions
[scope] DROPPED 10.44.9.7             no matching authorized range
[scope] DROPPED promo.partner.corp.lan resolves outside scope: 172.20.4.10
[scope] wildcard detected: *.corp-assets.com -- normalized, 1 candidate
[scope] passed 1821 targets; scope-state written
```

## The operator decision path through a recon run

The pipeline automates the boring parts, but the forks still need a human, and three are traps. Fork one: wordlist size for DNS brute-forcing. The tempting option is the biggest list you carry -- 200,000 names, complete coverage. It is the wrong turn: at the pinned 25 qps, 200,000 names is 2.2 hours per zone per resolver, and the deep half of a mega-list returns little but CDN CNAMEs and NXDOMAIN noise. The ladder is 5,000 core names first, diff the hit rate, and escalate to 50,000 only for zones with real core-pass density. Fork two: when do you stop being passive? The tempting option is staying passive forever because passive is quiet -- wrong in the other direction, because passive sources are days to months stale and the takeover candidate may have been re-registered last Tuesday. The sequence: passive to build the candidate list, then active verification of only the candidates -- one request per dangling record is a rounding error of noise for knowing what is live. Fork three: certificate transparency hits for internal-naming hosts, where the tempting option is to report every SAN as exposure. Wrong turn -- CT logs contain every certificate ever issued, including test ones from years back; the log date matters more than the hostname: a `grafana-int` cert from 2019 is trivia; the same SAN issued last week is same-day review material. Each fork spends either noise or accuracy, and both budgets are real.

## Dangling records are findings, not footnotes

The resolution stage checks live-host status and captures IP addresses and CNAME chains, and dangling records get flagged immediately as takeover candidates. A CNAME pointing at a deprovisioned service is a finding in itself -- an attacker who registers the freed resource on the provider side claims the subdomain and inherits its cookies, its OAuth redirect trust, and its mail reputation depending on the record type. The fingerprints matter at the record level: `*.cloudapp.azure.com` (regional-pool re-issue risk), `*.vercel-dns.com` (deleted project), `*.herokudns.com`, `*.elasticbeanstalk.com`, `*.azurewebsites.net`, plus the generic check of a NXDOMAIN at the provider's own endpoint while the CNAME persists. Most recon tooling reports the CNAME and moves on; this pipeline treats it as a first-class output because, in practice, it is one of the highest-value things passive recon can surface. And where does the low-hanging fruit actually live? Not in clever exploitation. It lives in the gap between what an organization provisioned and what it remembers provisioning -- a gap that only shows up if your tooling looks for it by name.

The same resolution stage is where forgotten infrastructure surfaces generally: hosts that resolve but serve nothing, certificates issued for internal naming conventions on public-facing addresses (the `vpn-int.corp` class of SAN entries), TXT and SRV records that name collaboration tools nobody inventoried. Passive DNS history deepens this -- a record that changed hands repeatedly is a tenant-rotation pattern worth flagging, because each rotation is a chance for a deprovisioning mistake. None of this requires an exploit.

## The churn clock

The model that organizes the diffing work is what I call the churn clock: an attack surface changes at three speeds, and each layer has its own clock you must match with the right cadence. The DNS layer churns fastest -- subdomains appear with marketing campaigns and cloud deploys, on a scale of hours to days, which is why the resolution stage runs weekly at minimum and why the highest-value diffs live there. The certificate layer churns on a 30-to-90-day renewal rhythm -- new issuances surface within a CT log watch within hours, but the meaningful pattern (internal naming on public IPs) develops over weeks. The application layer churns slowest and noisiest -- page content, framework versions, header sets shift with every deploy, and diffing it daily drowns you in deploy noise. The clock model earns its keep in one specific decision: what cadence to run each module at. My default: DNS diff weekly, CT watch continuous (it is passive and cheap), fingerprint diff biweekly, content sweep monthly. The staging-server pattern I describe below is really the churn clock working in reverse -- an asset stood up outside the process churns at DNS speed while its security posture was set at provisioning speed, and nobody's clock is watching it.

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

Run the arithmetic on why 8 x 40 matters: at 8 concurrent connections each taking a mean 300 ms, the raw ceiling is about 26 requests per second, so the 40-per-host-per-minute cap is not even the binding constraint on a single host -- it becomes binding across a shared CDN IP where the pipeline amortizes politeness per host. And the 25 qps DNS cap turns a 50,000-name wordlist into 2,000 seconds, about 33 minutes, which is why the wordlist fork above is a timing decision and not a completeness decision. The budgets also carry an evidentiary function. Because every module's concurrency and rate are logged per run, the pipeline can answer, after the fact, exactly what load it generated against which hosts at which times. When a client blames recon for a service disruption -- and one eventually will -- that record is the difference between a defensible position and an argument. Operational discipline that leaves no record is indistinguishable from luck, and luck is not a reportable control.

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

## Cost accounting: what each module spends in noise

Recon modules are not equally loud; the pipeline's sequencing reflects an explicit noise ledger. DNS brute-forcing is the quietest active stage: at 25 qps against the client's own approved resolvers, it is invisible except to the resolver's query log, which the client authorized. HTTP fingerprinting at 8 connections is a modest bump in access logs -- visible, attributable, defensible while the scope-state file stays current. The loud tiers start at content discovery: a 20,000-path sweep at 20 rps is an hour of uniform 404s that every WAF behavioral rule notices, so it runs only against hosts where JS extraction proved a real application, and last in schedule. The loudest step in the pipeline is takeover-candidate verification followed by registration testing on proof-of-concept providers -- the moment you interact with a provider's control plane as a third party, you have left observation behind, and the pipeline refuses to automate that step; it requires a human holding the engagement's written authorization. Noise is a budget like time, and the sequencing rule is simple: buy everything the quiet modules can buy first, and spend the loud budget only where the quiet modules proved something to spend it on.

## Failure modes and how they announce themselves

Failure one: the DNS stage returns near-zero results for a zone that obviously has hosts. Usual cause is a resolver silently rate-limiting or a firewall dropping UDP 53 -- the tell is latency spiking past 2 seconds on one resolver while a sibling stays fast. Wrong recovery: crank concurrency to "finish faster." Right recovery: drop to one resolver, verify with a known-host control query, and switch to TCP 53 if UDP is being shed. Failure two: wildcard detection misses a lazy wildcard that only answers for pattern-matching names (`staging-*` resolves, everything else NXDOMAINs), the `random12345.domain` probe passes, and the pipeline reports fabricated staging hosts as real. Wrong recovery is dedup after the fact; right recovery is a control probe matching the hit pattern, and treating any zone where controls differ from random names as wildcard-poisoned. Failure three: the HTTP probe reports every host down while the client swears the estate is up -- usually an egress proxy intercepting TLS; the tell is a uniform error class across unrelated providers. Right recovery is a control request to a known-good host from the same box before trusting a "down" verdict. Failure four, the slowest and worst: the diff reports only additions because someone re-ran with a different wordlist, and the "removed" half was never real.

## What repeats

One pattern across the telecom and enterprise work I have done: the single most reliable diff finding is the staging environment someone stood up for a launch and never decommissioned -- same naming convention as production, same certificate authority, weaker authentication, and invisible to every asset inventory because it was provisioned outside the standard process. Day-one recon found it in maybe one engagement out of five. The pipeline watching weekly found it in nearly all of them, usually within two weeks of standing up. The most valuable finding of many engagements did not exist on day one.

Recon is not a phase you complete. It is a diff you maintain -- and the moment your surface map can answer "what changed since last week," you stop doing inventory and start doing surveillance.

## The dialectic: the strongest defense is a hardened asset registry -- and the shadow layer defeats it by design

A registry that is complete, current, and authoritative would end most of this file's findings: dangling records would be deleted at TTL, new subdomains would be expected, cloud deployments would be pre-registered. The shadow layer -- marketing's campaign pages, a developer's preview environment, an acquisition nobody onboarded -- exists precisely outside the registry, and it grows by the same speed the business grows. Can a registry win? Not by discipline alone; it wins by becoming cheaper than not registering. Automated discovery that files pull requests against the registry, DNS-as-code with mandatory review, and the drift report wired into the same ticket queue the platform team already reads -- these turn registration into a side effect of deploying. So the registry is not just an inventory; it is the difference between your defenders' map and the attackers' map, and the attacker's map is assembled continuously while most registries are updated quarterly. Closing that cadence gap is the actual control; everything else in this file is instrumentation for measuring it.

## End-to-end trace: one subdomain from first resolution to escalation

Follow the asset and every fork it hits. (1) Birth -- a preview environment deploys with a generated hostname and a cloud-provider certificate; nothing registers it, and the certificate transparency log notices within the hour. (2) Enumeration -- the passive pass collects the name; the scope filter admits it because the domain matches the client suffix, and the rate limiter schedules its first resolution quietly. (3) Resolve -- the record answers with a cloud IP; the fingerprint module matches the provider and flags "not in client's declared cloud accounts" as a soft anomaly. (4) Corroborate -- the TLS certificate's SANs reference an internal project name, and a commit message in the client's public repo mentions the same preview host; two weak sources agree. (5) Classify -- the pipeline marks it a likely-shadow candidate, not a finding, and schedules a diff against the client's registry export. (6) Diff -- the registry has no such entry; the drift report pings the client POC with the evidence bundle. (7) Verdict -- the client confirms an abandoned experiment with an IAM role still attached; the shadow asset just became the engagement's highest-value finding without a single intrusive packet. Eight steps, one active probe; the escalation was earned by correlation, and the client's fix made their registry permanently better.

## Actor tiers on the same weakness

An opportunistic scanner finds the shadow asset during mass internet scanning, and if it has a vulnerability they sell it in bulk with a thousand others; their discovery is accidental and their window is short. A targeted adversary watches certificate transparency and the client's public repos continuously, and reaches the shadow asset days after birth -- before most internal scan cycles. A well-resourced intrusion set does the quietest thing: they register lookalike hostnames in your namespace's shadow and let typo traffic and misconfigured internal DNS resolve to them. Detection difficulty rises by tier exactly as detection value rises: the registry-diff signal in this file's artifact is the only one that touches all three.

## Detection artifact: new subdomain resolving to cloud infrastructure

```text
# detection_rule: new subdomain on cloud infra
# intent: detect shadow deployments and hostile lookalikes at first resolution
DATA:      CT-log stream + authoritative DNS zone diffs + passive DNS feeds
TRIGGER:   subdomain under owned namespace not in asset registry
ENRICH:    resolve A/AAAA; classify IP owner (cloud provider, CDN, parking)
           fetch TLS cert; extract SAN keywords; correlate with repo/deploy
           systems for a creating identity
ALERT-A:   new + cloud IP + no registry entry + no deploy identity -> P2
           (shadow asset; also the standard hostile-lookalike shape)
ALERT-B:   new + no resolution (NXDOMAIN) after prior resolution -> P4
           (dangling record; takeover candidate; fix DNS, no page)
SUPPRESS:  names matching documented CI preview patterns with valid deploy IDs
TUNE:      weekly against deploy events; rising SUPPRESS misses = shadow growth
```

One rule, two threats: it is simultaneously the shadow-layer sensor and the subdomain-takeover tripwire, and both readings derive from the same registry diff.

## What I would hunt next

Two extensions. First: churn-rate forecasting -- the pipeline's diff history is a time series of namespace change; forecasting next quarter's churn would let DNS and registry teams size their review capacity to reality instead of to last year's budget line. 

## Proof of concept

v5-poc/recon-automation-poc.py snapshots per-host response state (status, Server header, body hash) into JSON and diffs each run against the last -- the property that makes recon output usable twice. The diff core:

```python
old = prev.get(key)
if old is None:
    print("[new  ] %s first seen this run" % key)
elif old == now[key]:
    print("[same ] %s unchanged" % key)
elif old.get("hash") != now[key]["hash"]:
    print("[churn] %s body-hash changed" % key)
```

Expected output: `[same ]`/`[churn]`/`[new  ]`/`[gone ]` lines per target, then a `[state]` line confirming the snapshot write. Run twice with a changed index between runs and the churn line fires.

## The lab

v5-lab/recon-automation-lab.yml brings up two nginx targets and a persistent state volume; the file comments show the one-liner that flips a target's index between runs.

---

**Hasan Adibara** -- Pentest Team Lead (MTN Irancell), Red Team Operations, Web & Network Penetration Testing. PTES / OWASP / MITRE ATT&CK.
