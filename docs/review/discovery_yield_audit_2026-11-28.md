# Discovery-yield audit: Renata search `search-20261128T053817Z-30f043` (2026-11-28)

Scope: saved records only (trace, session, results, saved listing pool, saved posting text, profile). No model call,
search, board fetch, document generation or change to any disposition. Paid execution stayed OFF. Account
identifiers and local paths are omitted; the run is identified by its run ID.

## The bottleneck

**The shortlist, not the model's judgement or the budget's safety margin, decided this search.**

1. **The title ranker cannot tell Renata's occupation from generic words.**
   - Her work titles are stored as "Role | Employer, City | dates". `profile_terms` only splits on "—", so month
     names, place names and employer fragments became *core* terms. The role-focus words "detailed master career
     profile" became core terms too.
   - Plain collisions followed: "Inventory **Contr**ol" matches "**Contr**act", "Tri-**Count**y" matches
     "**Count**ry", and "**part**-time retail **sales**" matches "Seasonal Sales Associate, **Part**-Time".
   - "manager" is a stop word, so "Operations Manager | Atlanta Warehouse" scores 3 while "Contract Operations"
     scores 6.
   - The core part of the score is capped at two hits (6 points), so any two generic core words reach it: **68
     listings tie at score 6**. Ties are broken **alphabetically by
     employer**, and "Anduril Industries" (2,484 of the 5,107 pool listings) sorts first.
   - Result: positions 8–30 of the shortlist are all Anduril, and 27 of the 108 offered summaries were Anduril.
2. **Most paid assessments went to clearance-bound defense roles.**
   - The model read the top of each batch: 9 Anduril and 2 Palantir postings out of 15.
   - Every one of those 11 was decided by U.S.-person or clearance status, or by defense or hardware experience.
   - They cost **$0.121 of $0.220 (55%)**.
   - After the first U.S.-person question, a second identical question was refused as a duplicate. The model then
     skipped or abandoned eligibility-dependent jobs instead of attaching them to the pending question.
3. **Each assessment is expensive, and its full text stays in context.**
   - Decision arguments and their echoed outputs make up 65% of the final context.
   - Input grew from 2,785 to 29,824 tokens per request.
   - Five refused calls cost $0.029.

The stop itself was mostly genuine spend: $0.219884 of the $0.25 share. The conservative reservation withheld only
the last $0.030, about 5 requests or 2 assessments at the observed rate.

The records cannot establish how many of the never-reached listings Renata would qualify for: their full text was
never fetched, and this audit adds no network requests. The "plausible missed opportunities" below are
**candidates for investigation**, not verified matches.

## 1. Funnel

See table A. The pool step is deterministic: every U.S. or unknown-location listing is title-scored against the
profile, and a score of 0 drops the listing. Batches are 12 summaries, at most 3 per employer first, in rank order.
No posting was offered or read twice.

- **Stop:** `budget_exhausted`. "Request needs up to $0.0327; the search's discovery share ($0.25 per search) has
  $0.0301 left."
- **Remaining:** 870 shortlisted candidates had not been offered.
- **Spend:** discovery used $0.219884 actual (44 requests, all known, $0 uncertain).

## 2. The 15 postings read (14 decided)

Initial rank is the position in the 978-listing shortlist. Requirements are quoted from the saved posting text.
Evidence refs are Renata's records. "Model" is the LIVE Scout's recorded decision.

