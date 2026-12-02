"""AI Apply: the signed-in live workspace.

Run (from the repository root; set the key only in this process's environment):

    .venv\\Scripts\\python -m streamlit run streamlit_app.py --server.address 127.0.0.1

Journey: sign in → choose a profile → browse jobs → open one → Prepare résumé & cover letter (the Preparer and the
independent Judge) → open and download the documents.

Every page call goes through ``aiapply.live.Workspace``, which re-checks the session in the database before each
operation. There is no sample mode and no silent substitution: if live execution is not configured, the page says
so (configuration names only for administrators). Explanations are built from recorded events by
``aiapply.story``; no model is called to explain anything. Pages: Jobs, Scout, Preparer, Judge, History & Memory,
Evaluation, Deployment.

Layout conventions (docs/review/ui_audit_2026-11-27.md, design/mockups/): one blue primary action per view, real
navigation tabs, compact rows that open a detail view, wrapped tables (never cut-off cells), and technical
identifiers only under "Technical details". Containers whose key starts with ``desk-`` are hidden on phones and
``mob-`` ones on wider screens, so a phone gets a focused view instead of a squeezed side panel.
"""

from __future__ import annotations

import html
import json
import os
from pathlib import Path

import streamlit as st

from aiapply.envfile import load_local_env

load_local_env()  # <repo>/.env before any configuration is read; real environment variables win

from aiapply import replay as rp  # noqa: E402
from aiapply import story as sy
from aiapply.accounts import AppStore, AuthError
from aiapply.candidates import EXAMPLE, FORMAT_HELP, TEMPLATE
from aiapply.evidence import REPO_ROOT
from aiapply.ledger import ADDITIONAL_PREPARATION_CAP_USD, DISCOVERY_SHARE_USD, JOURNEY_CAP_USD
from aiapply.live import (PAGE_SIZE, ConfigProblem, Workspace, is_active_match, live_employers, runtime_problems,
                          test_double_active)
from aiapply.sources.location import LABELS as ELIGIBILITY
from aiapply.sources.pool import concise_location

st.set_page_config(page_title="AI Apply", page_icon="📄", layout="wide")
st.markdown(
    """<style>
    :root { --ink:#1f2328; --muted:#59636e; --line:#d8dee4; --soft:#f6f8fa; --accent:#1f4f8f; --accent-soft:#e8eef7;
            --ok:#1a7f37; --ok-soft:#dafbe1; --warn:#9a6700; --warn-soft:#fff8c5; --bad:#cf222e; --bad-soft:#ffebe9; }
    html, body, [class*="css"] { font-size: 16px; }
    .block-container { max-width: 1180px; padding-top: 2.6rem; padding-bottom: 3rem; }
    h3 { margin-top: 0.2rem; }
    .sec { font-size: 1.12rem; font-weight: 700; margin: 1.1rem 0 0.15rem 0; color: var(--ink); }
    .muted { color: var(--muted); font-size: 0.92rem; }
    .chip { display:inline-block; padding: 1px 9px; border-radius: 999px; font-size: 0.8rem; font-weight: 600;
            margin: 2px 4px 2px 0; background: var(--soft); color: var(--ink); white-space: nowrap; }
    .chip.ok { background: var(--ok-soft); color: var(--ok); } .chip.bad { background: var(--bad-soft); color: var(--bad); }
    .chip.warn { background: var(--warn-soft); color: var(--warn); } .chip.info { background: var(--accent-soft); color: var(--accent); }
    .chip.pick { background: var(--accent); color: #fff; }
    .quote { border-left: 3px solid var(--line); padding: 4px 12px; margin: 6px 0 8px 0; }
    .diff del { background: var(--bad-soft); color: #82071e; }
    .diff ins { background: var(--ok-soft); color: #116329; text-decoration: none; }
    table.tbl { width: 100%; border-collapse: collapse; font-size: 0.92rem; margin: 2px 0 10px 0; }
    table.tbl th, table.tbl td { text-align: left; vertical-align: top; padding: 6px 8px; border-top: 1px solid var(--line);
            white-space: normal; overflow-wrap: anywhere; }
    table.tbl th { color: var(--muted); font-weight: 600; border-top: none; }
    table.tbl caption { caption-side: top; text-align: left; font-weight: 700; padding: 6px 0 2px 0; color: var(--ink); }
    .tl-row { display: flex; gap: 8px; align-items: flex-start; padding: 3px 0 3px 4px; margin-bottom: 1rem;
              font-size: 0.92rem; color: #3c4043; }
    .badge { flex: 0 0 auto; border-radius: 6px; font-size: 0.72rem; font-weight: 700; padding: 1px 6px; margin-top: 2px; }
    .badge.info { background: #eef1f5; color: #3c4043; } .badge.rule { background: var(--warn-soft); color: var(--warn); }
    .badge.choice { background: var(--accent); color: #fff; }
    [class*="st-key-tl-"] button, [class*="st-key-tlsel-"] button, [class*="st-key-row-"] button {
        justify-content: flex-start !important; text-align: left !important; }
    [class*="st-key-tl-"] button > div, [class*="st-key-tlsel-"] button > div, [class*="st-key-row-"] button > div {
        justify-content: flex-start !important; }
    [class*="st-key-tl-"] button p, [class*="st-key-tlsel-"] button p, [class*="st-key-row-"] button p {
        text-align: left !important; white-space: normal; }
    [class*="st-key-tlsel-"] button { background: var(--accent-soft) !important; border: 1px solid var(--accent) !important; }
    [class*="st-key-tl-"] { gap: 0.15rem !important; }
    [class*="st-key-tl-"] button, [class*="st-key-tlsel-"] button { min-height: 1.9rem; padding: 2px 8px !important; }
    [class*="st-key-row-"] button p { font-weight: 600; color: var(--accent); text-decoration: underline; }
    @media (max-width: 640px) {
      .block-container { padding-left: 1rem; padding-right: 1rem; padding-top: 3.4rem; }
      [class*="st-key-desk-"] { display: none !important; }
      .stTabs [role="tablist"] { flex-wrap: wrap !important; overflow: visible !important; row-gap: 2px; }
      .stTabs [role="tablist"] [role="tab"] { padding-left: 2px; padding-right: 10px; }
      .st-key-hdr [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; gap: 0.4rem 0.5rem; }
      .st-key-hdr [data-testid="stColumn"] { min-width: 0 !important; width: auto !important; flex: 1 1 0 !important; }
      .st-key-hdr [data-testid="stColumn"]:first-child { flex: 0 0 auto !important; }
      .st-key-hdr [data-testid="stColumn"]:nth-child(2) { order: 3; flex: 1 1 100% !important; }
      .st-key-hdr h3 { font-size: 1.15rem; }
      table.stack thead { display: none; }
      table.stack tr { display: block; border-top: 1px solid var(--line); padding: 6px 0; }
      table.stack td { display: block; border: none; padding: 1px 0; }
      table.stack td[data-l]::before { content: attr(data-l) ": "; font-weight: 600; color: var(--muted); }
    }
    @media (min-width: 641px) { [class*="st-key-mob-"] { display: none !important; } }
    .st-key-jobdetail { scroll-margin-top: 4.25rem; }
    .st-key-scrolljs { display: none; }
    </style>""",
    unsafe_allow_html=True,
)

PAGES = ["Jobs", "Scout", "Preparer", "Judge", "History & Memory", "Evaluation", "Deployment"]
JOB_TABS = ["Matches", "Needs your answer", "Ready to recheck", "Needs attention", "Prepared", "Dismissed",
            "All checked"]
ss = st.session_state
APP = AppStore()
E = lambda s: html.escape(str(s), quote=False)  # text content; attributes use html.escape


def chip(text: str, kind: str = "") -> str:
    return f'<span class="chip {kind}">{E(str(text))}</span>'


def sec(text: str) -> None:
    st.markdown(f'<div class="sec">{E(text)}</div>', unsafe_allow_html=True)


def muted(text: str) -> None:
    st.markdown(f'<span class="muted">{E(text)}</span>', unsafe_allow_html=True)


def money(x: float) -> str:
    return f"${x:.2f}" if x >= 0.01 or x == 0 else f"${x:.4f}"


