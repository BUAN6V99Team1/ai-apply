"""AI Apply: public, read-only demonstration and agent-activity replay (M4a).

Run:  .venv\\Scripts\\python -m streamlit run streamlit_app.py

Reads only the curated, tracked evidence through aiapply.replay. It makes no model calls, needs no
API key, does not open the job-history database, and never fetches a job board.
"""

from __future__ import annotations

import json

import streamlit as st

from aiapply import replay as rp
from aiapply.evidence import load_profile

st.set_page_config(page_title="AI Apply demo", page_icon="📄", layout="wide")
st.markdown(
    """<style>
    html, body, [class*="css"] { font-size: 17px; }
    .block-container { max-width: 1250px; padding-top: 1.5rem; }
    .tag { display:inline-block; padding:2px 10px; border-radius:6px; font-weight:600; font-size:0.9rem; }
    .live { background:#e3f4e8; color:#145a2a; }
    .scripted { background:#fdf0dc; color:#7a4b00; }
    .det { background:#e8eef7; color:#1f3d66; }
    .seeded { background:#f1e6f7; color:#5a2a73; }
    </style>""",
    unsafe_allow_html=True,
)

PAGES = ["Review queue", "Agent activity", "Job-board check", "About this demo"]
DEMOS = {"A · LIVE two-agent handoff": ("m1b-live", 25), "B · LIVE judge feedback cycle": ("m2-live", 12),
         "C · SCRIPTED edge cases": ("scripted-overlong", 12)}
ss = st.session_state
ss.setdefault("page", PAGES[0])
ss.setdefault("run", "m1b-live")
ss.setdefault("seq", None)

# Deep links such as ?page=activity&run=m2-live&seq=12 (validated against fixed lists; never used as a path).
if not ss.get("_deep_link_read"):
    ss._deep_link_read = True
    qp = st.query_params
    page_alias = {"queue": "Review queue", "activity": "Agent activity", "check": "Job-board check", "about": "About this demo"}
    if qp.get("page") in page_alias:
        ss.page = page_alias[qp["page"]]
    if qp.get("run") in rp.BY_KEY:
        ss.run = qp["run"]
        seq = qp.get("seq", "")
        ss.seq = int(seq) if seq.isdigit() else None


def tag(text: str, kind: str) -> str:
    return f'<span class="tag {kind}">{text}</span>'


def go(page: str, run: str | None = None, seq: int | None = None) -> None:
    ss.page = page
    if run:
        ss.run = run
        ss.seq = seq


# --- sidebar -----------------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## AI Apply")
    st.caption("Public, read-only demo with a fictional candidate. Nothing here calls a model or changes any record.")
    st.radio("View", PAGES, key="page", label_visibility="collapsed")
    st.markdown("**Demonstrations**")
    for label, (run, seq) in DEMOS.items():
        st.button(label, key=f"demo-{run}", on_click=go, args=("Agent activity", run, seq), width="stretch")
    st.button("Job-board check (real employer site)", key="demo-avail", on_click=go, args=("Job-board check",),
              width="stretch")


def file_button(path, label: str, key: str) -> None:
    mime = {".pdf": "application/pdf", ".json": "application/json", ".md": "text/markdown"}[path.suffix]
    st.download_button(label, data=path.read_bytes(), file_name=path.name, mime=mime, key=key)


def pdf_preview(path, key: str) -> None:
    """Text preview of each page (works offline and on any host). Download the PDF to see the layout."""
    from pypdf import PdfReader
    pages = PdfReader(str(path)).pages
    st.caption(f"{len(pages)} page(s). Text preview; download the PDF to see the layout.")
    for i, page in enumerate(pages, 1):
        st.text_area(f"Page {i}", page.extract_text() or "", height=300, disabled=True, key=f"{key}-p{i}")