| Job | Employer | Rank | Hard requirements that decided it | Relevant Renata evidence | Model | Current | Audit verdict |
|---|---|---:|---|---|---|---|---|
| Associate, DashMart Supply Chain Profitability S&O | DoorDash | 1 | Six "We're excited about you" bullets, all stated as required. Two matter: "You are AI native… used AI tools like Claude, Cursor…" and "You have 1-3+ years of experience. You've succeeded at expanding businesses…" | SQL, Power BI, process improvement (job-01–03, proj-02). No AI-tool use, and no business expansion or growth, anywhere in the profile | recommended (fit strong; the model's own material gap: "AI-native tool usage is not documented") | **held**: the expansion half of the last bullet was never assessed | **Ambiguous / likely error by the model**: it recommended while stating a gap on a required bullet. The AI bullet escaped the gate (`is_material` treats it as a trait). The hold is defensible. See §2a |
| Inventory Control Supervisor | Anduril | 8 | "3+ years… inventory control, warehouse management, or materials management **in a manufacturing environment**"; "Must be a U.S. Person" | job-01, job-02 (retail distribution centre, not manufacturing) | question: U.S. person | needs answer | **Ambiguous**: the question is justified (legal eligibility). But "manufacturing environment" was marked met on retail-DC evidence, so it was over-credited |
| Inventory Control Supervisor, Materials | Anduril | 9 | 3+ yrs "within an aerospace, defense, or high-volume hardware manufacturing environment"; U.S. Person | Same; the model itself marked the environment item not established | question refused (duplicate of the pending question), then left undecided | read, undecided | **Mechanism gap**: a genuine environment gap should have made this a skip, but the model moved on without deciding |
| Lead Analyst, Pricing Operations | Anduril | 10 | 8+ yrs proposal/pricing; FAR/DFARS/TINA; ProPricer; Secret clearance | None | skipped | skipped | **Supported**: genuinely absent |
| Operations & Logistics Associate | Anduril | 13 | "Ability to work proficiently… in multiple connecting systems (Oracle ERP, Odoo, Salesforce, JIRA, Slack)"; "Ability to obtain and maintain a U.S. Secret security clearance" | WMS (RF picking, yard), TMS, Excel, SQL (skill-02, skill-03) | skipped | skipped | **Likely error**: an "ability to work in" systems item was treated as an absent credential, so transferable systems use was dismissed. Clearance *eligibility* is a legal-eligibility unknown, and the same question was already pending |
| Operations Analyst – US Government | Palantir | 54 | "Ability and willingness to obtain a US security clearance at the Top Secret designation"; travel 25-50% | Not addressable from the profile | skipped (the first attempt was refused: `accepted_by_preference` used for travel) | skipped | **Ambiguous**: eligibility is unknown rather than absent. Top Secret involves more than citizenship, so a skip is defensible |
| Operations & Logistics Associate, AIS | Anduril | 14 | "**Currently possesses** … an active U.S. Secret security clearance" | None | skipped | skipped | **Supported**: an active clearance is a held credential and is absent from a comprehensive profile |
| Operations Analyst, Hardware Platform Operations | Anduril | 16 | Required: degree; 1+ yr analytical/strategic ops; "U.S. Person status required". **Top Secret is listed under PREFERRED** | edu-01, job-01, job-03, proj-02 (the model marked every substantive item met) | skipped ("strong operational/analytical fit, but the required U.S. Person status… blocks recommendation") | skipped | **Likely error**: a preferred clearance was recorded as a hard requirement, and the only hard blocker was the already-pending U.S.-person question. It should have been "needs answer" |
| Procurement Operations Analyst | Palantir | 58 | "At least 4 years of finance operations experience" | None (operations, not finance) | skipped | skipped | **Supported** |
| Operations Analyst, Mission Engineering (Active Clearance) | Anduril | 17 | Active Secret; AFSIM; science/engineering field; MS&A | None | skipped | skipped | **Supported** |
| Senior Manager, Inventory Control (Multi-Site) | Anduril | 20 | 7+ yrs in manufacturing/defense with 3+ multi-site; 3PL management; ITAR/EAR; teams of 15+ across sites | Single-site DC, about 110 associates (job-01); no 3PL or ITAR | skipped | skipped | **Supported** |
| Senior Ops & Logistics Associate, Arsenal-1 | Anduril | 21 | 5+ yrs leading domestic and international logistics via commercial air; hardware/BOMs; Secret eligibility | LTL lane-cost analysis (job-03); no air freight or BOMs | skipped | skipped | **Supported** |
| Associate, S&O, Merchant Onboarding & Experience | DoorDash | 102 | Nine "about you" bullets (process building, SQL, cross-functional work, communication) | job-01–03, proj-01–02 | recommended | eligible | **Supported**: confirmed by the CLEAR package |
| Operational Excellence Lead | Formlabs | 111 | "Experience developing and managing budgets (including capital budget justification)…" (required) | None: "budget" appears nowhere in the profile | recommend refused (inconsistent), then skipped | skipped | **Supported** |
| Manager, Operations Program Management | Samsara | 126 | 7+ yrs ops program management/NPI in hardware manufacturing; hardware launches | None | skipped (the first attempt was refused: `accepted_by_preference` for travel) | skipped | **Supported** |

**Summary of the 15:**
- 10 supported.
- 2 likely errors (Operations & Logistics Associate; Hardware Platform Operations).
- 3 ambiguous (DashMart; Inventory Control Supervisor; Palantir Operations Analyst – US Government).
- 1 left undecided by a mechanism gap (Inventory Control Supervisor, Materials).

**The checklist questions:**
- **Job duties mistaken for required prior experience?** None found. Duty headings were not gated.
- **Preferred treated as mandatory?** Once: the Top Secret clearance at Hardware Platform Operations.
- **Transferable skills dismissed?** Once: "ability to work in" a systems stack.
- **Required qualifications genuinely absent?** Yes, in 10 of the read postings.
- **Missing assessment causing a hold?** Yes, DashMart (§2a).
- **Legal-eligibility questions justified?** The single question is justified. Its duplicate refusal then pushed
  three eligibility-dependent jobs into skip or undecided.
- **Multiple constraints making a question pointless?** At Pricing Lead, Mission Engineering, Multi-Site,
  Arsenal-1, Procurement and Samsara, several requirements are absent, so no single answer could change the
  outcome. Skips are right there.

### 2a. The held recommendation (DashMart)

- **Exact item:** "You have 1-3+ years of experience. You've succeeded at expanding businesses (whether in tech,
  retail, operations, strategy, consulting, banking, or a related experience)."
- **Evidence:** none in the profile for expanding a business. "expan", "growth" and "launch" do not occur. The
  1-3+ years half is met.
- **Why it was not resolved:**
  - At step 4 the recommendation was refused, and the refusal named this bullet.
  - At step 5 the model split it and covered only "You have 1-3+ years of experience." The keyword matcher does not
    pair that line with the full bullet, so the bullet stays uncovered.
  - The gate warns only **once per posting** (`omission_warned`). On the second attempt it accepted, and the
    observation said `recorded: "recommended"`, `recommendations_so_far: 1`. The uncovered item sat only inside the
    brief's `unassessed_requirements`, with no "held" wording.
  - The context was then compacted. The model believed it had a recommendation and never returned to the job.
- **Separately:** the "AI native" bullet is classed as non-material (a trait), so it never gates, even though the
  model itself named it as the material gap.

## 3. Shortlist quality

See tables B and C.

- **Employer dominance:** Anduril is 49% of the pool (2,484 of 5,107), 26 of the 68 score-6 ties, 48 of the top 108
  ranked listings, and 27 of the 108 offered. The per-batch cap of 3 per employer limited it, but the first three
  slots of every batch were Anduril, because ties sort by employer name.
- **Wrong role families and keyword collisions:**
  - "Contract Operations" ×4 (Palantir) and "Senior Technical Recruiter … (Contract)" ×2 came from `contr` (Inventory
    Control).
  - "(Seasonal Sales Associate, Part-Time) Editor" ×4 came from `part` and `sales` (her part-time retail job).
  - "Director of Country Operations, Kigali" came from `count` (Tri-County).
  - "Master NDE Inspector" ×2 and "Production Master Data Analyst" came from `maste` ("master career profile").
  - "Technical Sales Representative (May 2027 Grad)" came from `may` (a month in a date line).
  - "Instrumentation and Controls Engineer" ×2 came from `contr`.
- **Broad generic terms overwhelming specific ones:** `opera` matched 370 shortlisted titles, `analy` 163 and `contr`
  144. Any two of these reach the score-6 maximum, the same score as "Inventory Control Supervisor".
- **Seniority mismatch:** the senior penalty applies only below 6 years of experience. Renata has about 11, so
  "Senior Manager", "Staff" and "Director" titles were not penalised. That is reasonable, but nothing favours her
  actual level either.
