"""AI Apply: candidate workspace plus explanation tabs for the professor.

Run:  .venv\\Scripts\\python -m streamlit run streamlit_app.py

Tabs: Workspace (choose a profile → Find jobs → select one → Generate → preview and download), then Scout,
Preparer, Judge, and Evaluation, which explain the selected run.

Modes:
* **Sample** (default; the only mode on a public host): each browser session gets its own sandbox folder and
  job-history database in the system temp directory. Find jobs and Generate run the real discovery and
  preparation code with SCRIPTED model choices (aiapply/samples.py): no model call, no API key, $0. Nothing is
  shared between visitors, so purge is allowed there.
* **Local workspace** (only when started with AIAPPLY_LOCAL_WORKSPACE=1): runs/workspace/ with a persistent
  database, so saved applications are reopened across sessions and restarts. Scripted rehearsal by default;
  a live, paid model run is offered only when AIAPPLY_ALLOW_LIVE=1 and OPENAI_API_KEY are both set, and each
  run needs an explicit confirmation.

Historical examples (the M1b handoff, the M2 judge correction, scripted page-length and return cases, the job
board check) are explained by the same tabs: choose them under "Explain" or with the old deep links.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import streamlit as st

from aiapply import activity as act
from aiapply import replay as rp
from aiapply import workspace as ws
from aiapply.candidates import EXAMPLE, FORMAT_HELP, TEMPLATE, list_candidates, validate_upload
from aiapply.evidence import REPO_ROOT, load_profile
from aiapply.history import HistoryStore
from aiapply.samples import discovery_script, has_plan, preparation_script, sample_package_postings
from aiapply.scout.provider import ScriptedProvider

st.set_page_config(page_title="AI Apply", page_icon="📄", layout="wide")
st.markdown(
    """<style>
    html, body, [class*="css"] { font-size: 17px; }
    .block-container { max-width: 1200px; padding-top: 1.2rem; }
    .tag { display:inline-block; padding:2px 10px; border-radius:6px; font-weight:600; font-size:0.85rem; }
    .live { background:#e3f4e8; color:#145a2a; } .scripted { background:#fdf0dc; color:#7a4b00; }
    .det { background:#e8eef7; color:#1f3d66; } .seeded { background:#f1e6f7; color:#5a2a73; }
    .muted { color:#5f6368; font-size:0.9rem; }
    div[data-testid="stRadio"] > div[role="radiogroup"] { gap: 0.4rem 1.2rem; }
    </style>""",
    unsafe_allow_html=True,
)

TABS = ["Workspace", "Scout", "Preparer", "Judge", "Evaluation"]
LOCAL = os.environ.get("AIAPPLY_LOCAL_WORKSPACE") == "1"
LIVE_ALLOWED = LOCAL and os.environ.get("AIAPPLY_ALLOW_LIVE") == "1" and bool(os.environ.get("OPENAI_API_KEY"))
MODES = {"sample": "Sample (this browser session only, scripted, $0)"}
if LOCAL:
    MODES["local"] = "Local workspace: scripted rehearsal ($0)"
if LIVE_ALLOWED:
    MODES["live"] = "Local workspace: live model (paid)"
ss = st.session_state
CANDIDATES = {c.candidate_id: c for c in list_candidates()}
for k, v in {"tab": "Workspace", "mode": "sample", "cand_id": "dana-whitcombe", "uploads": {}, "search_dir": None,
             "selected": None, "prep_dir": None, "explain": "current", "focus": {}, "pending": None, "msg": None,
             "show_profile": False, "show_upload": False, "purge_open": False, "gen_msg": None}.items():
    ss.setdefault(k, v)

# Deep links (validated against fixed lists; never used as a path). Old M4a links keep working.
if not ss.get("_deep_link_read"):
    ss._deep_link_read = True
    qp = st.query_params
    legacy = {"queue": "Workspace", "activity": None, "check": "Evaluation", "about": "Evaluation"}
    tab_alias = {t.lower(): t for t in TABS}
    if qp.get("tab") in tab_alias:
        ss.tab = tab_alias[qp["tab"]]
    elif qp.get("page") in legacy and legacy[qp["page"]]:
        ss.tab = legacy[qp["page"]]
    if qp.get("run") in rp.BY_KEY:
        ss.explain = qp["run"]  # (widgets not yet created on the first run)
        seq = qp.get("seq", "")
        if seq.isdigit():
            d = rp.decision_by_seq(qp["run"], int(seq))
            if d is not None:
                agent_tab = "Scout" if d.agent == "scout" else "Preparer"
                ss.focus[(qp["run"], agent_tab)] = d.seq
                if qp.get("page") == "activity" or "tab" not in qp:
                    ss.tab = agent_tab
        elif qp.get("page") == "activity":
            ss.tab = "Preparer"
    if qp.get("page") == "check":
        ss.show_check = True


def tag(text: str, kind: str) -> str:
    return f'<span class="tag {kind}">{text}</span>'


# --- context: mode, candidate, storage ---------------------------------------------------------------

def workspace_root() -> Path:
    if ss.mode == "sample":
        if not ss.get("sandbox"):
            ss.sandbox = tempfile.mkdtemp(prefix="aiapply-sample-")
        return Path(ss.sandbox)
    return ws.WORKSPACE_ROOT


def store_for(cid: str) -> HistoryStore:
    root = workspace_root()
    root.mkdir(parents=True, exist_ok=True)
    return HistoryStore(root / "history.sqlite3", candidate=cid)


def all_candidates() -> dict:
    return {**CANDIDATES, **ss.uploads}


def candidate():
    return all_candidates().get(ss.cand_id) or CANDIDATES["dana-whitcombe"]


def set_explain(key: str, tab: str | None = None) -> None:
    ss.explain = key
    for t in TABS:
        ss.pop(f"explain_pick-{t}", None)
    if tab:
        ss.tab = tab


def select_job(posting_id: str, pending: tuple | None = None) -> None:
    """Programmatic selection: forget the radio's own memory so it shows this job."""
    ss.sel_nonce = ss.get("sel_nonce", 0) + 1  # a fresh radio instance that starts on this job
    ss.selected, ss.prep_dir, ss.purge_open, ss.gen_msg = posting_id, None, False, None
    if pending:
        ss.pending = pending


def clear_run_context() -> None:
    ss.search_dir = ss.selected = ss.prep_dir = ss.msg = ss.gen_msg = ss.pending = None
    ss.purge_open = False
    set_explain("current")
    ss.focus = {}


def on_candidate_pick() -> None:
    ss.cand_id = next(k for k, c in all_candidates().items() if c.label == ss.cand_pick)
    on_candidate_change()


def on_candidate_change() -> None:
    clear_run_context()
    ss.show_profile = ss.show_upload = False


def on_mode_change() -> None:
    ss.mode = next(k for k, v in MODES.items() if v == ss.mode_pick)
    clear_run_context()


def search() -> dict | None:
    if not ss.search_dir or not (Path(ss.search_dir) / "results.json").exists():
        return None
    s = ws.load_search(Path(ss.search_dir))
    if s["results"]["candidate_id"] != candidate().candidate_id:  # never show another candidate's results
        clear_run_context()
        return None
    return s


def prep_trace() -> dict | None:
    if ss.prep_dir and (Path(ss.prep_dir) / "trace.json").exists():
        t = json.loads((Path(ss.prep_dir) / "trace.json").read_text(encoding="utf-8"))
        return t if t.get("candidate_id") == candidate().candidate_id else None
    return None


def run_label(mode: str | None) -> str:
    return "LIVE" if mode and str(mode).startswith("LIVE") else "SCRIPTED"


# --- shared widgets -------------------------------------------------------------------------------------

def file_button(path: Path, label: str, key: str) -> None:
    mime = {".pdf": "application/pdf", ".json": "application/json", ".md": "text/markdown"}.get(path.suffix, "text/plain")
    st.download_button(label, data=path.read_bytes(), file_name=path.name, mime=mime, key=key)


def pdf_preview(path: Path, key: str) -> None:
    from pypdf import PdfReader
    pages = PdfReader(str(path)).pages
    st.caption(f"{len(pages)} page(s). Text preview of each page; download the PDF to see the layout.")
    for i, page in enumerate(pages, 1):
        st.text_area(f"Page {i}", page.extract_text() or "", height=260, disabled=True, key=f"{key}-p{i}")


def show_profile(c) -> None:
    prof = c.profile
    st.caption(f"Profile version `{prof.version}` · {len(prof.records)} evidence records. The agents may use only "
               "these records; contact details are kept apart and never sent to the model.")
    groups = [("work", "Experience"), ("education", "Education"), ("project", "Projects"),
              ("certification", "Certifications"), ("skill", "Skills")]
    for section, title in groups:
        recs = [r for r in prof.records if r.section == section]
        if not recs:
            continue
        st.markdown(f"**{title}**")
        for r in recs:
            body = "\n".join(l for l in r.text.splitlines() if not l.startswith("### "))
            st.markdown((f"*{r.title}* `{r.evidence_id}`  \n" if section != "skill" else f"`{r.evidence_id}` ") + body)
    with st.expander("Contact (used only to print your documents; not sent to the model)"):
        for k, v in prof.contact.items():
            st.write(f"{k}: {v}")


# --- top bar ---------------------------------------------------------------------------------------------

top_l, top_r = st.columns([3, 2])
with top_l:
    st.markdown("## AI Apply")
with top_r:
    if len(MODES) > 1:
        labels = list(MODES.values())
        st.selectbox("Mode", labels, index=list(MODES).index(ss.mode), key="mode_pick", on_change=on_mode_change)
    else:
        st.markdown(tag("Sample mode", "scripted") + " <span class='muted'>scripted choices, real tools, $0 · your "
                    "session only</span>", unsafe_allow_html=True)
st.radio("Section", TABS, key="tab", horizontal=True, label_visibility="collapsed")


# =========================================================================================================
# Workspace
# =========================================================================================================

def provider_for(phase: str, c, posting_id: str | None = None):
    """(provider, None) or (None, plain reason). Sample and rehearsal use SCRIPTED choices; live needs confirmation."""
    if ss.mode == "live":
        if not ss.get("live_ok"):
            return None, "Confirm the live run first (see the checkbox above)."
        from aiapply.scout.provider import OpenAIResponsesProvider
        return OpenAIResponsesProvider(), None
    if not has_plan(c):
        return None, ("Sample mode has scripted results only for the three synthetic candidates. Searching with an "
                      "uploaded profile needs an authorized local live run (see the README).")
    if phase == "discovery":
        return ScriptedProvider(discovery_script(c)), None
    if posting_id in sample_package_postings(c):
        return ScriptedProvider(preparation_script(c, posting_id)), None
    names = ", ".join(sample_package_postings(c))
    return None, (f"There is no sample package for {c.name} and this job. Sample mode can prepare only {names} "
                  f"for {c.name}; a new package for this job needs an authorized local live run.")


def run_find_jobs(c) -> None:
    provider, why = provider_for("discovery", c)
    if provider is None:
        ss.msg = ("warning", why)
        return
    with st.status(f"Finding jobs for {c.name}…", expanded=True) as status:
        box = st.empty()
        shown: list[str] = []

        def on_event(e):
            d = act.describe(e, {})
            if d:
                shown.append(f"{d[1]}")
                box.markdown("\n".join(f"- {x}" for x in shown[-8:]))
        s = ws.run_discovery(c, provider, store=store_for(c.candidate_id), out_root=workspace_root(),
                             on_event=on_event)
        status.update(label=f"Search finished: {s.trace['outcome'].get('recommended', 0)} recommended "
                            f"({s.stop_reason})", state="complete")
    clear_run_context()
    ss.search_dir = str(s.out_dir)
    if s.status == "stopped":
        ss.msg = ("warning", f"The search stopped early ({s.stop_reason}: {s.detail}). Results recorded so far are kept.")


def run_generate(c, posting_id: str, new_version: bool = False) -> None:
    st_ = store_for(c.candidate_id)
    kind, entry, why = ws.reuse_decision(st_, posting_id, c.profile.version, None)
    provider = ScriptedProvider([])  # replaced below only if paid/scripted work is actually needed
    if kind == "none" or (kind == "changed" and new_version):
        provider, reason = provider_for("preparation", c, posting_id)
        if provider is None:
            ss.gen_msg = ("warning", reason)
            return
    row = next((r for r in search()["results"]["results"] if r["posting_id"] == posting_id), {})
    with st.status(f"Generating for {row.get('title')} at {row.get('employer')}…", expanded=True) as status:
        box = st.empty()
        shown: list[str] = []

        def on_event(e):
            d = act.describe(e, {})
            if d:
                shown.append(d[1])
                box.markdown("\n".join(f"- {x}" for x in shown[-8:]))
        r = ws.prepare_selected(Path(ss.search_dir), posting_id, c, provider, store=st_, on_event=on_event,
                                new_version=new_version)
        status.update(label=f"Preparation: {r.status}", state="complete" if r.status in ("queued", "existing_package")
                      else "error")
    if r.status == "existing_package":
        run_dir = ws.run_dir_of(r.existing)
        if str(run_dir.parent) != ss.search_dir:  # show the search that produced this package, never a mix of runs
            ss.search_dir = str(run_dir.parent)
            select_job(posting_id)
        ss.prep_dir = str(run_dir)
        ss.gen_msg = ("success", f"Opened saved application · $0 spent · prepared {r.existing['queued_at']} "
                                 f"(run {r.existing['run_id']}, from the search that recommended it). No model was called.")
    elif r.out_dir is not None:
        ss.prep_dir = str(r.out_dir)
        texts = {"queued": ("success", "Ready for your review. This is an unapproved draft; nothing was submitted."),
                 "held": ("warning", f"Held, not queued: {r.trace['outcome'].get('held_reason') or r.detail}"),
                 "needs_answer": ("warning", r.detail), "returned_to_scout": ("warning", f"Returned to the Scout: {r.detail}"),
                 "clarification_requested": ("warning", f"The Preparer needs an answer: {r.detail}"),
                 "stopped": ("error", f"Stopped: {r.trace['outcome'].get('stop_reason')} ({r.detail}). Drafts are kept.")}
        ss.gen_msg = texts.get(r.status, ("info", r.detail))
    elif r.status == "changed":
        ss.prep_dir = str(ws.run_dir_of(r.existing))
        ss.gen_msg = ("info", f"A saved application exists from {r.existing['queued_at']}, but {r.detail}. It is kept. "
                          "Use “Generate a new version” if you want one.")
        ss.changed_for = posting_id
    else:
        ss.gen_msg = ("warning", r.detail)


def saved_applications(c) -> None:
    pkgs = store_for(c.candidate_id).queued_packages()
    if not pkgs:
        return
    st.markdown("**Your saved applications**")
    for p in pkgs:
        a, b, cbtn = st.columns([5, 3, 2])
        a.markdown(f"{p['title'] or p['identity']} · {p['employer'] or ''}")
        status = {"awaiting_review": "Awaiting your review", "approved": "Approved by you",
                  "applied_confirmed": "You confirmed applying"}.get(p["state"], p["state"])
        b.markdown(f"<span class='muted'>{status} · {p['queued_at'][:10]}</span>", unsafe_allow_html=True)
        def open_app(p=p):
            run_dir = ws.run_dir_of(p)
            ss.search_dir = str(run_dir.parent)
            select_job(p["identity"])
            ss.prep_dir = str(run_dir)
            ss.gen_msg = ("success", f"Opened saved application · $0 spent · prepared {p['queued_at']} (run {p['run_id']}). "
                                 "No model was called.")
        cbtn.button("Open application", key=f"open-{p['identity']}", on_click=open_app)


def upload_panel() -> None:
    st.markdown("**Upload my profile** (.md or .txt)")
    st.caption(FORMAT_HELP)
    c1, c2 = st.columns([3, 2])
    with c1:
        f = st.file_uploader("Profile file", type=["md", "txt"], key="upload_file", label_visibility="collapsed")
    with c2:
        st.download_button("Download the template", TEMPLATE.encode(), "aiapply_profile_template.md", "text/markdown",
                           key="dl-template")
    with st.expander("Short example"):
        st.code(EXAMPLE, language="markdown")
    if f is None:
        return
    res = validate_upload(f.name, f.getvalue(), candidate_id=ss.get("upload_id"))
    if not res.ok:
        st.error("This profile could not be used yet:\n\n" + "\n".join(f"- {e}" for e in res.errors))
        return
    ss.upload_id = res.candidate.candidate_id
    for w in res.warnings:
        st.warning(w)
    st.success(f"Parsed {len(res.candidate.profile.records)} evidence records. Check them before searching.")
    show_profile(res.candidate)
    st.caption("Your uploaded profile stays in this browser session. It is not saved to the project, the public "
               "examples, or anyone else's session. If you run a live search with it, its career evidence (not your "
               "contact details) is sent to the model provider, OpenAI.")
    def use_upload(cand=res.candidate):
        ss.uploads[cand.candidate_id] = cand
        ss.cand_id = cand.candidate_id
        ss.cand_pick = cand.label  # set the selector's own value before it is drawn again
        on_candidate_change()
    st.button("Use this profile", type="primary", key="use-upload", on_click=use_upload)


def result_card(r: dict, c, eligible: list[str]) -> None:
    title = f"**{r['title']}** · {r['employer']}" + (f" · {r['location']}" if r.get("location") else "")
    st.markdown(title)
    if r["disposition"] == "recommended":
        st.markdown(f"Why it fits: {r['fit_reason']}")
        if r.get("material_gap"):
            st.markdown(f"Gap to know about: {r['material_gap']}")
        if r.get("already_prepared"):
            st.markdown(tag("Application already prepared", "det") +
                        f" <span class='muted'>{r['already_prepared']['queued_at']}</span>", unsafe_allow_html=True)
            st.button("Open saved application", key=f"reuse-{r['posting_id']}", on_click=select_job,
                      args=(r["posting_id"], ("generate", r["posting_id"], False)))
    else:
        st.markdown(tag("Needs your answer", "scripted") + f" {r['question']}", unsafe_allow_html=True)
        st_ = store_for(c.candidate_id)
        prior = st_.clarification(r["posting_id"]) or {}
        if prior.get("answer"):
            st.markdown(f"Your answer: “{prior['answer']}”. The Scout will use it the next time you click Find jobs; "
                        "this job cannot be prepared until a search recommends it.")
        else:
            ans = st.text_input("Your answer", key=f"ans-{r['posting_id']}")
            if st.button("Save answer", key=f"save-ans-{r['posting_id']}") and ans.strip():
                st_.record_answer(r["posting_id"], ans)
                st.rerun()
            st.caption("Until you answer, this job cannot be prepared.")
    if r.get("posting_url"):
        st.markdown(f"[Open employer posting]({r['posting_url']})")
    else:
        with st.expander("Sample posting (fictional): view the saved description"):
            from aiapply.postings import load_posting
            try:
                st.markdown(load_posting(r["posting_id"]).text)
            except Exception:
                st.write("The saved description is not available.")


def documents_panel(prep: dict) -> None:
    pkg = Path(ss.prep_dir) / "preparer-1" / "package"
    manifest = json.loads((pkg / "manifest.json").read_text(encoding="utf-8")) if (pkg / "manifest.json").exists() else None
    if manifest is None:
        renders = sorted((Path(ss.prep_dir) / "preparer-1" / "renders").glob("*.pdf"))
        if renders:
            st.markdown("Drafts kept (not released):")
            for p in renders:
                file_button(p, f"Download draft {p.name}", key=f"draft-{p.name}")
        return
    judge = manifest.get("independent_judge")
    jtxt = f"Independent judge: CLEAR ({judge['review_id']}) for exactly these versions" if isinstance(judge, dict) \
        else "Independent judge: not reviewed"
    st.markdown(f"**Status:** awaiting your review (an unapproved draft; nothing was submitted). {jtxt}. "
                f"Mode: {manifest['mode']}.")
    cols = st.columns(2)
    for col, doc, title in ((cols[0], "resume", "Résumé"), (cols[1], "cover_letter", "Cover letter")):
        meta = manifest["documents"][doc]
        with col:
            st.markdown(f"**{title}** · {meta['version']} · {meta['measured_pages']} page(s)")
            file_button(pkg / f"{doc}.pdf", f"Download {title.lower()} (PDF)", key=f"dl-{doc}")
            if st.toggle("Preview (text)", key=f"pv-{doc}"):
                pdf_preview(pkg / f"{doc}.pdf", key=f"pdf-{doc}")


def purge_panel(c, posting_id: str) -> None:
    st_ = store_for(c.candidate_id)
    plan = ws.purge_plan(st_, posting_id)
    if plan is None or Path(plan["run_dir"]).resolve() != Path(ss.prep_dir).resolve():
        return
    if not ss.purge_open:
        st.button("Purge run…", key="purge-open", on_click=lambda: ss.update(purge_open=True))
        return
    with st.container(border=True):
        st.markdown(f"**Purge {c.name}'s application for {plan['title']} at {plan['employer']}?**")
        st.markdown(
            f"This removes run `{plan['run_id']}` (prepared {plan['queued_at']}): its {len(plan['files'])} generated "
            "files (drafts, rendered PDFs, the package, and the run trace) and its saved-application entry, so "
            "“Generate again” becomes available.  \n"
            "It keeps: the job search, every other job and candidate, the job's history (including any "
            "“confirmed applied” record), the classroom examples, and the spending record. Purging does not refund "
            "spend or reset the allowance, and it makes no model call.")
        a, b = st.columns(2)
        if a.button("Purge this run", type="primary", key="purge-confirm"):
            res = ws.purge_run(st_, posting_id, plan["run_id"], plan["manifest_sha256"], workspace_root())
            ss.purge_open = False
            if res.status == "purged":
                ss.prep_dir = None
                ss.gen_msg = ("info", f"Purged: {res.detail}. No model was called. “Generate again” is available.")
            else:
                ss.gen_msg = ("warning", res.detail)
            st.rerun()
        b.button("Cancel", key="purge-cancel", on_click=lambda: ss.update(purge_open=False))


def page_workspace() -> None:
    c = candidate()
    opts = list(all_candidates())
    if ss.cand_id not in opts:
        ss.cand_id = "dana-whitcombe"
    labels = [all_candidates()[k].label for k in opts]
    if ss.get("cand_pick") not in labels:
        ss.cand_pick = all_candidates()[ss.cand_id].label
    st.selectbox("Candidate", labels, key="cand_pick", on_change=on_candidate_pick)
    c = candidate()
    a, b, bb = st.columns([6, 2, 2])
    a.markdown(f"### {c.name}\n{c.role_focus}")
    b.button("View profile", key="view-profile", on_click=lambda: ss.update(show_profile=not ss.show_profile))
    bb.button("Upload profile", key="upload-profile", on_click=lambda: ss.update(show_upload=not ss.show_upload))
    if ss.show_profile:
        with st.container(border=True):
            show_profile(c)
    if ss.show_upload:
        with st.container(border=True):
            upload_panel()
    if ss.mode == "live":
        warn = "its career evidence (not contact details) will be sent to OpenAI" if c.uploaded else \
            "the synthetic profile's evidence will be sent to OpenAI"
        st.checkbox(f"I authorize a live, paid run (up to ${ws.JOURNEY_LIMIT_USD:.2f} for one search and one package); "
                    f"{warn}.", key="live_ok")
    pending = ss.pending
    if pending:
        ss.pending = None
        if pending[0] == "find":
            run_find_jobs(c)
        else:
            run_generate(c, pending[1], pending[2])
    saved_applications(c)

    find_disabled = (ss.mode == "sample" and not has_plan(c)) or (ss.mode == "live" and not ss.get("live_ok"))
    st.button("Find jobs", type="primary", key="find-jobs", disabled=find_disabled,
              on_click=lambda: ss.update(pending=("find",)))
    if ss.mode == "sample" and not has_plan(c):
        st.caption("Sample mode has scripted results only for the three synthetic candidates; your uploaded profile "
                   "can be inspected above, and searching with it needs an authorized local live run.")
    if ss.msg:
        getattr(st, ss.msg[0])(ss.msg[1])

    s = search()
    if s is not None:
        res = s["results"]
        rows = res["results"]
        shown = [r for r in rows if r["disposition"] in ("recommended", "needs_answer")]
        eligible = [r["posting_id"] for r in rows if r["disposition"] == "recommended"]
        out = res["outcome"]
        st.markdown(f"#### Results for {c.name}: {out.get('recommended', 0)} recommended"
                    + (f", {out.get('needs_answer')} waiting for your answer" if out.get("needs_answer") else ""))
        if not shown:
            st.info("No posting was recommended for this profile. See what was searched and why each job was skipped below.")
        labels = {r["posting_id"]: f"{r['title']} · {r['employer']}" for r in rows}
        if eligible:
            idx = eligible.index(ss.selected) if ss.selected in eligible else None
            opts = [labels[p] for p in eligible]
            picked = st.radio("Select one job to prepare", opts, index=idx,
                              key=f"select-{res['run_id']}-{ss.get('sel_nonce', 0)}")
            choice = eligible[opts.index(picked)] if picked is not None else None
            if choice != ss.selected:
                ss.selected, ss.prep_dir, ss.purge_open, ss.gen_msg = choice, None, False, None
                latest = ws.latest_preparation(Path(ss.search_dir), choice) if choice else None
                if latest is not None:
                    ss.prep_dir = str(latest)
        for r in shown:
            with st.container(border=True):
                result_card(r, c, eligible)
        with st.expander(f"What was searched ({len(res['searched'])} employers) and what was skipped"):
            for e in res["searched"]:
                st.markdown(f"- {e['employer']}: " + (f"{e['results']} posting(s)" if e["ok"] else f"could not be read ({e['error']})"))
            for r in rows:
                if r["disposition"] == "skipped":
                    st.markdown(f"- Skipped **{r['title']}** · {r['employer']}: {r['reason']}")
            st.caption(f"Search {out['status']} ({out['stop_reason']}). Run `{res['run_id']}`.")

        sel = next((r for r in rows if r["posting_id"] == ss.selected), None)
        g1, g2 = st.columns([2, 3])
        target = f"For: **{sel['title']}** at **{sel['employer']}**" if sel else "Select a recommended job first."
        g2.markdown(target)
        can_generate = sel is not None and sel["disposition"] == "recommended" and not ss.prep_dir
        label = "Generate again" if (sel and not ss.prep_dir and store_for(c.candidate_id).job(sel["posting_id"]) and
                                     (store_for(c.candidate_id).job(sel["posting_id"]) or {}).get("state") == "purged") \
            else "Generate résumé and cover letter"
        g1.button(label, type="primary", key="generate", disabled=not can_generate,
                  on_click=lambda: ss.update(pending=("generate", ss.selected, False)))
        if ss.get("changed_for") == ss.selected and sel is not None:
            st.button("Generate a new version (keeps the older package)", key="new-version",
                      on_click=lambda: ss.update(pending=("generate", ss.selected, True), changed_for=None))
        if ss.get("gen_msg"):
            getattr(st, ss.gen_msg[0])(ss.gen_msg[1])
        prep = prep_trace()
        if prep is not None and ss.selected == prep["outcome"].get("posting_id"):
            documents_panel(prep)
            purge_panel(c, ss.selected)
        al = ws.Allowance.from_json(json.loads((Path(ss.search_dir) / "allowance.json").read_text(encoding="utf-8")))
        parts = [f"{p['phase']} ${p['known_usd'] + p['uncertain_usd']:.4f} ({p['requests']} model request(s), {p['mode']})"
                 for p in al.phases]
        st.caption(f"Spending allowance ${al.limit_usd:.2f} for one search and one package: " + "; ".join(parts) +
                   f". Remaining ${al.remaining_usd:.4f}." + (" Scripted sample: $0 spent." if ss.mode != "live" else ""))
    activity_panel()


def activity_panel() -> None:
    st.divider()
    st.markdown("#### Activity")
    s = search()
    if s is None:
        st.caption("Nothing has run yet for this candidate. Click “Find jobs” to start; each step appears here.")
        return
    events, _ = ws.combined_timeline(Path(ss.search_dir), Path(ss.prep_dir) if ss.prep_dir else None)
    mode = s["trace"]["mode"]
    st.caption(("Recorded steps of this run, in order. " if True else "") +
               ("SCRIPTED choices (written in advance), real tools and checks." if run_label(mode) == "SCRIPTED"
                else "LIVE model choices.") + " Expand a step for details.")
    lines = act.lines(events)
    with st.container(height=360):
        for ln in lines:
            with st.expander(f"#{ln['seq']} · {ln['text']}"):
                st.caption(f"{ln['actor']} · event #{ln['seq']} · {ln['event'].get('at', '')}")
                st.json(ln["event"], expanded=False)


# =========================================================================================================
# Explanation context (current workspace run or a historical example)
# =========================================================================================================

def context() -> dict | None:
    """Everything the explanation tabs need, for the current workspace run or a chosen example."""
    if ss.explain != "current" and ss.explain in rp.BY_KEY:
        key = ss.explain
        t = rp.load_trace(key)
        meta = rp.BY_KEY[key]
        ds = list(rp.decisions(key))
        events = t.get("timeline") or []
        brief = next((e.get("brief") for e in events if e.get("kind") in ("handoff", "seeded_brief")), None)
        if brief is None and t.get("result") and isinstance(t["result"], dict) and t["result"].get("posting_id"):
            brief = t["result"]
        return {"kind": "example", "key": key, "title": meta["title"], "mode": meta["mode"], "events": events,
                "decisions": ds, "brief": brief, "profile": load_profile(), "candidate_name": "Dana Whitcombe",
                "run_id": t.get("workflow_run_id") or t.get("run_id"), "budget": t.get("budget"), "trace": t,
                "posting_id": (brief or {}).get("posting_id"), "replay_date": (t.get("started_at") or "")[:10],
                "resolve": lambda ref, key=key: rp.resolve_artifact(key, ref)}
    s = search()
    if s is None:
        return None
    c = candidate()
    events, sets = ws.combined_timeline(Path(ss.search_dir), Path(ss.prep_dir) if ss.prep_dir else None)
    trace = {"timeline": events, "mode": s["trace"]["mode"],
             "decision_points": s["trace"].get("decision_points")}
    ds = rp.decisions_for_trace(trace, sets)
    brief = None
    if ss.selected:
        row = next((r for r in s["results"]["results"] if r["posting_id"] == ss.selected), None)
        if row and row.get("brief_file"):
            brief = json.loads((Path(ss.search_dir) / row["brief_file"]).read_text(encoding="utf-8"))["brief"]
    prep = prep_trace()
    base_dirs = [Path(ss.search_dir)] + ([Path(ss.prep_dir)] if ss.prep_dir else [])

    def resolve(ref, dirs=base_dirs):
        for d in dirs:
            p = (d / str(ref).replace("\\", "/")).resolve()
            if d.resolve() in p.parents and p.suffix in (".pdf", ".json", ".md") and p.is_file():
                return p
        return None
    return {"kind": "workspace", "key": None, "title": f"{c.name} · " + (f"{brief['title']} at {brief['employer']}"
                                                                          if brief else "job search"),
            "mode": run_label(s["trace"]["mode"]), "events": events, "decisions": ds, "brief": brief,
            "profile": c.profile, "candidate_name": c.name, "run_id": s["results"]["run_id"]
            + (f" → {prep['workflow_run_id']}" if prep else ""), "budget": None, "trace": trace,
            "allowance": json.loads((Path(ss.search_dir) / "allowance.json").read_text(encoding="utf-8")),
            "posting_id": ss.selected, "replay_date": None, "resolve": resolve, "prep": prep, "search": s}


def context_bar(ctx: dict | None) -> None:
    keys = ["current"] + [c["key"] for c in rp.CATALOG]
    fmt = {"current": "This workspace run", **{c["key"]: f"Example: {c['title']}" for c in rp.CATALOG}}
    if ss.explain not in keys:
        ss.explain = "current"
    labels = [fmt[k] for k in keys]
    st.selectbox("Explain", labels, index=keys.index(ss.explain), key=f"explain_pick-{ss.tab}",
                 on_change=lambda: ss.update(explain=keys[labels.index(ss[f"explain_pick-{ss.tab}"])]))
    if ctx is None:
        st.info("Nothing to explain yet: go to Workspace, choose a candidate, and click “Find jobs” "
                "(or pick an example above).")
        return
    lab = "live" if ctx["mode"] == "LIVE" else "scripted"
    st.markdown(tag(ctx["mode"], lab) + f" &nbsp;**{ctx['title']}** <span class='muted'>· candidate "
                f"{ctx['candidate_name']} · run {ctx['run_id']}" +
                (f" · saved replay recorded {ctx['replay_date']}" if ctx["kind"] == "example" else "") + "</span>",
                unsafe_allow_html=True)


def three_steps(d: rp.Decision, agent_word: str) -> None:
    p = d.preceding
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**1. What it had just learned**")
        if p:
            st.markdown(tag(p["origin"], "seeded" if "seeded" in p["origin"] else "det") +
                        f" event #{p['seq'] if p.get('seq') else '–'}", unsafe_allow_html=True)
            st.markdown(p["summary"][:600])
        else:
            st.markdown("_not recorded in this run_")
    with c2:
        st.markdown("**2. What it chose to do next**")
        who = "LIVE model" if d.selected_by == "LIVE" else "SCRIPTED (written by a script)"
        st.markdown(f"{agent_word} selected **`{d.tool}`** ({who})")
        if d.why:
            st.markdown(f"Recorded reason: “{d.why}”")
    with c3:
        st.markdown("**3. What happened as a result**")
        body = d.result["summary"] if d.result else "_not recorded_"
        if d.result and not d.result.get("ok", True):
            body = "**Refused by a code check:** " + body
        st.markdown(body[:700])
        for s_ in d.side_events[:3]:
            st.markdown(f"<span class='muted'>#{s_['seq']} {s_['origin']}: {s_['summary'][:160]}</span>",
                        unsafe_allow_html=True)
        if d.after:
            st.markdown(f"<span class='muted'>Then: {d.after['summary']}</span>", unsafe_allow_html=True)


def inspect(d: rp.Decision, ctx: dict, label: str) -> None:
    with st.expander(label):
        st.markdown(f"**Tools offered:** " + (", ".join(f"`{t}`" for t in d.offered) + f"  \n_Source: {d.offered_source}_"
                                              if d.offered else f"_{rp.NOT_RECORDED}_"))
        st.markdown(f"**Selected tool:** `{d.tool}` · selected by {d.selected_by}")
        st.markdown(f"**Recorded reason:** {d.why or '_none recorded_'}")
        st.markdown(f"**Observation it had seen:** event #{(d.preceding or {}).get('seq', '–')}"
                    + (" (derived from event order)" if (d.preceding or {}).get("derived") else "")
                    + f" · **selection:** event #{d.seq if d.seq is not None else 'step ' + str(d.step)}"
                    + f" · **result:** event #{(d.result or {}).get('seq', '–')}")
        st.markdown(f"**Loop:** `{d.loop}` (the line marked `# >>> MODEL DECISION`)")
        if d.cost:
            st.caption(f"Cost record: {json.dumps(d.cost)}")
        st.json({"arguments": d.arguments}, expanded=False)
        if d.result:
            st.json({"result": d.result.get("raw")}, expanded=False)
        for i, ref in enumerate(d.artifacts):
            path = ctx["resolve"](ref)
            if path:
                file_button(path, f"Download {ref.split('/')[-1]}", key=f"art-{ctx['key']}-{d.id}-{i}")


def decision_stepper(ctx: dict, tab: str, ds: list, featured: rp.Decision | None) -> rp.Decision | None:
    if not ds:
        return None
    fkey = (ctx["key"] or "current", tab)
    seqs = [d.id for d in ds]
    cur = ss.focus.get(fkey)
    current = next((d for d in ds if d.seq == cur), featured or ds[0])
    i = seqs.index(current.id)
    a, b, cc = st.columns([1, 4, 1])
    if a.button("← Previous", key=f"prev-{tab}", disabled=i == 0):
        ss.focus[fkey] = ds[i - 1].seq
        st.rerun()
    b.markdown(f"<div style='text-align:center'>Decision {i + 1} of {len(ds)}: {current.label}</div>", unsafe_allow_html=True)
    if cc.button("Next →", key=f"next-{tab}", disabled=i == len(ds) - 1):
        ss.focus[fkey] = ds[i + 1].seq
        st.rerun()
    return current


# --- Scout ------------------------------------------------------------------------------------------------

def availability_block(ctx: dict, brief: dict | None) -> None:
    checks = [e for e in ctx["events"] if e.get("kind") == "availability_check"
              and (not brief or e.get("posting_id") == brief.get("posting_id"))]
    src = (brief or {}).get("source")
    if not src:
        st.markdown(tag("Sample posting", "scripted") + " A fictional saved posting (not a live opening).",
                    unsafe_allow_html=True)
        if brief:
            from aiapply.postings import load_posting
            with st.expander("Open the saved description"):
                try:
                    st.markdown(load_posting(brief["posting_id"]).text)
                except Exception:
                    st.write("The saved description is not available.")
        return
    simulated = "SIMULATED" in str(src.get("retrieval", ""))
    if src.get("posting_url"):
        st.markdown(f"[Open employer posting]({src['posting_url']})" + (" (fictional fixture board)" if simulated else ""))
    if not checks:
        st.markdown(tag("Not yet checked", "det") + " Availability is checked when the package is released, "
                    "after preparation.", unsafe_allow_html=True)
        return
    e = checks[-1]
    when = e.get("checked_at", "")
    prefix = "SIMULATED fixture check: " if simulated or e.get("mode", "").upper().startswith("SIM") else ""
    if e.get("result") == "open" and len(e.get("checks") or []) >= 2:
        date = f" on {when[:10]}" if ctx["kind"] == "example" else f" at {when}"
        st.markdown(tag(f"Open when checked{date}", "live"), unsafe_allow_html=True)
        st.markdown(prefix + "The employer's board listed this exact opening, and its job-specific application page "
                    "was available.")
        st.markdown(f"Application link (provider's own page for this job): {e.get('application_url')}")
    elif e.get("result") == "closed":
        st.markdown(tag(f"Closed when checked ({when})", "scripted"), unsafe_allow_html=True)
        st.markdown(prefix + e.get("reason", ""))
    else:
        st.markdown(tag(f"Could not be verified ({when})", "scripted"), unsafe_allow_html=True)
        st.markdown(prefix + e.get("reason", ""))
    st.caption(f"Who did what: the Scout found and assessed the role during the search; the availability checker "
               f"(deterministic code, aiapply/sources/availability.py) performed the recorded lookup at package release "
               f"(event #{e.get('seq')}).")


def why_this_job(ctx: dict, brief: dict) -> None:
    st.markdown("#### Why this job?")
    reqs = brief.get("requirements") or []
    specific_ids = ("job-", "proj-", "cert-")
    met = [r for r in reqs if r.get("status") == "met" and r.get("evidence_refs")]
    specific = [r for r in met if any(x.split(":")[-1].startswith(specific_ids) for x in r["evidence_refs"])]
    best = next((r for r in specific if r.get("required")), None) or (specific or met or [None])[0]
    if brief.get("fit_reason") or brief.get("recommendation_reason"):
        st.markdown(brief.get("fit_reason") or brief.get("recommendation_reason"))
    if best:
        ref = next((x for x in best["evidence_refs"] if x.split(":")[-1].startswith(specific_ids)), best["evidence_refs"][0])
        try:
            rec = ctx["profile"].resolve(ref)
            line = next((l[2:] for l in rec.text.splitlines() if l.startswith("- ") and not l.startswith(("- Location", "- Dates"))), "")
            st.markdown(f"Requirement: **{best['requirement']}** → met by `{ref.split(':')[-1]}` *{rec.title}*: “{line}”")
        except Exception:
            st.markdown(f"Requirement: **{best['requirement']}** → cited `{ref}`")
    gap = brief.get("material_gap") or ("; ".join(brief.get("unresolved_gaps") or []))
    st.markdown(f"Material gap: {gap or 'none recorded'}")


def page_scout() -> None:
    ctx = context()
    context_bar(ctx)
    if ctx is None:
        return
    if ss.get("show_check"):
        page_availability_example()
    brief = ctx["brief"]
    ds = [d for d in ctx["decisions"] if d.agent == "scout"]
    if brief:
        st.markdown(f"### {brief.get('title')} · {brief.get('employer')}" +
                    (f" · {brief['location']}" if brief.get("location") else ""))
        availability_block(ctx, brief)
        why_this_job(ctx, brief)
    elif ctx["kind"] == "workspace":
        st.info("Select a recommended job in Workspace to see why the Scout recommended it. Below are the Scout's "
                "decisions in this search.")
    if not ds:
        seeded = next((e for e in ctx["events"] if e.get("kind") == "seeded_brief"), None)
        st.info("The Scout did not run in this example: the Preparer started from a SEEDED (test-supplied) brief."
                if seeded else "No Scout decision was recorded in this run.")
        return
    featured = None
    pid = ctx["posting_id"]
    for d in ds:
        raw = (d.result or {}).get("raw") or {}
        if d.tool in ("recommend_posting", "handoff_to_preparer") and (not pid or raw.get("brief", {}).get("posting_id") == pid):
            featured = d
    featured = featured or ds[-1]
    st.markdown("#### One decision from this run")
    d = decision_stepper(ctx, "Scout", ds, featured)
    three_steps(d, "The Scout")
    inspect(d, ctx, "Inspect this decision")
    with st.expander("Inspect the Scout's decisions (all, in order) and the handoff"):
        st.dataframe([{"Event": x.seq, "By": x.selected_by, "Tool": x.tool,
                       "Result": (x.result or {}).get("summary", "")[:110]} for x in ds], hide_index=True, width="stretch")
        handoff = next((e for e in ctx["events"] if e.get("kind") == "handoff"), None)
        if handoff:
            st.markdown(f"**Handoff (event #{handoff['seq']}):** "
                        + ("you selected this recommendation; " if handoff.get("selected_by") == "candidate" else "")
                        + "the Preparer received this brief:")
            st.json(handoff.get("brief"), expanded=False)
        ret = next((e for e in ctx["events"] if e.get("kind") == "return"), None)
        if ret:
            after = next((x for x in ds if x.seq and x.seq > ret["seq"]), None)
            st.markdown(f"**Returned by the Preparer (event #{ret['seq']}):** {ret['return']['reason']}  \n"
                        + (f"The Scout then chose `{after.tool}` (event #{after.seq}): {(after.result or {}).get('summary', '')}"
                           if after else "No later Scout decision was recorded."))
        sources = [e for e in ctx["events"] if e.get("kind") in ("source_fetch", "source_fetch_posting")]
        if sources:
            st.markdown("**Source events (job-board requests):**")
            for e in sources:
                st.markdown(f"- #{e['seq']} {e.get('kind')}: {'ok' if e.get('ok') else 'failed'} "
                            f"{(e.get('request') or {}).get('url')}")


# --- Preparer ---------------------------------------------------------------------------------------------

def page_preparer() -> None:
    ctx = context()
    context_bar(ctx)
    if ctx is None:
        return
    ds = [d for d in ctx["decisions"] if d.agent == "preparer"]
    if not ds:
        st.info("The Preparer has not run for this selection yet. In Workspace, select a recommended job and click "
                "“Generate résumé and cover letter”.")
        return
    handoff = next((e for e in ctx["events"] if e.get("kind") in ("handoff", "seeded_brief")), None)
    featured = next((d for d in ds if d.preceding and "judge" in d.preceding["origin"]), None) \
        or next((d for d in ds if d.preceding and d.preceding["origin"] == "renderer measurement"
                 and "OVER" in d.preceding["summary"]), None) or ds[0]
    st.markdown("#### One decision from this run")
    d = decision_stepper(ctx, "Preparer", ds, featured)
    three_steps(d, "The Preparer")
    inspect(d, ctx, "Inspect this decision")
    if handoff:
        with st.expander(f"What the Preparer received (event #{handoff['seq']})"):
            if handoff.get("kind") == "seeded_brief":
                st.markdown(tag("SEEDED", "seeded") + " test-supplied brief; the Scout did not run.", unsafe_allow_html=True)
            else:
                st.markdown("The Scout's saved brief for the selected job (the same object the Scout tab shows):")
            st.json(handoff.get("brief"), expanded=False)
    # drafts and page counts
    renders = [e for e in ctx["events"] if e.get("kind") == "observation" and e.get("tool") == "render_draft" and e.get("ok")]
    if renders:
        st.markdown("#### Draft versions and measured page counts")
        st.table([{"Event": f"#{e['seq']}", "Version": e["result"]["version"], "Pages": e["result"]["measured_pages"],
                   "Limit": e["result"]["page_limit"], "Within limit": "yes" if e["result"]["within_limit"] else "no"}
                  for e in renders])
        over = [e for e in renders if not e["result"]["within_limit"]]
        if over:
            nxt = next((x for x in ds if x.seq and x.seq > over[0]["seq"]), None)
            st.markdown(f"Where judgment mattered: the renderer (code) measured {over[0]['result']['version']} at "
                        f"{over[0]['result']['measured_pages']} pages; the Preparer chose what to shorten"
                        + (f" (event #{nxt.seq}, `{nxt.tool}`)." if nxt else "."))
        else:
            st.caption("Every render was within its page limit, so no shortening decision occurred in this run.")
    ret = next((e for e in ctx["events"] if e.get("kind") == "return"), None)
    path = " → ".join(f"{x.tool}" for x in ds)
    if ret:
        st.markdown(f"**Returned to the Scout:** {ret['return']['reason']} (event #{ret['seq']}); see the Scout tab "
                    "for what the Scout chose next.")
    else:
        st.caption(f"Path this run took (no return to the Scout): {path}")
    if ctx["key"] == "m1b-live":
        a, b = rp.decision_by_seq("m1b-live", 25), rp.decision_by_seq("m1b-live", 29)
        st.markdown("##### Both queue attempts")
        st.table([{"Event": f"#{x.seq}", "Résumé": x.arguments.get("resume_version"),
                   "Cover letter": x.arguments.get("cover_letter_version"), "Result": x.result["summary"][:90]} for x in (a, b)])
        same = all(a.arguments.get(k) == b.arguments.get(k) for k in ("resume_version", "cover_letter_version"))
        st.markdown("Same document versions on both attempts: **yes**." if same else "The versions differ between attempts.")


# --- Judge ------------------------------------------------------------------------------------------------

def page_judge() -> None:
    ctx = context()
    context_bar(ctx)
    if ctx is None:
        return
    st.caption("Architecture: the Scout and the Preparer are tool-selecting agents. The Judge is an independent LLM "
               "reviewer: it selects no tools, sees fresh input, and is reached only through the Preparer's "
               "`request_review`. Code validates its output before the Preparer sees it.")
    reviews = [e for e in ctx["events"] if e.get("kind") == "review"]
    if not reviews:
        st.info("The Judge has not reviewed anything in this run yet. It runs when the Preparer requests a review "
                "during “Generate résumé and cover letter”.")
        return
    labels = [f"#{e['seq']} {e['review_id']}: {str(e['status']).upper()}" for e in reviews]
    picked = st.radio("Review", labels, horizontal=True, key=f"judge-review-{ctx['key'] or 'current'}")
    e = reviews[labels.index(picked)]
    rv = e.get("reviewed", {})
    st.markdown(tag(run_label(e.get("selected_by", "")), "live" if str(e.get("selected_by", "")).startswith("LIVE")
                    else "scripted") + f" Judge output {'from a live model' if str(e.get('selected_by', '')).startswith('LIVE') else 'written by a script'}",
                unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**What the reviewer received**")
        st.markdown(f"- Posting `{rv.get('posting_id')}` (text hash `{rv.get('posting_text_sha256')}`)\n"
                    f"- Evidence version `{rv.get('profile_version')}`\n"
                    f"- Résumé **{rv.get('resume_version')}** (hash `{rv.get('resume_hash')}`)\n"
                    f"- Cover letter **{rv.get('cover_letter_version')}** (hash `{rv.get('cover_letter_hash')}`)")
    with c2:
        st.markdown("**Verdict**")
        st.markdown(f"**{str(e['status']).upper()}**: {e.get('summary', '')}")
        cv = e.get("code_validation") or {}
        st.caption(f"Code validation: {'passed' if cv.get('ok') else 'failed'} ({cv.get('checked', '')})")
    findings = e.get("findings") or []
    if not findings:
        st.success("No findings: the reviewer reported no problem with this exact pair, so there was nothing for the "
                   "Preparer to correct.")
    for f in findings:
        with st.container(border=True):
            st.markdown(f"**{f['severity'].title()} · {f['issue_type'].replace('_', ' ')}** in {f['document']} {f['version']}")
            st.markdown(f"Affected text: “{f['excerpt']}”")
            if f.get("evidence_ref"):
                st.markdown(f"Source passage `{f['evidence_ref']}`: “{f.get('source_quote', '')}”")
            st.markdown(f"Feedback delivered to the Preparer: {f['explanation']}")
            st.caption("Where judgment mattered: code checked that the cited record exists and that the quotation "
                       "occurs in it; the judge assessed whether that passage supports the claim.")
    nxt = next((d for d in ctx["decisions"] if d.agent == "preparer" and d.preceding and d.preceding.get("seq") and
                d.preceding["seq"] > e["seq"]), None)
    if findings and nxt:
        st.markdown(f"**What the Preparer did next:** event #{nxt.seq}, `{nxt.tool}` — {(nxt.result or {}).get('summary', '')}")
        def go_prep(seq=nxt.seq, k=ctx["key"] or "current"):
            ss.focus[(k, "Preparer")] = seq
            ss.tab = "Preparer"
        st.button(f"Open this decision in the Preparer tab (#{nxt.seq})", key="to-prep", on_click=go_prep)
        recheck = next((r for r in reviews if r["seq"] > e["seq"]), None)
        if recheck:
            rr = recheck["reviewed"]
            st.markdown(f"**Recheck:** event #{recheck['seq']}, {str(recheck['status']).upper()} for "
                        f"{rr['resume_version']} + {rr['cover_letter_version']}.")
    if ctx["key"] == "m2-live":
        st.markdown("##### The challenged sentence")
        v1 = rp.draft_passage("m2-live", "resume-v1", "sections[1].entries[0].bullets[0]")
        v2 = rp.draft_passage("m2-live", "resume-v2", "sections[1].entries[0].bullets[0]")
        a, b = st.columns(2)
        a.markdown(tag("SEEDED", "seeded") + " resume-v1 (test-supplied)", unsafe_allow_html=True)
        a.info(v1)
        b.markdown(tag("LIVE", "live") + " resume-v2 (Preparer's edit, event #12)", unsafe_allow_html=True)
        b.success(v2)
        with st.expander("What the judge missed (found by inspection afterwards)"):
            s1, s2 = rp.draft_passage("m2-live", "resume-v1", "summary"), rp.draft_passage("m2-live", "resume-v2", "summary")
            st.markdown(f"Summary in resume-v1: “{s1}”  \nSummary in resume-v2: “{s2}”")
            st.write(rp.M2_MEASURED_RESULTS_NOTE)


# --- Evaluation -------------------------------------------------------------------------------------------

def run_checks(ctx: dict) -> list[dict]:
    ev = ctx["events"]
    obs = [e for e in ev if e.get("kind") == "observation"]
    saves = [e for e in obs if e.get("tool") in ("save_resume_draft", "save_cover_letter_draft")]
    bad_refs = [e for e in saves if not e.get("ok") and "does not resolve" in json.dumps(e.get("result"))]
    renders = [e for e in obs if e.get("tool") == "render_draft" and e.get("ok")]
    reviews = [e for e in ev if e.get("kind") == "review"]
    queued = next((e for e in obs if e.get("tool") == "queue_for_review" and e.get("ok")), None)
    refusals = [e for e in obs if e.get("tool") == "queue_for_review" and not e.get("ok")]
    avail = [e for e in ev if e.get("kind") == "availability_check"]
    rows = []
    if saves:
        rows.append({"Check": "Evidence references resolve (code)", "Recorded outcome":
                     f"{sum(1 for e in saves if e.get('ok'))} draft(s) saved with resolving references; "
                     f"{len(bad_refs)} save(s) refused for an unresolved reference"})
    for e in renders:
        r = e["result"]
        rows.append({"Check": f"Page limit, {r['version']} (renderer, code)", "Recorded outcome":
                     f"{r['measured_pages']} page(s), limit {r['page_limit']}: {'within' if r['within_limit'] else 'OVER'} (#{e['seq']})"})
    for e in reviews:
        rv = e["reviewed"]
        rows.append({"Check": f"Judge review of exact versions {rv['resume_version']} + {rv['cover_letter_version']}",
                     "Recorded outcome": f"{str(e['status']).upper()}, {len(e.get('findings') or [])} finding(s); "
                                         f"code validation {'passed' if (e.get('code_validation') or {}).get('ok') else 'failed'} (#{e['seq']})"})
    for e in refusals:
        rows.append({"Check": "Release gate (queue_for_review, code)", "Recorded outcome":
                     f"refused at #{e['seq']}: {rp.summarize('queue_for_review', e.get('result'), False)[:160]}"})
    for e in avail:
        rows.append({"Check": "Availability at release (code)", "Recorded outcome":
                     f"{str(e.get('result')).upper()} at {e.get('checked_at')}: {e.get('reason', '')[:140]}"})
    if queued:
        docs = queued["result"]["package"]["documents"]
        rows.append({"Check": "Released package", "Recorded outcome":
                     f"queued at #{queued['seq']}: {docs['resume']['version']} + {docs['cover_letter']['version']} "
                     "(unapproved draft; nothing submitted)"})
    sc = sum(1 for e in ev if e.get("kind") == "tool_call" and str(e.get("actor", "")).startswith("scout"))
    pc = sum(1 for e in ev if e.get("kind") == "tool_call" and str(e.get("actor", "")).startswith("preparer"))
    rows.append({"Check": "Model requests recorded", "Recorded outcome": f"Scout {sc}, Preparer {pc}, Judge {len(reviews)} "
                 f"({'LIVE' if ctx['mode'] == 'LIVE' else 'SCRIPTED: no API request was made'})"})
    if ctx.get("allowance"):
        al = ctx["allowance"]
        rows.append({"Check": "Spend (shared allowance)", "Recorded outcome": "; ".join(
            f"{p['phase']} ${p['known_usd'] + p['uncertain_usd']:.4f}" for p in al["phases"]) + f" of ${al['limit_usd']:.2f}"})
    elif ctx.get("budget"):
        b = ctx["budget"]
        rows.append({"Check": "Spend", "Recorded outcome": f"known ${b.get('known_spend_usd', 0):.6f}, uncertain "
                     f"${b.get('uncertain_spend_upper_bound_usd', 0):.6f}, cap ${b.get('limit_usd')}"
                     + ("" if ctx["mode"] == "LIVE" else " (scripted: $0 actually spent)")})
    return rows


def _requests(path: Path) -> dict:
    t = json.loads(path.read_text(encoding="utf-8"))
    tl = t.get("timeline", [])
    return {"Preparer": sum(1 for e in tl if e.get("kind") == "tool_call" and e.get("actor") == "preparer model"),
            "Judge": sum(1 for e in tl if e.get("kind") == "review"), "outcome": (t.get("outcome") or {}).get("status")}


INCIDENTS = [("INC-004", "Mutation experiment: no test caught an ignored judge stop signal (fixed; test added)."),
             ("INC-005", "LIVE judge run: the planted leadership claim was caught and repaired; the revision added an "
                         "unflagged plural (“measured results”)."),
             ("INC-007", "A job-board posting closes between discovery and queueing: the package is held, drafts kept."),
             ("INC-008", "Two processes prepare the same posting: duplicate release prevented; duplicate spending fixed "
                         "with a preparation reservation.")]


def page_availability_example() -> None:
    ex = rp.availability_example()
    cap, chk = ex["capture"], ex["check"]
    st.markdown("##### Release-time check on a real employer site (saved observation)")
    page, api = cap["employer_page"], cap["official_posting_endpoint"]
    c1, c2 = st.columns(2)
    c1.markdown(f"Employer careers page `{page['url']}` at {page['requested_at']}: **HTTP {page['status']}** (a generic "
                "roles page, not this job)")
    c2.markdown(f"Official job-board endpoint for this job `{api['url']}` at {api['requested_at']}: **HTTP {api['status']}**")
    st.markdown(f"Classified **{chk['result'].upper()}** ({chk['checked_at']}): {chk['reason']} A generic careers page "
                "is never shown as a verified application link.")


def page_evaluation() -> None:
    ctx = context()
    context_bar(ctx)
    st.markdown("### Checks on this run")
    if ctx is not None:
        st.caption("Only checks and outcomes recorded in this run's trace. Labels: SCRIPTED = choices written by a "
                   "script; the tools, renderer, validation, and release checks are real code either way; LIVE = a "
                   "real model call.")
        st.table(run_checks(ctx))
    st.markdown("### Project evaluation")
    st.markdown("**Induced incidents** (details in `docs/incident_log.md`):")
    for inc, text in INCIDENTS:
        st.markdown(f"- **{inc}**: {text}")
    st.markdown("**Before and after: concurrent preparation of one posting (INC-008)**")
    before_a = _requests(REPO_ROOT / "evidence/m3/concurrent-queue/proc-a/trace.json")
    before_b = _requests(REPO_ROOT / "evidence/m3/concurrent-queue/proc-b/trace.json")
    after = {p: json.loads((REPO_ROOT / f"evidence/m3/concurrent-reserved/{p}.summary.json").read_text(encoding="utf-8"))
             for p in ("proc-a", "proc-b")}
    st.table([
        {"Experiment": "Before the fix (evidence/m3/concurrent-queue)", "Process": "proc-a",
         "Preparer requests": before_a["Preparer"], "Judge requests": before_a["Judge"], "Outcome": before_a["outcome"]},
        {"Experiment": "Before the fix", "Process": "proc-b", "Preparer requests": before_b["Preparer"],
         "Judge requests": before_b["Judge"], "Outcome": before_b["outcome"]},
        *[{"Experiment": "After the reservation fix (evidence/m3/concurrent-reserved)", "Process": p,
           "Preparer requests": a["request_attempts"]["preparer"], "Judge requests": a["request_attempts"]["judge"],
           "Outcome": a["status"]} for p, a in after.items()]])
    st.caption("SCRIPTED choices in two real OS processes against one SQLite file; request attempts were counted. Before: "
               "both contenders reached preparation. After: the losing run made zero Preparer and zero Judge requests.")
    page_availability_example()
    st.markdown("**Not measured yet**")
    st.table([{"Measure": "Judge accuracy on held-out cases", "Status": "Not measured yet"},
              {"Measure": "Comparison with a deterministic baseline", "Status": "Not measured yet"}])
    st.caption("Passing unit tests show that code paths behave as specified; they are not an accuracy score.")
    st.markdown("### Example walkthroughs")
    st.caption("Recorded runs from earlier milestones. Choosing one makes the Scout, Preparer, Judge, and Evaluation "
               "tabs explain it; the Workspace keeps your own candidate and search.")
    for c in rp.CATALOG:
        a, b = st.columns([4, 1])
        a.markdown(f"{tag(c['mode'], 'live' if c['mode'] == 'LIVE' else 'scripted')} **{c['title']}**: {c['summary']}",
                   unsafe_allow_html=True)
        tab = "Judge" if c["key"] == "m2-live" else ("Preparer" if c["key"] in ("m1b-live", "scripted-overlong", "m2-scripted")
                                                     else "Scout")
        b.button("Explain", key=f"ex-{c['key']}", on_click=set_explain, args=(c["key"], tab))


{"Workspace": page_workspace, "Scout": page_scout, "Preparer": page_preparer, "Judge": page_judge,
 "Evaluation": page_evaluation}[ss.tab]()