# --- review queue --------------------------------------------------------------------------------
def page_queue() -> None:
    profile = load_profile()
    st.title("Review queue")
    st.write(f"Candidate: **{profile.contact.get('Name')}**, a fictional operations analyst "
             f"({len(profile.records)} evidence records, profile `{profile.version}`). Every package below is an "
             "unapproved draft or a held job; only the candidate could approve one, and nothing is ever submitted.")
    items = rp.queue_items()
    rows = [{"Job": f"{i.title}: {i.employer}", "Run": i.run_title,
             "Status": "Held" if i.status.startswith("Held") else "Awaiting approval",
             "Judge": "Not reviewed (pre-judge)" if i.judge.startswith("Not reviewed") else i.judge.split(" (")[0]}
            for i in items]
    st.table(rows)
    labels = [f"{i.title}: {i.employer} — {i.run_title}" for i in items]
    choice = st.selectbox("Open a job", range(len(items)), format_func=lambda n: labels[n])
    it = items[choice]
    st.subheader(f"{it.title}: {it.employer}")
    st.markdown(tag(it.mode, "live" if it.mode == "LIVE" else "scripted") + "&nbsp; " + it.run_title, unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(f"**Status:** {it.status}")
        st.markdown(f"**Independent judge:** {it.judge}")
        if it.availability:
            st.markdown(f"**Availability check:** {it.availability}")
    with c2:
        st.markdown(f"**Posting:** `{it.posting_id}`")
        st.markdown(f"**Source:** {it.source_kind}")
        jb = (it.manifest or {}).get("posting", {}).get("job_board")
        if jb:
            st.markdown(f"**Application link (provider's own):** {jb['application_url']}")
    if it.held_reason:
        st.warning(f"Why it was held: {it.held_reason}")
    brief = it.files.get("evidence_brief.md")
    if brief:
        text = brief.read_text(encoding="utf-8")
        reason = next((l.split(":", 1)[1].strip() for l in text.splitlines() if l.startswith("Scout's reason")), None)
        if reason:
            st.markdown(f"**Why it was recommended (Scout):** {reason}")
        with st.expander("Evidence brief"):
            st.markdown(text)
    if "resume.pdf" in it.files:
        d1, d2 = st.columns(2)
        for col, name, title in ((d1, "resume.pdf", "Résumé"), (d2, "cover_letter.pdf", "Cover letter")):
            with col:
                docs = (it.manifest or {}).get("documents", {})
                meta = docs.get("resume" if name == "resume.pdf" else "cover_letter", {})
                st.markdown(f"**{title}** · {meta.get('version')} · {meta.get('measured_pages')} page(s)")
                file_button(it.files[name], f"Download {title.lower()} (PDF)", key=f"dl-{it.key}-{name}")
                if st.toggle("Preview", key=f"pv-{it.key}-{name}"):
                    pdf_preview(it.files[name], key=f"pdf-{it.key}-{name}")
    else:
        for name, p in it.files.items():
            file_button(p, f"Download kept draft {name}", key=f"dl-{it.key}-{name}")
    st.caption("Open the Agent activity view to see how this package was produced.")
    st.button("Show how it was made", on_click=go, args=("Agent activity", it.key, None))


# --- agent activity -------------------------------------------------------------------------------
def section(title: str, body_md: str | None, raw=None, raw_label="Details") -> None:
    st.markdown(f"#### {title}")
    st.markdown(body_md or "_not recorded in this run_")
    if raw is not None:
        with st.expander(raw_label):
            st.json(raw, expanded=False)


def demo_panels(key: str, d: rp.Decision) -> None:
    if key == "m1b-live" and d.seq in (21, 23, 25, 26, 27, 29):
        a, b = rp.decision_by_seq(key, 25), rp.decision_by_seq(key, 29)
        same = all(a.arguments.get(k) == b.arguments.get(k) for k in ("resume_version", "cover_letter_version"))
        st.markdown("##### Both queue attempts")
        st.table([{"Event": f"#{x.seq}", "Résumé": x.arguments.get("resume_version"),
                   "Cover letter": x.arguments.get("cover_letter_version"), "Result": x.result["summary"][:90]} for x in (a, b)])
        st.markdown("Same document versions on both attempts: **yes**." if same else "The versions differ between attempts.")
    if key == "m2-live" and d.seq is not None and 9 <= d.seq <= 26:
        st.markdown("##### The challenged sentence")
        v1 = rp.draft_passage(key, "resume-v1", "sections[1].entries[0].bullets[0]")
        v2 = rp.draft_passage(key, "resume-v2", "sections[1].entries[0].bullets[0]")
        finding = next(e for e in rp.load_trace(key)["timeline"] if e.get("kind") == "review")["findings"][0]
        c1, c2 = st.columns(2)
        with c1:
            st.markdown(tag("SEEDED", "seeded") + " resume-v1 (test-supplied starting draft)", unsafe_allow_html=True)
            st.info(v1)
        with c2:
            st.markdown(tag("LIVE", "live") + " resume-v2 (Preparer's edit, event #12)", unsafe_allow_html=True)
            st.success(v2)
        st.markdown(f"**Judge finding #10** ({finding['issue_type']}, {finding['severity']}): “{finding['excerpt']}”  \n"
                    f"**Evidence {finding['evidence_ref']}:** “{finding['source_quote']}”")
        recheck = next(e for e in rp.load_trace(key)["timeline"] if e.get("kind") == "review" and e["seq"] == 19)
        st.markdown(f"**Recheck #19:** {str(recheck['status']).upper()} for "
                    f"{recheck['reviewed']['resume_version']} + {recheck['reviewed']['cover_letter_version']}.")
        with st.expander("What the judge missed (found by inspection afterwards)"):
            s1, s2 = rp.draft_passage(key, "resume-v1", "summary"), rp.draft_passage(key, "resume-v2", "summary")
            st.markdown(f"Summary in resume-v1: “{s1}”  \nSummary in resume-v2: “{s2}”")
            st.write(rp.M2_MEASURED_RESULTS_NOTE)


def page_activity() -> None:
    st.title("Agent activity")
    keys = [c["key"] for c in rp.CATALOG]
    fmt = lambda k: (f"Demo {rp.BY_KEY[k]['demo']} · " if rp.BY_KEY[k]["demo"] else "") + rp.BY_KEY[k]["title"]
    key = st.selectbox("Run", keys, index=keys.index(ss.run) if ss.run in keys else 0, format_func=fmt)
    if key != ss.run:
        ss.run, ss.seq = key, None
    meta, facts = rp.BY_KEY[key], rp.run_facts(key)
    st.write(meta["summary"])
    spend = f"${facts['known_spend_usd']:.6f}" if meta["mode"] == "LIVE" else "$0 (scripted)"
    bits = [facts["mode"], f"run {facts['run_id']}" if facts["run_id"] else None,
            f"started {facts['started_at']}" if facts["started_at"] else None,
            f"outcome {facts['outcome'].get('status')} ({facts['outcome'].get('stop_reason')})",
            f"model requests {facts['requests']}" if facts["requests"] is not None else None, f"spend {spend}",
            f"model {', '.join(facts['models'])}" if meta["mode"] == "LIVE" and facts["models"] else None]
    st.caption(" · ".join(b for b in bits if b))
    ds = rp.decisions(key)
    if meta["key_events"]:
        st.markdown("**Key moments**")
        cols = st.columns(len(meta["key_events"]))
        for col, seq in zip(cols, meta["key_events"]):
            d0 = rp.decision_by_seq(key, seq)
            if d0:
                col.button(f"#{seq} {d0.tool}", key=f"km-{key}-{seq}", on_click=lambda s=seq: ss.update(seq=s),
                           width="stretch")
    ids = [d.id for d in ds]
    default = next((i for i, d in enumerate(ds) if d.seq == ss.seq), 0)
    idx = st.selectbox("Decision", range(len(ds)), index=default, format_func=lambda n: ds[n].label)
    d = ds[idx]
    ss.seq = d.seq

    st.divider()
    if d.selected_by == "LIVE":
        st.markdown(tag("LIVE model choice", "live") + f"&nbsp; {d.agent.title()} selected **{d.tool}**", unsafe_allow_html=True)
    else:
        st.markdown(tag("SCRIPTED", "scripted") + f"&nbsp; {d.agent.title()} → **{d.tool}** was written by a test script. "
                    "The tools, renderer, page counts, and code checks it triggered are real.", unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    with c1:
        p = d.preceding
        body = None
        if p:
            where = f"event #{p['seq']}" if p.get("seq") else "earlier step"
            body = f"{tag(p['origin'], 'seeded' if 'seeded' in p['origin'] else 'det')}&nbsp; {where}  \n{p['summary']}"
            if p.get("derived"):
                body += "  \n_Link derived from event order (this run did not record it explicitly)._"
        st.markdown("#### 1. What it had just learned")
        st.markdown(body or "_not recorded in this run_", unsafe_allow_html=True)
        if p:
            with st.expander("Full observation"):
                st.json(p["raw"], expanded=False)
    with c2:
        section("2. Tools it could choose",
                ", ".join(f"`{t}`" for t in d.offered) + f"  \n_Source: {d.offered_source}_" if d.offered else None)
    c3, c4 = st.columns(2)
    with c3:
        args_short = {k: (v if len(json.dumps(v, ensure_ascii=False)) < 80 else "…") for k, v in d.arguments.items() if k != "why"}
        section("3. What it selected", f"**{d.tool}** " + (f"`{json.dumps(args_short, ensure_ascii=False)}`" if args_short else "") +
                (f"  \nReason recorded: “{d.why}”" if d.why else "  \n_No reason recorded._"), d.arguments, "Full arguments")
    with c4:
        body = d.result["summary"] if d.result else None
        if d.result and not d.result.get("ok", True):
            body = "**Refused / failed:** " + body
        for s in d.side_events:
            body = (body or "") + f"  \n· #{s['seq']} {s['origin']}: {s['summary']}"
        if d.after:
            body = (body or "") + f"  \n**Then:** {d.after['summary']}" + (f" (#{d.after['seq']})" if d.after.get("seq") else "")
        section("4. What happened", body, d.result["raw"] if d.result else None, "Full result")
        for i, ref in enumerate(d.artifacts):
            path = rp.resolve_artifact(key, ref)
            if path:
                file_button(path, f"Download {ref.split('/')[-1]}", key=f"art-{key}-{d.id}-{i}")
    where = f"trace event #{d.seq}" if d.seq is not None else f"step {d.step} (this run predates event numbers)"
    st.caption(f"Source: {meta['bundle']}/{meta['trace']}, {where}. Decision made in `{d.loop}`.")
    demo_panels(key, d)
    with st.expander("All decisions in this run"):
        st.dataframe([{"Event": x.seq if x.seq is not None else f"step {x.step}", "Agent": x.agent, "By": x.selected_by,
                       "Tool": x.tool, "Result": (x.result or {}).get("summary", "")[:100]} for x in ds],
                     hide_index=True, width="stretch")


# --- job-board check ---------------------------------------------------------------------------------
def page_availability() -> None:
    ex = rp.availability_example()
    cap, chk = ex["capture"], ex["check"]
    st.title("Is this exact job still open?")
    st.write("A careers page answering HTTP 200 does not show that a particular job is still open. These are saved "
             "observations of a real employer site (Samsara) for a deliberately nonexistent job ID; they are shown as "
             "recorded and do not depend on the live site.")
    c1, c2 = st.columns(2)
    page, api = cap["employer_page"], cap["official_posting_endpoint"]
    with c1:
        st.markdown("#### Employer careers page")
        st.markdown(f"`{page['url']}`  \nRequested {page['requested_at']}  \nRedirect: "
                    + ", ".join(f"{r['status']} → `{r['to']}`" for r in page["redirects"])
                    + f"  \nFinal answer: **HTTP {page['status']}** (a generic roles page)")
    with c2:
        st.markdown("#### Official job-board endpoint for this job")
        st.markdown(f"`{api['url']}`  \nRequested {api['requested_at']}  \nAnswer: **HTTP {api['status']}**")
    st.error(f"The availability check classified this posting **{chk['result'].upper()}** "
             f"(its own run, {chk['checked_at']}): {chk['reason']}")
    st.caption("The side-by-side requests above were captured separately at 03:41 UTC so both answers are saved together.")
    st.write("Why: the release check asks the employer's official board about this specific posting ID. A 404 there "
             "means the posting is no longer listed. A 200 from a page that does not identify the posting proves nothing, "
             "so it can never make a job count as open.")
    st.caption("Limit: a posting can still be closed in practice if the employer leaves it published. "
               "Source files: " + ", ".join(ex["source_files"]))


def page_about() -> None:
    st.title("About this demo")
    st.markdown("""
- **Candidate:** fictional. **Postings:** fictional saved postings and fictional fixture boards, plus dated, read-only
  observations of real employer boards (Job-board check).
- **LIVE** means a real model (`gpt-5.4-mini`) chose the action. **SCRIPTED** means a test script chose it; the tools,
  renderer, page counts, judge validation, and release checks it triggered are real. **SEEDED** means test-supplied input.
- **Where the models decide:** `aiapply/scout/agent.py::run_scout` and `aiapply/preparer/agent.py::run_preparer`
  (marked `# >>> MODEL DECISION`). The judge is `aiapply/judge.py::review_pair`, used through the Preparer's `request_review`.
- **Read-only:** this site makes no model calls, needs no API key, does not open the job-history database, and does not
  contact any job board. It can show and download recorded examples only.
""")


{"Review queue": page_queue, "Agent activity": page_activity, "Job-board check": page_availability,
 "About this demo": page_about}[ss.page]()