- **Duplicates:** same-title, multi-location listings used batch slots (see the note under table C). 11 of the 108
  offered slots repeated an exact title already offered (14 if the four Glossier seasonal-editor variants count as
  one title).
- **Relevant roles ranked below weak ones:** Flexport's "Operations Manager | Atlanta Warehouse" ranked #367, and
  "Operations Manager / Senior Operations Manager | San Bernardino/Phillipsburg Warehouse" #491–#493, all with score
  3 and the last three with location "unknown". "Faire Warehouse GM", "Thrive Market Area Manager – Frozen
  Fulfillment" and "Relativity Manager, Materials Management" scored **0** and never entered the shortlist:
  "fulfillment" is not in her vocabulary (she writes "distribution centre"), "warehouse" is only a supporting term,
  and "manager" is a stop word.
- **Unread offered candidates:** the model left these in batches:
  - Flexport "Analyst, Transportation & Supply Chain Strategy" (#2, batch 1), arguably the closest title to her
    transportation-analysis background;
  - Anduril "Logistics Analyst" (#12);
  - DoorDash "Sr. Associate, Dasher & Logistics – Regional Operations (Parcel)" (batch 4);
  - Zipline "Business Operations Manager, Supply Chain" (batch 5);
  - DoorDash "Manager, Dasher & Logistics – Capacity Planning" (batch 7).

**Plausible missed opportunities (candidates for investigation only):** no full text was saved for any of these, so
none is verified.
- **Flexport:** Operations Manager (Atlanta, San Bernardino and Phillipsburg warehouses); Senior Operations Manager
  (Phillipsburg); Analyst, Transportation & Supply Chain Strategy.
- **Faire:** Warehouse GM; Strategy & Operations Senior Lead, Fulfillment.
- **Thrive Market:** Area Manager – Frozen Fulfillment.
- **DoorDash:** Fulfillment Strategy & Operations (Associate Manager, Senior Associate, Senior Manager); Dasher &
  Logistics Capacity Planning and Regional Operations (Parcel).
- **Zipline:** Business Operations Manager, Supply Chain.
- **Relativity Space:** Manager, Materials Management.
- **Misfits Market:** Inventory Lead.

## 4. Where the 44 requests went

See table D for every request.

| Purpose | Requests | Actual $ | Share |
|---|---:|---:|---:|
| Shared: batches (`next_candidates`) | 9 | 0.030901 | 14% |
| Shared: evidence (`get_candidate_evidence`, once) | 1 | 0.001419 | 1% |
| Per job: `read_posting` | 15 | 0.074044 | 34% |
| Per job: accepted decisions (11 skips, 2 recommendations, 1 question) | 14 | 0.084297 | 38% |
| Per job: refused decisions | 5 | 0.029223 | 13% |
| **Total** | **44** | **0.219884** | |

- **Per job:**
  - Directly attributable cost (read plus decisions, including refusals) averages **$0.0125** per job read (range
    $0.0078–$0.0251).
  - With the shared $0.0323 spread evenly over the 14 decided jobs, it is **$0.0157 per decided job**. The shared
    cost is not tied to any one job, so the even split is only an average, not an attribution.
- **Repeated retrieval or searches:** none. The evidence was retrieved once, no posting was read twice, and no batch
  was repeated.
- **Invalid calls (5):**
  - Two used `accepted_by_preference` for travel, which the schema allows only for location.
  - One repeated the pending U.S.-person question.
  - One recommendation omitted required bullets (the warning).
  - One recommendation contradicted the model's own "not established" (Formlabs).
- **Unused information:** 108 batch summaries were shown and 15 read; 93 summaries (about 27,000 of the 31,062 batch characters) were shown and never acted on. Compaction later keeps only the undecided rows of each batch.
- **Batches instead of available candidates?** Yes. After each batch the model read 1–3 postings, usually the first
  Anduril rows, then asked for the next batch while 10–11 undecided candidates remained (`context_compaction`
  records "undecided": 10–11). It favoured the top of each batch, which is Anduril because of the alphabetical
  tie-break.

## 5. Context growth, caching and reservations

- **Fixed part:** instructions, tool definitions and the first message are about 2,785 tokens (request 1).
  Evidence adds about 2,500 tokens (request 3: 6,144).
- **Growth:** each assessment then adds roughly 1,000–2,000 tokens net, up to 29,824 input tokens at request 43.
- **Final context composition (89 items, about 109,000 characters, after compaction):**

| Source | Characters | Share |
|---|---:|---:|
| Model decision arguments (skip/recommend/ask: the requirement lists the model writes) | 40,410 | 37% |
| Decision outputs echoed back (each skip or recommendation repeats the full requirement list) | 31,043 | 28% |
| Full posting text still present (after compaction elided 131,191 characters across 14 decided postings) | 12,251 | 11% |
| Candidate evidence (no saved answers for Renata) | 9,752 | 9% |
| Batch summaries (compacted to undecided rows) | 7,627 | 7% |
| Other calls and the first message | 8,171 | 7% |

- **Trimming that actually happened:** decided postings' text is elided (14 compaction events) and old batches are
  reduced to undecided rows. Decision arguments and outputs are never compacted.
- **Caching:** 612,480 of 768,757 input tokens (80%) were cached. Request 32 had a cache miss (0 cached of 20,736),
  costing $0.016070, about 3× a typical request.
- **Reservations versus actual spend:** each request reserves a conservative upper bound before sending. Summed
  bounds were $1.11 against $0.22 actual (median 5.5× the actual cost of each request). Reservations are released
  after usage is known, so they limit only the next request, not cumulative spend.
- **The stop:** the run stopped with $0.0301 left when the next bound was $0.0327. At the recent actual cost of
  about $0.005 per request, the margin withheld about 5 requests, roughly 2 assessments. **The stop was mainly
  genuine spend; the reservation margin is a minor factor and should not be reduced.**

## 6. Candidate and catalog fit

- **Renata's profile:** a distribution-centre operations manager with inventory-control and transportation-analysis
  history and about 11 years of experience, in Columbus, Ohio, with no clearance documented.
- **The catalog:** 24 boards, mostly technology companies.
  - Anduril alone is 49% of the U.S./unknown pool, and Anduril plus Palantir 53%. Most of their operations and
    logistics roles require U.S.-person status, a clearance or defense experience.
  - A title-pattern count (warehouse, distribution, fulfillment, inventory, logistics, transportation, supply chain,
    operations manager or analyst, excluding engineers, sales and recruiters) finds 182 of 5,107 listings (3.6%).
    103 of them are Anduril or Palantir, leaving about 79 at other employers.
- **The limitation is real.** The catalog has few distribution-centre management roles, and those sit at Flexport,
  Faire, Thrive Market, Misfits Market and DoorDash.
- **But the search never reached most of them:** of the 79 non-defense occupation-relevant listings, 16 were
  offered and 1 was read (DashMart).
- **Fourteen assessments cannot show that only one suitable job exists.** The records show the search spent most
  assessments outside her occupation, not that her occupation is absent.

## 7. Recommended fixes, in priority order

Nothing below is implemented. No budget, model or allowance change and no paid run is proposed.

### 1. Fix the shortlist (ranking only; the model still decides fit)

- **Problem:** polluted core terms (dates, places, employer names, profile-meta words), substring collisions
  (`contr`, `count`, `part`, `maste`, `may`), "manager" ignored, occupational synonyms missing, and a capped score
  that yields a 68-way tie broken alphabetically, so one employer dominates.
- **Change:**
  - Build core terms from the role words only: strip "| Employer, City | dates" segments and month and year tokens,
    and drop meta words from the role focus.
  - Score whole words rather than 5-letter prefixes for core terms.
  - Keep "manager" and "supervisor" as role nouns that match the candidate's held roles.
  - Add a small, documented occupational synonym set for ranking only (distribution centre ↔ fulfillment ↔
    warehouse ↔ DC).
  - Break ties by spreading across employers (round-robin within a score tier), not by name.
  - Collapse same-title multi-location listings into one summary that lists its locations.
- **Why:** occupation-relevant roles would move from #300–#500 or score 0 into the first batches, and defense roles
  would no longer fill every batch's first slots.
- **Offline check:**
  - Before changing code, write a labelled reference list of occupation-relevant and clearly irrelevant titles from
    the saved `listing_pool.json`.
  - Then compare rank positions before and after, for Renata **and** for Dana and the other profiles, so the change
    is not tuned to one candidate.
  - Also add unit tests for the term extraction.
- **Still needs a bounded live test:** whether better candidates lead the model to more eligible recommendations
  per dollar.
- **Risk:** hand synonyms can overfit. Diversity across employers can push a genuinely better same-employer listing
  down a batch.

### 2. Handle legal-eligibility unknowns once per candidate, not once per job

- **Problem:** 11 of 15 reads were defense postings ($0.121) where U.S.-person or clearance status, or defense
  experience, decided the outcome. After one pending U.S.-person question, a repeat was refused, and the model
  skipped or left undecided jobs whose only hard blocker was that same unknown (two likely errors, one undecided
  job).
- **Change:**
  - Let the Scout record a job as awaiting an already-pending question (attach it to the existing memory question).
    The model still chooses whether the question is the deciding issue.
  - Show employer-level facts already observed in this search's reads in the batch summaries, e.g. "3 of 3 read
    Anduril postings required U.S.-person status". These are facts, not filters.
- **Why:** eligibility-dependent jobs keep their place instead of being skipped. The model can also deprioritise an
  employer whose observed postings all depend on an unknown it can't resolve.
- **Offline check:** scripted Scout runs over the saved posting text. A second job attaches to the pending question,
  one answer updates every attached job, and nothing is attached without the model's call.
- **Still needs a bounded live test:** whether the model uses the attachment correctly and reads fewer blocked
  postings.
- **Risk:** the employer facts could become an implicit filter. Keep them factual and per search.

### 3. Make each assessment cheaper and its result unambiguous

- **Problem:** decision arguments and echoed outputs are 65% of the final context and are never compacted. Five
  refused calls cost $0.029. One acceptance reported "recommended" for a job that is held.
- **Change:**
  - After a decision is accepted, compact the call's argument and output in the model input to a one-line record
    (posting, disposition, the unresolved items). The trace keeps everything.
  - Stop echoing the requirement list in skip and recommendation outputs.
  - When an acceptance leaves required items unassessed, say so plainly in the observation ("recorded as held: …
    not assessed").
  - State in the tool schema that `accepted_by_preference` is for location conditions only.
- **Why:** per-request input would grow by about 100 tokens per decision instead of about 1,500. Fewer refusals
  would follow, and the model would know which recommendations count.
- **Offline check:** run the compaction over the saved `scout_session.json` input items and measure the size
  reduction. Use scripted tests for the held-acceptance wording and the schema refusal.
- **Still needs a bounded live test:** actual cost per assessment and whether decision quality holds when earlier
  reasoning is compacted.
- **Risk:** compacting earlier decisions removes context the model might use for consistency across similar
  postings. A one-line record keeps the outcome.

**Not recommended:** raising budgets, reducing the reservation margin, changing the model, enriching Renata's
profile, or tightening the screening rules. The records point to retrieval and context, not to those.

## Data tables

### A. Funnel (computed from saved records)

| Stage | Count | Filter applied | Source |
|---|---:|---|---|
| Fetched listings | 5713 | none (24 boards, all read) | results.json counts |
| Outside U.S. removed | 606 | location parser: clearly non-U.S. | results.json |
| U.S./unknown pool | 5107 | ‑ | listing_pool.json |
| Title-matching shortlist | 978 | score_title > 0 (title stems vs profile stems) | recomputed; equals 978 in the Scout's first message |
| Offered in batches | 108 unique (0 repeats) | 9 batches × 12, max 3 per employer, then by rank | trace next_candidates |
| Read in full | 15 unique (0 repeats) | the model's choice | trace read_posting |
| Decided | 14 | 1 read posting left undecided (question refused as duplicate) | results.json |
| Recommended (by the model) | 2 | | |
| …currently eligible | 1 | DashMart held: one required bullet never assessed | current state |
| Questions | 1 | U.S.-person status (Anduril) | |
| Skipped | 11 | | |

### B. Shortlist score distribution

| Score | Listings | Of which Anduril |
|---:|---:|---:|
| 8 | 2 | 0 |
| 7 | 3 | 1 |
| 6 | 68 | 26 |
| 5 | 10 | 6 |
| 4 | 45 | 15 |
| 3 | 397 | 164 |
| 2 | 69 | 36 |
| 1 | 384 | 202 |

Employers among the 108 offered: Anduril Industries 27, DoorDash 23, Palantir 16, Faire 6, Relativity Space 6, Formlabs 5, Zipline 5, Glossier 4, Motive 4, Samsara 4, Flexport 2, Oscar Health 2, Misfits Market 2, Nuro 1, Grove Collaborative 1.

Employers in the pool (U.S./unknown): Anduril Industries 2484, Relativity Space 405, DoorDash 400, Zipline 290, Formlabs 243, Palantir 239, Samsara 204, Oscar Health 178, …

### C. Top 30 of the shortlist (the order the batches drew from)

| # | Score | Core stems | Supporting stems | Employer | Title | Location | What happened |
|---:|---:|---|---|---|---|---|---|
| 1 | 8 | opera, profi | chain, suppl | DoorDash | Associate,  DashMart - Supply Chain Profitability Strategy & Operation | New York, NY; San Francisco, | batch 1; read → recommended |
| 2 | 8 | analy, trans | chain, suppl | Flexport | Analyst, Transportation & Supply Chain Strategy | Atlanta, Georgia, United Sta | batch 1 |
| 3 | 7 | analy, opera | plann | Anduril Industries | Data Analytics Lead, Corporate Planning & Operations | Costa Mesa, California, Unit | batch 1 |
| 4 | 7 | opera, super | area | Faire | Brand Operations, Process Area Supervisor | Chicago, IL | batch 1 |
| 5 | 7 | opera, super | shift | Nuro | Shift Supervisor, On-Road Operations | California - SF | batch 1 |
| 6 | 6 | analy, opera |  | Anduril Industries | AFSIM Operations Analyst, Mission Engineering, Air Dominance & Strike, | Ashville, Ohio, United State | batch 1 |
| 7 | 6 | analy, opera |  | Anduril Industries | Business Operations Analyst, Connected Warfare | Seattle, Washington, United  | batch 1 |
| 8 | 6 | contr, inven, super |  | Anduril Industries | Inventory Control Supervisor | Quonset, Rhode Island, Unite | batch 2; read → needs_answer |
| 9 | 6 | contr, inven, super |  | Anduril Industries | Inventory Control Supervisor, Materials | Santa Ana, California, Unite | batch 2; read → undecided |
| 10 | 6 | analy, opera |  | Anduril Industries | Lead Analyst, Pricing Operations | Costa Mesa, California, Unit | batch 2; read → skipped |
| 11 | 6 | analy, opera |  | Anduril Industries | Lead Analyst, Pricing Operations | Washington, District of Colu | batch 3 |
| 12 | 6 | analy, logis |  | Anduril Industries | Logistics Analyst | Costa Mesa, California, Unit | batch 3 |
| 13 | 6 | logis, opera |  | Anduril Industries | Operations & Logistics Associate | Costa Mesa, California, Unit | batch 3; read → skipped |
| 14 | 6 | logis, opera |  | Anduril Industries | Operations & Logistics Associate, AIS | Santa Ana, California, Unite | batch 4; read → skipped |
| 15 | 6 | logis, opera |  | Anduril Industries | Operations & Logistics Associate, Arsenal -1 | Ashville, Ohio, United State | batch 4 |
| 16 | 6 | analy, opera |  | Anduril Industries | Operations Analyst, Hardware Platform Operations | Costa Mesa, California, Unit | batch 4; read → skipped |
| 17 | 6 | analy, opera |  | Anduril Industries | Operations Analyst, Mission Engineering, Air Dominance & Strike, Activ | Ashville, Ohio, United State | batch 5; read → skipped |
| 18 | 6 | analy, maste |  | Anduril Industries | Production Master Data Analyst | Costa Mesa, California, Unit | batch 5 |
| 19 | 6 | contr, super |  | Anduril Industries | Quality Control Supervisor | Costa Mesa, California, Unit | batch 5 |
| 20 | 6 | contr, inven |  | Anduril Industries | Senior Manager, Inventory Control (Multi-Site) | Waltham, Massachusetts, Unit | batch 6; read → skipped |
| 21 | 6 | logis, opera |  | Anduril Industries | Senior Operations & Logistics Associate, Arsenal-1 | Ashville, Ohio, United State | batch 6; read → skipped |
| 22 | 6 | analy, opera |  | Anduril Industries | Senior Operations Analyst, Mission Engineering, Air Dominance & Strike | Costa Mesa, California, Unit | batch 6 |
| 23 | 6 | logis, opera |  | Anduril Industries | Senior Operations and Logistics Associate | Ashville, Ohio, United State | batch 7 |
| 24 | 6 | opera, super |  | Anduril Industries | Senior Supervisor, Manufacturing Operations, Sentry | Irvine, California, United S | batch 7 |
| 25 | 6 | contr, logis |  | Anduril Industries | Senior Technical Recruiter, Global Logistics (Contract) | Costa Mesa, California, Unit | batch 7 |
| 26 | 6 | contr, opera |  | Anduril Industries | Senior Technical Recruiter, Manufacturing Operations (Contract) | Costa Mesa, California, Unit | batch 8 |
| 27 | 6 | analy, opera |  | Anduril Industries | Staff Operations Analyst, Mission Engineering, Air Dominance & Strike, | Costa Mesa, California, Unit | batch 8 |
| 28 | 6 | opera, super |  | Anduril Industries | Supervisor, Manufacturing Operations, Core Tech | Santa Ana, California, Unite | batch 8 |
| 29 | 6 | opera, super |  | Anduril Industries | Supervisor, Manufacturing Operations, Electromagnetic Warfare | Irvine, California, United S | batch 9 |
| 30 | 6 | opera, super |  | Anduril Industries | Supervisor, Manufacturing Operations, Intelligence Systems | Santa Ana, California, Unite | batch 9 |

Read postings by shortlist position: #1 (DoorDash), #8 (Anduril), #9 (Anduril), #10 (Anduril), #13 (Anduril), #54 (Palantir), #14 (Anduril), #16 (Anduril), #58 (Palantir), #17 (Anduril), #20 (Anduril), #21 (Anduril), #102 (DoorDash), #111 (Formlabs), #126 (Samsara).

Same-title listings among the 108 offered (multi-location postings): Glossier "(Seasonal Sales Associate, Part-Time) Editor" ×4; Palantir "Contract Operations" ×4; Anduril Industries "Lead Analyst, Pricing Operations" ×2; DoorDash "Manager, Sales Strategy & Operations" ×2; Palantir "Operations Analyst - US Government" ×2; Palantir "Operations Analyst - US Government Security" ×2; Palantir "Procurement Operations Analyst" ×2; Palantir "Site Reliability Operations Analyst - Legal" ×2; Formlabs "Operational Excellence Lead" ×2; Palantir "Supply Chain Security Analyst" ×2.

### D. All 44 requests

| Step | Action | Posting | Input | Cached | Output / reasoning | Actual $ | Reserved upper bound $ | Result |
|---:|---|---|---:|---:|---:|---:|---:|---|
| 1 | next_candidates |  | 2,785 | 0 | 37 / 0 | 0.002255 | 0.0211 | batch 1: 12 summaries |
| 2 | get_candidate_evidence |  | 3,648 | 2,304 | 53 / 12 | 0.001419 | 0.0125 | 23 evidence records |
| 3 | read_posting | DoorDash: Associate,  DashMart - Supply Chain Pr | 6,144 | 2,304 | 69 / 15 | 0.003363 | 0.0186 | full posting text |
| 4 | recommend_posting | DoorDash: Associate,  DashMart - Supply Chain Pr | 8,424 | 4,480 | 595 / 143 | 0.005972 | 0.0212 | REFUSED: the posting states hard requirement(s) your assessment does not cover: You’re equally comfortable operating at |
| 5 | recommend_posting | DoorDash: Associate,  DashMart - Supply Chain Pr | 9,017 | 6,912 | 722 / 83 | 0.005346 | 0.0155 | recorded recommended |
| 6 | next_candidates |  | 8,447 | 4,480 | 51 / 14 | 0.003541 | 0.0195 | batch 2: 12 summaries |
| 7 | read_posting | Anduril: Inventory Control Supervisor | 8,655 | 2,304 | 84 / 23 | 0.005314 | 0.0172 | full posting text |
| 8 | ask_candidate | Anduril: Inventory Control Supervisor | 10,935 | 7,552 | 619 / 78 | 0.005889 | 0.0233 | recorded needs_answer |
| 9 | read_posting | Anduril: Inventory Control Supervisor, Material | 9,892 | 7,552 | 68 / 10 | 0.002627 | 0.0193 | full posting text |
| 10 | ask_candidate | Anduril: Inventory Control Supervisor, Material | 11,856 | 9,600 | 610 / 67 | 0.005157 | 0.0228 | REFUSED: the same question is already waiting for the candidate's answer on another job (mem-eb4a54fa3b, Inventory Cont |
| 11 | read_posting | Anduril: Lead Analyst, Pricing Operations | 12,462 | 9,600 | 105 / 50 | 0.003339 | 0.0182 | full posting text |
| 12 | skip_posting | Anduril: Lead Analyst, Pricing Operations | 14,611 | 12,160 | 691 / 93 | 0.005860 | 0.0256 | recorded skipped |
| 13 | next_candidates |  | 13,780 | 12,160 | 63 / 22 | 0.002410 | 0.0228 | batch 3: 12 summaries |
| 14 | read_posting | Anduril: Operations & Logistics Associate | 14,061 | 7,552 | 92 / 33 | 0.005862 | 0.0212 | full posting text |
| 15 | skip_posting | Anduril: Operations & Logistics Associate | 15,717 | 12,288 | 491 / 204 | 0.005703 | 0.0246 | recorded skipped |
| 16 | read_posting | Palantir: Operations Analyst - US Government | 14,759 | 12,288 | 83 / 10 | 0.003148 | 0.0212 | full posting text |
| 17 | skip_posting | Palantir: Operations Analyst - US Government | 16,554 | 14,464 | 246 / 94 | 0.003759 | 0.0253 | REFUSED: requirements[1] ('Ability to travel 25-50%.'): accepted_by_preference applies only to a location condition (re |
| 18 | skip_posting | Palantir: Operations Analyst - US Government | 16,778 | 14,464 | 171 / 52 | 0.003590 | 0.0204 | recorded skipped |
| 19 | next_candidates |  | 15,372 | 14,464 | 48 / 14 | 0.001982 | 0.0209 | batch 4: 12 summaries |
| 20 | read_posting | Anduril: Operations & Logistics Associate, AIS | 15,623 | 12,288 | 71 / 11 | 0.003742 | 0.0224 | full posting text |
| 21 | skip_posting | Anduril: Operations & Logistics Associate, AIS | 17,285 | 14,336 | 303 / 18 | 0.004650 | 0.0258 | recorded skipped |
| 22 | read_posting | Anduril: Operations Analyst, Hardware Platform  | 16,318 | 14,336 | 75 / 14 | 0.002899 | 0.0223 | full posting text |
| 23 | skip_posting | Anduril: Operations Analyst, Hardware Platform  | 18,856 | 14,336 | 478 / 95 | 0.006616 | 0.0299 | recorded skipped |
| 24 | next_candidates |  | 17,208 | 14,336 | 76 / 33 | 0.003571 | 0.0242 | batch 5: 12 summaries |
| 25 | read_posting | Palantir: Procurement Operations Analyst | 17,440 | 14,336 | 101 / 28 | 0.003858 | 0.0237 | full posting text |
| 26 | skip_posting | Palantir: Procurement Operations Analyst | 19,094 | 16,384 | 359 / 30 | 0.004877 | 0.0267 | recorded skipped |
| 27 | read_posting | Anduril: Operations Analyst, Mission Engineerin | 18,251 | 16,384 | 112 / 48 | 0.003133 | 0.0239 | full posting text |
| 28 | skip_posting | Anduril: Operations Analyst, Mission Engineerin | 19,966 | 16,384 | 476 / 41 | 0.006057 | 0.0279 | recorded skipped |
| 29 | next_candidates |  | 19,250 | 16,384 | 71 / 32 | 0.003698 | 0.0256 | batch 6: 12 summaries |
| 30 | read_posting | Anduril: Senior Manager, Inventory Control (Mul | 19,558 | 16,384 | 100 / 43 | 0.004059 | 0.0254 | full posting text |
| 31 | skip_posting | Anduril: Senior Manager, Inventory Control (Mul | 21,422 | 18,432 | 576 / 48 | 0.006217 | 0.0294 | recorded skipped |
| 32 | read_posting | Anduril: Senior Operations & Logistics Associat | 20,736 | 0 | 115 / 57 | 0.016070 | 0.0274 | full posting text |
| 33 | skip_posting | Anduril: Senior Operations & Logistics Associat | 23,000 | 18,432 | 944 / 8 | 0.009056 | 0.0326 | recorded skipped |
| 34 | next_candidates |  | 22,730 | 20,480 | 131 / 99 | 0.003813 | 0.0309 | batch 7: 12 summaries |
| 35 | read_posting | DoorDash: Associate, Strategy & Operations, Merc | 22,965 | 18,432 | 81 / 19 | 0.005147 | 0.0279 | full posting text |
| 36 | recommend_posting | DoorDash: Associate, Strategy & Operations, Merc | 25,175 | 20,864 | 827 / 32 | 0.008520 | 0.0337 | recorded recommended |
| 37 | read_posting | Formlabs: Operational Excellence Lead | 24,951 | 20,864 | 65 / 9 | 0.004923 | 0.0325 | full posting text |
| 38 | recommend_posting | Formlabs: Operational Excellence Lead | 26,251 | 23,552 | 598 / 18 | 0.006482 | 0.0311 | REFUSED: inconsistent with your own assessment: it marks hard requirement(s) not established or contradicted (Experienc |
| 39 | skip_posting | Formlabs: Operational Excellence Lead | 26,927 | 25,728 | 580 / 45 | 0.005439 | 0.0292 | recorded skipped |
| 40 | next_candidates |  | 26,812 | 23,552 | 73 / 36 | 0.004540 | 0.0311 | batch 8: 12 summaries |
| 41 | read_posting | Samsara: Manager, Operations Program Management | 27,032 | 20,864 | 82 / 27 | 0.006560 | 0.0311 | full posting text |
| 42 | skip_posting | Samsara: Manager, Operations Program Management | 29,104 | 25,344 | 696 / 54 | 0.007853 | 0.0360 | REFUSED: requirements[8] ('Willingness to travel internationally as required (up to 20%).'): accepted_by_preference app |
| 43 | skip_posting | Samsara: Manager, Operations Program Management | 29,824 | 27,776 | 635 / 29 | 0.006477 | 0.0315 | recorded skipped |
| 44 | next_candidates |  | 29,082 | 25,344 | 86 / 48 | 0.005091 | 0.0341 | batch 9: 12 summaries |

## Addendum: fixes implemented (2026-11-28, offline; no model call, no live board request, paid execution OFF)

### 1. Shortlist ranking (`ranking-2026-11-28`, `aiapply/sources/pool.py`)
- **Occupation terms:** built only from role titles. The role is found by role noun whatever the separator, or in the
  record's first lines when the heading names only the employer. A structured `role` field wins when present.
  Employer names, cities, dates, months and role-focus notes such as "detailed master career profile" are never terms.
  Internships, part-time and seasonal jobs set neither occupation nor level.
- **Matching:** whole words and phrases after documented normalization (British spellings, plural "s"). Control ≠
  Contract, County ≠ Country, and "DC" is not a distribution-centre term (Washington, DC).
- **Vocabulary:** a small occupation vocabulary (warehouse / distribution / fulfillment, inventory / materials,
  transportation / logistics, supply chain / planning, …) used as retrieval signals only.
- **Weights:**
  - Domain groups count more than function groups ("operations analysis").
  - Held role phrases count by specificity.
  - Role fit uses held role nouns; a technical or unrelated role never held is pushed down.
  - Seniority is compared with the highest level held, so "manager" is kept for a manager.
  - A small penalty applies for a field outside the candidate's roles (sales, security, recruiting, …).
  - A workplace named in the location ("Dallas Warehouse") is a weak signal.
- **Inspectable:** every component is returned, and the Scout sees `why_ranked`.
- **Ties:** interleaved across employers in hash order, never alphabetically; listings already offered in an earlier
  session follow fresh ones of the same score. Diversity never outranks a higher score.
- **Same-title openings** at one employer share one batch row that keeps every posting ID; each remains a separate job.
- No employer is blocked and no employer order is hard-coded.

**Development comparison** (`evals/ranking_dev/`; 122 listing-relevance labels frozen in commit `177b583` BEFORE the
change; the old ranker reproduces all 108 live batch slots). Measured in the order the Scout is shown (batches of 12):

| Profile | P@12 old → new | P@36 old → new | Relevant offered within 108 | Labelled-irrelevant in first 36 | Shortlist |
|---|---|---|---|---|---|
| Renata | 0.17 → 0.58 | 0.17 → 0.44 | 34% → 63% | 6 → 0 | 978 → 313 |
| Dana | 0.33 → 0.50 | 0.19 → 0.22 | 50% → 94% | 5 → 4 | 739 → 169 |
| Priya | 0.08 → 0.08 | 0.06 → 0.08 | 50% → 83% | 2 → 0 | 2,568 → 494 |

- **Unlabelled listings count as not relevant.** 20–33 of each profile's first 36 are unlabelled.
- **Dev results are optimistic.** The labels were frozen first, but the ranker was adjusted twice while viewing these
  results (the Washington "DC" collision, the field penalty, the location signal, a cap on the below-level penalty).
  This is a development result, not a held-out evaluation.
- **Remaining misses and tradeoffs:**
  - Renata still sees Formlabs "Materials Program Manager" (likely a materials-science collision) and Flexport
    air/ocean freight managers (plausible but unlabelled).
  - Dana's first batch still contains generic operations-analyst roles (Oscar plan loading, Palantir US Government).
  - Priya has too few labels to judge.

Before/after first batch for Renata:
- **Old:** DashMart S&O, Flexport Transportation Strategy, Anduril Data Analytics Lead, Faire Brand Operations
  Supervisor, Nuro Shift Supervisor, Anduril AFSIM Operations Analyst, …
- **New:** Anduril Inventory Control Supervisor (×2 openings), Anduril Senior Materials Manager – Warehouse, DoorDash
  Manager – Dasher & Logistics Capacity Planning, DoorDash Regional Operations Manager (Parcel), Zipline Material Flow
  Manager, Thrive Market Area Manager – Frozen Fulfillment, Relativity Manager – Materials Management, …

### 2. Persistent progress across sessions (`aiapply/progress.py`, `aiapply/live.py`)
- **One body of progress per account and profile:**
  - The Jobs view aggregates every discovery session.
  - Completed assessments (recommended, held, questions, skips) are reused and never offered or paid for again.
  - Read-but-undecided postings resume first from saved text.
  - Offered-but-unassessed postings stay in the pool, marked as offered before.
  - Prepared applications are reused through the existing queue.
- **Paying to continue:**
  - **"Continue finding jobs"** uses only the remaining balance of the existing allowance.
  - When that is used up, continuing needs an explicitly confirmed **new paid session** (a new search allowance under
    the account and application limits), which reuses all progress. Earlier spending stays recorded.
  - One discovery session runs at a time per profile (a lock in the account database), and each paid action carries a
    one-time request ID, so a double click, a rerun or a second tab starts nothing.
- **Targeted invalidation:**
  - A Greenhouse posting updated after its assessment, or a renamed listing.
  - A profile change touching cited evidence (recommendations), or sharing keywords with an unresolved requirement
    (skips and questions).
  - A changed answer to this job's own or linked question, or to a reusable answer on the same topic.
  - **Not detected:** a changed Lever posting whose title is unchanged, until it is read again (Lever lists no update
    time).
  - Policy changes are recorded per assessment; the deterministic checks are re-applied for free, but model-judgment
    changes are not re-run automatically (documented fallback).
  - Keyword overlap is approximate.
- **Scripted demonstration** (`evals/discovery_context/demo_reuse_2026-11-28.json`): after a stop and a restart, the
  second session reads 0 of the 6 already-assessed postings and makes 19 requests to reach 10 eligible matches. With
  reuse disabled (the earlier behaviour) it reads all 6 again, makes 23 requests and ends with 6 matches.

### 3. Shared pending questions (`aiapply/memory.py`)
- When the same question is pending on another job, `ask_candidate` links the job to it (`question_links`) and replies
  "This job is waiting on your existing question about …". The link counts toward the job's two-question limit.
- The answer reaches every linked job. Linked jobs become stale for reassessment, never automatically eligible.
- Batches report per-employer counts of postings inspected **in this session** with an unresolved legal-eligibility
  requirement, with an explicit scope note. They are facts, not exclusions.

### 4. Context (`aiapply/scout/agent.py`, `aiapply/scout/tools.py`)
- **Compaction:** after a decision is recorded, its long arguments and any refused earlier attempts become a short
  record in the conversation. The record keeps the posting ID, decision and status, material reason,
  unresolved / not-assessed items, pending question, and a pointer to `review_assessment`. Call/output pairs stay
  intact, and the trace keeps everything.
- **Shorter outputs:** decision outputs no longer echo the full requirement list.
- **Replayed on the saved live Renata conversation** (`evals/discovery_context/results_2026-11-28.json`; character
  counts exact, tokens estimated at 4 characters per token):
  - Decision text falls from 64,476 to 10,736 characters.
  - The last request falls from 29,082 actual input tokens to about 15,650 (estimate).
  - Across all 44 requests, input tokens fall by about 31% (estimate). Caching means the cost effect is smaller.
- Safety margins and uncertain-charge handling are unchanged.

### 5. Truthful feedback and interpretation rules
- **Held results:** a recommendation with required items still unassessed after the one reminder now returns
  `"Held—not an eligible recommendation"` with the outstanding items. It does not count toward the target, and the UI
  shows it as held. The raw model recommendation is kept separately.
- **Trait rule:** the "AI native" bullet was not excluded by the trait list; it simply had no concrete pattern.
  Materiality is now judged per sentence, and an explicit statement of prior use ("have used …", "tools like …") is
  concrete. The saved bullet's second sentence states prior use of named tools, so it is material.
- **Refusals and interpretation rules:**
  - A hard `not_established` item that the posting lists under a preferred heading is refused, with the heading named.
  - `accepted_by_preference` for travel is refused with "says nothing about willingness to travel".
  - The instructions state the capability rule for "ability to work in" a set of systems.
  - Two regression dev cases are added to `evals/live_dev_cases.json`.
  - Scripted tests prove the mechanics only; whether a live Scout judges these correctly is unverified.

### Proposed corrections to Renata's live records (NOT applied)
- **Anduril Hardware Platform Operations (5286764007):** record the Top Secret item as preferred and reassess as
  waiting on the pending U.S.-person question (`admin correct-assessment`).
- **Anduril Operations & Logistics Associate (5005246007):** review the systems item (comparable systems documented),
  and treat clearance eligibility as dependent on the same pending question.
- **Anduril Inventory Control Supervisor (5270133007):** add a review flag. "Manufacturing environment" was credited
  from retail-DC evidence.
- **DashMart (8273901):** stays held. Under the per-sentence rule, the AI-tool-use bullet is also an unassessed
  required item.
- **Anduril Inventory Control Supervisor, Materials (5186086007):** no correction. It resumes first in the next
  session from its saved text.

### Remaining live uncertainties
- Whether a live Scout reads better-ranked postings and records more eligible matches per dollar.
- Whether it uses shared questions and the preferred / capability rules correctly.
- Actual (not estimated) token savings.
- All require one bounded live session.