def table(head: list[str], rows: list[list[str]], caption: str = "", stack: bool = True) -> str:
    """A wrapped HTML table (cells are already-escaped HTML). On phones a ``stack`` table shows one item per block."""
    th = "".join(f"<th>{E(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(f'<td data-l="{html.escape(h)}">{c}</td>' for h, c in zip(head, r)) + "</tr>" for r in rows)
    cap = f"<caption>{E(caption)}</caption>" if caption else ""
    return f'<table class="tbl{" stack" if stack else ""}">{cap}<thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>'


# =========================================================================================================
# Sign-in (server-side session check on every rerun and inside every Workspace call)
# =========================================================================================================

def sign_in_screen(note: str = "") -> None:
    st.markdown("## AI Apply")
    st.markdown("Sign in with the account you were assigned.")
    if os.environ.get("AIAPPLY_REVIEW_WORKSPACE"):
        st.markdown(chip("EXPERIMENT REVIEW WORKSPACE", "warn") + " Saved experiment runs, browse only; paid execution "
                    "is off.", unsafe_allow_html=True)
    if note:
        st.warning(note)
    with st.form("signin"):
        user = st.text_input("Username", key="si_user")
        pw = st.text_input("Password", type="password", key="si_pw")
        if st.form_submit_button("Sign in", type="primary"):
            token, msg = APP.sign_in(user, pw)
            if token:
                ss.clear()
                ss.token = token
                st.rerun()
            st.error(msg)
    st.caption("No public registration: accounts are created by the course operator. Your workspace (profiles, "
               "searches, documents, answers) is visible only to your account.")


def sign_out() -> None:
    try:
        APP.sign_out(ss.get("token"))
    finally:
        ss.clear()  # nothing of the previous account stays in this browser session


try:
    ACCOUNT = APP.authorize(ss.get("token"))
except AuthError as exc:
    had = bool(ss.get("token"))
    if had:  # an ended session: drop everything it held (but never the sign-in form's own submitted values)
        ss.clear()
    sign_in_screen(f"{exc}." if had else "")
    st.stop()

W = Workspace(APP, ss.token)
for k, v in {"page": "Jobs", "profile_id": "dana-whitcombe", "sel": None, "page_no": 0, "view_run": None, "msg": None,
             "show_profile": False, "show_upload": False, "open_docs": None, "confirm_delete": None,
             "confirm_applied": None, "jobs_sub": "Matches", "ans_sel": None, "drafts": {}, "focus": {},
             "hist_sub": "History", "scroll": None, "scroll_n": 0}.items():
    ss.setdefault(k, v)

PROFILES = W.profiles()
EMPTY = not PROFILES  # every candidate was deleted: upload one or restore the demo profile
if EMPTY:
    ss.profile_id = None
    PROFILE = {"profile_id": None, "name": "No candidate yet", "kind": "uploaded"}
else:
    if ss.profile_id not in {p["profile_id"] for p in PROFILES}:
        ss.profile_id = PROFILES[0]["profile_id"]
    PROFILE = next(p for p in PROFILES if p["profile_id"] == ss.profile_id)
PROBLEMS = runtime_problems(APP)
UNAVAILABLE = "Searching and preparing are switched off right now."


def reset_selection() -> None:
    for k in ("sel", "view_run", "msg", "open_docs", "confirm_delete", "confirm_applied", "ans_sel",
              "confirm_delete_candidate", "scout_job"):
        ss[k] = None
    ss.page_no = 0
    ss.focus = {}
    ss.show_profile = ss.show_upload = False


def on_profile_pick() -> None:
    ss.profile_id = next(p["profile_id"] for p in PROFILES if p["name"] == ss.profile_pick)
    reset_selection()


def go(page: str, **state) -> None:
    """Switch the navigation tab (and any shared selection) from a button callback."""
    ss.update(state)
    ss.page = page


def open_why(row: dict) -> None:
    """The Scout page at the run that produced this job's current assessment, with the job selected (2026-12-01:
    users had to guess which internal session held a job's decision)."""
    ss.scout_job = row["posting_id"]
    go("Scout", view_run=row.get("row_run_id"))


def why_button(container, row: dict, key: str) -> None:
    container.button("Why this result?", key=f"why-{key}-{row['posting_id']}", icon=":material/help:",
                     disabled=not row.get("row_run_id"), on_click=lambda r=row: open_why(r),
                     help="The Scout's assessment of this job, in the run that produced its current status.")


def go_jobs(sub: str, **state) -> None:
    ss.update(state)
    ss.jobs_sub, ss.jobs_force = sub, True
    ss.page = "Jobs"


# --- compact header: name, profile selector, account menu --------------------------------------------------

_hdr = st.container(key="hdr")
h1, h2, h3 = _hdr.columns([1.3, 3, 1.4], vertical_alignment="center")
h1.markdown("### AI Apply")
names = [p["name"] for p in PROFILES]
if ss.pop("pick_sync", False) or ss.get("profile_pick") not in names:
    # the profile changed in code (created, updated, opened): set the selector before it is drawn, so the browser's
    # old selection can't switch it back on the next click
    ss.profile_pick = PROFILE["name"]
with h2:
    if EMPTY:
        st.markdown('<span class="muted">No candidate in this account yet</span>', unsafe_allow_html=True)
    else:
        st.selectbox("Profile", names, key="profile_pick", on_change=on_profile_pick,
                     label_visibility="collapsed",
                     help=None if PROFILE["kind"] == "uploaded" else "A synthetic demonstration profile (fictional person).")
with h3:
    with st.popover(f"{ACCOUNT.display_name}", icon=":material/account_circle:", width="stretch"):
        st.markdown(f"Signed in as **{E(ACCOUNT.display_name)}** ({E(ACCOUNT.username)})")
        prev_s = W.preview_search()
        st.markdown(f"**Balances**  \nYour account: {money(prev_s['account'])} left  \nWhole application: "
                    f"{money(prev_s['application'])} left")
        st.caption(f"Each search can use up to {money(DISCOVERY_SHARE_USD)}, and preparing one application from it "
                   f"up to the rest of {money(JOURNEY_CAP_USD)}. Every new search, and every further application, has "
                   "its own allowance; these are maximums, not charges. Browsing, opening, downloading and deleting "
                   "send no model request, so they cost nothing.")
        if ACCOUNT.is_admin and PROBLEMS:
            st.markdown("**Configuration (administrator)**")
            for prob in PROBLEMS:
                st.markdown(f"- {E(prob)}")
        st.button("Sign out", key="signout", on_click=sign_out)
if len(PROFILE["name"]) > 30:
    with st.container(key="mob-fullname"):
        st.caption(f"Profile: {PROFILE['name']}")
if os.environ.get("AIAPPLY_REVIEW_WORKSPACE"):  # a read-only review instance over saved experiment artifacts
    st.markdown(chip("EXPERIMENT REVIEW WORKSPACE", "warn") + " " + E(os.environ["AIAPPLY_REVIEW_WORKSPACE"])
                + " Paid execution is off: nothing here runs a model, and nothing here is a real application.",
                unsafe_allow_html=True)
if test_double_active():
    st.markdown(chip("TEST DOUBLE", "warn") + " This server uses offline verification doubles (fixture boards and "
                "scripted model outputs). Results are not real jobs or model decisions.", unsafe_allow_html=True)


# =========================================================================================================
# Shared helpers
# =========================================================================================================

def pdf_text_preview(path: Path, key: str) -> None:
    from pypdf import PdfReader
    pages = PdfReader(str(path)).pages
    st.caption(f"Text of each page ({sy.plural(len(pages), 'page')}). Download the PDF to see the layout.")
    for i, page in enumerate(pages, 1):
        st.text_area(f"Page {i}", page.extract_text() or "", height=220, disabled=True, key=f"{key}-p{i}")


def record_titles(profile) -> dict[str, str]:
    out = {r.evidence_id: r.title for r in profile.records}
    for r in profile.records:  # one line of a record (an accomplishment): "title — line"
        for iid, text in profile.items(r.evidence_id):
            out[iid] = f"{r.title} — {text[:110]}{'…' if len(text) > 110 else ''}"
    return out


def evidence_words(refs: list[str], titles: dict[str, str]) -> str:
    out = []
    for ref in refs or []:
        eid = str(ref).split(":")[-1]
        if eid.startswith("mem-") or eid.startswith("clar-"):
            out.append("your saved answer")
        else:
            out.append(titles.get(eid, eid))
    return "; ".join(dict.fromkeys(out))


STATUS_CHIP = {"met": "ok", "candidate_confirmed": "info", "accepted_by_preference": "info"}
SHORT_STATUS = {"met": "Met", "not_established": "Not established", "contradicted": "Contradicted",
                "candidate_confirmed": "Confirmed by your answer", "accepted_by_preference": "Accepted by your preference"}


from aiapply.scout.requirements import requirement_category  # noqa: E402
UNDECIDED_LINE_REASON = "No decision was given for this line; recorded as left out."  # = preparer.tools (tested)


def requirements_html(reqs: list[dict], titles: dict[str, str], posting_text: str | None,
                      original: dict[str, dict] | None = None, state: dict | None = None) -> tuple[str, list[str]]:
    """Requirements grouped by the classification preparation uses (required, preferred, job duty; see
    ``requirement_category``), with status and evidence. The posting's headings never move an item between groups:
    when they disagree, the item keeps its group and gets a "Check type" note. Returns the HTML and the notes."""
    groups: dict[str, list[list[str]]] = {"required": [], "preferred": [], "duty": []}
    notes: list[str] = []
    for group, q, note in [(g, q, n) for g, items in sy.group_requirements(reqs, posting_text).items() for q, n in items]:
        if note:
            notes.append(f"“{q['requirement']}”: {note}")
        status = q.get("status")
        ev = evidence_words(q.get("evidence_refs"), titles)
        if status in ("met", "candidate_confirmed", "accepted_by_preference"):
            ev_html = E(ev) if ev else '<span class="muted">nothing named</span>'
            if q.get("support") and not q.get("corrected"):  # support-2026-11-28: what the Scout quoted and why
                quotes = "; ".join(f"“{E(s['passage'])}”" for s in q["support"])
                src = "From your answer" if status == "candidate_confirmed" else "From your profile"
                ev_html += f'<br><span class="muted">{src}: {quotes}. Why it counts: {E(q.get("explanation") or "")}</span>'
            if q.get("support_shown") is False and not q.get("corrected") and status == "candidate_confirmed":
                ev_html += "<br>" + chip("Not stated in the answer", "bad") + ' <span class="muted">The cited answer ' \
                           "doesn't state this, so it isn't counted as confirmed; it stays unknown (not a no).</span>"
            elif q.get("support_shown") is False and not q.get("corrected"):
                ev_html += "<br>" + chip("Detail not shown", "bad") + ' <span class="muted">The quoted lines ' \
                           "don't show this requirement's specific detail, so it isn't counted as met; it's treated " \
                           "as a gap in your experience.</span>"
        elif group == "duty":
            ev_html = "Your profile doesn't show this duty before." + (f' <span class="muted">Looked at: {E(ev)}</span>' if ev else "")
        elif q.get("support_not_shown") and q.get("note") == "cited a saved answer that does not state this":
            ev_html = ("Not established: your saved answer was cited, but it doesn't state this. Unknown, not a no."
                       + (f' <span class="muted">Cited: {E(ev)}</span>' if ev else ""))
        else:
            ev_html = "Not shown in your profile." + (f' <span class="muted">Looked at: {E(ev)}</span>' if ev else "")
        req_html = E(q["requirement"])
        if note:
            req_html += " " + chip("Check category", "warn")
        changed = ""
        if original is not None:
            o = original.get(q["requirement"])
            if q.get("corrected") or (o is not None and (o.get("status") != q.get("status")
                                                         or bool(o.get("required")) != bool(q.get("required")))):
                changed = " " + chip("Corrected later", "info")
        if group == "duty" and status not in STATUS_CHIP:
            status_html = chip("Not shown before", "warn")  # a duty is not a qualification: never shown as a blocker
        else:
            status_html = chip(SHORT_STATUS.get(status, sy.requirement_status(status)), STATUS_CHIP.get(status, "bad"))
        groups[group].append([req_html, status_html + changed, ev_html])
    caps = {"required": "Required qualifications", "preferred": "Preferred qualifications",
            "duty": "Job duties (what the job involves; they don't decide whether you qualify)"}
    out = "".join(table(["Requirement", "Status", "From your profile"], rows, caption=f"{caps[g]} ({len(rows)})")
                  for g, rows in groups.items() if rows)
    # Posting lines the assessment does not cover, from the same current state preparation gates on.
    unassessed, review = sy.uncovered_lines(state, posting_text)
    if unassessed:
        out += table(["Posting line", "Status", "Effect"],
                     [[E(u), chip("Not checked", "bad"), "Listed as required; the job is on hold until it's checked."]
                      for u in unassessed], caption=f"Required items not checked yet ({len(unassessed)})")
    if review:
        out += table(["Posting line", "Status", "Why"],
                     [[E(line), chip("Needs review", "warn"),
                       f"Listed under “{E(head)}”, after the required qualifications. The heading doesn't say whether "
                       "it's required, so it doesn't decide whether you qualify."] for line, head in review],
                     caption=f"Posting lines to review ({len(review)})")
    return out, notes


def show_profile(cand) -> None:
    prof = cand.profile
    st.caption(f"{sy.plural(len(prof.records), 'entry', 'entries')}, exactly as uploaded. AI Apply uses only these "
               "and your saved answers; your contact details are never sent to the model.")
    for section, title in [("work", "Experience"), ("education", "Education"), ("project", "Projects"),
                           ("certification", "Certifications"), ("skill", "Skills")]:
        recs = [r for r in prof.records if r.section == section]
        if recs:
            st.markdown(f"**{title}**")
            for r in recs:
                body = "\n".join(l for l in r.text.splitlines() if not l.startswith("### "))
                st.markdown((f"*{r.title}*  \n" if section != "skill" else "") + body)
    with st.expander("Contact details (printed on your documents only; never sent to the model)"):
        for k, v in prof.contact.items():
            st.write(f"{k}: {v}")
    with tech():
        st.markdown(f"Profile version `{prof.version}` · entry IDs: " + ", ".join(f"`{r.evidence_id}`" for r in prof.records))


def run_with_progress(label: str, fn):
    with st.status(label, expanded=True) as status:
        box = st.empty()
        shown: list[str] = []
        names: dict[str, str] = {}

        def on_event(e):
            names.update(sy.posting_names([e]))
            if e.get("kind") in ("observation", "review", "availability_check", "handoff", "return") and \
                    not (e.get("kind") == "observation" and e.get("tool") == "request_review"):
                shown.append(sy.event_text(e, names))
                box.markdown("\n".join(f"- {x}" for x in shown[-8:]))
        try:
            out = fn(on_event)
        except ConfigProblem as exc:
            status.update(label="Not started", state="error")
            ss.msg = ("error", "This couldn't start because searching and preparing are switched off right now."
                      + (f" ({exc})" if ACCOUNT.is_admin else ""))
            return None
        status.update(label=f"{label}: finished", state="complete", expanded=False)
        return out


def tech(label: str = "Technical details"):
    return st.expander(label, icon=":material/code:")


def package_docs(pkg_dir: Path) -> tuple[dict, list[tuple[str, str, Path, dict]]]:
    manifest = json.loads((pkg_dir / "manifest.json").read_text(encoding="utf-8"))
    docs = []
    for doc, label in (("resume", "Résumé"), ("cover_letter", "Cover letter")):
        d = manifest["documents"][doc]
        docs.append((doc, label, W.document(ss.profile_id, pkg_dir / d["pdf"]), d))
    return manifest, docs


def download_buttons(row, pkg_dir: Path, key: str) -> None:
    """The two document downloads of a released package (reading files only; no model call)."""
    manifest, docs = package_docs(pkg_dir)
    safe = "".join(ch if ch.isalnum() else "_" for ch in f"{PROFILE['name']}_{manifest['posting']['employer']}")[:60]
    for doc, label, path, d in docs:
        row.download_button(f"Download {label.lower()} ({sy.plural(d['measured_pages'], 'page')})", path.read_bytes(),
                            file_name=f"{doc}_{safe}.pdf", mime="application/pdf", key=f"dl-{doc}-{key}",
                            on_click="ignore", icon=":material/download:")


# =========================================================================================================
# Jobs
# =========================================================================================================

def profile_actions() -> None:
    cand = W.candidate(ss.profile_id)
    row = st.container(horizontal=True, vertical_alignment="center")
    row.button("Hide profile" if ss.show_profile else "View profile", key="btn-view", icon=":material/person:",
               on_click=lambda: ss.update(show_profile=not ss.show_profile, show_upload=False))
    row.button("Hide upload" if ss.show_upload else "Upload profile", key="btn-upload", icon=":material/upload:",
               on_click=lambda: ss.update(show_upload=not ss.show_upload, show_profile=False))
    row.button("Delete candidate", key="btn-delete-candidate", icon=":material/person_remove:", type="tertiary",
               on_click=lambda: ss.update(confirm_delete_candidate=ss.profile_id, show_profile=False,
                                          show_upload=False))
    reset_demos_button("row", row)
    if PROFILE["kind"] != "uploaded":
        row.markdown('<span class="muted">Synthetic demonstration profile</span>', unsafe_allow_html=True)
    if ss.get("confirm_delete_candidate") == ss.profile_id:
        delete_candidate_panel()
    if ss.get("confirm_reset_demos"):
        reset_demos_panel()
    if ss.show_profile:
        with st.container(border=True):
            show_profile(cand)
            vers = W.profile_versions(ss.profile_id)
            st.caption(f"{sy.plural(len(vers), 'version')} kept so past runs still show what they used.")
            reset_panel()
            if PROFILE["kind"] == "uploaded":
                new = st.text_input("Rename this profile", value=PROFILE["name"], key="rename")
                if st.button("Save name", key="rename-save") and new != PROFILE["name"]:
                    try:
                        W.rename_profile(ss.profile_id, new)
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
    if ss.show_upload:
        upload_panel()


def reset_demos_button(where: str, container=None) -> None:
    (container or st).button("Reset all demo candidates", key=f"btn-reset-demos-{where}",
                             icon=":material/settings_backup_restore:", type="tertiary",
                             on_click=lambda: ss.update(confirm_reset_demos=True, confirm_delete_candidate=None,
                                                        show_profile=False, show_upload=False),
                             help="Brings every built-in demonstration candidate back to a fresh start. Your uploaded "
                                  "candidates are not touched.")


def reset_demos_panel() -> None:
    """One confirmation for resetting every bundled demo candidate (uploaded candidates are never included)."""
    pre = W.demo_reset_preview()
    with st.container(border=True, key="reset-demos"):
        st.markdown("**Reset all demo candidates?**")
        lines = []
        for d in pre["demos"]:
            r = d["rows"] or {}
            lines.append(f"- {E(d['name'])}: " + (f"{sy.plural(r.get('jobs', 0), 'job')}, {sy.plural(r.get('runs', 0), 'run')}, "
                                                   f"{sy.plural(r.get('clarifications', 0), 'question')}, "
                                                   f"{sy.plural(r.get('queue', 0), 'application')} will be cleared"
                                                   if d["present"] else "deleted; it will be restored"))
        st.markdown("Every built-in demonstration candidate goes back to its original profile with no activity: "
                    "jobs, exclusions, searches, assessments, questions and answers, applications, documents, reviews, "
                    "comparisons and history are cleared, and deleted demos are restored.  " + chr(10) + chr(10).join(lines),
                    unsafe_allow_html=True)
        muted("Kept: your uploaded candidates and all their activity, other accounts, every spending record and limit, "
              "and the spending counter. Demo candidates are recognised by their built-in identity, so an uploaded "
              "candidate with the same name is not affected. No model call; nothing is refunded.")
        if pre["blocked"]:
            st.info("Not available right now: " + "; ".join(pre["blocked"]) + ". Try again when that has finished.")
            st.button("Cancel", key="reset-demos-cancel", on_click=lambda: ss.update(confirm_reset_demos=False))
            return
        a, b = st.columns(2)
        if a.button("Reset all demo candidates", key="reset-demos-go", type="primary",
                    icon=":material/settings_backup_restore:"):
            res = W.reset_all_demos(request_id=_request_id("reset-all-demos"))
            ss.pop(f"req_reset-all-demos_{ss.profile_id}", None)
            ss.confirm_reset_demos = False
            if res["status"] == "reset":
                reset_selection()
                ss.profile_id, ss.pick_sync = res["selected"], True
                ss.msg = ("success", "All demo candidates are ready for a fresh start. Samwise Gamgee is selected.")
            else:
                ss.msg = ("warning", res.get("detail", "Nothing was changed."))
            st.rerun()
        b.button("Cancel", key="reset-demos-cancel", on_click=lambda: ss.update(confirm_reset_demos=False))


def restore_button(where: str, container=None) -> None:
    """Restore the bundled Samwise Gamgee demonstration profile (profile only), or select it when it is here."""
    (container or st).button("Restore Samwise Gamgee demo profile", key=f"btn-restore-demo-{where}",
                             icon=":material/settings_backup_restore:", type="tertiary", on_click=restore_demo,
                             help="Adds the original built-in demonstration profile back to this account: the profile "
                                  "only, with no jobs, answers or history. It does not recover deleted edits or "
                                  "activity.")


def restore_demo() -> None:
    out = W.restore_demo_profile()
    reset_selection()
    ss.profile_id, ss.pick_sync = out["profile_id"], True
    ss.msg = (("success", "The original Samwise Gamgee demonstration profile was restored (profile only: no jobs, "
                          "answers or history).") if out["status"] == "restored" else
              ("info", "The Samwise Gamgee demonstration profile is already in your account; it is now selected."))


def delete_candidate_panel() -> None:
    """One explicit confirmation: the candidate's name, what goes, what stays, typed name, one button."""
    pid = ss.profile_id
    pre = W.reset_preview(pid)
    name = pre["profile_name"]
    with st.container(border=True, key="delete-candidate"):
        st.markdown(f"**Delete the candidate {E(name)} permanently?**")
        r = pre["rows"]
        st.markdown(f"This removes **{E(name)}** from your account: the profile and all its versions and uploaded "
                    f"files; {sy.plural(r['jobs'], 'job')} with their assessments and exclusions; "
                    f"{sy.plural(r['runs'], 'run')} (searches, rechecks and preparations); "
                    f"{sy.plural(r['clarifications'], 'question')} and saved answers; "
                    f"{sy.plural(r['queue'], 'application')} with their drafts, documents, reviews and comparisons; "
                    f"and {sy.plural(pre['files'], 'saved file')}. It can't be undone.", unsafe_allow_html=True)
        muted("Kept: your other candidates, your account settings, every spending record and limit, and the "
              "spending counter. Nothing is refunded." + (" A built-in demonstration profile can be brought back "
                                                          "with “Reset all demo candidates”."
                                                          if PROFILE["kind"] != "uploaded" else ""))
        if pre["blocked"] and "search for this profile is running" not in pre["blocked"]:
            st.info(pre["blocked"][:1].upper() + pre["blocked"][1:] + "; the candidate can be deleted when it has "
                    "finished.")
            st.button("Cancel", key="del-cand-cancel", on_click=lambda: ss.update(confirm_delete_candidate=None))
            return
        typed = st.text_input(f"Type the candidate's name ({name}) to confirm", key=f"del-cand-name-{pid}")
        a, b = st.columns(2)
        if a.button("Delete candidate permanently", key="del-cand-go", type="primary", disabled=typed.strip() != name,
                    icon=":material/delete_forever:"):
            res = W.delete_candidate(pid, request_id=_request_id(f"delete-{pid}"), confirm_name=typed)
            ss.pop(f"req_delete-{pid}", None)
            if res["status"] in ("deleted", "already_done"):
                reset_selection()
                ss.confirm_delete_candidate = None
                rest = [p_["profile_id"] for p_ in W.profiles()]
                ss.profile_id = rest[0] if rest else None
                ss.pick_sync = True
                ss.msg = ("success", f"{name} was deleted with all of its activity. Spending records are kept.")
            else:
                ss.msg = ("warning", res.get("detail", "Nothing was removed."))
            st.rerun()
        b.button("Cancel", key="del-cand-cancel", on_click=lambda: ss.update(confirm_delete_candidate=None))


def reset_panel() -> None:
    """Demonstration reset for the selected profile only (confirmed; no model call; spending records kept)."""
    with st.expander("Reset this profile's activity", icon=":material/restart_alt:"):
        pre = W.reset_preview(ss.profile_id)
        name = pre["profile_name"]
        st.markdown(f"Removes **{E(name)}'s** found and saved jobs, their assessments, questions and saved answers, "
                    "prepared applications and documents, and run history, so the profile can be demonstrated from "
                    f"the start. **Kept:** the profile itself (as uploaded), your other profiles, your settings and "
                    "search preferences, and every spending record. Nothing is refunded, and the current search's "
                    "unused budget isn't carried over; a new search starts through Find jobs as usual.",
                    unsafe_allow_html=True)
        r = pre["rows"]
        muted(f"Would remove: {sy.plural(r['runs'], 'run')}, {sy.plural(r['jobs'], 'job')}, "
              f"{sy.plural(r['clarifications'], 'question')} and their answers, {sy.plural(r['queue'], 'application')}, "
              f"and {sy.plural(pre['files'], 'saved file')}.")
        if pre["blocked"]:
            st.info(pre["blocked"][:1].upper() + pre["blocked"][1:] + "; reset is available when it has finished.")
            return
        typed = st.text_input(f"Type the profile name ({name}) to confirm", key=f"reset-name-{ss.profile_id}")
        if st.button("Reset this profile's activity", key=f"reset-go-{ss.profile_id}", type="primary",
                     disabled=typed.strip() != name, icon=":material/restart_alt:"):
            res = W.reset_profile_activity(ss.profile_id, request_id=_request_id("reset"), confirm_name=typed)
            ss.pop(f"req_reset_{ss.profile_id}", None)
            reset_selection()
            ss.msg = ("success", f"{name}'s activity was reset. The profile itself is unchanged.") \
                if res["status"] in ("reset", "already_done") else ("warning", res.get("detail", "Nothing was removed."))
            st.rerun()


def upload_panel() -> None:
    with st.container(border=True):
        st.markdown("**Upload a profile** (.pdf, .md or .txt). A text-based PDF résumé, or an ordinary résumé or career profile works: AI Apply reads "
                    "common headings (Experience, Education, Projects, Certifications, Skills) and keeps your own lines "
                    "exactly as written. The template is optional.")
        a, b = st.columns(2)
        a.download_button("Download the template", TEMPLATE, file_name="profile_template.md", key="tpl",
                          on_click="ignore")
        with b.expander("Short example"):
            st.code(EXAMPLE, language="markdown")
        st.warning("When you search or prepare, your experience (not your contact details) is sent to the model "
                   "provider (OpenAI).")
        f = st.file_uploader("Profile file", type=["md", "txt", "pdf"], key="up_file")
        if f is None:
            return
        ckey = f"resume-confirm-{f.name}-{len(f.getvalue())}"
        chk = W.check_upload(f.name, f.getvalue(), confirmed=bool(ss.get(ckey)))
        if chk.status == "needs_confirmation":
            st.warning(chk.errors[0] if chk.errors else "Check this file before saving it.")
            try:
                from aiapply.evidence import parse_profile as _pp
                recs = _pp(chk.text).records if chk.text else []
            except Exception:  # noqa: BLE001 - the preview is best effort
                recs = []
            with st.expander(f"What AI Apply extracted ({sy.plural(len(recs), 'entry', 'entries')})", expanded=True):
                for sec_name in ("education", "work", "project", "certification", "skill", "other"):
                    items = [r_ for r_ in recs if r_.section == sec_name]
                    if items:
                        st.markdown(f"**{sec_name.title()}**  \n" + "  \n".join(E(r_.title) for r_ in items))
            st.checkbox("This is my candidate résumé", key=ckey)
            return
        if chk.status in ("invalid", "needs_more_information"):
            for e in chk.errors:
                (st.error if chk.status == "invalid" else st.info)(e)
            for wmsg in chk.warnings:
                st.info(wmsg)
            return
        for wmsg in chk.warnings:
            st.info(wmsg)
        if chk.status == "identical":
            other = next((p for p in PROFILES if p["profile_id"] == chk.profile_id), {"name": "an existing profile"})
            st.success(f"This file has exactly the content of your profile “{other['name']}” (whatever its file name).")
            st.button(f"Open “{other['name']}”", key="open-identical",
                      on_click=lambda pid=chk.profile_id: (ss.update(profile_id=pid, show_upload=False),
                                                           ss.update(pick_sync=True)))
            return
        st.markdown(f"Found {sy.plural(len(chk.profile.records), 'entry', 'entries')}. Check them before saving:")
        with st.expander("Entries found"):
            for r in chk.profile.records:
                st.markdown(f"*{r.title}*")
        uploaded = [p for p in PROFILES if p["kind"] == "uploaded"]
        choice = "Create new profile"
        if uploaded:
            choice = st.radio("This content is new. Save it as", ["Create new profile", "Update existing profile"],
                              key="up_choice", horizontal=True)
        if choice == "Create new profile":
            name = st.text_input("Profile name (unique in your account)", value=chk.suggested_name or "", key="up_name")
            why = W.name_available(name)
            if why:
                st.caption(why)
            if st.button("Create profile", key="up_create", disabled=bool(why)):
                try:
                    pid = W.create_profile(name, chk.text, f.name, chk.original, chk.ingest)
                    ss.profile_id, ss.show_upload = pid, False
                    ss.update(pick_sync=True)
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        else:
            target = st.selectbox("Profile to update", [p["name"] for p in uploaded], key="up_target")
            pid = next(p["profile_id"] for p in uploaded if p["name"] == target)
            st.caption("Earlier versions are kept, so past runs still show what they used. Answers that may be "
                       "affected by the change will ask you to confirm them.")
            if st.button("Update profile", key="up_update"):
                res = W.update_profile(pid, chk.text, f.name, chk.original, chk.ingest)
                ss.profile_id, ss.show_upload = pid, False
                ss.update(pick_sync=True)
                ss.msg = ("info", "Profile updated. "
                                  + (f"{sy.plural(len(res['memory_needing_confirmation']), 'saved answer')} need your "
                                     "confirmation in History & Memory." if res["memory_needing_confirmation"] else ""))
                st.rerun()


def _request_id(kind: str) -> str:
    """One ID per paid action shown on the page: a repeated click or a rerun sends the same ID and is refused by the
    service before anything starts (aiapply/accountspace.py::claim_request)."""
    import uuid
    key = f"req_{kind}_{ss.profile_id}"
    if key not in ss:
        ss[key] = uuid.uuid4().hex
    return ss[key]


def find_section(data: dict) -> None:
    """One confirmed action: "Find more jobs — up to $0.25". Each confirmed click is one discovery session with its own
    budget (a maximum, not a flat charge), within the account and application balances; the previous session is
    closed by the service with its unused budget recorded. Session management stays with administrators (CLI)."""
    ov = W.search_overview(ss.profile_id) if data["search"] else None
    prev = W.preview_search()
    active, target = k_active(), W.search_target()
    wanted = max(0, target - active)
    pid = ss.profile_id
    with st.container(border=True):
        st.markdown("**Find more jobs**" if data["search"] else "**Find jobs**")
        if not data["search"]:
            muted(f"No search yet for {PROFILE['name']}.")
        progress = (ov or {}).get("progress") or {}
        if progress.get("assessed"):
            muted(f"{sy.plural(active, 'active match', 'active matches')} · {sy.plural(progress['assessed'], 'job')} "
                  "decided so far (each job counted once)"
                  + (f" · {progress['waiting_on_answers']} waiting on your answers" if progress["waiting_on_answers"]
                     else "")
                  + (f" · {progress['held']} held" if progress["held"] else "")
                  + ". Jobs already checked, dismissed or cleared aren't checked again.")
            k = progress.get("run_kinds") or {}
            parts = [sy.plural(k.get("search", 0), "search", "searches")]
            if k.get("continuation"):
                parts.append(sy.plural(k["continuation"], "continuation"))
            if k.get("reassessment"):
                parts.append(sy.plural(k["reassessment"], "recheck"))
            with st.expander("How these numbers add up"):
                st.markdown(
                    f"- The Scout has run {sy.plural(progress['sessions'], 'time')} for {E(PROFILE['name'])}: "
                    f"{', '.join(parts)}. A continuation carries on an earlier search, and a recheck looks again at one "
                    "job after you answer its question; neither is a new search.\n"
                    f"- They used {sy.plural(progress.get('budgets', 0), 'search budget')} of up to {money(DISCOVERY_SHARE_USD)} "
                    f"each (a maximum, not a charge), and the model requests in them cost {money(progress.get('discovery_spent_usd', 0))} "
                    "in total.\n"
                    "- A job is counted once however many times it was looked at; a recheck updates its decision.")
        if PROBLEMS:
            muted(f"{UNAVAILABLE} Saved jobs, documents, and history stay available.")
            return
        if wanted <= 0:
            st.button("Find more jobs", key="find-more", type="primary", icon=":material/search:", disabled=True)
            muted("Your list is full. Prepare or dismiss a job to make room.")
            return
        maxc = min(prev["available"], DISCOVERY_SHARE_USD)
        if maxc <= 0:
            muted("No search balance is left on this account.")
            return
        muted(f"Looks for up to {wanted} more {'match' if wanted == 1 else 'matches'} (you have {active}; the list holds "
              f"{target}). It can spend up to {money(maxc)}: a maximum, not a flat charge, and it stops sooner when "
              "nothing more is worth checking. Ten is a target, not a promise.")
        ok = st.checkbox(f"Spend up to {money(maxc)} to look for up to {wanted} more jobs for {PROFILE['name']}",
                         key=f"confirm-find-{pid}")
        st.button(f"Find more jobs — up to {money(maxc)}", key="find-more", type="primary", icon=":material/search:",
                  disabled=not ok,
                  on_click=lambda: ss.update(pending=("find_more", _request_id("find"), k_active())))


def new_session_block(sm: dict) -> None:
    """The explicit, confirmed transition: what the current session spent, what it leaves unused, what the new one may
    spend, and what is kept. The service re-checks all of it (Workspace.start_new_session)."""
    closed = sm.get("closed")
    lines = []
    if sm.get("journey_id") and not closed:
        lines.append(f"This search has spent {money(sm.get('charged_usd', 0))} over "
                     f"{sy.plural(sm.get('requests', 0), 'model request')}"
                     + (f" (including {money(sm['uncertain_usd'])} of uncertain cost)" if sm.get("uncertain_usd") else "")
                     + ". That record is kept.")
        lines.append(f"Its unused budget ({money(sm.get('unused_allowance_usd', 0))}) isn't charged and doesn't move to "
                     "the new search.")
        if sm.get("last_stop_category") == "budget_limit":
            lines.append("It stopped because its next step would have gone over what was left.")
    elif closed:
        lines.append(f"The last search was ended ({money(closed['discovery_known_usd'] + closed['discovery_uncertain_usd'])} "
                     f"spent; {money(closed['unused_allowance_usd'])} unused).")
    lines.append(f"A new search can spend up to {money(sm['new_session_max_usd'])}, within your account's balance, and "
                 f"looks for up to {max(0, W.search_target() - k_active())} more matches.")
    k = sm["retained"]
    lines.append(f"Kept: {sy.plural(k['matches'], 'match', 'matches')}, {sy.plural(k['assessed'], 'checked job')}, "
                 f"{k['waiting_on_answers']} waiting on your answers, and the saved job descriptions. Jobs already checked "
                 "aren't checked again; prepared applications stay available.")
    for ln in lines:
        muted(ln)
    if sm.get("running"):
        muted("A search for this profile is running; wait for it to finish.")
    elif sm.get("open_reservations"):
        muted("A request from this search is still being settled; try again in a moment.")
    can = sm["can_start"] and (sm["can_close"] or bool(closed) or not sm.get("journey_id"))
    if can:  # opening a session runs nothing: the work (a search, or rechecking an answered job) is chosen after
        if st.button("Open a new session without searching", key="open-session", icon=":material/add:",
                     help="Ends the current session as described above and opens a new one. Nothing is searched and "
                          "nothing is spent until you start a search or recheck a job."):
            res = W.open_session(ss.profile_id, request_id=_request_id("open"), expected_journey_id=sm.get("journey_id"))
            ss.pop(f"req_open_{ss.profile_id}", None)
            ss.msg = ("success", "A new session is open. Nothing was searched or spent.") if res["status"] in (
                "opened", "already_open") else ("warning", res.get("detail", "No session was opened."))
            st.rerun()
    label = "Start a new paid search" if closed else "End this search and start a new paid search"
    ok = st.checkbox(label, key=f"confirm-new-{ss.profile_id}", disabled=not can)
    st.button("Start new search", key="new-session", type="primary", icon=":material/playlist_add:",
              disabled=not ok or not can,
              on_click=lambda: ss.update(pending=("new_session", _request_id("new"), sm.get("journey_id"))))
    if sm["new_session_max_usd"] <= 0:
        muted("No search balance is available on this account.")


def k_active() -> int:
    return W.active_match_count(ss.profile_id)


def _cost_note(row, prev) -> None:
    if PROBLEMS:
        row.markdown(f'<span class="muted">{E(UNAVAILABLE)} Saved jobs, documents, and history stay available.'
                     "</span>", unsafe_allow_html=True)
    elif prev["available"] <= 0:
        row.markdown('<span class="muted">No search balance left.</span>', unsafe_allow_html=True)
    else:
        row.markdown(f'<span class="muted">Costs up to {money(min(prev["available"], DISCOVERY_SHARE_USD))}</span>',
                     unsafe_allow_html=True)


def job_lists(data: dict) -> dict:
    rows = data["rows"]
    matches = [r for r in rows if r["current_disposition"] == "recommended" and not r["prepared"] and not r["dismissed"]
               and not r["paused"]]
    attention = {a["posting_id"]: a for a in W.needs_attention(ss.profile_id)}
    waiting = []
    for r in rows:
        if r["dismissed"]:
            continue
        live_q = [m for m in r["memory"] if m["status"] in ("pending", "answered", "skipped")]
        if r["prepared"]:  # a saved application stays in Prepared; a later question about the job still shows here
            if r["paused"]:
                waiting.append({"row": r, "kind": "question"})
            continue
        if r.get("returned_by_preparer") or r["posting_id"] in attention or r["current_disposition"] == "held":
            waiting.append({"row": r, "kind": "look", "attention": attention.get(r["posting_id"])})
        elif r["paused"] or (r["current_disposition"] == "needs_answer" and live_q):
            waiting.append({"row": r, "kind": "question"})
    for pid, a in attention.items():  # attention items from a search that is no longer the latest
        if not any(w["row"]["posting_id"] == pid for w in waiting) and not any(r["posting_id"] == pid for r in rows):
            waiting.append({"row": {"posting_id": pid, "title": a.get("title"), "employer": a.get("employer"),
                                    "memory": []}, "kind": "look", "attention": a})
    prepared = W.prepared(ss.profile_id)
    dismissed = W.trash(ss.profile_id)
    others = [r for r in rows if r["current_disposition"] in ("skipped", "rejected") and not r["dismissed"]]
    for w in waiting:  # every question of the job is answered or skipped: nothing more is asked of the user
        mem = [m for m in w["row"].get("memory") or [] if m["status"] in ("pending", "answered", "skipped")]
        if w["kind"] == "question" and mem and not any(m["status"] == "pending" for m in mem):
            w["kind"] = "recheck"
    return {"matches": matches, "waiting": waiting, "questions": [w for w in waiting if w["kind"] == "question"],
            "recheck": [w for w in waiting if w["kind"] == "recheck"],
            "attention": [w for w in waiting if w["kind"] == "look"], "prepared": prepared, "dismissed": dismissed,
            "others": others}


def jobs_section(data: dict) -> None:
    L = job_lists(data)
    sec("Your jobs")
    if ss.msg:
        getattr(st, ss.msg[0])(ss.msg[1])
    counts = {"Matches": len(L["matches"]), "Needs your answer": len(L["questions"]), "Ready to recheck": len(L["recheck"]),
              "Needs attention": len(L["attention"]), "Prepared": len(L["prepared"]), "Dismissed": len(L["dismissed"]),
              "All checked": len(data["rows"])}
    parts = [sy.plural(counts["Matches"], "match", "matches") + " ready to prepare",
             f"{counts['Needs your answer']} waiting for your answer"]
    if counts["Ready to recheck"]:
        parts.append(f"{counts['Ready to recheck']} ready to recheck")
    if counts["Needs attention"]:
        parts.append(f"{counts['Needs attention']} needing attention")
    parts.append(sy.plural(counts["Prepared"], "prepared application"))
    if L["others"]:
        parts.append(f"{sy.plural(len(L['others']), 'assessed job')} {'was' if len(L['others']) == 1 else 'were'} "
                     "not a match")
    muted(" · ".join(parts))
    labels = [f"{k} ({counts[k]})" for k in JOB_TABS]
    key = f"jobs_tab_{'_'.join(str(counts[k]) for k in JOB_TABS)}"
    if key not in ss or ss.pop("jobs_force", False):  # programmatic switches go through session state, not `default`
        ss[key] = labels[JOB_TABS.index(ss.jobs_sub)]
    tabs = st.tabs(labels, key=key, on_change=lambda: ss.update(jobs_sub=ss[key].rsplit(" (", 1)[0]))
    for t, name in zip(tabs, JOB_TABS):
        if t.open:
            with t:
                {"Matches": matches_tab, "Needs your answer": questions_tab, "Ready to recheck": recheck_tab,
                 "Needs attention": attention_tab,
                 "Prepared": prepared_tab, "Dismissed": dismissed_tab, "All checked": all_checked_tab}[name](data, L)
    clear_jobs_panel(L)


def job_status(r: dict) -> tuple[str, str]:
    """(label, chip kind) of a job's current status, as the other tabs show it."""
    if r.get("dismissed"):
        return "Dismissed", ""
    if r.get("prepared"):
        return "Prepared", "ok"
    d = r.get("current_disposition")
    if d == "recommended":
        return (f"Match ({r.get('fit_strength')})" if r.get("fit_strength") else "Match"), "ok"
    if d == "needs_answer" or r.get("paused"):
        return "Waiting for your answer", "warn"
    if d == "held":
        return "On hold", "warn"
    if d in ("skipped", "rejected"):
        return "Not a match", ""
    return sy.DISPOSITION.get(d, str(d)), ""


DISCOVERY_NOTE = ("Discovery assessment: an estimate of relevance from the posting's requirement and duty lines and "
                  "your profile. Requirements weren't checked one by one; preparing the application checks every claim "
                  "in your documents, and the Judge reviews them.")
ALL_FILTERS = ["All", "Matches", "Waiting or on hold", "Not a match", "Prepared", "Dismissed"]


def all_checked_tab(data: dict, L: dict) -> None:
    """Every job the Scout has assessed for this profile, across all searches and rechecks, with its current status
    and a direct way to its explanation. Reads saved results only (no model call)."""
    rows = data["rows"]
    if not rows:
        st.caption("Every job the Scout checks for this profile appears here, across all searches.")
        return
    st.caption(f"All {len(rows)} jobs the Scout has checked for {PROFILE['name']}, across every search and recheck, with "
               "their current status. “Why this result?” opens the Scout's assessment from the run that produced it.")
    pick = st.segmented_control("Show", ALL_FILTERS, default="All", key=f"allf-{ss.profile_id}") or "All"
    keep = {"All": lambda r: True, "Matches": lambda r: job_status(r)[0].startswith("Match"),
            "Waiting or on hold": lambda r: job_status(r)[0] in ("Waiting for your answer", "On hold"),
            "Not a match": lambda r: job_status(r)[0] == "Not a match",
            "Prepared": lambda r: job_status(r)[0] == "Prepared", "Dismissed": lambda r: job_status(r)[0] == "Dismissed"}
    shown = [r for r in rows if keep[pick](r)]
    if not shown:
        muted("No job has this status right now.")
    for r in shown:
        label, kind = job_status(r)
        with st.container(border=True, key=f"allrow-{r['posting_id']}"):
            a, b = st.columns([4, 1.6], vertical_alignment="center")
            with a:
                st.markdown(f"**{E(r.get('title') or '')}** · {E(r.get('employer') or '')}  " + chr(10)
                            + chip(label, kind), unsafe_allow_html=True)
                reason = r.get("reason") if label == "Not a match" else r.get("material_gap") or r.get("fit_reason")
                if reason:
                    muted(sy.humanize(reason)[:220])
                muted("Discovery assessment (an estimate; requirements are checked when you prepare)"
                      if r.get("assessment_level") == "discovery" else "Detailed assessment (requirements checked one by one)")
            why_button(b, r, "all")


def clear_jobs_panel(L: dict) -> None:
    n = len(L["matches"]) + len(L["waiting"]) + len(L["prepared"])
    if not n:
        return
    with st.expander("Clear all jobs"):
        name = PROFILE["name"]
        muted(f"Moves all {n} of {name}'s current job cards (matches, questions, held jobs and prepared applications) "
              "to Dismissed. Nothing is deleted: history, documents and saved answers stay, and you can restore any job. "
              "Cleared jobs aren't searched again until you restore them or delete their history, so clearing never "
              "triggers a paid search of the same jobs.")
        ok = st.checkbox(f"Clear all of {name}'s current jobs", key=f"confirm-clear-{ss.profile_id}")
        if st.button("Clear all jobs", key="clear-jobs", disabled=not ok):
            res = W.clear_all_jobs(ss.profile_id, request_id=_request_id("clear"))
            ss.pop(f"req_clear_{ss.profile_id}", None)
            ss.pop(f"confirm-clear-{ss.profile_id}", None)
            ss.msg = (("success", f"Cleared {res.get('cleared', 0)} job cards; they're in Dismissed.")
                      if res["status"] == "done" else ("warning", res.get("detail", "Nothing was cleared.")))
            st.rerun()


FIT = {"strong": ("Strong match", "ok"), "reasonable": ("Reasonable match", "info"), "stretch": ("Stretch opportunity", "warn"),
       "moderate": ("Reasonable match", "info"), "partial": ("Stretch opportunity", "warn")}  # older labels map across


def fit_chip(r: dict) -> str:
    key = r.get("fit_strength") or ""
    if key == "strong" and r.get("fit_gaps"):  # a current gap (e.g. a later correction) means not a strong match
        key = "reasonable"
    label, kind = FIT.get(key, ("Fit not rated", ""))
    return chip(label, kind)


def matches_tab(data: dict, L: dict) -> None:
    recs = L["matches"]
    if not data["search"]:
        st.caption("Matches appear here after a search.")
        return
    if not recs:
        st.info("No available matches right now. Prepared, dismissed, and paused jobs are in their own tabs."
                + ("" if PROBLEMS else " A new search runs only when you start it."))
        return
    n = len(recs)
    pages = max(1, -(-n // PAGE_SIZE))
    ss.page_no = min(ss.page_no, pages - 1)
    start = ss.page_no * PAGE_SIZE
    page = recs[start:start + PAGE_SIZE]
    selected = next((r for r in recs if r["posting_id"] == ss.sel), None)
    if selected is None:
        ss.sel = None
        match_list(page, start, n, pages)
        scroll_script()
        return
    left, right = st.columns([2, 3], gap="medium")
    with left:
        with st.container(key="desk-matchlist"):  # on a phone the open job replaces the list
            match_list(page, start, n, pages)
    with right:
        with st.container(key="jobdetail"):
            match_detail(data, selected)
    scroll_script()


_SCROLL_JS = """<script>
(function () {
  const want = %s, pid = %s, n = %d;
  const A = window.__aiapply || (window.__aiapply = {});
  function scroller(el) {
    for (let e = el; e; e = e.parentElement) {
      const o = getComputedStyle(e).overflowY;
      if ((o === "auto" || o === "scroll") && e.scrollHeight > e.clientHeight) return e;
    }
    return document.scrollingElement;
  }
  if (!A.listener) {  // remember where the list was when View job is pressed (per page view, in memory only)
    A.listener = true;
    document.addEventListener("click", function (ev) {
      const b = ev.target.closest && ev.target.closest('[class*="st-key-pv-"] button');
      if (b) { A.top = scroller(b).scrollTop; }
    }, true);
  }
  if (!want || A.done === n) return;
  let tries = 0;
  (function go() {
    const sel = want === "job" ? ".st-key-jobdetail" : '[class*="st-key-pv-"]';
    const el = document.querySelector(sel);
    if (!el || el.getBoundingClientRect().height === 0) { if (tries++ < 40) return setTimeout(go, 50); return; }
    A.done = n;
    if (want === "job") { el.scrollIntoView({block: "start"}); return; }
    const sc = scroller(el);
    if (typeof A.top === "number") {  // the list may still be growing: retry until the offset holds
      sc.scrollTop = A.top;
      if (Math.abs(sc.scrollTop - A.top) > 5 && tries++ < 40) setTimeout(go, 50);
      return;
    }
    const key = "st-key-pv-" + String(pid).replace(/[^A-Za-z0-9_-]/g, "-");
    const row = document.querySelector("." + key) || el;
    row.scrollIntoView({block: "center"});
  })();
})();
</script>"""


def scroll_script() -> None:
    """Always installs the listener that remembers the list's scroll offset when View job is pressed. One-shot: after
    View job, bring the job's heading into view; after Back to matches, put the list back where it was. Runs in the
    browser only; nothing is stored or sent."""
    want, pid = ss.scroll or (None, None)
    if ss.scroll:
        ss.scroll, ss.scroll_n = None, ss.scroll_n + 1
    with st.container(key="scrolljs"):
        st.html(_SCROLL_JS % (json.dumps(want), json.dumps(pid), ss.scroll_n), unsafe_allow_javascript=True)


def match_list(page: list[dict], start: int, n: int, pages: int) -> None:
    st.caption(f"Showing {start + 1}–{start + len(page)} of {sy.plural(n, 'match', 'matches')}, ordered by fit.")
    for r in page:
        pid = r["posting_id"]
        loc, _n = concise_location(r.get("location"))
        opened = ss.sel == pid
        with st.container(border=True):
            st.markdown(f"**{E(r['title'])}**  \n{E(r['employer'])} · {E(loc)}  \n" + fit_chip(r)
                        + (chip("U.S. eligibility unknown", "warn") if r.get("us_location_eligibility") == "unknown" else "")
                        + (chip("Open", "pick") if opened else ""), unsafe_allow_html=True)
            row = st.container(horizontal=True)
            row.button("View job", key=f"pv-{pid}", type="secondary",
                       on_click=lambda p=pid: ss.update(sel=p, msg=None, scroll=("job", p)), disabled=opened)
            row.button("Dismiss", key=f"dis-{pid}", type="tertiary", on_click=dismiss, args=(r,))
    if pages > 1:
        nav = st.container(horizontal=True, horizontal_alignment="center", vertical_alignment="center")
        nav.button("Previous page", key="pg-prev", icon=":material/chevron_left:", disabled=ss.page_no == 0,
                   on_click=lambda: ss.update(page_no=ss.page_no - 1, sel=None))
        nav.markdown(f"Page {ss.page_no + 1} of {pages}")
        nav.button("Next page", key="pg-next", icon=":material/chevron_right:", icon_position="right",
                   disabled=ss.page_no >= pages - 1, on_click=lambda: ss.update(page_no=ss.page_no + 1, sel=None))


def recover_job(posting_id: str) -> None:
    out = W.recover_interrupted(ss.profile_id, posting_id)
    if out["status"] == "recovered":
        f = out["facts"]
        ss.msg = ("success", f"Recovered: the interrupted attempt had sent {sy.plural(f['requests'], 'model request')} "
                             f"and {'kept ' + sy.plural(len(f['drafts']), 'draft') if f['drafts'] else 'saved no drafts'}"
                             ". Nothing was released as an application. You can prepare this job again.")
    else:
        ss.msg = ("warning", "Not recovered: " + sy.humanize(out.get("detail")) + ".")


def dismiss(row: dict) -> None:
    W.dismiss(ss.profile_id, row)
    if ss.sel == row["posting_id"]:
        ss.sel = None


def match_detail(data: dict, row: dict) -> None:
    with st.container(key="mob-back"):
        st.button("Back to matches", key="back-matches", icon=":material/arrow_back:",
                  on_click=lambda p=row["posting_id"]: ss.update(sel=None, scroll=("list", p)))
    loc, _n = concise_location(row.get("location"))
    with st.container(border=True):
        st.markdown(f"#### {E(row['title'])}")
        st.markdown(f"{E(row['employer'])} · {E(loc)}  \n" + fit_chip(row), unsafe_allow_html=True)
        prev = W.preview_preparation_for(ss.profile_id, row["search_dir"])  # the job's own search, as prepare uses
        blocked = bool(PROBLEMS) or prev["available"] <= 0
        act = st.container(horizontal=True, vertical_alignment="center")
        held = W.interruption(ss.profile_id, row["posting_id"])
        if held and held["state"] in ("running", "uncertain"):
            act.button("Preparing… (in the background)", key="prepare", disabled=True, icon=":material/hourglass_top:")
            act.markdown('<span class="muted">Its progress is shown at the top of every page.</span>',
                         unsafe_allow_html=True)
            return
        if held and held["state"] == "interrupted":
            act.button("Recover the interrupted attempt", key="recover", type="primary", icon=":material/healing:",
                       on_click=recover_job, args=(row["posting_id"],))
            act.markdown('<span class="muted">An earlier preparation of this job stopped before finishing. Recovering '
                         "records what it left (no model call) and frees the job to be prepared again.</span>",
                         unsafe_allow_html=True)
            return
        act.button("Prepare résumé & cover letter", key="prepare", type="primary", icon=":material/description:",
                   disabled=blocked,
                   on_click=lambda r=row: ss.update(pending=("prepare", r["search_dir"], r["posting_id"])))
        act.markdown('<span class="muted">' + (E(UNAVAILABLE) if PROBLEMS else "No balance left for preparing."
                                              if blocked else f"May cost up to {money(prev['available'])} ("
                                              + ("a further application's own allowance" if prev.get("limit_kind") ==
                                                 "further_application" else f"what is left of the {money(JOURNEY_CAP_USD)} "
                                                 "allowance for the search that found it plus one application")
                                              + "). Nothing is ever submitted.") + "</span>", unsafe_allow_html=True)
        st.markdown(f"**Why it may fit:** {E(row.get('fit_reason', ''))}", unsafe_allow_html=True)
        if row.get("assessment_level") == "discovery":
            muted(DISCOVERY_NOTE)
        if row.get("fit_gaps"):
            st.markdown(("**Apparent gaps** (what the posting asks that your profile doesn't show, as the Scout read "
                         "it): " if row.get("assessment_level") == "discovery" else
                         "**Gaps to know about** (the posting lists these as required; your profile doesn't show "
                         "them): ") + "; ".join(E(g) for g in row["fit_gaps"]), unsafe_allow_html=True)
        if row.get("to_confirm"):
            st.markdown("**To confirm before applying:** " + "; ".join(E(g) for g in row["to_confirm"]),
                        unsafe_allow_html=True)
        for fl in row.get("review_flags") or []:
            st.warning(f"Check before preparing: **{fl['requirement']}**. {fl['note']}")
        snap = W.posting(ss.profile_id, row.get("row_run_id") or data["search"]["run_id"], row["posting_id"])
        text = (snap or {}).get("text")
        links = st.container(horizontal=True)
        why_button(links, row, "match")
        if row.get("posting_url"):
            links.link_button("Open posting", row["posting_url"], icon=":material/open_in_new:")
        src = (snap or {}).get("source") or {}
        if src.get("application_url") and src.get("application_url") != src.get("posting_url"):
            links.link_button("Application page", src["application_url"], icon=":material/open_in_new:")
        titles = record_titles(W.candidate(ss.profile_id).profile)
        reqs = row.get("effective_requirements") or []
        if reqs:
            body, notes = requirements_html(reqs, titles, text, state=row)
            hard = [q for q in reqs if requirement_category(q) == "required"]
            met = sum(1 for q in hard if q.get("status") in ("met", "candidate_confirmed", "accepted_by_preference"))
            if notes:
                st.warning("How a requirement was classified: " + " ".join(notes) + " This note doesn't change "
                           "whether you qualify.")
            with st.expander(f"Requirements and your experience ({met} of {len(hard)} required met)"):
                st.markdown(body, unsafe_allow_html=True)
                st.caption("Only required qualifications decide whether you qualify. Includes any later corrections.")
        if snap:
            with st.expander("Full job description"):
                locs = [x.strip() for x in (snap.get("location") or "").replace("|", ";").split(";") if x.strip()]
                st.caption(f"As read by the Scout{' on ' + sy.when(src['retrieved_at']) if src.get('retrieved_at') else ''}"
                           f" · {'; '.join(locs) or 'location not stated'} · "
                           f"{ELIGIBILITY.get(snap.get('us_location_eligibility') or row.get('us_location_eligibility'), '')}")
                st.markdown(text or "")


def question_topic(m: dict | None) -> str:
    req = (m or {}).get("requirement") or ""
    return req if len(req) <= 70 else req[:67].rsplit(" ", 1)[0] + "…"


def questions_tab(data: dict, L: dict) -> None:
    if not L["questions"]:
        st.caption("No questions are waiting. When a job's requirement isn't clear from your profile, its question "
                   "appears here.")
        return
    st.caption("Answering or skipping sends no model request, so it costs nothing. Checking the job again afterwards is a separate paid step that you "
               "start. These jobs don't count as matches until they're settled.")
    qids = {m.get("clar_id") for it in L["questions"] for m in (it["row"].get("memory") or [])
            if isinstance(m, dict) and m.get("status") == "pending"}
    if 0 < len(qids) < len(L["questions"]):
        st.caption(f"{sy.plural(len(L['questions']), 'job')} are waiting on {sy.plural(len(qids), 'question')}: the "
                   "same question can apply to several jobs (such as one eligibility question for several roles at "
                   "the same employer), and one answer is saved for each of them.")
    waiting_tab(data, L, L["questions"])


def recheck_tab(data: dict, L: dict) -> None:
    if not L["recheck"]:
        st.caption("Jobs you've answered questions about appear here, ready for the Scout to check again.")
        return
    st.caption("You've answered the questions about these jobs; nothing more is needed from you. They aren't matches "
               "until the Scout checks them again with your answers (a paid step you start).")
    waiting_tab(data, L, L["recheck"])


def attention_tab(data: dict, L: dict) -> None:
    if not L["attention"]:
        st.caption("Nothing needs attention. Jobs on hold and preparations that didn't finish appear here, with their "
                   "drafts.")
        return
    st.caption("Jobs on hold and preparations that didn't finish. Their drafts are kept; they aren't applications.")
    waiting_tab(data, L, L["attention"])


def waiting_tab(data: dict, L: dict, items: list) -> None:
    for it in items:
        r = it["row"]
        pid = r["posting_id"]
        opened = ss.ans_sel == pid
        mem = [m for m in r.get("memory") or [] if m["status"] in ("pending", "answered", "skipped")]
        cur = next((x for x in mem if x["status"] == "pending"), mem[0] if mem else None)
        if it["kind"] == "recheck":
            status, kind = "Ready to recheck", "info"
            topic = f"you answered: {question_topic(cur)}" if cur else "you answered"
        elif it["kind"] == "question":
            status, kind = ("Question waiting", "warn") if r.get("paused") else ("Answered: ready to resume", "ok")
            topic = f"about {question_topic(cur)}" if cur else "question"
            if cur and cur.get("linked"):
                topic += " (a question shared with another job)"
        elif r.get("current_disposition") == "held" and not r.get("returned_by_preparer"):
            status, kind = "On hold", "warn"
            topic = ("your profile's wording doesn't show a required detail"
                     if "support not shown" in (r.get("held_reason") or "")
                     or any("(support not shown)" in u for u in r.get("unresolved_mandatory") or [])
                     else "required items not checked yet")
        elif (it.get("attention") or {}).get("run_id") and W.finalizable(ss.profile_id, it["attention"]["run_id"]):
            status, kind, topic = "Reviewed, not saved", "warn", "documents passed review; posting not confirmed"
        else:
            status, kind, topic = "Needs another look", "warn", "the last preparation didn't finish"
        with st.container(border=True):
            a, b = st.columns([4, 1.4], vertical_alignment="center")
            with a:
                with st.container(key=f"row-ans-{pid}"):
                    st.button(f"{r.get('title')}", key=f"ans-open-{pid}", type="tertiary",
                              on_click=lambda p=pid: ss.update(ans_sel=None if ss.ans_sel == p else p))
                muted(f"{r.get('employer')} · {topic}")
            b.markdown(chip(status, kind), unsafe_allow_html=True)
            if opened and r.get("row_run_id"):
                why_button(st, r, "wait")
            if opened and it["kind"] == "recheck":
                recheck_panel(r)
            elif opened and it["kind"] == "question":
                question_panel(r)
            elif opened:
                another_look_panel(r, it.get("attention"))


def recheck_panel(r: dict) -> None:
    """An answered job: the saved question and answer on demand, and the paid recheck (never marked eligible here)."""
    mem = [m for m in r["memory"] if m["status"] in ("answered", "skipped")]
    with st.expander(f"Your saved {'answer' if len(mem) == 1 else 'answers'}"):
        for m in mem:
            st.markdown(f"**Question:** {E(m['question'])}  \n**Your answer:** "
                        + (E(m["answer"]) if m["status"] == "answered" else "Skipped (not used as a fact)")
                        + (f"  \n**Limit:** {E(m['restriction'])}" if m.get("restriction") else ""), unsafe_allow_html=True)
        muted("To change an answer, use History & Memory.")
    sm = W.session_summary(ss.profile_id)
    closed = bool(sm.get("closed")) or not sm.get("journey_id")
    left = None if closed else sm.get("unused_allowance_usd")
    row = st.container(horizontal=True, vertical_alignment="center")
    row.button("Recheck this job", key=f"resume-{r['posting_id']}", type="primary", disabled=bool(PROBLEMS),
               icon=":material/refresh:", on_click=lambda p=r["posting_id"]: ss.update(pending=("resume", p)))
    row.markdown('<span class="muted">' + (E(UNAVAILABLE) if PROBLEMS else
                                          (f"A paid step from the current search's remaining budget ({money(left)} left)"
                                           if left is not None else
                                           f"A paid step that opens a new search budget of up to {money(DISCOVERY_SHARE_USD)}")
                                          + ". It stops without charging more if the next request doesn't fit.")
                 + "</span>", unsafe_allow_html=True)


def _keep_draft(cid: str) -> None:
    ss.drafts[cid] = ss.get(f"ans-{cid}", "")


ASKED_BY = {"scout": "Asked by the Scout", "preparer": "Asked by the Preparer"}


def question_panel(r: dict) -> None:
    mem = [m for m in r["memory"] if m["status"] in ("pending", "answered", "skipped")]
    m = next((x for x in mem if x["status"] == "pending"), mem[0] if mem else None)
    if m is None:
        st.markdown("No open question is recorded for this job.")
        return
    who = ASKED_BY.get(m["asked_by"], "Added when the assessment was corrected (not asked by an agent)")
    st.markdown(f'<div class="quote">{E(m["question"])}</div>', unsafe_allow_html=True)
    muted(f"{who}, {sy.day(m['asked_at'])}. This job can't be prepared until it's settled.")
    cid = m["clar_id"]
    if m["status"] == "pending":
        st.text_input("Your answer", key=f"ans-{cid}", value=ss.drafts.get(cid, ""), on_change=_keep_draft, args=(cid,))
        st.text_input("Limits, if any (optional)", key=f"lim-{cid}", placeholder="For example: only for roles in Costa Mesa, CA")
        row = st.container(horizontal=True)
        text = ss.get(f"ans-{cid}") or ss.drafts.get(cid, "")
        if row.button("Save answer", key=f"save-{cid}", type="primary", disabled=not text.strip()):
            W.answer(ss.profile_id, cid, text, (ss.get(f"lim-{cid}") or "").strip())
            ss.drafts.pop(cid, None)
            st.rerun()
        if row.button("Skip this question", key=f"skip-{cid}"):
            W.skip(ss.profile_id, cid)
            st.rerun()
        st.caption("Your answer is saved with this question as one of this profile's saved answers. Later jobs can "
                   "use it only within the question's meaning and any limit you add. Your uploaded profile doesn't change.")
    else:
        shown = f"“{m['answer']}”" if m["status"] == "answered" else "Skipped (not used as a fact)"
        st.markdown(f"**Your answer:** {shown}" + (f" · limit: {E(m['restriction'])}" if m.get("restriction") else "")
                    + ". Edit it in History & Memory.", unsafe_allow_html=True)
        row = st.container(horizontal=True, vertical_alignment="center")
        row.button("Resume this job", key=f"resume-{r['posting_id']}", type="primary", disabled=bool(PROBLEMS),
                   on_click=lambda p=r["posting_id"]: ss.update(pending=("resume", p)))
        row.markdown('<span class="muted">' + (E(UNAVAILABLE) if PROBLEMS else "A paid step: the agent that asked "
                                              "checks this job again with your answer.") + "</span>", unsafe_allow_html=True)


def another_look_panel(r: dict, a: dict | None) -> None:
    o = (a or {}).get("outcome") or {}
    ret = r.get("returned_by_preparer") or ((a or {}).get("return") and {"reason": a["return"].get("reason"),
                                                                           "run_id": a.get("run_id")})
    status = (a or {}).get("status")
    held = W.interruption(ss.profile_id, r["posting_id"])
    if held and held["state"] == "interrupted":
        st.markdown("**This preparation was interrupted before it finished.** "
                    + ("It ran inside the page before background preparation existed, so leaving the page stopped it. "
                       if held.get("legacy") else "Its worker stopped before finishing. ")
                    + "Recovering records what it left and frees the job; it sends no model request.")
        st.button("Recover the interrupted attempt", key=f"att-recover-{r['posting_id']}", type="primary",
                  icon=":material/healing:", on_click=recover_job, args=(r["posting_id"],))
        return
    if held and held["state"] in ("running", "uncertain"):
        st.markdown("**Being prepared now.** Its progress is shown at the top of every page.")
        return
    if status == "interrupted":
        st.markdown("**This attempt was interrupted and has been recovered.** "
                    + ("Its drafts are kept, unreleased, on the Preparer page. " if (o.get("drafts_kept") or
                                                                                    a.get("drafts")) else
                       "It saved no drafts. ")
                    + "You can prepare the job again from its match.")
    if a and a.get("run_id") and W.finalizable(ss.profile_id, a["run_id"]):
        st.markdown("**Your documents passed the Judge's review but weren't saved.** Saving was stopped because the "
                    "posting's availability couldn't be confirmed (an earlier rule; it is now a warning, not a stop). "
                    "Nothing is wrong with the documents, and the job doesn't need another search.")
        if st.button("Save the reviewed documents", key=f"att-finalize-{a['run_id']}", type="primary",
                     icon=":material/save:", help="Checks the files are exactly the reviewed versions, then saves them "
                     "with the posting's availability. No model call, no cost."):
            out = W.finalize_reviewed(ss.profile_id, a["run_id"])
            ss.msg = (("info", "Your reviewed documents are saved. They're under Prepared.")
                      if out["status"] in ("finalized", "already_saved")
                      else ("warning", "Not saved: " + sy.humanize(out.get("detail"))))
            if out["status"] in ("finalized", "already_saved"):
                go_jobs("Prepared")
            st.rerun()
        return
    if status == "needs_attention" and any(x.get("issue_type") == "review_validation_failed"
                                           for x in o.get("unresolved_claims") or []):
        st.markdown("**The review couldn't be used.** The Judge's output broke the review rules on every allowed "
                    "attempt, so no review covers the drafts. It isn't a finding about your qualifications.")
    elif status == "needs_attention":
        st.markdown("**Some claims still aren't supported by your experience** after the last allowed review:")
        for x in o.get("unresolved_claims") or []:
            st.markdown(f"- {sy.doc_version(x.get('version'))}: “{x.get('excerpt')}” — "
                        f"{sy.ISSUES.get(x.get('issue_type'), 'a concern')}. {sy.humanize(x.get('explanation'))}")
        st.caption("If your profile is missing something true, update it; otherwise you can try again.")
    elif status == "technical_failure":
        st.markdown("**Stopped by a technical problem**, not a problem with your experience. You can try again.")
    elif status == "held":
        st.markdown(f"**Held when saving:** {sy.humanize(o.get('held_reason'))}")
    elif ret:
        st.markdown(f"**Needs another look.** The Preparer sent the job back without making an application: "
                    f"{sy.humanize(ret.get('reason'))}")
    elif r.get("unresolved_mandatory"):
        st.markdown("**On hold:** this needs your answer or another check before preparing: "
                    + "; ".join(r["unresolved_mandatory"]))
    kept = o.get("drafts_kept") or []
    if kept:
        st.caption("Drafts kept (not an application): " + ", ".join(sy.doc_version(k) for k in sorted(kept))
                   + ". They're on the Preparer page.")
    run_id = (a or {}).get("run_id") or (ret or {}).get("run_id")
    if run_id:
        st.button("See what happened", key=f"att-open-{run_id}", icon=":material/visibility:",
                  on_click=lambda x=run_id: go("Preparer", view_run=x))


def later_review_notice(run_id: str | None, key: str = "") -> bool:
    """A saved application with a known claim problem recorded after the run: a short actionable notice, with the
    specific claim on demand. The run's own review is shown unchanged on the Judge page."""
    hits = [m for m in sy.KNOWN_JUDGE_MISSES if run_id and m["run"] in run_id]
    for m in hits:
        st.warning(f"Review this claim before using the document ({sy.doc_version(m['document']).lower()}).")
        with st.expander("What to check"):
            st.markdown(E(m["check"]), unsafe_allow_html=True)
    return bool(hits)


def prepared_tab(data: dict, L: dict) -> None:
    items = L["prepared"]
    if not items:
        st.caption("No prepared applications yet. A prepared application is a résumé and cover letter ready for your "
                   "review; nothing is ever submitted.")
        return
    for p in items:
        pid = p["identity"]
        opened = ss.open_docs == pid
        state = {"awaiting_review": ("Ready for your review", "ok"), "approved": ("Approved by you", "ok"),
                 "applied_confirmed": ("You recorded applying", "info"),
                 "held_unavailable": ("Posting closed · documents kept", "bad")}.get(p.get("state"), ("Saved", ""))
        with st.container(border=True):
            st.markdown(f"**{E(p.get('title') or 'Application')}** · {E(p.get('employer') or '')}  \n"
                        + (chip(*state) if p.get("state") != "awaiting_review" else "")
                        + f'<span class="muted">Prepared {E(sy.when(p["queued_at"]))}</span>',
                        unsafe_allow_html=True)
            if not p.get("package_usable"):
                st.warning("The files of this application are missing; it cannot be opened.")
                continue
            if not later_review_notice(p.get("run_id"), "jobs"):
                st.markdown("Judge review: " + chip("Passed", "ok") + '<span class="muted">for these exact documents. '
                            "Awaiting your approval; nothing has been submitted.</span>", unsafe_allow_html=True)
            availability_block(pid, f"jobs-{pid}")
            for old in W.earlier_versions(ss.profile_id, pid)[:3]:
                reason = (old.get("reason") or "").replace("replaced by an intentional regeneration: ", "")
                st.caption(f"Replaces an earlier version prepared {sy.when(old.get('queued_at') or '')}"
                           + (f" ({reason})" if reason else "") + ". The earlier version and its review are kept.")
                st.button("See the earlier version", key=f"earlier-{pid}-{old['run_id']}", type="tertiary",
                          icon=":material/history:", on_click=lambda r=old["run_id"]: go("Preparer", view_run=r))
            row = st.container(horizontal=True)
            row.button("Close application" if opened else "Open application", key=f"open-{pid}",
                       type="secondary" if opened else "primary", icon=":material/folder_open:",
                       on_click=lambda x=pid: ss.update(open_docs=None if ss.open_docs == x else x))
            download_buttons(row, Path(p["package_path"]), pid)
            more = st.container(horizontal=True)
            more.button("Mark as applied", key=f"applied-{pid}", type="tertiary",
                        disabled=p.get("state") == "applied_confirmed", on_click=lambda x=pid: ss.update(confirm_applied=x))
            more.button("Delete application", key=f"del-{pid}", type="tertiary", icon=":material/delete:",
                        on_click=lambda x=pid: ss.update(confirm_delete=x))
            if ss.confirm_applied == pid:
                with st.container(border=True):
                    st.markdown(f"Record that you applied to **{p.get('title')}** at **{p.get('employer')}** yourself, "
                                "outside AI Apply? This is only your own record; AI Apply never submits anything.")
                    a, b = st.columns(2)
                    if a.button("Yes, I applied", key=f"applied-yes-{pid}"):
                        W.mark_applied(ss.profile_id, pid)
                        ss.confirm_applied = None
                        st.rerun()
                    if b.button("Cancel", key=f"applied-no-{pid}"):
                        ss.confirm_applied = None
                        st.rerun()
            if ss.confirm_delete == pid:
                delete_confirmation(pid)
            if opened:
                documents_panel(Path(p["package_path"]), p)


def documents_panel(pkg_dir: Path, item: dict) -> None:
    manifest, docs = package_docs(pkg_dir)
    judge = manifest["independent_judge"]
    jstat = (judge.get("status") if isinstance(judge, dict) else str(judge)) or ""
    st.markdown(chip("Passed the Judge's review", "ok") if jstat.upper() == "CLEAR" else chip("Judge: " + jstat.title(), "warn"),
                unsafe_allow_html=True)
    for doc, label, path, d in docs:
        if st.toggle(f"Show the {label.lower()} text ({sy.plural(d['measured_pages'], 'page')})",
                     key=f"pvdoc-{doc}-{item['identity']}"):
            pdf_text_preview(path, f"pp-{doc}-{item['identity']}")
    st.button("See how it was made", key=f"how-{item['identity']}", icon=":material/timeline:",
              on_click=lambda: go("Preparer", view_run=manifest["workflow_run_id"]))
    with tech():
        st.markdown(f"Run `{manifest['workflow_run_id']}` · profile version `{manifest['profile_version']}` · résumé "
                    f"`{manifest['documents']['resume']['version']}` · cover letter "
                    f"`{manifest['documents']['cover_letter']['version']}` · Judge `{jstat}`")
        st.caption(manifest.get("approval", ""))


def delete_confirmation(pid: str) -> None:
    plan = W.delete_plan(ss.profile_id, pid)
    if plan is None:
        ss.confirm_delete = None
        return
    with st.container(border=True):
        st.markdown(f"**Delete {plan['profile_name']}'s application for {plan['title']} at {plan['employer']}?**")
        st.markdown(f"This removes the {sy.plural(len(plan['files']), 'generated file')} of this application (drafts, "
                    "PDFs, and its run record) and its saved-application entry, so it can be prepared again.  \n"
                    "It keeps: your spending record (no refund), your answers, the job's history (including any "
                    "“applied” record), other applications and profiles. Deleting makes no model call.")
        a, b = st.columns(2)
        if a.button("Delete application", key=f"del-yes-{pid}", type="primary"):
            res = W.delete_application(ss.profile_id, pid, plan["run_id"], plan["manifest_sha256"])
            ss.confirm_delete = ss.open_docs = None
            ss.msg = ("info", "Application deleted. The job can be prepared again.") if res.status == "purged" else \
                ("warning", res.detail[:1].upper() + res.detail[1:] + ".")
            st.rerun()
        if b.button("Cancel", key=f"del-no-{pid}"):
            ss.confirm_delete = None
            st.rerun()
        with tech():
            st.markdown(f"Run `{plan['run_id']}`; files: " + ", ".join(f"`{f}`" for f in plan["files"][:30]))


def dismissed_tab(data: dict, L: dict) -> None:
    items = L["dismissed"]
    if not items:
        st.caption("Dismissed matches appear here. Dismissing keeps their history, and you can restore them.")
    for t in items:
        with st.container(border=True):
            row = st.container(horizontal=True, vertical_alignment="center")
            row.markdown(f"**{E(t['title'])}** · {E(t['employer'])} <span class='muted'>dismissed {E(sy.day(t['dismissed_at']))}</span>",
                         unsafe_allow_html=True)
            row.button("Restore", key=f"restore-{t['posting_id']}",
                       on_click=lambda p=t["posting_id"]: W.restore(ss.profile_id, p))


def handle_pending() -> None:
    p = ss.pop("pending", None)
    if not p:
        return
    if p[0] == "find_more":
        before = p[2] if len(p) > 2 else k_active()
        r = run_with_progress(f"Finding jobs for {PROFILE['name']}",
                              lambda cb: W.find_more(ss.profile_id, on_event=cb, request_id=p[1]))
        ss.pop(f"req_find_{ss.profile_id}", None)  # the next click is a new action
        ss.pop(f"confirm-find-{ss.profile_id}", None)
        if r and r.get("status") == "refused":
            ss.msg = ("info" if r.get("list_full") else "warning", sy.humanize(r["detail"]))
        elif r:
            ss.sel, ss.page_no, ss.view_run, ss.focus = None, 0, None, {}
            after = k_active()
            why = {"candidates_exhausted": "no more promising jobs were left to check.",
                   "budget_limit": "this search's budget was used up.",
                   "target_reached": "your list reached its target.",
                   "model_finished": "the Scout decided the remaining jobs weren't worth checking now.",
                   "model_judged_rest_irrelevant": "the Scout decided the remaining jobs weren't worth checking now.",
                   "model_finished_low_budget": "the Scout judged the remaining budget too small for another step.",
                   "output_limit": sy.OUTPUT_LIMIT_STOP,
                   }.get(r.get("stop_category") or "") or sy.plain_stop(r.get("detail"), r.get("stop_reason"))
            spent = ((r.get("spent") or {}).get("phases") or [{}])[0].get("charged_usd")
            ss.msg = ("success" if after > before else "warning",
                      f"{sy.plural(max(0, after - before), 'new match', 'new matches')} added (you now have {after}). "
                      + (f"Why it stopped: {why} " if why else "")
                      + (f"This search spent {money(spent)}. " if spent is not None else "")
                      + "The Scout page shows how it decided.")
            ss.jobs_sub, ss.jobs_force = "Matches", True
    elif p[0] == "find":
        req = p[1] if len(p) > 1 else None
        r = run_with_progress(f"Finding jobs for {PROFILE['name']}",
                              lambda cb: W.find_jobs(ss.profile_id, on_event=cb, request_id=req))
        ss.pop(f"req_find_{ss.profile_id}", None)  # the next click is a new action
        if r and r.get("status") == "refused":
            ss.msg = ("warning", sy.humanize(r["detail"]))
        elif r:
            ss.sel, ss.page_no, ss.view_run, ss.focus = None, 0, None, {}
            ok = r["status"] != "stopped"
            ss.msg = ("success" if ok else "warning",
                      ("Search finished." if ok else "The search stopped early; results so far are kept.")
                      + " Earlier matches are kept. The Scout page shows how it decided.")
            ss.jobs_sub, ss.jobs_force = "Matches", True
    elif p[0] == "new_session":
        r = run_with_progress(f"Starting a new search session for {PROFILE['name']}",
                              lambda cb: W.start_new_session(ss.profile_id, on_event=cb, request_id=p[1],
                                                             expected_journey_id=p[2]))
        ss.pop(f"req_new_{ss.profile_id}", None)
        ss.pop(f"confirm-new-{ss.profile_id}", None)
        if r and r.get("status") == "refused":
            ss.msg = ("warning", sy.humanize(r["detail"]))
        elif r:
            ss.sel, ss.page_no, ss.view_run, ss.focus = None, 0, None, {}
            ok = r["status"] != "stopped"
            ss.msg = ("success" if ok else "warning",
                      ("New search session finished." if ok else "The new session stopped early; results so far are "
                       "kept.") + " The earlier session was ended and its spending is kept. The Scout page shows how "
                                  "it decided.")
            ss.jobs_sub, ss.jobs_force = "Matches", True
    elif p[0] == "continue":
        req = p[1] if len(p) > 1 else None
        r = run_with_progress(f"Continuing the search for {PROFILE['name']}",
                              lambda cb: W.continue_search(ss.profile_id, on_event=cb, request_id=req))
        ss.pop(f"req_continue_{ss.profile_id}", None)
        if r:
            ss.msg = ("warning", sy.humanize(r["detail"])) if r.get("status") == "refused" else \
                ("success", "Search continued with jobs not checked before; earlier results are kept.")
    elif p[0] == "prepare":
        try:
            r = W.start_preparation(ss.profile_id, p[1], p[2])
        except ConfigProblem as exc:
            ss.msg = ("error", "This couldn't start because searching and preparing are switched off right now."
                      + (f" ({exc})" if ACCOUNT.is_admin else ""))
            return
        if r["status"] == "started":
            ss.setdefault("watch_runs", set()).add(r["run_id"])
            ss.msg = ("info", "Preparing your résumé and cover letter in the background. Its progress is shown at the "
                              "top of every page; you can keep using the app.")
            st.rerun()  # draw the progress banner (above the pages) at once
        elif r["status"] == "already_running":
            ss.msg = ("info", "This job is already being prepared; its progress is shown at the top. Nothing new was "
                              "started.")
        else:
            ss.msg = ("warning", "An earlier attempt for this job was interrupted. Recover it under Needs attention; "
                                 "then you can prepare again.")
    elif p[0] == "resume":
        r = run_with_progress("Resuming the paused job", lambda cb: W.resume_job(ss.profile_id, p[1], on_event=cb))
        if r:
            if r.get("status") in ("refused", "needs_answer"):
                ss.msg = ("warning", sy.humanize(r["detail"]).capitalize() + ".")
            elif "counts" in r:
                done = (r.get("counts") or {}).get("assessed")
                ss.msg = (("success", sy.humanize(r.get("explanation") or "The Scout rechecked the job with your "
                                                  "answer and recorded its decision.")
                           + (" Your answer was applied without a model call; nothing was spent."
                              if r.get("mechanism") == "answer applied without a model call" else "")
                           + " “Why this result?” on the job shows the full assessment.") if done else
                          ("warning", "The recheck stopped before a decision was recorded: "
                           + sy.plain_stop(r.get("detail"), r.get("stop_reason")) + " The job is unchanged."))
            else:
                report_preparation(r)


def report_preparation(r: dict | None) -> None:
    if not r:
        return
    st_ = r["status"]
    o = r.get("outcome") or {}
    ss.view_run = None
    if st_ == "existing_package":
        ss.msg = ("success", f"Opened your saved application (prepared {sy.when(r['existing']['queued_at'])}). No model "
                             "was called and nothing was spent.")
        ss.open_docs = r["existing"]["identity"]
        ss.jobs_sub = "Prepared"
    elif st_ == "queued":
        ss.msg = ("success", "Your résumé and cover letter are ready for your review. Nothing has been submitted. The "
                             "Preparer and Judge pages show how they were made.")
        ss.open_docs, ss.sel = o.get("posting_id"), None
        ss.jobs_sub = "Prepared"
    else:
        ss.jobs_sub = "Needs your answer" if st_ == "needs_answer" else "Needs attention"
        ss.ans_sel, ss.sel = o.get("posting_id"), None
        if st_ == "returned_to_scout":
            back = o.get("return") or {}
            ss.msg = ("warning", "Needs another look: the Preparer sent the job back without making an application. "
                                 + (f"Reason: {sy.humanize(back.get('reason'))}" if back.get("reason") else ""))
        elif st_ == "needs_attention":
            ss.msg = ("warning", "Needs revision: after the last allowed review, some claims in the drafts still "
                                 "weren't supported by your experience (or the review couldn't be used). This is about the "
                                 "wording, not about whether you should apply. The drafts are kept, unreleased. Next: open "
                                 "the Judge page to see the exact claims, add anything true that's missing to your profile, "
                                 "and prepare again.")
        elif st_ == "technical_failure":
            ss.msg = ("error", "Preparation didn't finish: a technical problem stopped it, not your experience. The "
                               "drafts are kept, unreleased, on the Preparer page. Next: prepare again.")
        elif st_ == "needs_answer":
            ss.msg = ("warning", "The Preparer asked you a question; answer it under Needs your answer.")
        elif st_ == "held":
            ss.msg = ("warning", f"Held when saving: {sy.humanize(o.get('held_reason'))}")
        elif st_ == "stopped_budget":
            ss.msg = ("warning", "Preparation didn't finish. " + sy.plain_stop(r.get("detail"), "budget_exhausted")
                      + " The drafts are kept, unreleased, on the Preparer page. Next: prepare again (a new attempt has "
                        "its own budget).")
        elif st_ == "in_progress":
            ss.msg = ("info", "This job is already being prepared; nothing new was started. Its progress is shown at "
                              "the top, or under Needs attention if it was interrupted.")
        elif st_ == "interrupted":
            ss.msg = ("warning", "Preparation was interrupted before it finished. Whatever it saved is on the Preparer "
                                 "page; recover it under Needs attention to prepare again.")
        else:
            kept = (o.get("drafts_kept") or [])
            ss.msg = ("warning", f"Preparation didn't finish: {sy.plain_stop(r.get('detail'))}"
                      + (" The drafts are kept, unreleased, on the Preparer page." if kept else " No drafts were saved.")
                      + " Next: prepare again.")
    ss.jobs_force = True


def page_jobs() -> None:
    handle_pending()
    profile_actions()
    data = W.rows(ss.profile_id)
    find_section(data)
    jobs_section(data)


# =========================================================================================================
# Run selection shared by Scout, Preparer, and Judge
# =========================================================================================================

def profile_runs() -> list[dict]:
    return [r for r in W.history(ss.profile_id) if r["status"] != "deleted" and r.get("dir")]


def selected_run(runs: list[dict]) -> dict | None:
    if ss.view_run:
        hit = next((r for r in runs if r["run_id"] == ss.view_run), None)
        if hit:
            return hit
        ss.view_run = None
    return runs[0] if runs else None


def run_picker(runs: list[dict], current: dict, page: str, *, kinds: tuple[str, ...] | None = None) -> None:
    opts = [r for r in runs if kinds is None or r["kind"] in kinds]
    if current not in opts:
        opts = [current] + opts
    ids = [r["run_id"] for r in opts]
    label = {r["run_id"]: sy.run_label(r) for r in opts}
    key = f"runpick-{page}-{ss.profile_id}"
    st.selectbox("Run", ids, index=ids.index(current["run_id"]), format_func=lambda x: label[x], key=key,
                 on_change=lambda: ss.update(view_run=ss[key]), help="Choose an earlier run. Scout, Preparer, and "
                 "Judge show the same selection.")


def load_run(run: dict) -> dict:
    r, d = W.run(run["run_id"])
    tf = d / "trace.json"
    trace = json.loads(tf.read_text(encoding="utf-8")) if tf.exists() else {
        "timeline": [], "mode": "LIVE model run" if run.get("mode") == "live" else "", "outcome": {"status": run.get("status")},
        "missing": True}  # an attempt interrupted before it could write its record (INC-019)
    sets = json.loads((d / "tool_sets.json").read_text(encoding="utf-8")) if (d / "tool_sets.json").exists() else {}
    events = trace.get("timeline", [])
    ds = rp.decisions_for_trace({"timeline": events, "mode": trace.get("mode"),
                                 "decision_points": trace.get("decision_points")}, sets)

    def load_json(ref: str):
        p = (d / str(ref).replace("\\", "/")).resolve()
        if d.resolve() in p.parents and p.is_file() and p.suffix == ".json":
            return json.loads(W.document(ss.profile_id, p).read_text(encoding="utf-8"))
        return None

    def resolve(ref: str):
        p = (d / str(ref).replace("\\", "/")).resolve()
        if d.resolve() in p.parents and p.is_file() and p.suffix in (".pdf", ".json", ".md"):
            return W.document(ss.profile_id, p)
        return None
    return {"run": r, "dir": d, "trace": trace, "events": events, "sets": sets, "decisions": ds,
            "load_json": load_json, "resolve": resolve, "live": str(trace.get("mode", "")).startswith("LIVE")}


def fictional(ctx: dict) -> bool:
    """A run on fictional job postings written for an experiment (fixture boards), not real employer postings."""
    r = ctx["run"]

    def pid(e: dict) -> str:  # recorded results are usually objects, but some older events store plain text
        res = e.get("result")
        return str((res.get("posting_id") if isinstance(res, dict) else None) or e.get("posting_id") or "")
    return ":fixture-" in str(r.get("posting_id") or "") or "(fixture)" in str(r.get("employer") or "") or \
        any(":fixture-" in pid(e) for e in ctx["events"][:200])


def mode_note(ctx: dict, who: str = "choices") -> None:
    """Says plainly when a run's decisions were scripted or its job posting is fictional; quiet for ordinary live runs."""
    chips, text = [], []
    if not ctx["live"]:
        chips.append(chip("Scripted", "warn"))
        text.append(f"The {who} in this run were written in advance by a script, not made by a live model.")
    elif fictional(ctx):
        chips.append(chip("Live model", "info"))
        text.append(f"The {who} were made by the live model.")
    if fictional(ctx):
        chips.append(chip("Fictional job posting", "warn"))
        text.append("The job posting was written for an experiment; it isn't a real job.")
    if chips:
        st.markdown(" ".join(chips) + " " + E(" ".join(text)), unsafe_allow_html=True)


def page_title(title: str, subtitle: str) -> None:
    st.markdown(f"### {title}")
    muted(subtitle)


def run_bar(runs: list[dict], current: dict, page: str, kinds=None) -> None:
    """The selected job (or search) and the run selector, in one compact bar."""
    a, b = st.columns([3, 2], vertical_alignment="center")
    with a:
        what = f"**{E(current['title'])}** · {E(current['employer'])}" if current.get("title") else "**Job search**"
        st.markdown(f"{what}  \n" + f'<span class="muted">{E(sy.RUN_KIND.get(current["kind"], current["kind"]))} · '
                    f"{E(sy.when(current['started_at']))}</span>", unsafe_allow_html=True)
    with b:
        run_picker(runs, current, page, kinds=kinds)


# --- the decision explorer (Scout and Preparer) ---------------------------------------------------------------

BADGE = {sy.INFO: ("info", "Result"), sy.RULE: ("rule", "Check")}


def decision_explorer(ctx: dict, agent: str, ds: list, featured_seq: int | None, word: str) -> None:
    items = sy.timeline(ctx["events"], agent, ds)
    if not ds:
        st.info(f"No {word} decision was recorded in this run.")
        return
    fkey = f"{agent}-{ctx['run']['run_id']}"
    idx = ss.focus.get(fkey)
    if idx is None or idx >= len(ds):
        idx = next((i for i, d in enumerate(ds) if featured_seq is not None and
                    (d.seq == featured_seq or (d.result or {}).get("seq") == featured_seq)), 0)
    st.markdown(f'<span class="badge choice">1</span> the {E(word)}\'s choices (select one to see why) · '
                f'<span class="badge info">Result</span> what came back · '
                f'<span class="badge rule">Check</span> an automatic rule, not a model choice',
                unsafe_allow_html=True)
    left, right = st.columns([1, 1.15], gap="large")
    with left:
        with st.container(key=f"tl-{agent}"):
            n = 0
            for it in items:
                if it["kind"] == sy.CHOICE:
                    n += 1
                    label = f"{n} · {it['text']}"
                    if it["index"] == idx:
                        with st.container(key=f"tlsel-{agent}"):
                            st.button(label, key=f"tl-{fkey}-{it['seq']}", width="stretch", type="secondary")
                        with st.container(key=f"mob-detail-{agent}"):  # on a phone the details sit under the step
                            decision_panel(ctx, ds, idx, fkey, "m")
                    else:
                        st.button(label, key=f"tl-{fkey}-{it['seq']}", width="stretch", type="tertiary",
                                  on_click=lambda i=it["index"]: ss.focus.update({fkey: i}))
                else:
                    cls, tag = BADGE[it["kind"]]
                    st.markdown(f'<div class="tl-row"><span class="badge {cls}">{tag}</span><span>{E(it["text"])}'
                                "</span></div>", unsafe_allow_html=True)
                    if it.get("detail"):  # the exact recorded message, on request
                        with st.expander("Details", expanded=False):
                            st.code(it["detail"], language=None, wrap_lines=True)
    with right:
        with st.container(key=f"desk-detail-{agent}"):
            decision_panel(ctx, ds, idx, fkey, "d")


def decision_panel(ctx: dict, ds: list, idx: int, fkey: str, where: str) -> None:
    d = ds[idx]
    v = sy.decision_view(d, ctx["events"])
    with st.container(border=True):
        st.markdown(f"**Decision {idx + 1} of {len(ds)}** · {E(v['chose'])}", unsafe_allow_html=True)
        nav = st.container(horizontal=True)
        nav.button("Previous decision", key=f"prev-{fkey}-{where}", icon=":material/chevron_left:", disabled=idx == 0,
                   on_click=lambda: ss.focus.update({fkey: idx - 1}))
        nav.button("Next decision", key=f"next-{fkey}-{where}", icon=":material/chevron_right:", icon_position="right",
                   disabled=idx == len(ds) - 1, on_click=lambda: ss.focus.update({fkey: idx + 1}))
        st.markdown(f"**What it saw**  \n{E(v['learned'])}", unsafe_allow_html=True)
        st.markdown("**Options available**")
        if v["options"]:
            st.markdown(" ".join(chip(o, "pick" if o == v["chosen_option"] else "") for o in v["options"]),
                        unsafe_allow_html=True)
            st.caption("The actions it could choose at this point. Highlighted: the one it chose.")
        else:
            st.markdown(sy.NOT_RECORDED)
        st.markdown(f"**What it chose**  \n{E(v['chose'])}"
                    + (f"  \nIts reason: “{E(v['reason'])}”" if v["reason"] else ""), unsafe_allow_html=True)
        st.markdown("**What happened next**  \n" + "  \n".join(E(x) for x in v["next"]), unsafe_allow_html=True)
        if v.get("recovered") is True:
            st.markdown(chip("Recovered", "ok") + ' <span class="muted">A later attempt of this step was accepted.</span>',
                        unsafe_allow_html=True)
        elif v.get("recovered") is False:
            st.markdown(chip("Not resolved in this run", "warn") + ' <span class="muted">No later attempt of this step '
                        "was accepted.</span>", unsafe_allow_html=True)
        with tech():
            if v.get("refusal_full"):
                st.markdown("Exact check message: " + E(v["refusal_full"]))
            st.markdown(f"Tool `{d.tool}` · chosen by {'the live model' if d.selected_by == 'LIVE' else 'a script'} · "
                        f"events: saw #{(d.preceding or {}).get('seq', '–')} → chose #{d.seq} → result "
                        f"#{(d.result or {}).get('seq', '–')} · decision point `{d.loop}`")
            st.markdown("Offered tools: " + (", ".join(f"`{t}`" for t in d.offered) if d.offered else "not recorded")
                        + f" ({d.offered_source})")
            st.json({"arguments": d.arguments}, expanded=False)
            if d.result:
                st.json({"result": d.result.get("raw")}, expanded=False)
            for i, ref in enumerate(d.artifacts):
                path = ctx["resolve"](ref)
                if path:
                    st.download_button(f"Download {Path(ref).name}", path.read_bytes(), file_name=path.name,
                                       key=f"art-{fkey}-{d.id}-{i}-{where}", on_click="ignore")


# =========================================================================================================
# Scout
# =========================================================================================================

def scout_source(run: dict) -> tuple[dict | None, str | None, str]:
    """The search run whose Scout assessed the selected job (for a preparation run: the job's own search run)."""
    if run["kind"] != "preparation":
        return run, None, ""
    rows = W.rows(ss.profile_id, run.get("search_run_id"))["rows"]
    row = next((r for r in rows if r["posting_id"] == run.get("posting_id")), None)
    src_id = (row or {}).get("row_run_id") or run.get("search_run_id")
    src, _d = W.run(src_id) if src_id else (None, None)
    kind = sy.RUN_KIND.get((src or {}).get("kind"), "search").lower()
    note = (f"You selected the application for {run.get('title') or 'this job'} prepared {sy.when(run.get('started_at'))}. "
            f"The Scout's part came earlier: below is the {kind} of {sy.when((src or {}).get('started_at'))} in which it "
            "decided about this job. Figures below describe that search at the time; the job's current status is "
            "shown with the job. The Preparer's own steps are on the Preparer page.")
    return src, run.get("posting_id"), note


AVAIL_CHIP = {"open": "ok", "unverified": "warn", "closed": "bad"}


def availability_block(posting_id: str, key: str) -> None:
    """Posting availability for a saved application: a fact separate from the documents and their review (INC-018).
    Checking again is read-only HTTP to the job board: no model call and no change to the documents."""
    a = W.availability_for(ss.profile_id, posting_id)
    if not a:
        return
    res = a.get("result")
    row = st.container(horizontal=True, vertical_alignment="center")
    row.markdown("Posting: " + chip(a.get("summary") or res, AVAIL_CHIP.get(res, "warn"))
                 + f'<span class="muted">checked {E(sy.when(a.get("checked_at") or ""))}</span>', unsafe_allow_html=True)
    if a.get("application_url"):
        row.link_button("Open posting", a["application_url"], icon=":material/open_in_new:")
    if row.button("Check posting again", key=f"recheck-avail-{key}", icon=":material/refresh:",
                  help="Asks the job board again. No model call and no change to your documents."):
        out = W.check_posting_again(ss.profile_id, posting_id)
        ss.msg = (("info", f"Posting checked again: {(out.get('summary') or '').lower()}.") if out.get("status") == "checked"
                  else ("warning", sy.humanize(out.get("detail"))))
        st.rerun()
    if res == "unverified":
        st.warning("We couldn't confirm that this posting is still open. " + sy.humanize(a.get("reason"))
                   + " Your reviewed documents are saved and unchanged; open the posting link to confirm before you "
                     "use them.")
    elif res == "closed":
        st.error("This posting is closed. " + sy.humanize(a.get("reason")) + " Your reviewed documents are kept for "
                 "your records; this isn't an open opportunity.")


def availability_for(posting_id: str) -> dict | None:
    saved = W.availability_for(ss.profile_id, posting_id)
    if saved:
        return saved
    latest = None
    for r in W.history(ss.profile_id):
        if r["kind"] != "preparation" or r.get("posting_id") != posting_id or not r.get("dir"):
            continue
        _r, d = W.run(r["run_id"])
        if d is None or not (d / "trace.json").exists():
            continue
        for e in json.loads((d / "trace.json").read_text(encoding="utf-8")).get("timeline", []):
            if e.get("kind") == "availability_check" and (latest is None or str(e.get("checked_at")) > str(latest.get("checked_at"))):
                latest = e
    return latest


def page_scout() -> None:
    page_title("Scout", "Finds U.S. jobs on employers' job boards and decides, job by job, whether to recommend it, "
               "skip it, or ask you a question first.")
    runs = profile_runs()
    current = selected_run(runs)
    if current is None:
        st.info(f"No run yet for {PROFILE['name']}. Find jobs on the Jobs page; the Scout's decisions then appear here.")
        return
    run_bar(runs, current, "scout")
    src, focus_pid, note = scout_source(current)
    if note:
        muted(note)
    if src is None:
        st.info("The search behind this run is not available.")
        return
    ctx = load_run(src)
    mode_note(ctx, "Scout's choices")
    ev = ctx["events"]
    ds = [d for d in ctx["decisions"] if d.agent == "scout"]
    results = json.loads((ctx["dir"] / "results.json").read_text(encoding="utf-8")) if (ctx["dir"] / "results.json").exists() else {}
    outcome = results.get("outcome") or ctx["trace"].get("outcome") or {}
    sm = sy.search_summary(outcome, W.search_target(), ev)
    root = src.get("search_run_id") or src["run_id"]
    all_rows = {r["posting_id"]: r for r in W.rows(ss.profile_id, root)["rows"]}
    sec("What this search found")
    total = len(all_rows)
    scope = (f"{sy.plural(sm['assessed'], 'job')} checked in this run"
             + (f", of {total} in this search so far" if total > sm["assessed"] else "")
             + f" ({sy.RUN_KIND.get(src['kind'], src['kind']).lower()}, {sy.when(src['started_at'])}).")
    st.markdown(E(scope) + "  \n" + chip(f"{sm['matches']} recommended", "ok") + chip(sy.plural(sm['questions'], 'question'), "warn")
                + chip(f"{sm['skipped']} skipped"), unsafe_allow_html=True)
    st.markdown(f"**Why it stopped:** {E(sm['stop'])}", unsafe_allow_html=True)
    b = ctx["trace"].get("budget") or {}
    left = (b.get("limit_usd") or 0) - (b.get("known_spend_usd") or 0) - (b.get("uncertain_spend_upper_bound_usd") or 0)
    if outcome.get("stop_category") in ("model_finished", "model_judged_rest_irrelevant",
                                        "model_finished_low_budget") and left >= 0.005:
        muted(f"No spending limit stopped this search: {money(left)} of its budget was still available when the Scout "
              "chose to end it.")
    stages = sy.search_stages(outcome, src.get("started_at"))
    if stages:
        with st.expander("How this search narrowed the jobs", expanded=False):
            st.markdown("\n".join(f"{n}. {ln}" for n, ln in enumerate(stages, 1)))
            muted("Only model requests are charged. Collecting listings, the rule filters, and showing these numbers "
                  "make no model request. Counts are for this run; current statuses are on the Jobs page.")
    elif src["kind"] == "reassessment" or (outcome.get("counts") or {}).get("saved_posting_supplied"):
        # a recheck gets the job's saved posting from the workflow: nothing is collected and nothing new is read
        st.caption("This was a recheck of one job: the Scout was given the job's saved posting (no job board was "
                   "searched) and its saved assessment, and recorded one decision. Counts are for this run; current "
                   "statuses are on the Jobs page.")
    elif sm["fetched"] is not None:
        st.caption(f"{sm['fetched']} listings were collected from the job boards (no model charge); the Scout read "
                   f"{sm['read']} in full."
                   + (f" {sm['remaining']} listings that passed the filters weren't shown to the Scout." if sm["remaining"] else "")
                   + " Counts are for this run; current statuses are on the Jobs page.")
    if outcome.get("coverage"):
        with st.expander("By employer"):
            staged = bool(outcome.get("screening"))  # older runs record titles offered, not screened
            st.markdown(table(["Employer", "Board", "Collected", "Outside U.S.", "Titles screened" if staged else "Offered",
                               "Read", "Checked", "Recommended"],
                              [[E(r["employer"]), "read" if r["board_ok"] else "failed", str(r["fetched"]),
                                str(r["outside_us_excluded"]),
                                str(r.get("model_screened", 0) if staged else r["offered_in_batches"] + r["listed_by_search"]),
                                str(r["read_in_full"]), str(r["assessed"]), str(r["recommended"])]
                               for r in outcome["coverage"]]), unsafe_allow_html=True)

    assessed = results.get("results") or []
    featured = None
    if assessed:
        sec("A job checked in this run")
        muted(f"This run checked {sy.plural(len(assessed), 'job')}. Every current job across all searches, with its "
              "status, is on Jobs → All checked.")
        pids = [r["posting_id"] for r in assessed]
        key = f"scoutjob-{src['run_id']}" + (f"-{focus_pid}" if focus_pid else "")
        wanted = ss.pop("scout_job", None)  # arriving from "Why this result?": that job, not a remembered selection
        if wanted in pids:
            ss.pop(key, None)
        default = (wanted if wanted in pids else focus_pid if focus_pid in pids else ss.get(key) if ss.get(key) in pids
                   else next((r["posting_id"] for r in assessed if r.get("disposition") == "recommended"), pids[0]))
        lab = {r["posting_id"]: f"{r.get('title')} · {r.get('employer')} — "
                                f"{sy.DISPOSITION.get(r.get('disposition'), r.get('disposition'))} in this run"
               for r in assessed}
        if ss.get(key) != default:
            ss[key] = default  # set before the widget is drawn (no index argument: one source of the value)
        pid = st.selectbox("Job checked in this run", pids, format_func=lambda x: lab[x], key=key,
                           on_change=lambda: ss.pop(key + "-batch", None))
        decision_history(pid, src["run_id"])
        featured = scout_job(ctx, next(r for r in assessed if r["posting_id"] == pid), all_rows.get(pid))
    discovery_comparison_section(src["run_id"])
    sec("Explore the decisions")
    batches = sy.discovery_batches(ev)
    if batches and assessed:  # batched discovery: the jobs and their own decisions are the main view
        scout_batches(ctx, batches, key, all_rows, assessed)
        if st.toggle("Show every step in order", key=f"allsteps-{src['run_id']}",
                     help="The same run as a sequence of steps, including how the search ended."):
            decision_explorer(ctx, "scout", ds, featured, "Scout")
    else:
        decision_explorer(ctx, "scout", ds, featured, "Scout")


# --- Scout: decisions per job, grouped by the batch requests that made them (light discovery) -----------------------

FINAL_CHIP = {"recommended": "ok", "skipped": "", "needs_answer": "warn", "kept_for_later": "info", "refused": "bad",
              "undecided": ""}


def later_decisions(posting_id: str, run_id: str) -> list[tuple[dict, dict]]:
    """Decisions about this job recorded by runs that started after ``run_id`` (saved results only)."""
    runs = sorted(profile_runs(), key=lambda r: r.get("started_at") or "")
    start = next((r.get("started_at") for r in runs if r["run_id"] == run_id), None)
    out = []
    for r in runs:
        if r["kind"] == "preparation" or r["run_id"] == run_id or (start and (r.get("started_at") or "") <= start):
            continue
        _r, d = W.run(r["run_id"])
        f = (d / "results.json") if d is not None else None
        if f is None or not f.exists():
            continue
        hit = next((x for x in json.loads(f.read_text(encoding="utf-8")).get("results") or []
                    if x.get("posting_id") == posting_id), None)
        if hit:
            out.append((r, hit))
    return out


def scout_batches(ctx: dict, batches: list, sel_key: str, all_rows: dict, assessed: list) -> None:
    """The main view of a batched search: every batch with its jobs; selecting a job shows that job's own recorded
    information, decision and outcome (the job selector above follows the same selection)."""
    titles = record_titles(W.candidate(ss.profile_id, ctx["run"].get("profile_version")).profile)
    names = {r["posting_id"]: r for r in assessed}
    run_id = ctx["run"]["run_id"]
    picked = set(names)
    selected = ss.get(sel_key + "-batch") or ss.get(sel_key)  # a job not among this run's results (kept for later)

    def pick(x: str) -> None:
        if x in picked:
            ss[sel_key] = x
            ss.pop(sel_key + "-batch", None)
        else:
            ss[sel_key + "-batch"] = x
    opened = ss.setdefault("batch_open", {})
    st.markdown('<span class="badge choice">Model</span> a step the Scout chose · '
                '<span class="badge rule">Automatic</span> done by software, not a model choice',
                unsafe_allow_html=True)
    n_jobs = sum(len(b["order"]) for b in batches)
    n_req = sum(len(b["decide"]) for b in batches)
    muted(f"The Scout decided {sy.plural(n_jobs, 'job')} in {sy.plural(n_req, 'model request')}: each request covers "
          "a whole batch, so jobs in the same batch share one request. Select a job to see what the Scout was given "
          "about it, what it decided and why, and what happened next.")
    left, right = st.columns([1, 1.15], gap="large")
    with left:
        for b in batches:
            bkey = f"{run_id}-{b['number']}"
            is_open = opened.get(bkey, selected in b["order"] or (b["number"] == 1 and selected not in
                                                                    {p for x in batches for p in x["order"]}))
            with st.container(border=True, key=f"batch-{b['number']}"):
                st.markdown(f"**{E(sy.batch_title(b))}**")
                steps = []
                if b["fetch_call"]:
                    steps.append(('choice', "Model", "The Scout asked for the next postings."))
                    steps.append(('rule', "Automatic", f"Software picked {sy.plural(len(b['order']), 'posting')} by "
                                  "rank against your whole profile (at most two per employer, across your fields), "
                                  "fetched each one, and checked its required lines for travel and eligibility "
                                  "conditions." + (f" {len(b['unreadable'])} couldn't be read and were skipped "
                                                   "automatically." if b["unreadable"] else "")))
                else:
                    steps.append(('rule', "Automatic", "A recheck: the workflow supplied the job's saved posting and "
                                  "saved assessment (no job board was searched)."))
                for i, dq in enumerate(b["decide"]):
                    ok = (dq["result"] or {}).get("ok")
                    steps.append(('choice', "Model", f"The Scout decided {sy.plural(dq['jobs'], 'job')} in one request"
                                  + ("." if ok or ok is None else "; the request was refused by an automatic check.")))
                st.markdown("".join(f'<div class="tl-row"><span class="badge {c}">{t}</span><span>{E(x)}</span></div>'
                                    for c, t, x in steps), unsafe_allow_html=True)
                st.button(("Hide the jobs" if is_open else f"Show the {sy.plural(len(b['order']), 'job')}"),
                          key=f"bt-{bkey}", type="tertiary",
                          icon=":material/expand_less:" if is_open else ":material/expand_more:",
                          on_click=lambda k=bkey, v=is_open: opened.update({k: not v}))
                if is_open:
                    with st.container(key=f"tl-batch-{b['number']}"):
                        for pid in b["order"]:
                            job = b["jobs"][pid]
                            p = job.get("prospect") or {}
                            nm = names.get(pid) or {}
                            title = p.get("title") or nm.get("title") or "A job"
                            employer = p.get("employer") or nm.get("employer") or ""
                            fin = sy.job_final(job)
                            label = f"{title} · {employer} — {fin['text'].split(':')[0]}"
                            if pid == selected:
                                with st.container(key=f"tlsel-job-{b['number']}"):
                                    st.button(label, key=f"jb-{bkey}-{pid}", width="stretch", type="secondary")
                                with st.container(key=f"mob-job-{b['number']}"):
                                    job_decision_panel(ctx, b, job, titles, all_rows.get(pid), nm, "m")
                            else:
                                st.button(label, key=f"jb-{bkey}-{pid}", width="stretch", type="tertiary",
                                          on_click=lambda x=pid: pick(x))
                with tech("Technical details of this batch"):
                    if b["fetch_call"]:
                        st.markdown(f"Retrieval request: tool `{b['fetch_call']['tool']}` (event "
                                    f"#{b['fetch_call'].get('seq')}), chosen by "
                                    f"{'the live model' if b['fetch_call'].get('selected_by') == 'LIVE model' else 'a script'}.")
                    for dq in b["decide"]:
                        st.markdown(f"Decision request: tool `{dq['call']['tool']}` (event #{dq['call'].get('seq')} → "
                                    f"result #{(dq['result'] or {}).get('seq', '–')}), {dq['jobs']} job(s) in one "
                                    "request.")
                        st.json({"arguments": dq["call"].get("arguments"),
                                 "result": (dq["result"] or {}).get("result")}, expanded=False)
    with right:
        sel_batch = next((b for b in batches if selected in b["order"]), None)
        with st.container(key="desk-job"):
            if sel_batch is None:
                st.info("Select a job in a batch to see its decision.")
            else:
                job_decision_panel(ctx, sel_batch, sel_batch["jobs"][selected], titles, all_rows.get(selected),
                                   names.get(selected) or {}, "d")


def job_decision_panel(ctx: dict, b: dict, job: dict, titles: dict, cur: dict | None, res_row: dict,
                       where: str) -> None:
    """One job's recorded decision in a batch: what the Scout was given, what it decided and why, what happened."""
    p = job.get("prospect") or {}
    s = sy.job_story(job)
    pid = job["posting_id"]
    title = p.get("title") or res_row.get("title") or "A job"
    employer = p.get("employer") or res_row.get("employer") or ""
    fin = s["final"]
    with st.container(border=True):
        st.markdown(f"**{E(title)}** · {E(employer)}")
        now = (cur or {}).get("current_disposition")
        st.markdown("In this run: " + chip(fin["text"].split(":")[0], FINAL_CHIP.get(fin["state"], ""))
                    + (" · Status now: " + chip(sy.DISPOSITION.get(now, now), "ok" if now == "recommended" else "warn")
                       + (chip("Application prepared", "ok") if (cur or {}).get("prepared") else "")
                       if now else ""), unsafe_allow_html=True)
        if s["shared_with"] > 1:
            muted(f"Decided together with {sy.plural(s['shared_with'] - 1, 'other job')} in one model request "
                  f"(batch {b['number']}); this is this job's part of it.")

        st.markdown("**What the Scout was given about this job**")
        if p:
            req, pref = p.get("required") or [], p.get("preferred") or []
            st.markdown(E(f"The posting's location ({p.get('location') or 'not stated'}), its "
                          f"{sy.plural(len(req), 'required line')} and {sy.plural(len(pref), 'preferred line')}, "
                          "and your profile (summarized for the whole search)."))
            if req or pref:
                if st.toggle("Show the posting lines it was given", key=f"pl-{where}-{ctx['run']['run_id']}-{pid}"):
                    st.markdown("\n".join([f"- Required: {E(x)}" for x in req] + [f"- Preferred: {E(x)}" for x in pref]))
            if p.get("why_ranked"):
                st.markdown('<span class="badge rule">Automatic</span> Why software put it in this batch: '
                            + E("; ".join(str(x) for x in p["why_ranked"])), unsafe_allow_html=True)
            if p.get("conditions_found"):
                st.markdown('<span class="badge rule">Automatic</span> Conditions software found in its required '
                            "lines: " + E("; ".join(str(x).split(": ", 1)[-1] for x in p["conditions_found"])),
                            unsafe_allow_html=True)
            if p.get("already_answered"):
                muted("Already covered by your saved answers: " + "; ".join(str(x).split(":")[0]
                                                                           for x in p["already_answered"]) + ".")
        elif b["fetch_call"] is None:
            st.markdown("The job's saved posting and its saved assessment (a recheck).")
        else:
            st.markdown(E(sy.NOT_RECORDED_TEXT))

        st.markdown("**What the Scout decided**")
        if not job["attempts"]:
            st.markdown(E(fin["text"]))
        else:
            st.markdown(chip(s["decision"] or "–", "pick")
                        + (f" Fit estimate: {chip(s['fit'], 'info')}" if s["fit"] else ""), unsafe_allow_html=True)
            if s["fit_note"]:
                muted(s["fit_note"])
            st.markdown("Its reason for this job: " + (f"“{E(sy.humanize(s['reason']))}”" if s["reason"]
                                                       else E(sy.NOT_RECORDED_TEXT)))
            ev = [titles.get(x.split(":")[-1]) or "a record of your profile" for x in s["evidence_ids"]]
            st.markdown("**Your experience it cited**  \n" + ("\n".join(f"- {E(x)}" for x in dict.fromkeys(ev))
                                                             if ev else E(sy.NOT_RECORDED_TEXT)))
            if s["gaps"]:
                st.markdown("**Apparent gaps it noted**  \n" + "\n".join(f"- {E(sy.humanize(x))}" for x in s["gaps"]))
            if s["to_confirm"]:
                st.markdown("**To confirm**  \n" + "\n".join(f"- {E(sy.humanize(x))}" for x in s["to_confirm"]))
            if s["other_blockers"]:
                st.markdown("**Other blockers it named**  \n" + "\n".join(f"- {E(sy.humanize(x))}"
                                                                         for x in s["other_blockers"]))
            if s["model_question"]:
                st.markdown(f"**The Scout asked:** “{E(s['model_question'])}”"
                            + (f"  \nWhy it matters: {E(sy.humanize(s['model_condition']))}" if s["model_condition"] else ""))
            elif s["questions"]:
                st.markdown('<span class="badge rule">Automatic</span> Question asked by software because the '
                            "posting's required lines state a condition your profile and saved answers don't settle: "
                            + " ".join(f"“{E(q)}”" for q in s["questions"]), unsafe_allow_html=True)
            if s["covered_by_answers"]:
                muted("Conditions settled by your saved answers: " + ", ".join(s["covered_by_answers"]) + ".")

        st.markdown("**What happened**")
        lines = []
        for r_ in s["earlier_refusals"]:
            lines.append(f"An automatic check refused an earlier version of this decision: {r_['text']}"
                         + (" It was corrected in a later request." if fin["state"] not in ("refused",) else ""))
        lines.append(f"In this run: {fin['text']}")
        for m in (cur or {}).get("memory") or []:
            if m.get("status") == "answered":
                lines.append(f"You answered “{m.get('question')}”: “{m.get('answer')}”.")
            elif m.get("status") == "skipped":
                lines.append(f"You skipped “{m.get('question')}”.")
            elif m.get("status") == "pending":
                lines.append(f"Waiting for your answer to “{m.get('question')}”.")
        for c in (cur or {}).get("corrections") or []:
            lines.append(f"{sy.day(c.get('created_at'))}: {sy.humanize(c.get('note'))}"
                         + (f" ({c['source']})" if c.get("source") else ""))
        for r, hit in later_decisions(pid, ctx["run"]["run_id"]):
            lines.append(f"{sy.when(r.get('started_at'))}, {sy.RUN_KIND.get(r['kind'], r['kind']).lower()}: "
                         f"{sy.DISPOSITION.get(hit.get('disposition'), hit.get('disposition'))}"
                         + (f" — “{sy.humanize(hit.get('fit_reason') or hit.get('reason'))}”"
                            if hit.get("fit_reason") or hit.get("reason") else ""))
        if (cur or {}).get("prepared"):
            lines.append("An application was prepared for this job.")
        if now:
            lines.append(f"Status now: {sy.DISPOSITION.get(now, now)}.")
        st.markdown("\n".join(f"- {E(x)}" for x in lines))
        with tech():
            st.markdown(f"Posting `{pid}` · batch {b['number']} · "
                        + ", ".join(f"decision request #{a['call_seq']} → result #{a['result_seq']}"
                                    for a in job["attempts"]) if job["attempts"] else f"Posting `{pid}`")
            if s["evidence_ids"]:
                st.markdown("Record IDs: " + ", ".join(f"`{x}`" for x in s["evidence_ids"]))
            st.json({"given (this job's part of the retrieval result)": p or None,
                     "decided (this job's part of the shared arguments)": [a["decision"] for a in job["attempts"]],
                     "result (this job's part of the shared result)": [a["outcome"] for a in job["attempts"]]},
                    expanded=False)


def decision_history(posting_id: str, shown_run: str) -> None:
    """Every recorded Scout decision about one job across this profile's runs, oldest first, so a recheck that changed
    the outcome shows the earlier decision too (saved results only; no model call)."""
    hist = []
    for r in sorted(profile_runs(), key=lambda r: r.get("started_at") or ""):
        if r["kind"] == "preparation":
            continue
        _r, d = W.run(r["run_id"])
        f = (d / "results.json") if d is not None else None
        if f is None or not f.exists():
            continue
        hit = next((x for x in json.loads(f.read_text(encoding="utf-8")).get("results") or []
                    if x.get("posting_id") == posting_id), None)
        if hit:
            hist.append((r, hit))
    cur = next((x for x in W.rows(ss.profile_id)["rows"] if x["posting_id"] == posting_id), None)
    # one run is enough when a later correction changed the job (e.g. an answer applied without a model call)
    if not hist or (len(hist) < 2 and not (cur or {}).get("corrections")):
        return
    lines = []
    for i, (r, hit) in enumerate(hist):
        tag = " (shown below)" if r["run_id"] == shown_run else ""
        now = " — the latest decision" if i == len(hist) - 1 else ""
        lines.append(f"- {sy.when(r.get('started_at'))}, {sy.RUN_KIND.get(r['kind'], r['kind']).lower()}: "
                     f"{sy.DISPOSITION.get(hit.get('disposition'), hit.get('disposition'))}{now}{tag}")
    if cur is not None:  # what the job shows now, including later recorded corrections and your own actions
        label, _k = job_status(cur)
        corr = len(cur.get("corrections") or [])
        last = (cur.get("corrections") or [{}])[-1].get("source") or ""
        lines.append(f"- Now: {label}" + (f" (after {sy.plural(corr, 'recorded correction')}" + (f"; latest: {last}" if last else "") + ")"
                                          if corr else ""))
    with st.container(border=True, key=f"dechist-{posting_id}"):
        st.markdown("**Decisions about this job over time**  \n" + "\n".join(E(x) for x in lines))
        muted("Earlier decisions stay as history; choose that run above to see it.")


DECISION_LABEL = {"include": "Include", "condense": "Shorten", "omit": "Leave out"}
APPROACH = {"agentic": "AI Apply application", "baseline": "Rule-based version", "tie": "Tie",
            "neither_acceptable": "Neither is acceptable"}
DOC_LABEL = {"resume": "Résumé", "cover_letter": "Cover letter"}


def selected_documents(prep: dict) -> tuple[dict[str, dict], dict[str, str], bool]:
    """The exact document versions this view describes: the released package, else the latest saved drafts.
    Returns (doc -> content, doc -> version, released). Reads saved files only."""
    run_dir = Path(W.run(prep["run_id"])[1])
    pkg = W.package_for_run(ss.profile_id, prep["run_id"])
    contents, versions = {}, {}
    if pkg:
        pdir = Path(pkg["package_path"])
        m = json.loads(W.document(ss.profile_id, pdir / "manifest.json").read_text(encoding="utf-8"))
        for doc in ("resume", "cover_letter"):
            f = pdir / f"{doc}.json"
            if f.exists():
                c = json.loads(W.document(ss.profile_id, f).read_text(encoding="utf-8"))
                contents[doc], versions[doc] = c.get("content", c), m["documents"][doc]["version"]
        return contents, versions, True
    for doc in ("resume", "cover_letter"):
        files = sorted((run_dir / "preparer-1" / "drafts").glob(f"{doc}-v*.json"),
                       key=lambda f: int(f.stem.rsplit("-v", 1)[1]))
        if files:
            c = json.loads(W.document(ss.profile_id, files[-1]).read_text(encoding="utf-8"))
            contents[doc], versions[doc] = c.get("content", c), files[-1].stem
    return contents, versions, False


def answer_snapshot(prep: dict) -> dict[str, dict]:
    """ref -> saved-answer item of the run's own fixed snapshot (never today's answers)."""
    f = Path(W.run(prep["run_id"])[1]) / "preparer-1" / "additional_evidence.json"
    if not f.exists():
        return {}
    snap = json.loads(W.document(ss.profile_id, f).read_text(encoding="utf-8"))
    return {i["ref"]: i for i in snap.get("items") or []}


def _where(docs: set[str]) -> str:
    return "Résumé and cover letter" if len(docs) > 1 else DOC_LABEL[next(iter(docs))]


def plan_vs_documents(latest: dict, uses: dict, prof) -> None:
    """INC-021: the plan's intended use next to what each document actually cites, per profile record; omissions with
    whose decision they were. A citation shows the record is used; the passages below show what is actually said."""
    def rec_of(ref: str) -> str:
        return ref.split(":")[-1].split(".")[0]
    in_doc = {"resume": set(), "cover_letter": set()}
    for ref, u in uses.items():
        for doc in u["docs"]:
            in_doc[doc].add(rec_of(ref))
    planned: dict[str, dict] = {}
    for x in latest["items"]:
        if x["evidence_ref"].startswith("ae:"):
            continue
        r = rec_of(x["evidence_ref"])
        e = planned.setdefault(r, {"use": set(), "decisions": set(), "reasons": [], "software": False,
                                   "use_known": False})
        e["decisions"].add(x["decision"])
        if "use_in" in x:
            e["use_known"] = True
            e["use"] |= set(x.get("use_in") or [])
        if x.get("decided_by") == "software" or x.get("reason") == UNDECIDED_LINE_REASON:
            e["software"] = True
        elif x["decision"] == "omit" and x.get("reason"):
            e["reasons"].append(x["reason"])
    titles = {r.evidence_id: r.title for r in prof.records}
    rows = []
    for r in prof.records:
        if r.section == "other":
            continue
        k = r.evidence_id
        e = planned.get(k)
        chosen = e and (e["decisions"] & {"include", "condense"})
        plan_cell = ("Not considered" if e is None else
                     ("For " + " and ".join({"resume": "résumé", "cover_letter": "cover letter"}[u] for u in sorted(e["use"]))
                      if e["use"] else "Selected (document not stated)") if chosen else
                     "Left out" + (" (software default)" if e["software"] and not e["reasons"] else ""))
        why = "; ".join(e["reasons"])[:160] if e and not chosen else ""
        res, let = k in in_doc["resume"], k in in_doc["cover_letter"]
        gap = chosen and "resume" in e["use"] and not res
        rows.append([E(titles[k][:70]), E(plan_cell) + (f'<br><span class="muted">{E(why)}</span>' if why else ""),
                     chip("Yes", "ok") if res else (chip("No: planned", "warn") if gap else "No"),
                     chip("Yes", "ok") if let else "No"])
    st.markdown("**Plan and documents, record by record**")
    st.markdown(table(["Profile record", "Plan", "In the résumé", "In the cover letter"], rows),
                unsafe_allow_html=True)
    muted("“In” means the document cites that record; the passages below show exactly what it says. A record can be "
          "relevant to one document and not the other. “Not considered” means the plan never mentioned it.")


def evidence_selection_section(prep: dict) -> None:
    """What the selected document versions actually refer to, grouped by entry, with the Preparer's own recorded
    reason where it recorded one for that exact item. Nothing is reconstructed or inferred."""
    contents, versions, released = selected_documents(prep)
    sec("Included in your documents" if released else "Included in the latest drafts")
    if not contents:
        muted("No document was saved in this run.")
        return
    data = W.comparison(ss.profile_id, prep["run_id"])
    plans = data.get("evidence_plans") or []
    plan = {x["evidence_ref"]: x for x in (plans[-1]["items"] if plans else [])}
    cand = W.candidate(ss.profile_id, prep.get("profile_version"))
    prof = cand.profile
    answers = answer_snapshot(prep)
    uses: dict[str, dict] = {}
    for doc, content in contents.items():
        for it in sy.flatten(content).values():
            for ref in it["refs"]:
                u = uses.setdefault(ref, {"docs": set(), "text": []})
                u["docs"].add(doc)
                u["text"].append((doc, it["text"]))
    muted(("These are the parts of your experience that the saved " if released else
           "These are the parts of your experience that the latest unreleased ")
          + f"{sy.pair(versions.get('resume'), versions.get('cover_letter')).lower()} refer to"
          + (". Whether each claim is fully supported is checked by the Judge's review, not by this list."))
    if not plans:
        muted("The Preparer's reasons weren't recorded for this run; it began recording them on Nov 28, 2026.")
    else:
        plan_vs_documents(plans[-1], uses, prof)
    groups: dict[str, list[str]] = {}
    for ref in uses:
        key = "answers" if ref.startswith("ae:") else ref.split(":")[-1].split(".")[0]
        groups.setdefault(key, []).append(ref)
    order = [r.evidence_id for r in prof.records]
    for key in sorted((k for k in groups if k != "answers"), key=lambda k: order.index(k) if k in order else 999):
        rec = prof.records[order.index(key)] if key in order else None
        lines = dict(prof.items(key)) if rec else {}
        with st.container(border=True):
            st.markdown(f"**{E(rec.title if rec else key)}**  " + chip("Candidate profile", "info"), unsafe_allow_html=True)
            whole = next((r for r in groups[key] if r.split(":")[-1] == key), None)
            entry = next((plan[r] for r in plan if r.split(":")[-1] == key), None)
            if entry and entry.get("decision") in ("include", "condense"):
                muted(f"Why this entry: {entry['reason']}")
            for ref in sorted((r for r in groups[key] if r != whole), key=lambda r: int(r.rsplit(".", 1)[1])
                              if r.rsplit(".", 1)[-1].isdigit() else 0):
                iid = ref.split(":")[-1]
                why = (plan.get(ref) or {}).get("reason") if (plan.get(ref) or {}).get("decision") in ("include", "condense") else None
                st.markdown(f"- {E(lines.get(iid, iid))}  \n"
                            f'<span class="muted">In: {E(_where(uses[ref]["docs"]))}'
                            + (f" · Why: {E(why)}" if why else "") + "</span>", unsafe_allow_html=True)
            if whole:
                muted(("Both documents use" if len(uses[whole]["docs"]) > 1 else
                       f"The {DOC_LABEL[next(iter(uses[whole]['docs']))].lower()} uses")
                      + " this entry as a whole, in these passages:")
                for doc, text in uses[whole]["text"][:4]:
                    st.markdown(f'<div class="quote">{E(text)}<br><span class="muted">{E(DOC_LABEL[doc])}</span></div>',
                                unsafe_allow_html=True)
    for ref in groups.get("answers", []):
        item = answers.get(ref)
        with st.container(border=True):  # the question always stays with the answer: a bare "yes" means nothing alone
            st.markdown(chip("Saved answer", "info") + f" **Question:** {E((item or {}).get('question') or 'not in this run’s snapshot')}"
                        f"  \n**Your answer:** {E((item or {}).get('answer') or '')}", unsafe_allow_html=True)
            why = (plan.get(ref) or {}).get("reason")
            muted(f"In: {_where(uses[ref]['docs'])}" + (f" · Why: {why}" if why else ""))
            with st.expander("Details of this answer"):
                if item:
                    st.markdown((f"**Limit you gave:** {E(item['restriction'])}  \n" if item.get("restriction") else
                                 "No limit was given.  \n") + f"Version {E(item.get('version'))}, as saved when this run "
                                "started; later edits in Memory don't change it.", unsafe_allow_html=True)
                else:
                    muted("This answer isn't in the run's saved snapshot.")
    with tech():
        if plans:
            latest = plans[-1]
            st.markdown(f"Selection plan {latest['version']} (latest of {len(plans)}); documents "
                        f"{', '.join(f'`{v}`' for v in versions.values())}.")
            software = lambda x: x.get("decided_by") == "software" or x.get("reason") == UNDECIDED_LINE_REASON  # noqa: E731
            rows = [[E(x["evidence_ref"].split(":")[-1] if not x["evidence_ref"].startswith("ae:") else x["evidence_ref"]),
                     DECISION_LABEL.get(x["decision"], x["decision"]) + (" (software default)" if software(x) else ""),
                     str(x.get("priority", "")) if not software(x) else "",
                     ('<span class="muted">No decision from the Preparer; the software recorded it as left out.</span>'
                      if software(x) else E(x.get("reason") or ""))]
                    for x in latest["items"]]
            st.markdown(table(["Item", "Decision", "Priority", "Reason"], rows), unsafe_allow_html=True)
            for pl in plans[1:]:
                st.markdown(f"**{pl['version']}**" + (f": {E(pl['change_note'])}" if pl.get("change_note") else ""),
                            unsafe_allow_html=True)
                for ch in [c for c in pl.get("changes") or [] if c.get("reason") != UNDECIDED_LINE_REASON]:
                    st.markdown(f"- `{E(ch['evidence_ref'].split(':')[-1])}`: {DECISION_LABEL.get(ch['from'], 'not listed')} → "
                                f"{DECISION_LABEL.get(ch['to'], 'not listed')}" + (f" — {E(ch['reason'])}" if ch.get("reason") else ""),
                                unsafe_allow_html=True)
        else:
            st.markdown("No selection plan was recorded for this run.")
        st.markdown("References in the documents: " + ", ".join(f"`{E(r.split(':')[-1] if not r.startswith('ae:') else r)}`"
                                                                 for r in sorted(uses)), unsafe_allow_html=True)


def review_link(prep: dict, story: dict) -> None:
    """Preparer: one line about the Judge's reviews and the comparison, and a link to the Judge page, which shows them
    in full (2026-12-02: the review summary, final checks and comparison were shown on both pages)."""
    sec("Review and comparison")
    reviews = story["reviews"]
    if reviews:
        last = reviews[-1]
        rvd = last.get("reviewed") or {}
        line = (f"The Judge reviewed the documents {sy.plural(len(reviews), 'time')}. Last review "
                f"({sy.pair(rvd.get('resume_version'), rvd.get('cover_letter_version'))}): "
                f"**{sy.REVIEW.get(last.get('status'), last.get('status'))}**.")
    else:
        line = "The Judge didn't review anything in this run."
    try:
        c = (W.comparison(ss.profile_id, prep["run_id"]) or {}).get("comparison") or {}
    except PermissionError:
        c = {}
    cmp_line = {"completed": "The comparison with the rule-based version completed.",
                "invalid": "The comparison with the rule-based version didn't complete.",
                "failed": "The comparison with the rule-based version didn't complete."}.get(
        c.get("status"), "No comparison with the rule-based version is recorded." if not c else
        "The comparison with the rule-based version wasn't run.")
    st.markdown(E(line) + " " + E(cmp_line), unsafe_allow_html=True)
    st.button("View review and comparison", key=f"to-judge-{prep['run_id']}", icon=":material/fact_check:",
              on_click=lambda r=prep["run_id"]: go("Judge", view_run=r),
              help="The Judge page for this same application: each review, what changed, the final checks, and the "
                   "comparison with the rule-based version.")


def _latest_drafts(prep: dict) -> list[tuple[str, Path, int | None]]:
    """(label, pdf, pages) of the latest rendered résumé and letter of a run that saved no application."""
    try:
        run_dir = Path(W.run(prep["run_id"])[1])
    except Exception:
        return []
    out = []
    for doc, label in (("resume", "résumé"), ("cover_letter", "cover letter")):
        pdfs = sorted((run_dir / "preparer-1" / "renders").glob(f"{doc}-v*.pdf"),
                      key=lambda f: int(f.stem.rsplit("-v", 1)[1]))
        if pdfs:
            out.append((f"Unreleased {label} draft (v{pdfs[-1].stem.rsplit('-v', 1)[1]})", pdfs[-1], None))
    return out


NOT_COMPARED = {
    "not_run_not_requested": "The comparison wasn't requested for this run.",
    "not_run_budget": "The comparison would have gone over this run's spending limit, so it wasn't run.",
    "not_run_missing_documents": "The application wasn't finished, so there was no pair to compare.",
}


def comparison_view(prep: dict, where: str) -> None:
    """The recorded rule-based versus AI Apply comparison of one run, the same on every page. Reads saved files only:
    browsing never runs a comparison or any model call."""
    data = W.comparison(ss.profile_id, prep["run_id"])
    b, c = data.get("baseline"), data.get("comparison")
    note = (ss.get("cmp_note") or {}).pop(prep["run_id"], None)  # the outcome of a retry, shown where it happened
    if note:
        getattr(st, note[0])(note[1])
    if b is None and c is None:
        st.info("These documents haven't been compared. No rule-based version was made for this run.")
        return
    muted("AI Apply also builds a rule-based résumé and cover letter from the same job posting and your experience, "
          "without a model, so the two approaches can be compared. The comparison never replaces your application "
          "or its review.")
    a_col, b_col = st.columns(2)
    with a_col:
        st.markdown(f"**{APPROACH['agentic']}**")
        pkg = W.package_for_run(ss.profile_id, prep["run_id"])
        if pkg:
            download_buttons(st.container(horizontal=True), Path(pkg["package_path"]), f"cmp-{where}-{prep['run_id']}")
        else:
            drafts = _latest_drafts(prep)
            muted("Your application isn't ready yet." + (" These are the latest drafts; they were never released."
                                                         if drafts else ""))
            row = st.container(horizontal=True)
            for label, pdf, _ in drafts:
                path = W.document(ss.profile_id, pdf)
                row.download_button(label, path.read_bytes(), file_name=pdf.name, mime="application/pdf",
                                    key=f"cmpd-{where}-{pdf.stem}-{prep['run_id']}", on_click="ignore",
                                    icon=":material/download:")
    with b_col:
        st.markdown(f"**{APPROACH['baseline']}**")
        if b is None:
            muted("Not made for this run.")
        else:
            row = st.container(horizontal=True)
            for doc, label in (("resume", "Résumé"), ("cover_letter", "Cover letter")):
                d = b["documents"].get(doc) or {}
                if d.get("pdf"):
                    path = W.document(ss.profile_id, Path(data["baseline_dir"]) / d["pdf"])
                    row.download_button(f"Rule-based {label.lower()} ({sy.plural(d['measured_pages'], 'page')})",
                                        path.read_bytes(), file_name=f"rule_based_{doc}.pdf", mime="application/pdf",
                                        key=f"bl-{where}-{doc}-{prep['run_id']}", on_click="ignore",
                                        icon=":material/download:")
            muted("Made by fixed rules, without a model (no model charge).")
    status = (c or {}).get("status")
    if pkg and status != "completed" and b is not None:  # the comparison alone can be run again
        if st.button("Run the comparison again", key=f"cmp-retry-{where}-{prep['run_id']}", disabled=bool(PROBLEMS),
                     icon=":material/compare_arrows:",
                     help="One model request comparing exactly the documents offered above with the rule-based "
                          "versions. Your documents and their review don't change."):
            out = W.retry_comparison(ss.profile_id, prep["run_id"])
            ss.setdefault("cmp_note", {})[prep["run_id"]] = (
                ("success", "The comparison completed (one model request). Your documents and their review are "
                            "unchanged.") if out["status"] == "completed" else
                ("warning", "The comparison didn't complete: " + (
                    comparison_problem_text((out.get("comparison") or {}).get("problems") or [])
                    if (out.get("comparison") or {}).get("problems") else sy.humanize(out.get("detail") or out["status"]))
                 + ". Your documents and their review are unchanged."))
            st.rerun()
        muted("Running it again sends one model request within this application's remaining allowance."
              if not PROBLEMS else UNAVAILABLE)
    if c is None or status in NOT_COMPARED:
        st.info("These documents haven't been compared. " + NOT_COMPARED.get(status, "No comparison was recorded."))
    elif status != "completed":
        why = {"invalid": "The comparison ran, but " + comparison_problem_text(c.get("problems") or [])
                          + ", so it wasn't used (details under Technical details).",
               "failed": "The comparison request failed (" + sy.humanize(c.get("detail") or "no detail") + ")."}.get(
            status, "The comparison didn't produce a usable result.")
        st.warning(why + " It says nothing about either version; your documents and their review are unaffected.")
    else:
        key = f"reveal-{prep['run_id']}"
        revealed = ss.get(key, False)
        compared = ((c.get("versions") or {}).get("agentic") or {})
        offered = {}
        if pkg:
            try:
                man = json.loads(W.document(ss.profile_id, Path(pkg["package_path"]) / "manifest.json").read_text(encoding="utf-8"))
                rv = (man.get("independent_judge") or {}).get("reviewed") or {}
                offered = {k: rv.get(k) for k in ("resume_version", "resume_hash", "cover_letter_version", "cover_letter_hash")}
            except (OSError, ValueError, PermissionError):
                offered = {}
        if compared and offered:
            same = (compared.get("resume_hash") == offered.get("resume_hash")
                    and compared.get("cover_letter_hash") == offered.get("cover_letter_hash"))
            label = sy.pair(compared.get("resume"), compared.get("cover_letter")).lower()
            if same:
                muted(f"This comparison evaluated exactly the AI Apply documents offered above ({label}).")
            else:
                st.warning(f"This comparison evaluated {label}, which are not the AI Apply documents offered above; "
                           "it says nothing about the current versions.")
        if not revealed:
            st.button("Show the reviewer's verdict", key=f"btn-{where}-{key}", on_click=lambda k=key: ss.update({k: True}))
            muted("Hidden until you choose to see it, so you can read both versions and form your own view first.")
        elif c.get("preferences"):
            order = c.get("order") or {}
            if order:  # the reviewer saw blinded labels; its reasons may use them
                muted("The reviewer saw the two versions as A and B: " + ", ".join(
                    f"{k} = {APPROACH.get(v, v)}" for k, v in sorted(order.items())) + ".")
            for doc in ("resume", "cover_letter"):
                comparison_document(c, doc)
        else:  # earlier rubric: one verdict for the pair, shown as recorded
            st.markdown(f"**Preference for the pair (one verdict for both documents):** "
                        f"{E(APPROACH.get(c['preferred'], c['preferred']))}", unsafe_allow_html=True)
            for r in c.get("reasons") or []:
                st.markdown(f"- {E(r)}")
            for who in ("agentic", "baseline"):
                ok = (c.get("factually_acceptable") or {}).get(who)
                st.markdown(f"{E(APPROACH[who])}: " + (chip("No factual concerns", "ok") if ok else chip("Factual concerns", "bad")),
                            unsafe_allow_html=True)
                for x in (c.get("unsupported") or {}).get(who) or []:
                    muted(f"“{x['excerpt']}” — {x['explanation']}")
        if data.get("attempts"):
            muted(f"Completed on attempt {len(data['attempts']) + 1}. The earlier "
                  + ("attempt" if len(data["attempts"]) == 1 else "attempts")
                  + " couldn't be used and " + ("is" if len(data["attempts"]) == 1 else "are")
                  + " kept under Technical details.")
        cost = c.get("cost") or {}
        if revealed:
            muted("A preference isn't a factual approval: only the Judge's review and your own reading decide whether "
                  "a document can be used." + (f" This comparison cost ${cost['usd']:.4f}." if cost.get("usd") is not None else ""))
    with tech():
        if c is not None:
            st.markdown(f"Comparison status `{status}`" + (f" · rubric `{c['rubric_version']}`" if c.get("rubric_version") else "")
                        + (f" · output `{c['output_format']}`" if c.get("output_format") else "")
                        + (f" · blind order {json.dumps(c['order'])} (seed {c.get('seed')})" if c.get("order") else "")
                        + (f" · {c['duration_s']} s" if c.get("duration_s") is not None else "")
                        + (f" · {c.get('mode')}" if c.get("mode") else ""))
            if c.get("problems") or c.get("detail"):
                st.markdown("Recorded detail: " + E("; ".join(c.get("problems") or [c.get("detail") or ""]))[:600])
            if c.get("limit_detail"):
                st.markdown(f"Spending detail: {E(c['limit_detail'])}")
            for n, a in enumerate((data.get("attempts") or []) + [c], 1):
                if not data.get("attempts"):
                    break
                v = (a.get("versions") or {}).get("agentic") or {}
                st.markdown(f"Attempt {n}: `{a.get('status')}` · A = {APPROACH.get((a.get('order') or {}).get('A'), '?')}, "
                            f"B = {APPROACH.get((a.get('order') or {}).get('B'), '?')} · compared "
                            f"`{v.get('resume')}` (`{v.get('resume_hash')}`) + `{v.get('cover_letter')}` "
                            f"(`{v.get('cover_letter_hash')}`)"
                            + (f" · problems: {E('; '.join(a.get('problems') or []))[:500]}" if a.get("problems") else ""))
        if b is not None:
            st.markdown(f"Rule-based version: rules `{b['baseline_version']}`"
                        + (" (reused for identical inputs)" if b.get("reused") else "") + "; 0 model calls.")
        if data.get("selection"):
            titles = record_titles(W.candidate(ss.profile_id, prep.get("profile_version")).profile)
            rows = [[E(titles.get(x["ref"].split(":")[-1], "your saved answer")), DECISION_LABEL.get(x["decision"], x["decision"]),
                     str(x["score"]), E(x["rule"])] for x in data["selection"]["ranking"][:14]]
            st.markdown(table(["Entry", "Decision", "Match score", "Rule"], rows,
                              caption="How the rule-based version chose (highest scores first)"), unsafe_allow_html=True)
            for f in data["selection"].get("fitting") or []:
                muted(f"Removed to fit the page limit: {E(f.get('removed_line') or f.get('removed_entry') or f.get('removed_paragraph') or '')}")


def comparison_problem_text(problems: list[str]) -> str:
    """Why a comparison answer couldn't be used, in plain words (the recorded problems stay under Technical details)."""
    t = " ".join(problems)
    if problems and all("does not occur" in x or "is labelled side" in x for x in problems):
        return "its example quotations didn't match the documents word for word"
    if problems and all("examples must list" in x for x in problems):
        return "it gave no examples from the documents"
    if "incomplete output" in t:
        return "its answer was cut off before it was complete"
    return "its answer broke the comparison's format rules"


def comparison_document(c: dict, doc: str) -> None:
    pref = c["preferences"].get(doc)
    with st.container(border=True):
        st.markdown(f"**{DOC_LABEL[doc]}:** {E(APPROACH.get(pref, pref))}", unsafe_allow_html=True)
        for r in (c.get("reasons") or {}).get(doc) or []:
            st.markdown(f"- {E(r)}")
        for x in (c.get("examples") or {}).get(doc) or []:
            st.markdown(f'<div class="quote">“{E(x["excerpt"])}”<br><span class="muted">'
                        f'{E(APPROACH.get(x["approach"], x["approach"]))} · {E(x["point"])}</span></div>',
                        unsafe_allow_html=True)
        fa = (c.get("factually_acceptable") or {}).get(doc) or {}
        st.markdown(" ".join(f"{E(APPROACH[w])}: " + (chip("No factual concerns", "ok") if fa.get(w) else chip("Factual concerns", "bad"))
                             for w in ("agentic", "baseline")), unsafe_allow_html=True)
        for w in ("agentic", "baseline"):
            for x in ((c.get("unsupported") or {}).get(doc) or {}).get(w) or []:
                muted(f"{APPROACH[w]}: “{x['excerpt']}” — {x['explanation']}")


def discovery_comparison_section(run_id: str) -> None:
    d = W.discovery_comparison(ss.profile_id, run_id)
    with tech("Technical details: keyword ranking for comparison (no model)"):
        if d is None:
            muted("Not generated for this run.")
            return
        muted(d["label"] + " " + d["note"])
        ll = d.get("listing_level")
        st.markdown("**Listing-level ranking** (the same starting pool; title and location only)")
        if ll:
            muted(ll["scope"] + f" Of the rule ranking's top 20, the Scout read {ll['rule_top_20_read_by_scout']}.")
            rows = [[str(x["rank"]), E(f"{x['title']} · {x['employer']}"), ", ".join(x["title_terms"][:5]) or "—"]
                    for x in ll["top"][:15]]
            st.markdown(table(["Rule rank", "Listing", "Title terms matching the profile"], rows), unsafe_allow_html=True)
            rows = [[E(x["posting_id"].split(":")[-1]), str(x["listing_rank"] or "—"),
                     E(sy.DISPOSITION.get(x["scout_disposition"], x["scout_disposition"]))] for x in ll["scout_read"]]
            st.markdown(table(["Posting the Scout read", "Its rule rank", "Scout's decision"], rows), unsafe_allow_html=True)
        else:
            muted(d.get("listing_level_note") or "Not available for this run.")
        sub = d.get("read_subset") or ({"scope": "Postings the Scout read.", "ranking": d["ranking"]} if d.get("ranking") else None)
        if sub:
            st.markdown("**Full-text keyword check** (only the postings the Scout chose to read)")
            muted(sub["scope"])
            rows = [[str(x["rank"]), E(f"{x['title']} · {x['employer']}"), x["rule_match"],
                     f"{int(x['required_term_coverage'] * 100)}%",
                     E(sy.DISPOSITION.get(x["scout_disposition"], x["scout_disposition"]))] for x in sub["ranking"][:25]]
            st.markdown(table(["Rule rank", "Posting", "Keyword match", "Required terms found", "Scout's decision"], rows),
                        unsafe_allow_html=True)


def scout_job(ctx: dict, res_row: dict, cur: dict | None) -> int | None:
    ev = ctx["events"]
    pid = res_row["posting_id"]
    job = sy.job_decision(ev, pid)
    titles = record_titles(W.candidate(ss.profile_id, ctx["run"].get("profile_version")).profile)
    brief = snap = None
    if res_row.get("brief_file") and (ctx["dir"] / res_row["brief_file"]).exists():
        saved = json.loads((ctx["dir"] / res_row["brief_file"]).read_text(encoding="utf-8"))
        brief, snap = saved.get("brief"), saved.get("posting_snapshot")
    if snap is None:
        root = ctx["run"].get("search_run_id") or ctx["run"]["run_id"]
        snap = W.posting(ss.profile_id, root, pid)
    text = (snap or {}).get("text")
    original = (brief or {}).get("requirements") or (job or {}).get("record", {}).get("requirements") or []
    with st.container(border=True):
        st.markdown(f"#### {E(res_row.get('title') or '')} · {E(res_row.get('employer') or '')}")
        disp = (cur or {}).get("current_disposition") or res_row.get("disposition")
        row = st.container(horizontal=True, vertical_alignment="center")
        row.markdown("Current status: " + chip(sy.DISPOSITION.get(disp, disp), "ok" if disp == "recommended" else "warn")
                     + (chip("Application prepared", "ok") if (cur or {}).get("prepared") else ""),
                     unsafe_allow_html=True)
        if res_row.get("posting_url"):
            row.link_button("Open posting", res_row["posting_url"], icon=":material/open_in_new:")
        chk = availability_for(pid)
        muted((sy.availability_text(chk) + " This automatic check runs when an application is saved.") if chk else
              "Whether the job is still open is checked automatically when an application is saved.")
        current = (cur or {}).get("effective_requirements") or []
        corrections = (cur or {}).get("corrections") or []
        if current:
            orig = {q["requirement"]: q for q in original}
            body, notes = requirements_html(current, titles, text, orig if corrections else None, state=cur)
            st.markdown("**Whether you qualify now**" + (f" (after {sy.plural(len(corrections), 'correction')})"
                                                       if corrections else ""))
            if notes:
                st.warning("How a requirement was classified: " + " ".join(notes))
            st.markdown(body, unsafe_allow_html=True)
            if (cur or {}).get("unresolved_mandatory"):
                st.markdown("Still open: " + "; ".join(E(sy.humanize(x)) for x in cur["unresolved_mandatory"]))
        st.markdown("**The Scout's original decision**" + f" ({sy.day(ctx['run'].get('started_at'))})")
        if (cur or {}).get("prepared") or disp != res_row.get("disposition"):
            muted("Recorded at the time of this search. Later answers, corrections or a prepared application can change "
                  "the job's status; the current status is the one above.")
        if job:
            st.markdown(f"The Scout {job['verb']} this job" + (" after reading the full posting." if job["read"] else ".")
                        + (f"  \nIts reason: “{E(sy.humanize(job['reason']))}”" if job["reason"] else ""),
                        unsafe_allow_html=True)
            basis = sy.scout_basis(job, original)
            if basis:
                muted(basis)
        else:
            st.markdown("The Scout's decision for this job isn't recorded in this run.")
        if res_row.get("material_gap"):
            muted(f"Gap noted then: {res_row['material_gap']}")
        if original:
            with st.expander(f"The Scout's original requirement notes ({len(original)})"):
                body, _n = requirements_html(original, titles, text)
                st.markdown(body, unsafe_allow_html=True)
        if corrections:
            with st.expander(f"Corrections to this assessment ({len(corrections)})"):
                for c in corrections:
                    st.markdown(f"- {sy.day(c['created_at'])} · {sy.humanize(c['note'])}")
    return job["event"]["seq"] if job else None


# =========================================================================================================
# Preparer and Judge
# =========================================================================================================

def prep_run_for(runs: list[dict], current: dict) -> dict | None:
    if current["kind"] == "preparation":
        return current
    root = current.get("search_run_id") or current["run_id"]
    return next((r for r in runs if r["kind"] == "preparation" and r.get("search_run_id") == root), None)


def outcome_statement(prep: dict, story: dict) -> tuple[str, str]:
    st_ = prep.get("status")
    ret = story.get("returned")
    fins = [f for f in W.finalizations(ss.profile_id, prep["run_id"]) if f.get("status") == "finalized"]
    if fins and W.package_for_run(ss.profile_id, prep["run_id"]):
        return "Reviewed documents saved", (
            "The Judge passed these exact documents. This attempt first ended without saving them: the posting "
            "availability check couldn't confirm the posting, which stopped the save under an earlier rule. They were "
            f"saved {sy.when(fins[-1]['at'])} after checks that the files are exactly the reviewed versions. No model "
            "call and no spending. Nothing has been submitted.")
    if st_ in ("held", "returned_to_scout") and W.finalizable(ss.profile_id, prep["run_id"]):
        return "Reviewed, not saved yet", (
            "The Judge passed your documents, but saving was stopped because the posting's availability couldn't be "
            "confirmed (an earlier rule; it is now a warning, not a stop). The documents are intact.")
    if st_ == "interrupted":
        intr = None
        try:
            f = Path(W.run(prep["run_id"])[1]) / "interruption.json"
            intr = json.loads(W.document(ss.profile_id, f).read_text(encoding="utf-8")) if f.exists() else None
        except (OSError, ValueError, PermissionError, TypeError):
            intr = None
        if intr:
            return "Interrupted", (f"This attempt stopped before finishing after {sy.plural(intr['requests'], 'model request')}"
                                   f" ({money(intr['known_usd'])}). "
                                   + (f"It kept {sy.plural(len(intr['drafts']), 'draft')}." if intr["drafts"] else
                                      "It saved no drafts, so there is nothing to show from it.")
                                   + " Nothing was released as an application; it was recovered so the job can be "
                                     "prepared again.")
        return "Interrupted", ("This attempt stopped before finishing. Any drafts it saved are shown below; nothing was "
                               "released as an application.")
    if st_ == "queued":
        return "Ready for your review", "Passed automated review; awaiting your approval. The Judge cleared these " \
                                        "exact documents and they were released as your application. Nothing has " \
                                        "been submitted."
    if st_ == "returned_to_scout":
        why = sy.humanize((ret or {}).get("return", {}).get("reason")) if ret else sy.humanize(prep.get("detail"))
        return "Needs another look", f"The Preparer sent the job back without making an application: {why}"
    if st_ == "needs_attention":
        return "Your application isn't ready yet", "After the last allowed review some claims still weren't " \
                                                   "supported by your experience, or the review couldn't be used."
    if st_ == "held":
        return "Held when saving", f"Your application isn't ready yet: {sy.humanize(prep.get('detail'))}"
    if st_ == "technical_failure":
        return "Stopped by a technical problem", "Your application isn't ready yet. This isn't a problem with your " \
                                                 "experience."
    return "Your application isn't ready yet", sy.plain_stop(prep.get("detail"), prep.get("stop_reason"))


def revision_block(v: dict, titles: dict[str, str], key: str, review_summary: str | None = None) -> None:
    """One Judge finding and the Preparer's change to it: the shared display on the Preparer and Judge pages."""
    f = v["finding"]
    rc = v.get("recheck")
    where = (v.get("original") or {}).get("where")
    st.markdown(chip("Needs revision", "bad") + chip(sy.ISSUES.get(f.get("issue_type"), "Concern"))
                + f'<span class="muted">{E(sy.doc_version(f.get("version")))} → {E(sy.doc_version(v["revised_version"]))}'
                + (f" · {E(where)}" if where else "") + "</span>", unsafe_allow_html=True)
    if v.get("original") and v.get("revised"):
        a, rem, add, z = sy.word_diff(v["original"]["text"], v["revised"]["text"])
        st.markdown(f'<div class="quote diff">{E(a)} <del>{E(rem)}</del> <ins>{E(add)}</ins> {E(z)}</div>',
                    unsafe_allow_html=True)
    elif v.get("removed"):
        st.markdown(f'<div class="quote diff"><del>{E(v["original"]["text"])}</del></div>', unsafe_allow_html=True)
        muted("The Preparer removed the sentence in the revision.")
    else:
        muted("The exact sentences couldn't be matched in the saved drafts.")
    st.markdown(f"**The Judge's concern:** {E(sy.humanize(f.get('explanation')))}", unsafe_allow_html=True)
    st.markdown("**Recheck:** " + (chip(sy.REVIEW.get(rc.get("status")), "ok" if rc.get("status") == "clear" else "warn")
                                   + E(sy.pair(rc["reviewed"]["resume_version"], rc["reviewed"]["cover_letter_version"]))
                                   if rc else "no later review is recorded."), unsafe_allow_html=True)
    with st.expander("Your experience and the full review"):
        ev_line = (f"From your profile: {evidence_line(f, titles)}" if evidence_line(f, titles)
                   else "The Judge found nothing in your profile that shows this wording.")
        st.markdown(ev_line)
        if v.get("original"):
            st.markdown(f"The original sentence was based on: {evidence_words(v['original']['refs'], titles) or 'nothing named'}.")
        if v.get("original") and v.get("revised"):
            st.markdown(f"**Original sentence:** {v['original']['text']}  \n**Revised sentence:** {v['revised']['text']}")
        if review_summary:
            st.markdown(f"**The Judge's summary of that review:** {sy.humanize(review_summary)}")


def page_preparer() -> None:
    page_title("Preparer", "Writes your résumé and cover letter for the job, checks their length, asks the Judge to "
               "check them, and revises them when needed.")
    runs = profile_runs()
    current = selected_run(runs)
    prep = prep_run_for(runs, current) if current else None
    if prep is None:
        st.info("No application has been prepared from this search yet. Open a match on the Jobs page and choose "
                "“Prepare résumé & cover letter”.")
        return
    run_bar(runs, prep, "preparer", kinds=("preparation",))
    ctx = load_run(prep)
    mode_note(ctx, "Preparer's choices and the Judge's reviews")
    ev = ctx["events"]
    drafts = sy.draft_contents(ev, ctx["load_json"])
    story = sy.preparer_story(ev, prep.get("status"), drafts)
    titles = record_titles(W.candidate(ss.profile_id, prep.get("profile_version")).profile)

    sec("Application result")
    label, statement = outcome_statement(prep, story)
    with st.container(border=True):
        st.markdown(chip(label, "ok" if prep.get("status") == "queued" or label == "Reviewed documents saved"
                         else "warn") + " " + E(statement), unsafe_allow_html=True)
        pkg = W.package_for_run(ss.profile_id, prep["run_id"])
        if not pkg and W.finalizable(ss.profile_id, prep["run_id"]):
            if st.button("Save the reviewed documents", key=f"finalize-{prep['run_id']}", type="primary",
                         icon=":material/save:", help="Checks the files are exactly the reviewed versions, then saves "
                         "them with the posting's availability. No model call, no cost."):
                out = W.finalize_reviewed(ss.profile_id, prep["run_id"])
                ss.msg = (("info", "Your reviewed documents are saved.") if out["status"] in ("finalized", "already_saved")
                          else ("warning", "Not saved: " + sy.humanize(out.get("detail"))))
                st.rerun()
        if pkg:
            later_review_notice(prep["run_id"], "prep")
            if pkg.get("current"):
                availability_block(pkg["identity"], f"prep-{prep['run_id']}")
            row = st.container(horizontal=True)
            if pkg.get("current"):
                row.button("Open application", key="prep-open-app", type="primary", icon=":material/folder_open:",
                           on_click=lambda x=pkg["identity"]: go_jobs("Prepared", open_docs=x))
            else:
                st.info("This is an earlier version of this application. A later version replaced it as the current "
                        "download" + (f" ({pkg['reason'].replace('replaced by an intentional regeneration: ', '')})"
                                      if pkg.get("reason") else "")
                        + ". Its files and its review are kept unchanged.")
            download_buttons(row, Path(pkg["package_path"]), f"prep-{prep['run_id']}")
        elif story["renders"]:
            muted("The drafts are kept for you to look at (under Draft versions below); they aren't an application.")
            if sy.spending_detail(prep.get("detail")):
                with tech("Spending details"):
                    st.markdown(E(prep.get("detail") or ""))

    evidence_selection_section(prep)

    review_link(prep, story)

    sec("Explore the decisions")
    ds = [d for d in ctx["decisions"] if d.agent == "preparer"]

    def after_feedback(d) -> bool:
        raw = (d.preceding or {}).get("raw") or {}
        if raw.get("kind") == "review":
            return raw.get("status") in ("blocked", "invalid")
        return raw.get("tool") == "request_review" and (raw.get("result") or {}).get("status") in ("blocked", "invalid")
    featured = next((d.seq for d in ds if after_feedback(d)), None)
    if featured is None:
        featured = next((d.seq for d in ds if d.result and not d.result.get("ok", True)), ds[0].seq if ds else None)
    decision_explorer(ctx, "preparer", ds, featured, "Preparer")
    drafts_section(ctx, story, prep)


def drafts_section(ctx: dict, story: dict, prep: dict) -> None:
    renders = story["renders"]
    if not renders:
        return
    with st.expander(f"Draft versions and page counts ({sy.plural(len(renders), 'draft')})"):
        st.caption("Every draft is saved as the Preparer writes it, before any review. Only the exact pair that passes "
                   "the Judge's review and the page limits is released as your application.")
        if prep.get("status") != "queued":
            st.caption("These drafts weren't released: no passed review covers them. They're kept so you can look at "
                       "them; they aren't an application.")
        final = set()
        for e in ev_queue(ctx["events"]):
            final |= {x["version"] for x in (((e.get("result") or {}).get("package") or {}).get("documents") or {}).values()}
        for e in renders:
            r = e["result"]
            row = st.container(horizontal=True, vertical_alignment="center")
            row.markdown(f"**{sy.doc_version(r['version'])}** · {sy.plural(r['measured_pages'], 'page')} · "
                         + ("within the limit" if r["within_limit"] else "over the limit")
                         + (" " + chip("in your application", "ok") if r["version"] in final else ""), unsafe_allow_html=True)
            path = next((ctx["resolve"](a) for a in e.get("artifacts") or [] if str(a).endswith(".pdf")), None)
            if path is not None:
                row.download_button(f"Draft {sy.doc_version(r['version'])} (PDF)", path.read_bytes(),
                                    file_name=f"DRAFT-{r['version']}.pdf", mime="application/pdf",
                                    key=f"draft-{ctx['run']['run_id']}-{e['seq']}", on_click="ignore", type="tertiary",
                                    icon=":material/download:")


def ev_queue(events: list[dict]) -> list[dict]:
    return [e for e in events if e.get("kind") == "observation" and e.get("tool") == "queue_for_review" and e.get("ok")]


def page_judge() -> None:
    page_title("Judge", "An independent reviewer that checks each claim in your documents against your experience. It "
               "doesn't choose actions or edit documents.")
    runs = profile_runs()
    current = selected_run(runs)
    prep = prep_run_for(runs, current) if current else None
    if prep is None:
        st.info("The Judge checks documents while an application is prepared. No application has been prepared from "
                "this search yet.")
        return
    run_bar(runs, prep, "judge", kinds=("preparation",))
    st.caption("Each review is a separate model call that sees the job posting, your experience and the exact "
               "documents. The app checks that each review follows the rules, and only a passed review lets the "
               "application be saved.")
    ctx = load_run(prep)
    mode_note(ctx, "Judge's reviews")
    ev = ctx["events"]
    drafts = sy.draft_contents(ev, ctx["load_json"])
    revs = sy.revisions(ev, drafts)
    rounds = sy.judge_rounds(ev, revs)
    story = sy.preparer_story(ev, prep.get("status"), drafts)
    sec("Reviews")
    if not rounds:
        st.info("The Judge didn't review anything in this run.")
    feedback_overview(story, ctx)
    titles = record_titles(W.candidate(ss.profile_id, prep.get("profile_version")).profile)
    for rd in rounds:
        e = rd["event"]
        kind = "ok" if rd["status"] == "clear" else "bad" if rd["status"] == "blocked" else "warn"
        with st.container(border=True):
            st.markdown(f"#### Review {rd['n']}")
            st.markdown(chip(sy.REVIEW.get(rd["status"], rd["status"]), kind) + chip(rd["pair"], "info")
                        + (chip("Correction request", "warn") if rd["correction_of"] else ""), unsafe_allow_html=True)
            st.markdown(E(rd["summary"]), unsafe_allow_html=True)
            if rd["status"] == "not_completed" and sy.spending_detail(e.get("detail")):
                with tech("Spending details"):
                    st.markdown(E(e.get("detail") or ""))
            if rd["status"] == "invalid":
                rec = rd.get("recovery") or {}
                if rec.get("text"):
                    st.markdown((chip("Recovered", "ok") + " " if rec.get("status") == "recovered" else "")
                                + E(rec["text"]), unsafe_allow_html=True)
                with tech("Technical details: what the app found wrong with the review"):
                    st.markdown("\n".join(f"- {E(x)}" for x in rd["errors"]), unsafe_allow_html=True)
                if rd["unaccepted"]:
                    with st.expander("What the review said (not used)"):
                        for f in rd["unaccepted"]:
                            st.markdown(f"- {sy.ISSUES.get(f.get('issue_type'), 'note')}: {sy.humanize(f.get('explanation'))}")
            for i, it in enumerate(rd["items"]):
                finding_chain(it, titles, f"j{rd['n']}-{i}")
            if rd["status"] == "clear" and not rd["items"]:
                muted("No claim needed changing." if rd["n"] == 1 else
                      "This review requested no further changes to these versions.")
            if rd["response"] is not None and rd["status"] != "clear":
                st.markdown(f"**What the Preparer did next:** {E(sy.action(rd['response'].get('tool')))}"
                            + (f" — “{E(sy.humanize(rd['response'].get('why')))}”" if rd['response'].get('why') else ""),
                            unsafe_allow_html=True)
                if rd["status"] == "invalid" and str(rd["response"].get("tool", "")).startswith("save_"):
                    muted("This was the Preparer's own revision. The review above was invalid and not used, so it was "
                          "not a correction requested by the Judge.")
            with tech():
                rv = e.get("reviewed") or {}
                cv = e.get("code_validation") or {}
                st.markdown(f"Review `{e.get('review_id')}` · event #{e['seq']} · résumé `{rv.get('resume_version')}` "
                            f"(`{rv.get('resume_hash')}`) · cover letter `{rv.get('cover_letter_version')}` "
                            f"(`{rv.get('cover_letter_hash')}`) · profile `{rv.get('profile_version')}` · posting text "
                            f"`{rv.get('posting_text_sha256')}` · instructions `{rv.get('judge_instructions_sha256')}`")
                st.markdown(f"Code validation: {'passed' if cv.get('ok') else 'not run' if not cv else 'failed'} — {cv.get('checked', '')}"
                            + ("; problems: " + "; ".join(cv.get("problems") or []) if cv.get("problems") else ""))
                if e.get("correction_of"):
                    st.markdown(f"Correction of `{e['correction_of']}`; input: "
                                + json.dumps(e.get("correction_input") or {}, ensure_ascii=False))
    st.caption("A passed review is the Judge's verdict on these exact versions, not a guarantee that every claim is "
               "correct. You decide whether to use a document.")
    checks = [e for e in ev if e.get("kind") == "availability_check"]
    if checks:
        sec("Final checks")
        st.markdown("  \n".join(E(sy.availability_text(e)) for e in checks)
                    + '  \n<span class="muted">An automatic check before saving, separate from the Judge\'s review.</span>',
                    unsafe_allow_html=True)
    sec("Compared with the rule-based version")
    muted("This is a preference between two versions, separate from the factual reviews above. The preferred version "
          "isn't thereby accurate or approved for use.")
    comparison_view(prep, "judge")


def feedback_overview(story: dict, ctx: dict) -> None:
    """What the Judge's feedback changed, in one paragraph (moved from the Preparer page, 2026-12-02); each review's
    own card below has the detail."""
    expl = sy.repair_explanation(story, ctx["live"])
    if expl:
        st.markdown(E(expl), unsafe_allow_html=True)
    elif story["reviews"] and all(rv.get("status") == "clear" for rv in story["reviews"]) and story["queued"] \
            and len(story.get("saves") or []) > 2:
        muted("The Judge requested no changes. The earlier draft versions in this run were the Preparer's own revisions "
              "before it asked for a review (for example after a software check refused a draft or a page count was "
              "over the limit).")
    fixes = [lp for lp in story["loops"] if lp["name"].startswith("Software check")
             and "review didn't finish" not in lp["text"].lower() and "review not completed" not in lp["text"].lower()]
    for lp in fixes:
        muted("Also in this run, an automatic check stopped a step: " + lp["text"])


def evidence_line(f: dict, titles: dict[str, str]) -> str:
    """Every record a finding cites, each with its own quote (one or several; earlier reviews cite one)."""
    items = f.get("evidence") if isinstance(f.get("evidence"), list) else (
        [{"ref": f.get("evidence_ref"), "quote": f.get("source_quote")}] if f.get("evidence_ref") else [])
    items = [x for x in items if x.get("ref")]
    if not items:
        return ""
    return "; ".join(f"{evidence_words([x['ref']], titles)}: “{x.get('quote') or ''}”" for x in items)


def finding_chain(it: dict, titles: dict[str, str], key: str) -> None:
    """Claim → Evidence → Feedback → Preparer response → Recheck, stacked (no narrow columns)."""
    f, v = it["finding"], it.get("revision")
    sev = "Needs revision" if f.get("severity") == "blocking" else "Suggestion"
    with st.container(border=True):
        if v and v.get("revised_version") and not v.get("unchanged"):
            revision_block(v, titles, key)
            return
        st.markdown(chip(sev, "bad" if sev == "Needs revision" else "info") + chip(sy.ISSUES.get(f.get("issue_type"), "Concern")),
                    unsafe_allow_html=True)
        st.markdown(f"**Claim:** “{E(f.get('excerpt') or '(whole document)')}” "
                    f'<span class="muted">{E(sy.doc_version(f.get("version")))}</span>', unsafe_allow_html=True)
        st.markdown("**Your experience:** " + (E(evidence_line(f, titles)) or "Nothing in your profile shows this."),
                    unsafe_allow_html=True)
        st.markdown(f"**Feedback:** {E(sy.humanize(f.get('explanation')))}", unsafe_allow_html=True)
        resp = ("No change to this claim is recorded." if f.get("severity") == "blocking"
                else "Not required (a suggestion).")
        st.markdown(f"**What the Preparer did:** {resp}")


# =========================================================================================================
# History & Memory
# =========================================================================================================

STATUS_FILTER = {"Any outcome": None, "Ready for your review": "queued", "Needs another look": "returned_to_scout",
                 "Claims still unsupported": "needs_attention", "Search finished": "search_finished",
                 "Stopped early": "stopped", "Technical problem": "technical_failure", "Deleted": "deleted"}


def page_history() -> None:
    page_title("History & Memory", "Every saved run, and the questions you were asked with your answers.")
    labels = ["History", "Memory"]
    key = "hist_tab"
    if key not in ss or ss.pop("hist_force", False):
        ss[key] = ss.hist_sub
    tabs = st.tabs(labels, key=key, on_change=lambda: ss.update(hist_sub=ss[key]))
    if tabs[0].open:
        with tabs[0]:
            history_tab()
    if tabs[1].open:
        with tabs[1]:
            memory_tab()


ACTIVITY = {"dismissed": "Dismissed", "restored": "Restored", "awaiting_review": "Application prepared",
            "approved": "Approved by you", "applied_confirmed": "You recorded applying"}


def history_tab() -> None:
    slot = st.container()  # always present, so a one-time message never shifts (and collapses) the panels below
    if ss.get("msg"):
        getattr(slot, ss.msg[0])(ss.msg[1])
        ss.msg = None
    delete_all_panel("history")
    acts = W.job_activity(ss.profile_id)
    if acts:
        with st.expander(f"Your actions on jobs ({len(acts)})"):
            st.markdown(table(["When", "Action", "Job"], [[E(sy.when(a["at"])), ACTIVITY.get(a["kind"], a["kind"]),
                                                          E(f"{a['title']} · {a['employer']}")] for a in acts]),
                        unsafe_allow_html=True)
    row = st.columns([3, 2, 2])
    q = row[0].text_input("Search title, employer, or date", key="hist_q")
    scope = row[1].selectbox("Profiles", ["This profile", "All my profiles"], key="hist_scope")
    status = row[2].selectbox("Outcome", list(STATUS_FILTER), key="hist_status")
    runs = W.history(ss.profile_id if scope == "This profile" else None, q, STATUS_FILTER[status])
    names = {p["profile_id"]: p["name"] for p in PROFILES}
    if not runs:
        st.caption("No saved runs match.")
    prepared = {p["run_id"]: p for p in W.prepared(ss.profile_id)} if scope == "This profile" else {}
    for r in runs:
        with st.container(border=True):
            a, b = st.columns([3, 2], vertical_alignment="center")
            what = f"**{E(r['title'])}** · {E(r['employer'])}" if r.get("title") else "**Job search**"
            a.markdown(f"{what}  \n" + f'<span class="muted">{E(sy.RUN_KIND.get(r["kind"], r["kind"]))} · '
                       f"{E(sy.when(r['started_at']))}"
                       + (f" · {E(names.get(r['profile_id'], 'another profile'))}" if scope != "This profile" else "")
                       + "</span>  \n" + chip(sy.run_outcome(r), "ok" if r["status"] in ("queued", "search_finished") else "warn"),
                       unsafe_allow_html=True)
            with b:
                btns = st.container(horizontal=True)
                btns.button("Open run", key=f"h-open-{r['run_id']}", disabled=r["status"] == "deleted" or not r.get("dir"),
                            on_click=open_run, args=(r,))
                if scope == "This profile":
                    btns.button("Delete", key=f"h-del-{r['run_id']}", type="tertiary", icon=":material/delete:",
                                on_click=lambda x=r["run_id"]: ss.update(confirm_run_delete=x))
                if r["run_id"] in prepared:
                    btns.button("Open application", key=f"h-app-{r['run_id']}", type="primary",
                                on_click=lambda x=prepared[r["run_id"]]["identity"]: go_jobs("Prepared", open_docs=x))
            if ss.get("confirm_run_delete") == r["run_id"]:
                run_delete_confirm(r)


def run_delete_confirm(r: dict) -> None:
    plan = W.delete_history_preview(ss.profile_id, r["run_id"])
    lines = [f"Deletes this run's files and records for {plan['profile_name']}."]
    if len(plan["run_ids"]) > 1:
        lines.append(f"It also deletes {len(plan['run_ids']) - 1} application run(s) saved inside this search.")
    if plan["applications"]:
        lines.append("Applications removed: " + "; ".join(f"{a['title']} at {a['employer']}" for a in plan["applications"]))
    if plan["postings"]:
        lines.append(f"{sy.plural(len(plan['postings']), 'job')} assessed only in this run will leave your Jobs list.")
    lines.append("Saved answers stay in Memory. Spending records are kept.")
    for ln in lines:
        st.warning(ln) if "removed" in ln or "leave" in ln else muted(ln)
    if plan["blocked"]:
        muted(plan["blocked"].capitalize() + "; try again when it has finished.")
    a, b = st.columns(2)
    if a.button("Delete this run", key=f"h-del-yes-{r['run_id']}", type="primary", disabled=bool(plan["blocked"])):
        res = W.delete_history(ss.profile_id, request_id=_request_id(f"delrun-{r['run_id']}"), run_id=r["run_id"])
        ss.pop(f"req_delrun-{r['run_id']}_{ss.profile_id}", None)
        ss.confirm_run_delete = None
        ss.msg = ("success", "Deleted.") if res["status"] == "done" else ("warning", res.get("detail", "Not deleted."))
        st.rerun()
    b.button("Keep it", key=f"h-del-no-{r['run_id']}", on_click=lambda: ss.update(confirm_run_delete=None))


def delete_all_panel(kind: str) -> None:
    name = PROFILE["name"]
    if kind == "history":
        title = "Delete all history"
        text = (f"Deletes all of {name}'s runs, their files, applications, assessments, dismissed and cleared jobs, and "
                "reuse records. The current search budget is closed (its unused part isn't charged). Saved answers "
                "stay in Memory; the profile and every spending record are kept.")
    else:
        title = "Delete all memory"
        text = (f"Deletes all of {name}'s questions (pending or answered) and saved answers. Future runs won't use them; "
                "jobs that relied on an answer show that as a gap or need another look. Past run snapshots keep the "
                "answer text they were given until their history is deleted.")
    with st.expander(title):
        muted(text)
        ok = st.checkbox(f"{title} for {name}", key=f"confirm-{kind}-{ss.profile_id}")
        if st.button(title, key=f"delete-all-{kind}", disabled=not ok):
            fn = W.delete_history if kind == "history" else W.delete_all_memory
            res = fn(ss.profile_id, request_id=_request_id(f"delall-{kind}"))
            ss.pop(f"req_delall-{kind}_{ss.profile_id}", None)
            ss.pop(f"confirm-{kind}-{ss.profile_id}", None)
            ss.msg = (("success", f"{title}: done.") if res["status"] == "done"
                      else ("warning", res.get("detail", "Nothing was deleted.")))
            st.rerun()


def open_run(r: dict) -> None:
    if r["profile_id"] != ss.profile_id:
        ss.profile_id = r["profile_id"]
        ss.update(pick_sync=True)
        reset_selection()
    ss.view_run = r["run_id"]
    ss.page = "Preparer" if r["kind"] == "preparation" else "Scout"


EVIDENCE_STATUS = {"active": ("In use", "ok"), "conflicting": ("Conflicts with another answer", "bad"),
                   "replaced": ("Replaced by a later answer", "warn")}
MEM_STATUS = {"pending": "Waiting for your answer", "answered": "Answered", "skipped": "Skipped: not used as a fact",
              "superseded": "No longer needed (question withdrawn)", "resolved_by_preference": "Settled by your search preference",
              "deleted": "Deleted"}


def memory_tab() -> None:
    st.markdown(f"**{E(PROFILE['name'])}'s saved answers**", unsafe_allow_html=True)
    st.caption("Your answers to questions about specific jobs, each kept with its question. They stay with this "
               "profile only and are kept apart from the uploaded profile (View profile shows it unchanged). An answer "
               "in use can help with later jobs, but only within its question's meaning and any limit you gave. "
               "Changes apply to future runs; past runs and saved applications keep what they used.")
    with st.expander("How saved answers are used"):
        st.markdown(
            "- **Shared with an agent:** the Scout receives your saved answers when it looks up your evidence or a "
            "job's history during a search or recheck. The Preparer receives this job's own answers and the others "
            "most related to the job (up to 12 per lookup). Not every answer reaches every run.\n"
            "- **Cited:** an agent named the answer in a recorded decision, or a prepared document cites it.\n"
            "- **Requirement confirmed by your answer:** The Scout identified a requirement that needed your input. "
            "Your answer confirmed it, allowing this job to move into Matches.\n\n"
            "Being shared isn't the same as being relied on, and having no citation doesn't mean an answer was "
            "ignored: only a recorded citation or a confirmed requirement shows how it was used.")
    slot = st.container()  # always present, so a one-time message never shifts (and collapses) the panels below
    if ss.get("msg"):
        getattr(slot, ss.msg[0])(ss.msg[1])
        ss.msg = None
    delete_all_panel("memory")
    mem = W.memory(ss.profile_id)
    clash = [m for m in mem if m.get("evidence_status") == "conflicting"]
    if clash:
        st.warning(f"{sy.plural(len(clash), 'answer')} disagree on the same topic, so none of them is used until you "
                   "choose the right one.")
        by_id = {m["clar_id"]: m for m in mem}
        for m in clash:
            row = st.container(horizontal=True, vertical_alignment="center")
            row.markdown(f"“{E(m['question'])}” → **“{E(m['answer'])}”**", unsafe_allow_html=True)
            for other in m.get("conflicts_with") or []:
                if other in by_id:
                    row.button("Keep this answer", key=f"m-keep-{m['clar_id']}-{other}",
                               on_click=lambda o=other, n=m["clar_id"]: W.replace_answer(ss.profile_id, o, n))
    pending = [m for m in mem if m["status"] == "pending"]
    answered = [m for m in mem if m["status"] == "answered"]
    skipped = [m for m in mem if m["status"] == "skipped"]
    older = [m for m in mem if m["status"] not in ("pending", "answered", "skipped")]
    if not mem:
        st.caption("No questions yet. When a job's requirement isn't clear from your profile, the question appears "
                   "under Jobs → Needs your answer.")
    if pending:
        st.markdown(f"#### Waiting for your answer ({len(pending)})")
        for m in pending:
            row = st.container(horizontal=True, vertical_alignment="center")
            row.markdown(f"**{E(m.get('posting_title') or 'A job')}** · {E(m.get('posting_employer') or '')} "
                         f'<span class="muted">about {E(question_topic(m))}</span>', unsafe_allow_html=True)
            row.button("Answer on Jobs", key=f"m-go-{m['clar_id']}", icon=":material/arrow_forward:", type="tertiary",
                       icon_position="right",
                       on_click=lambda p=m.get("posting_id"): go_jobs("Needs your answer", ans_sel=p))
    if answered:
        st.markdown(f"#### Saved answers ({len(answered)})")
        try:
            ss["_mem_matches"] = {r["posting_id"] for r in W.rows(ss.profile_id)["rows"] if is_active_match(r)}
        except Exception:
            ss["_mem_matches"] = set()
        for m in answered:
            memory_card(m, editable=True)
    if skipped:
        st.markdown(f"#### Skipped ({len(skipped)})")
        for m in skipped:
            memory_card(m, editable=True)
    if older:
        with st.expander(f"Earlier and superseded questions ({len(older)})"):
            for m in older:
                st.markdown(f"- **{m.get('posting_title') or 'A job'}** · {MEM_STATUS.get(m['status'], m['status'])}: "
                            f"“{m['question']}”" + (f" — {sy.humanize(m['confirmation_note'])}" if m.get("confirmation_note") else ""))


def memory_usage(m: dict) -> None:
    matches = ss.get("_mem_matches") or set()
    for n, (kind, text, link) in enumerate(sy.usage_lines(m)):
        row = st.container(horizontal=True, vertical_alignment="center")
        row.markdown(chip({"auto": "Requirement confirmed by your answer", "cited": "Cited", "shared": "Shared",
                           "available": "Available"}[kind], "ok" if kind in ("auto", "cited") else "info")
                     + f' <span class="muted">{E(text)}</span>', unsafe_allow_html=True)
        if link and link.get("identity"):
            row.button("Open documents", key=f"m-doc-{m['clar_id']}-{n}", type="tertiary", icon=":material/description:",
                       on_click=lambda x=link["identity"]: go_jobs("Prepared", open_docs=x))
        elif link and link.get("posting_id"):
            pid = link["posting_id"]
            row.button("Open job", key=f"m-job-{m['clar_id']}-{n}", type="tertiary", icon=":material/work:",
                       on_click=(lambda p=pid: go_jobs("Matches", sel=p)) if pid in matches
                       else (lambda: go_jobs("All checked")),
                       help=None if pid in matches else "Jobs → All checked lists this job with its current status.")


def memory_card(m: dict, editable: bool) -> None:
    cid = m["clar_id"]
    who = ASKED_BY.get(m["asked_by"], "Added when the assessment was corrected (not asked by an agent)")
    with st.container(border=True):
        st.markdown(f"**{E(m.get('posting_title') or 'A job')}** · {E(m.get('posting_employer') or '')}  \n"
                    f'<span class="muted">{E(who)} · {E(sy.day(m["asked_at"]))}</span>', unsafe_allow_html=True)
        st.markdown(f"**Question:** “{m['question']}”  \nAbout this requirement: {m['requirement']}")
        if m["status"] == "answered":
            st.markdown(f"**Your answer:** “{m['answer']}”")
            if m.get("restriction"):
                muted(f"Limit: {m['restriction']}")
            elif m.get("legacy_scope") == "job":
                muted("Saved earlier as applying to this job only; it stays limited to this job.")
        uses = m["uses"]
        label, tone = EVIDENCE_STATUS.get(m.get("evidence_status") or "", (MEM_STATUS.get(m["status"], m["status"]),
                                                                          "ok" if m["status"] == "answered" else "warn"))
        st.markdown(chip(label, tone) + (chip(f"version {m['version']}", "info") if m.get("ref") else ""),
                    unsafe_allow_html=True)
        if m["status"] == "answered":
            memory_usage(m)
        if m["needs_confirmation"]:
            st.warning(sy.humanize(m["confirmation_note"]))
            st.button("Confirm it still holds", key=f"m-conf-{cid}", on_click=lambda x=cid: W.confirm_memory(ss.profile_id, x))
        if editable:
            with st.expander("Change or delete"):
                new = st.text_input("Answer", value=m.get("answer") or "", key=f"m-ans-{cid}")
                lim = st.text_input("Limits, if any", value=m.get("restriction") or "", key=f"m-lim-{cid}")
                st.caption("Saving makes a new version for future runs; past runs keep the version they used. Use this "
                           "to correct a fact; to withdraw it, delete it.")
                x, y = st.columns(2)
                if x.button("Save change", key=f"m-save-{cid}", disabled=not new.strip()):
                    W.answer(ss.profile_id, cid, new, lim.strip())
                    st.rerun()
                if y.button("Delete answer", key=f"m-del-{cid}"):
                    W.delete_memory(ss.profile_id, cid)
                    st.rerun()
        with tech():
            st.markdown(f"Question `{cid}` · reference `{m.get('ref') or '—'}` · asked in run "
                        f"`{m.get('asked_in_run') or 'not recorded'}` · profile version `{m['profile_version']}` · "
                        f"status `{m['status']}`" + (f" · original scope `{m['legacy_scope']}`" if m.get("legacy_scope") else ""))
            for u in uses:
                st.markdown(f"- used by the {u['agent']} in run `{u['run_id']}` at event #{u['event_seq']} ({sy.when(u['used_at'])})")
            for rv in m.get("revisions") or []:
                st.markdown(f"- revision: {json.dumps(rv, ensure_ascii=False)[:200]}")


# =========================================================================================================
# Evaluation and Deployment (project level; independent of the selected run)
# =========================================================================================================

# How the product was tested. "Scripted" = written model responses with the real tools; "live model, fixture" = a
# real model on fictional or seeded postings; "real postings" = a real model on employers' job boards. Sources are the
# repository's tests and dated reports; nothing here is computed at run time.
TEST_MATRIX = [
    ("Search, refill and duplicate prevention",
     "One confirmed click starts at most one search; the list fills to 10 active matches and then refuses with "
     "\"Your list is full\"; dismissed jobs aren't found again until restored.",
     "Offline tests (tests/test_clearing.py, test_sessions_open.py, test_discovery_pool.py) and a browser check on "
     "isolated data with scripted responses (searches adding 3 at a time: 0 → 3 → 6 → 9 → 10, then full).",
     "Passed (browser 37/37). Real postings (Jordan, fictional profile): ordinary searches went 0 → 3, a recheck added "
     "a fourth, the next search reached 10; after dismissing 2 (7 left) one search refilled to 10 with no duplicates "
     "and the dismissed jobs excluded; restoring one made 11, and searching was then offered nowhere.",
     "One live sequence; the scripted check covers the combinations."),
    ("Ordinary gaps and eligibility questions",
     "An ordinary missing skill or year count is shown as a gap and doesn't block preparing; an unknown legal or "
     "licensing prerequisite (citizenship, clearance) becomes a question.",
     "Offline tests (test_fit_policy.py, test_assessment_support.py) and four real-posting searches for Samwise.",
     "Samwise reached 13 active opportunities (6 strong, 7 reasonable) with gaps disclosed; eligibility items "
     "became questions.",
     "Some live decisions were wrong and were corrected afterwards (an unsupported \"met\" claim, a portfolio "
     "instruction read as a requirement). Accuracy isn't measured."),
    ("Saved answers, rechecks and evidence use",
     "An answer is saved with its question, used only within its scope, cited when relied on, and never invented.",
     "Offline end-to-end tests (test_recheck_answered.py, test_renata_selection.py, test_evidence_review.py, "
     "test_answer_scope.py); two real rechecks (Samwise, Oscar Health; Jordan, Zipline).",
     "Oscar: the recheck cited the answer and recorded a supported skip. Jordan (a fictional answer labelled test "
     "input): the recheck cited the answer for the driver's-license requirement and recommended the job; Memory shows "
     "it as cited in that decision. Neither answer was relevant to a document, so none appears in one.",
     "The Jordan recheck also cited the license answer for \"travel between sites\", which it doesn't state. That "
     "item is now recorded as to confirm (a correction; the original assessment is kept), and a cited answer is now "
     "checked against what its question and answer say (offline only; no live recheck since). Answers are the "
     "candidate's statements, not verified facts."),
    ("Dismiss, restore, delete and reset",
     "Each control names the profile, needs confirmation, is refused while a run is active, and runs once per click; "
     "other profiles are untouched; spending records are kept.",
     "Offline tests (test_clearing.py) and the browser check on isolated data.",
     "Passed, including a fresh search after a full clear.", "Not exercised on real accounts (by design)."),
    ("Profile and PDF import",
     "A text PDF or Markdown résumé becomes a profile with roles, dates, education and certifications; contact "
     "details are never evidence; scanned or protected PDFs are refused with a reason.",
     "Offline tests (test_pdf_upload.py, test_ingest.py) with the fictional Jordan Ellery PDF; browser upload.",
     "Passed, also live in the browser for the demo account and inside the Linux container; re-uploading the same "
     "file, or a file identical to a built-in profile, is recognised.", "Text PDFs only (no scanning/OCR)."),
    ("Document length, entry titles and qualifications",
     "Résumé 1–2 pages and letter 1 page, measured on the real PDF; every entry carries its own title; "
     "qualifiers such as \"expected\" or \"generated data\" are kept.",
     "Release checks in code (tests/test_preparer.py incl. entry headings) and page-by-page inspection of real "
     "packages.",
     "All released packages met the limits. Samwise's package went through two corrections: project titles, then "
     "section organization with the degrees included. The second took four failed attempts first (the same draft "
     "resent, then rules about how finely evidence is cited); each led to a small fix before one more attempt. "
     "Entries are now grouped by the kind of record they come from, and the result reports any move.",
     "Wording quality is judged by people; the checks cover structure only. Minor layout points remain."),
    ("Judge feedback and revision",
     "The Judge flags an unsupported claim; the Preparer rewrites it; the exact new versions are reviewed again "
     "before release.",
     "Scripted tests, one live-model exercise with a planted claim on a fixture posting, and real-posting "
     "preparations.",
     "Observed live: Dana's application (Judge asked for a change, résumé v2 passed). Two documented misses: the "
     "Judge passed claims it should have questioned.", "Agreement with independent human labels isn't measured."),
    ("Account isolation and spending reservations",
     "Each account sees only its own work; a model request is sent only after its worst-case cost is reserved; "
     "simultaneous requests can't both use the same balance; one preparation per job at a time.",
     "Offline tests: 8 simultaneous requests against $0.30 → exactly 3 accepted (test_accounts.py); 8 simultaneous "
     "claims on one job → exactly 1 (test_reservations.py).",
     "Passed; no uncertain cost in the ledger.", "One server with one database (no multi-machine setup)."),
    ("Desktop, phone and deployment",
     "The main flows work at desktop and phone widths; the container starts with paid execution off.",
     "Browser checks (desktop and Chrome phone emulation); Linux container build with the full test suite, health "
     "check, PDF rendering, and backup/restore.",
     "Passed locally: browser 26/26 desktop and 17/17 phone on a copy of the real data (Nov 30); the image builds, "
     "is healthy, starts paid off, keeps accounts apart, imports the PDF and renders documents; backup and restore "
     "into an empty volume keep the accounts.",
     "Phone checks were emulated, not a physical phone; no hosted address yet."),
]
REAL_USE = [
    ("Dana (fictional profile), Nov 26–29", "Searches on real boards found Flexport roles; the first search stopped "
     "early with results cut at 25 (fixed). Three preparation attempts: returned on stale notes, returned after an "
     "unusable review, then a package after one Judge revision. A later retry produced a second package."),
    ("Renata (fictional profile), Nov 28", "Two searches; one DoorDash application prepared and passed on its first "
     "review. The second search's one recommendation credited requirements the profile didn't show, so it was held."),
    ("Samwise (fictional profile), Nov 29–30", "12 searches, 1 continuation and 9 rechecks; for a long time no "
     "eligible match, then 13 active opportunities under the gap policy. One DoorDash application prepared and "
     "corrected twice (project titles, then sections and degrees); each version passed the Judge's review, and the "
     "earlier versions are kept."),
    ("Jordan (fictional PDF upload), Nov 30", "Uploaded as a PDF in a separate demo account. Three searches and one "
     "recheck filled the list to 10 with reasonable and stretch opportunities; one saved answer was used in a "
     "decision; a Fictiv Inventory Planning Manager application passed review. The blinded comparison preferred the "
     "rule-based résumé and the AI Apply letter. A later fresh preparation on the final code (Relativity Space, "
     "Manager, Materials Management) passed its first review; the comparison preferred AI Apply for both documents."),
]
COSTS = [
    ("A fresh search", "up to $0.25", "$0.05–$0.22 per search (Samwise: $1.91 over 12 search budgets, which also "
     "covered 1 continuation and 9 rechecks)"),
    ("Continuing a search", "within the open search's budget", "$0.02–$0.12 per continuation"),
    ("Rechecking one job after an answer", "within the open search's budget, or a new one", "$0.01–$0.04 per recheck"),
    ("Preparing one application", "the rest of $0.50, or $0.25 for a further application",
     "$0.06–$0.14 per finished application, including the Judge and the comparison; an attempt that doesn't finish "
     "is still charged for its requests ($0.02–$0.13 recorded)"),
    ("Browsing, downloads, answers, deleting", "no model request", "$0"),
]


# Recorded runs worth opening during a demonstration. A button appears only when the run exists in the signed-in
# account (accounts never see each other's runs). Labels say what the recorded events show; nothing is re-run.
EXAMPLES = [
    ("Judge feedback and a real revision", "prep-20261127T010203Z-d6de3b", "Judge",
     "Dana, Flexport Global Operations Associate (real posting, live model). The Judge flagged \"shipment "
     "execution\" as unsupported; the Preparer rewrote the résumé (v2); the Judge cleared the new pair. A later review "
     "found a claim this Judge had missed; that notice is shown with the application (Jobs → Prepared and the "
     "Preparer page). A real revision loop doesn't make the Judge infallible."),
    ("The Preparer reacting to a tool result", "prep-20261127T010203Z-d6de3b", "Preparer",
     "Same run: saving the application was refused because the posting hadn't been read; the Preparer read it and "
     "saved the same reviewed pair (Explore the decisions)."),
    ("The Preparer choosing evidence", "prep-20261130T140021Z-349c2d", "Preparer",
     "Samwise, DoorDash Restaurant Growth (real posting): the evidence it chose, with its reasons, and the Judge's "
     "review of the exact pair."),
    ("The Scout investigating, asking and recommending", "search-20261130T134137Z-68a313", "Scout",
     "Jordan (fictional), first search: it screened titles, read postings, asked about U.S. Person status instead of "
     "guessing, recovered from a refused recommendation by quoting its support, and asked about a driver's license."),
    ("A saved answer used in a decision", "search-20261130T140407Z-e63fc8", "Scout",
     "Jordan (fictional; the answer is labelled test input): after the answer about a driver's license, the Scout "
     "rechecked the Zipline job and cited the answer for that requirement."),
]


def examples_section() -> None:
    shown = [(label, rid, page, note) for label, rid, page, note in EXAMPLES if W.run(rid)[0] is not None]
    if not shown:
        return
    sec("Examples you can open")
    for label, rid, page, note in shown:
        with st.container(border=True):
            st.markdown(f"**{E(label)}**  \n{E(note)}")
            st.button(f"Open on the {page} page", key=f"ex-{page}-{rid}", icon=":material/open_in_new:",
                      on_click=lambda r=rid, pg=page: open_example(r, pg))


def open_example(run_id: str, page: str) -> None:
    r = W.run(run_id)[0]
    if r is None:
        return
    open_run(r)
    ss.page = page


def page_evaluation() -> None:
    page_title("Evaluation", "How we tested the app, what happened in real use, what it costs, and what remains "
               "unproven. Only the last section changes with the run you select.")
    examples_section()
    sec("How we tested the app")
    muted("Three kinds of evidence, labelled throughout: scripted responses (a written script plays the model, "
          "the tools and checks are real), a live model on fictional or seeded postings, and real journeys on "
          "employers' job boards with fictional profiles. Passing tests show the code behaves as specified; they "
          "aren't an accuracy score.")
    for area, expected, how, outcome, limit in TEST_MATRIX:
        with st.expander(area):
            st.markdown(f"**Expected:** {E(expected)}  \n**How it was checked:** {E(how)}  \n"
                        f"**Recorded outcome:** {E(outcome)}  \n**Limitation:** {E(limit)}")
    sec("What happened in real use")
    for who, what in REAL_USE:
        st.markdown(f"- **{E(who)}:** {E(what)}")
    muted("Each prepared application was reviewed by the Judge before release and inspected page by page; nothing was "
          "ever submitted to an employer.")
    sec("What it costs to use")
    st.markdown(table(["Activity", "Allowance (a maximum, not a charge)", "Recorded cost"],
                      [[E(a), E(b), E(c)] for a, b, c in COSTS]), unsafe_allow_html=True)
    muted("Costs are the model provider's usage charges, recorded per request by the ledger; hosting isn't included. "
          "Model requests are what cost money; the local tools themselves (job-board downloads, filters, page "
          "measurement, the rule-based version) send no model request. The $0.50 limit applies to one search plus one "
          "application: every new search, and every further application, has its own allowance, so a profile that "
          "searches many times spends more in total. All live use of this app so far: $3.60 over 626 model requests, "
          "with $0 of uncertain cost (Nov 30, 2026, before the closeout); the closeout added $0.96 over 133 requests, again "
          "with $0 uncertain, including $0.27 of attempts that stopped before a result; the final check added one "
          "preparation, $0.06 over 11 requests.")
    sec("What remains unproven")
    st.markdown("- **Not measured yet:** Scout accuracy on held-out cases with answers written in advance, the "
                "Judge's agreement with five independently hand-labelled cases, and any advantage of AI Apply over the "
                "rule-based version. No accuracy or superiority is claimed.\n"
                "- The blinded comparisons so far are a few examples (each preferred AI Apply for both documents), "
                "not a measurement.\n"
                "- Development cases were used to shape the instructions, so they can't serve as an accuracy "
                "estimate.\n"
                "- Known errors and their analysis are in the repository's development reports (docs/incident_log.md "
                "and docs/review/), not on this page.")
    sec("How the rule-based version works")
    st.markdown(
        "The rule-based version is built for every new application, before AI Apply starts writing, from the same job "
        "posting, the same profile version and the same saved answers. It uses no model, so it has no model charge.\n\n"
        "- **Matching.** It collects the posting's words and weights them by where they appear: required "
        "qualifications count most, then the job title and preferred qualifications, then duties. Each entry in "
        "your profile, and each saved answer in use, gets a score from the posting words it contains.\n"
        "- **Choosing.** It keeps your three most recent jobs (and an older one only if it scores well), the two "
        "best-scoring projects, your degrees, courses and certifications that share a posting term, and all skills. "
        "From each job it keeps up to four of the best-matching lines, and from each project up to two. Dates, "
        "locations and a degree's \"expected\" date go with the entry's heading, and a project's note that its "
        "data was generated is kept among its selected lines.\n"
        "- **Writing.** Every résumé bullet is one of your own lines, copied word for word. The summary names your two "
        "most recent roles and the matching skills. The cover letter is a fixed template: an opening sentence, the "
        "best-matching lines from your top two jobs or projects, the matching skills, and a closing. A saved answer is "
        "used only when it is a clear, positive statement of at least six words (never a bare \"yes\").\n"
        "- **Fitting the page limits.** While the résumé is over two pages it removes the lowest-scoring bullet, then "
        "the last project or oldest job; while the letter is over one page it drops its last content paragraph.")
    sec("How AI Apply writes its version")
    st.markdown(
        "The Preparer, a model that chooses its own next step, reads the posting and your experience, records which "
        "entries and lines to include, shorten or leave out (with a short reason for each), and writes the résumé and "
        "cover letter in its own words, tied to the entries it used. Each draft is saved as it is written. The "
        "renderer measures the real page count, and the Judge, a separate model request, checks every claim against "
        "your experience. When the Judge or the page count finds a problem, the Preparer decides how to revise. Only "
        "the exact versions that pass both checks are released as your application. Each model request has a usage "
        "charge; the tools it uses (saving, measuring, checking) don't charge separately.")
    sec("The practical difference")
    st.markdown(
        "- The rule-based version copies your own lines, so it doesn't invent wording, but copying can still mislead: "
        "a line taken without its context or qualifier (an expected degree, generated project data) can read as more "
        "than it was. It also can't connect lines into an argument or tell a keyword match from a relevant "
        "accomplishment.\n"
        "- AI Apply can choose what matters for the job and write a connected case, but it can misstate or overstate "
        "what you did, which is why its documents must pass the Judge's review before release, and why you should "
        "still read them.\n"
        "- You can download either version and decide for yourself. The comparison records, job by job, which version "
        "a blinded reviewer preferred and why; it's a preference, not a factual check.")
    sec("Recorded comparison for the selected run")
    runs = profile_runs()
    current = selected_run(runs)
    prep = prep_run_for(runs, current) if current else None
    if prep is None:
        st.info("No application preparation is recorded for this profile, so there is no comparison to show.")
        return
    run_bar(runs, prep, "evaluation", kinds=("preparation",))
    comparison_view(prep, "eval")


_STYLE = ('rankdir=LR; bgcolor="transparent"; node [shape=box, style="rounded,filled", fillcolor="#eef1f5", '
          'color="#9aa0a6", fontname="Helvetica", fontsize=12, margin="0.15,0.08"]; '
          'edge [color="#5f6368", fontname="Helvetica", fontsize=10];')
DISCOVERY_DOT = "digraph D {" + _STYLE + """
  profile [label="Profile evidence\\n(uploaded records)", fillcolor="#f3eefa"];
  answers [label="Saved answers\\n(Memory)", fillcolor="#f3eefa"];
  scout [label="Scout\\n(chooses its next tool)", fillcolor="#e8eef7"];
  tools [label="Job-board tools\\n(listings, postings;\\nread-only)"];
  user [label="You\\n(answer a question)"];
  ledger [label="Spending control\\n(reserve before each call)", fillcolor="#e3f4e8"];
  model [label="Model provider"];
  jobs [label="Jobs list\\n(strong / reasonable /\\nstretch, with gaps)"];
  profile -> scout; answers -> scout [label="applicable answers"];
  scout -> tools [label="request listings\\nor a posting"]; tools -> scout [label="results"];
  scout -> user [label="focused question", style=dashed]; user -> answers [label="saved", style=dashed];
  answers -> scout [label="recheck with\\nthe answer", style=dashed];
  scout -> ledger -> model; scout -> jobs [label="decision"];
}"""
PREPARATION_DOT = "digraph P {" + _STYLE + """
  snap [label="Evidence snapshot\n(profile records + saved\nanswers, fixed per run)", fillcolor="#f3eefa"];
  brief [label="Selected job\n(posting + Scout brief)"];
  prep [label="Preparer\n(chooses its next tool)", fillcolor="#e8eef7"];
  render [label="Renderer\n(PDF, page count)"];
  judge [label="Judge\n(factual review only)", fillcolor="#fff4dc"];
  pkg [label="Application package\n(exact reviewed versions)"];
  base [label="Rule-based version\n(no model)"];
  cmp [label="Blinded comparison\nreviewer (separate)", fillcolor="#fff4dc"];
  {rank=same; render; judge}
  brief -> prep; snap -> prep;
  snap -> judge [label="same snapshot", style=dotted];
  prep -> render [label="draft"]; render -> prep [label="pages\n(shorten if over)"];
  prep -> judge [label="drafts"]; judge -> prep [label="findings\n(revise, review again)"];
  prep -> pkg [label="clear review +\nin-limit renders"];
  snap -> base [style=dotted]; pkg -> cmp; base -> cmp;
}"""


def page_deployment() -> None:
    page_title("Deployment", "How the application is built, and what is still pending.")
    sec("Architecture")
    muted("Two loops, as implemented. Dashed arrows happen only when needed (a question and its answer). The revision "
          "loops run only when a render is too long or the Judge has findings. Every model call (Scout, Preparer, Judge, "
          "comparison) first reserves its maximum cost with the spending control.")
    st.markdown("**1. Finding jobs: the Scout's loop**")
    st.graphviz_chart(DISCOVERY_DOT, width="stretch")
    st.markdown("**2. Preparing an application: the Preparer, the renderer and the Judge**")
    st.graphviz_chart(PREPARATION_DOT, width="stretch")
    muted("The Judge reviews; it never edits documents. The Preparer decides what to change. The blinded comparison "
          "reviewer is a separate request after preparation and never changes the application. Scripted demonstration "
          "runs are labelled as scripted wherever they appear.")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Sign-in.** Accounts are assigned by the course operator; there is no public registration. "
                    "Passwords are stored only as Argon2id hashes. Each sign-in creates a random session that the server "
                    "checks before every action; signing out ends it, and repeated failures are slowed down.")
        st.markdown("**Account isolation.** Every account has its own profiles, searches, documents, and answers. Two "
                    "accounts using the same synthetic profile still see only their own work.")
        st.markdown("**Storage.** Each account has its own database and folder on the server, outside the code "
                    "repository. Deleting an application removes its files but keeps the spending record.")
    with c2:
        st.markdown("**API secrets.** For local setup the model key is read from a `.env` file in the project folder, "
                    "which Git ignores (only `.env.example`, with placeholders, is tracked). On a server it comes from the "
                    "server's environment. Either way the credentials stay on the server, outside Git; the app never shows "
                    "them, writes them to other files, or sends them to the browser.")
        st.markdown("**Evidence.** The Scout and the Preparer read your uploaded profile and, separately, the saved "
                    "answers that apply to the job. Each preparation fixes an exact snapshot of those answers; the Judge "
                    "reviews the drafts against the same snapshot, and the saved application keeps it.")
        led = W.spending()
        st.markdown(f"**Spending protection.** Before each model request, its worst-case cost is reserved against "
                    f"several limits at once: {money(JOURNEY_CAP_USD)} per search plus one application (the search "
                    f"itself up to {money(DISCOVERY_SHARE_USD)}), {money(ADDITIONAL_PREPARATION_CAP_USD)} for each further "
                    f"application from a search, your account's allowance ({money(led['account_allowance'])}), and the "
                    "whole application's allowance. A request that does not fit is never sent; uncertain costs stay "
                    "charged.")
    sec("Status")
    a, b = st.columns(2)
    with a:
        st.markdown("**Implemented**")
        st.markdown("- Assigned accounts, server-side sessions, account isolation\n- Real job boards (read-only) with "
                    "U.S. filtering\n- Scout, Preparer, and Judge with spending protection\n- Additional evidence (saved "
                    "answers) you can view and edit\n- Release-time posting availability check\n- Browsing, downloads, and history "
                    "without model calls")
    with b:
        st.markdown("**Pending**")
        st.markdown("- Hosted HTTPS address (not deployed yet; nothing purchased)\n- Hosted smoke test with synthetic "
                    "data before presenting\n- Switch paid access off after presenting\n- Sessions that survive a browser "
                    "refresh (not planned: no cookie by design)")
        st.markdown("**Checked locally**")
        st.markdown("- Linux container (Nov 29): image build, full offline test suite, health check, paid execution "
                    "off in a new data root, PDF rendering, backup and restore\n- The hosted checks above are still "
                    "pending")
    if ACCOUNT.is_admin:  # administrators only, collapsed by default
        with st.expander("Administrator controls", expanded=False):
            on = APP.paid_enabled()
            st.markdown(table(["Item", "Status"], [
                ["Paid execution switch", chip("On", "warn") if on else chip("Off", "ok")],
                ["Model key on this server", "Present" if os.environ.get("OPENAI_API_KEY") else "Absent"],
                ["Verification doubles active", "Yes" if test_double_active() else "No"],
                ["Configured live job boards", E(", ".join(live_employers()))],
                ["Account spend", money(led["account"]["charged_usd"])],
                ["Application spend", money(led["application"]["charged_usd"])]]), unsafe_allow_html=True)
            if st.button("Switch paid execution off" if on else "Switch paid execution on", key="paid-toggle"):
                APP.set_setting("paid_enabled", not on)
                st.rerun()


# =========================================================================================================
# Navigation
# =========================================================================================================

def spending_bar() -> None:
    """Recorded API spending of this account (all profiles) since the counter was last reset. Display only: resetting
    moves a display baseline and never changes the ledger, allowances or limits."""
    c = W.spending_counter()
    bar = st.container(horizontal=True, vertical_alignment="center", key="spendbar")
    extra = []
    if c["uncertain_usd"]:
        extra.append(f"plus up to ${c['uncertain_usd']:.4f} whose exact charge is uncertain")
    if c["in_flight_usd"]:
        extra.append(f"up to ${c['in_flight_usd']:.4f} reserved for requests in progress")
    bar.markdown(f"**API spent since reset: ${c['known_usd']:.4f}** "
                 f'<span class="muted">({sy.plural(c["requests"], "model request")} recorded for this account, all '
                 "profiles" + ("; " + "; ".join(extra) if extra else "") + (f"; since {E(sy.when(c['reset_at']))}"
                                                                           if c.get("reset_at") else "")
                 + ". Recorded by AI Apply, not your provider balance.)</span>", unsafe_allow_html=True)
    if ss.get("confirm_counter_reset"):
        bar.button("Confirm reset", key="counter-reset-yes", type="primary",
                   on_click=lambda: (W.reset_spending_counter(), ss.update(confirm_counter_reset=False)))
        bar.button("Cancel", key="counter-reset-no", on_click=lambda: ss.update(confirm_counter_reset=False))
    else:
        bar.button("Reset counter", key="counter-reset", type="tertiary", icon=":material/restart_alt:",
                   help="Starts this display from zero. Spending records, balances and limits don't change.",
                   on_click=lambda: ss.update(confirm_counter_reset=True))


def prep_banner() -> None:
    running = [t for t in W.preparation_tasks() if t["state"] in ("running", "uncertain")]
    if running or ss.get("watch_runs"):
        _prep_banner_live()


@st.fragment(run_every=2.0)
def _prep_banner_live() -> None:
    """Background preparations of this account, refreshed every 2 seconds from their saved state. When one this
    browser started ends, its result is announced and the page refreshes."""
    import time as _t
    from datetime import datetime as _dt
    ts = W.preparation_tasks()
    names = {p_["profile_id"]: p_["name"] for p_ in PROFILES}
    for t in ts:
        if t["state"] not in ("running", "uncertain"):
            continue
        try:
            secs = int(_t.time() - _dt.fromisoformat(t["started_at"]).timestamp())
        except ValueError:
            secs = 0
        who = f" for {names.get(t['profile_id'], 'another profile')}" if t["profile_id"] != ss.profile_id else ""
        st.info(f"Preparing a résumé and cover letter{who}: {t.get('title') or 'a job'} · {t.get('employer') or ''} "
                f"— running for {secs // 60} min {secs % 60} s."
                + (f" Last step: {t['last_event']}" if t.get("last_event") else " Starting…")
                + (" A model request's outcome is still being recorded." if t["state"] == "uncertain" else "")
                + " It continues in the background: you can use any page, or close this tab and come back.",
              icon=":material/hourglass_top:")
    watch = ss.get("watch_runs") or set()
    done = [t for t in ts if t["run_id"] in watch and t["state"] not in ("running", "uncertain")]
    if done:
        for t in done:
            watch.discard(t["run_id"])
            if t["state"] == "finished" and t.get("result"):
                report_preparation(t["result"])
            else:
                ss.msg = ("error", "Preparation stopped by a technical problem, not your experience: "
                          + sy.humanize(t.get("detail") or "no detail was recorded")
                          + ". Whatever it saved is on the Preparer page.")
                ss.jobs_sub, ss.jobs_force = "Needs attention", True
        st.rerun(scope="app")


spending_bar()
if EMPTY:
    if ss.get("msg"):
        getattr(st, ss.msg[0])(ss.msg[1])
        ss.msg = None
    st.markdown("### Add a candidate")
    st.markdown("This account has no candidate profile. Upload a résumé, or restore the built-in demonstration "
                "profile.")
    reset_demos_button("empty")
    if ss.get("confirm_reset_demos"):
        reset_demos_panel()
    upload_panel()
    st.stop()
prep_banner()
TABS = st.tabs(PAGES, key="page", on_change="rerun")
for _tab, _name in zip(TABS, PAGES):
    if _tab.open:
        with _tab:
            {"Jobs": page_jobs, "Scout": page_scout, "Preparer": page_preparer, "Judge": page_judge,
             "History & Memory": page_history, "Evaluation": page_evaluation, "Deployment": page_deployment}[_name]()
