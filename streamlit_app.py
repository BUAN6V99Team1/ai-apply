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
from aiapply.live import PAGE_SIZE, ConfigProblem, Workspace, live_employers, runtime_problems, test_double_active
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
JOB_TABS = ["Matches", "Needs your answer", "Prepared", "Dismissed"]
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
if ss.profile_id not in {p["profile_id"] for p in PROFILES}:
    ss.profile_id = PROFILES[0]["profile_id"]
PROFILE = next(p for p in PROFILES if p["profile_id"] == ss.profile_id)
PROBLEMS = runtime_problems(APP)
UNAVAILABLE = "Unavailable right now: paid runs are switched off or not configured."


def reset_selection() -> None:
    for k in ("sel", "view_run", "msg", "open_docs", "confirm_delete", "confirm_applied", "ans_sel"):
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


def go_jobs(sub: str, **state) -> None:
    ss.update(state)
    ss.jobs_sub, ss.jobs_force = sub, True
    ss.page = "Jobs"


# --- compact header: name, profile selector, account menu --------------------------------------------------

_hdr = st.container(key="hdr")
h1, h2, h3 = _hdr.columns([1.3, 3, 1.4], vertical_alignment="center")
h1.markdown("### AI Apply")
names = [p["name"] for p in PROFILES]
with h2:
    st.selectbox("Profile", names, index=names.index(PROFILE["name"]), key="profile_pick", on_change=on_profile_pick,
                 label_visibility="collapsed",
                 help=None if PROFILE["kind"] == "uploaded" else "A synthetic demonstration profile (fictional person).")
with h3:
    with st.popover(f"{ACCOUNT.display_name}", icon=":material/account_circle:", width="stretch"):
        st.markdown(f"Signed in as **{E(ACCOUNT.display_name)}** ({E(ACCOUNT.username)})")
        prev_s = W.preview_search()
        st.markdown(f"**Balances**  \nYour account: {money(prev_s['account'])} left  \nWhole application: "
                    f"{money(prev_s['application'])} left")
        st.caption(f"A search may use up to {money(DISCOVERY_SHARE_USD)}; a search plus one prepared application is "
                   f"limited to {money(JOURNEY_CAP_USD)}. Browsing, opening, downloading, and deleting never call a "
                   "model and cost nothing.")
        if ACCOUNT.is_admin and PROBLEMS:
            st.markdown("**Configuration (administrator)**")
            for prob in PROBLEMS:
                st.markdown(f"- {E(prob)}")
        st.button("Sign out", key="signout", on_click=sign_out)
if len(PROFILE["name"]) > 30:
    with st.container(key="mob-fullname"):
        st.caption(f"Profile: {PROFILE['name']}")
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
            ev_html = E(ev) if ev else '<span class="muted">none cited</span>'
            if q.get("support") and not q.get("corrected"):  # support-2026-11-28: what the Scout quoted and why
                quotes = "; ".join(f"“{E(s['passage'])}” ({E(s['ref'].split(':')[-1])})" for s in q["support"])
                ev_html += (f'<br><span class="muted">Quoted: {quotes}. Why: {E(q.get("explanation") or "")} '
                            "A quote shows what was cited; it is not proof the requirement is met.</span>")
            if q.get("support_shown") is False and not q.get("corrected"):
                ev_html += "<br>" + chip("Support not shown", "bad") + ' <span class="muted">The quoted passages ' \
                           "do not show this requirement's specific qualifier, so the job is held.</span>"
        elif group == "duty":
            ev_html = "No record shows prior experience of this duty." + (f' <span class="muted">Looked at: {E(ev)}</span>' if ev else "")
        else:
            ev_html = "No evidence record establishes it." + (f' <span class="muted">Looked at: {E(ev)}</span>' if ev else "")
        req_html = E(q["requirement"])
        if note:
            req_html += " " + chip("Check type", "warn")
        changed = ""
        if original is not None:
            o = original.get(q["requirement"])
            if q.get("corrected") or (o is not None and (o.get("status") != q.get("status")
                                                         or bool(o.get("required")) != bool(q.get("required")))):
                changed = " " + chip("Updated later", "info")
        if group == "duty" and status not in STATUS_CHIP:
            status_html = chip("Not shown before", "warn")  # a duty is not a qualification: never shown as a blocker
        else:
            status_html = chip(SHORT_STATUS.get(status, sy.requirement_status(status)), STATUS_CHIP.get(status, "bad"))
        groups[group].append([req_html, status_html + changed, ev_html])
    caps = {"required": "Required qualifications", "preferred": "Preferred qualifications",
            "duty": "Job duties (what the job involves; not counted as qualifications)"}
    out = "".join(table(["Requirement", "Status", "Evidence"], rows, caption=f"{caps[g]} ({len(rows)})")
                  for g, rows in groups.items() if rows)
    # Posting lines the assessment does not cover, from the same current state preparation gates on.
    unassessed, review = sy.uncovered_lines(state, posting_text)
    if unassessed:
        out += table(["Posting line", "Status", "Effect"],
                     [[E(u), chip("Not assessed", "bad"), "Stated as required; holds the job until it is assessed."]
                      for u in unassessed], caption=f"Stated requirements not assessed ({len(unassessed)})")
    if review:
        out += table(["Posting line", "Status", "Why"],
                     [[E(line), chip("Needs review", "warn"),
                       f"Listed under “{E(head)}”, after the required qualifications. The heading does not say whether "
                       "it is required, so it is not counted toward eligibility."] for line, head in review],
                     caption=f"Posting lines to review ({len(review)})")
    return out, notes


def show_profile(cand) -> None:
    prof = cand.profile
    st.caption(f"{sy.plural(len(prof.records), 'evidence record')}. The agents may use only these records; contact "
               "details are kept apart and never sent to the model.")
    for section, title in [("work", "Experience"), ("education", "Education"), ("project", "Projects"),
                           ("certification", "Certifications"), ("skill", "Skills")]:
        recs = [r for r in prof.records if r.section == section]
        if recs:
            st.markdown(f"**{title}**")
            for r in recs:
                body = "\n".join(l for l in r.text.splitlines() if not l.startswith("### "))
                st.markdown((f"*{r.title}*  \n" if section != "skill" else "") + body)
    with st.expander("Contact (printed on your documents only; never sent to the model)"):
        for k, v in prof.contact.items():
            st.write(f"{k}: {v}")
    with tech():
        st.markdown(f"Profile version `{prof.version}` · evidence IDs: " + ", ".join(f"`{r.evidence_id}`" for r in prof.records))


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
            status.update(label="Not started: live execution is not available", state="error")
            ss.msg = ("error", "This could not start because live execution is not available right now."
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
    if PROFILE["kind"] != "uploaded":
        row.markdown('<span class="muted">Synthetic demonstration profile</span>', unsafe_allow_html=True)
    if ss.show_profile:
        with st.container(border=True):
            show_profile(cand)
            vers = W.profile_versions(ss.profile_id)
            st.caption(f"{sy.plural(len(vers), 'version')} kept so past runs still show what they used.")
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


def upload_panel() -> None:
    with st.container(border=True):
        st.markdown("**Upload a profile** (.md or .txt): your ordinary résumé or career profile works. AI Apply "
                    "reads common headings (Experience, Education, Projects, Certifications, Skills) and copies your "
                    "own lines into evidence records; it never rewords or adds anything. The template below is "
                    "optional.")
        a, b = st.columns(2)
        a.download_button("Download the template", TEMPLATE, file_name="profile_template.md", key="tpl",
                          on_click="ignore")
        with b.expander("Short example"):
            st.code(EXAMPLE, language="markdown")
        st.warning("When you search or prepare with an uploaded profile, its career evidence (not your contact "
                   "details) is sent to the model provider (OpenAI).")
        f = st.file_uploader("Profile file", type=["md", "txt"], key="up_file")
        if f is None:
            return
        chk = W.check_upload(f.name, f.getvalue())
        if chk.status in ("invalid", "needs_more_information"):
            for e in chk.errors:
                (st.error if chk.status == "invalid" else st.info)(e)
            for wmsg in chk.warnings:
                st.info(wmsg)
            return
        for wmsg in chk.warnings:
            st.info(wmsg)
        if chk.status == "identical":
            other = next(p for p in PROFILES if p["profile_id"] == chk.profile_id)
            st.success(f"This file has exactly the content of your profile “{other['name']}” (whatever its file name).")
            st.button(f"Open “{other['name']}”", key="open-identical",
                      on_click=lambda pid=chk.profile_id: (ss.update(profile_id=pid, show_upload=False),
                                                           ss.pop("profile_pick", None)))
            return
        st.markdown(f"Found {sy.plural(len(chk.profile.records), 'evidence record')}. Check them before saving:")
        with st.expander("Parsed evidence records"):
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
                    ss.pop("profile_pick", None)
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
                ss.pop("profile_pick", None)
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
    ov = W.search_overview(ss.profile_id) if data["search"] else None
    prev = W.preview_search()
    with st.container(border=True):
        progress = (ov or {}).get("progress") or {}
        if not data["search"]:
            st.markdown("**Find jobs**")
            muted(f"No search yet for {PROFILE['name']}."
                  + ("" if PROBLEMS else " A search reads employers' job boards for U.S. roles and assesses the "
                     "promising postings against this profile."))
            row = st.container(horizontal=True, vertical_alignment="center")
            disabled = bool(PROBLEMS) or prev["available"] <= 0
            row.button("Find jobs", key="find-jobs", type="primary", icon=":material/search:", disabled=disabled,
                       on_click=lambda: ss.update(pending=("find", _request_id("find"))))
            _cost_note(row, prev)
            return
        st.markdown("**Continue finding jobs**" if progress.get("assessed") else "**Find jobs**")
        rem = ov.get("remaining_candidates")
        if progress.get("assessed"):
            muted(f"{sy.plural(ov['matches'], 'match', 'matches')} · {sy.plural(progress['assessed'], 'job posting')} "
                  f"assessed across {sy.plural(progress['sessions'], 'session')}"
                  + (f" · {progress['waiting_on_answers']} waiting on your answers" if progress["waiting_on_answers"]
                     else "")
                  + (f" · {progress['held']} held" if progress["held"] else "")
                  + (f" · {rem} more listing{'s' if rem != 1 else ''} not reviewed yet" if rem else "")
                  + ". Your matches are listed below; nothing is assessed again unless something it depended on "
                    "changed.")
        nxt = ov["next_action"]
        sm = W.session_summary(ss.profile_id)
        if nxt == "continue":
            row = st.container(horizontal=True, vertical_alignment="center")
            row.button("Continue finding jobs", key="continue-search", type="primary", icon=":material/playlist_add:",
                       on_click=lambda: ss.update(pending=("continue", _request_id("continue"))))
            row.markdown(f'<span class="muted">Uses what is left of this search session\'s allowance (up to '
                         f'{money(min(ov["discovery_available_usd"], DISCOVERY_SHARE_USD))}).</span>',
                         unsafe_allow_html=True)
            if sm.get("last_stop_category") == "budget_limit":
                muted("This session last stopped because its next request did not fit what was left "
                      f"({sy.humanize(sm.get('last_stop_detail') or '')}). Continuing tries again with a new request "
                      "size; it may stop at once.")
        elif nxt == "target_reached":
            muted(f"The target of {ov['target']} matches is reached.")
        elif nxt == "unavailable":
            muted(f"{UNAVAILABLE} Saved jobs, documents, and history stay available.")
            return
        box = st.expander("End this session and start a new one") if nxt in ("continue", "target_reached") \
            else st.container()
        with box:
            new_session_block(sm)


def new_session_block(sm: dict) -> None:
    """The explicit, confirmed transition: what the current session spent, what it leaves unused, what the new one may
    spend, and what is kept. The service re-checks all of it (Workspace.start_new_session)."""
    closed = sm.get("closed")
    lines = []
    if sm.get("journey_id") and not closed:
        lines.append(f"This search session's discovery spending: {money(sm.get('charged_usd', 0))} over "
                     f"{sy.plural(sm.get('requests', 0), 'request')}"
                     + (f" (including {money(sm['uncertain_usd'])} of uncertain cost)" if sm.get("uncertain_usd") else "")
                     + ". It stays recorded.")
        lines.append(f"Unused allowance in this session: {money(sm.get('unused_allowance_usd', 0))}. Unused allowance "
                     "is not spending: nothing is charged for it, and it is not moved to the new session.")
        if sm.get("last_stop_category") == "budget_limit":
            lines.append("The session stopped because its next request did not fit what was left "
                         f"({sy.humanize(sm.get('last_stop_detail') or '')}).")
    elif closed:
        lines.append(f"The last search session was ended ({money(closed['discovery_known_usd'] + closed['discovery_uncertain_usd'])} "
                     f"spent; {money(closed['unused_allowance_usd'])} left unused).")
    lines.append(f"A new session may spend up to {money(sm['new_session_max_usd'])}, within your account and "
                 "application balances.")
    k = sm["retained"]
    lines.append(f"Kept: {sy.plural(k['matches'], 'match', 'matches')}, {sy.plural(k['assessed'], 'assessed job')}, "
                 f"{k['waiting_on_answers']} waiting on your answers, and the saved posting text. Completed assessments "
                 "are reused, not repeated; prepared applications stay available.")
    for ln in lines:
        muted(ln)
    if sm.get("running"):
        muted("A search for this profile is running; a session cannot be ended underneath it.")
    elif sm.get("open_reservations"):
        muted("A request of this session is still unresolved; try again once it has settled.")
    can = sm["can_start"] and (sm["can_close"] or bool(closed) or not sm.get("journey_id"))
    label = "Start a new paid search session" if closed else "End this session and start a new paid search session"
    ok = st.checkbox(label, key=f"confirm-new-{ss.profile_id}", disabled=not can)
    st.button("Start new session", key="new-session", type="primary", icon=":material/playlist_add:",
              disabled=not ok or not can,
              on_click=lambda: ss.update(pending=("new_session", _request_id("new"), sm.get("journey_id"))))
    if sm["new_session_max_usd"] <= 0:
        muted("No search balance is available on this account.")


def _cost_note(row, prev) -> None:
    if PROBLEMS:
        row.markdown(f'<span class="muted">{E(UNAVAILABLE)} Saved jobs, documents, and history stay available.'
                     "</span>", unsafe_allow_html=True)
    elif prev["available"] <= 0:
        row.markdown('<span class="muted">No search balance left.</span>', unsafe_allow_html=True)
    else:
        row.markdown(f'<span class="muted">Cost limit: up to {money(min(prev["available"], DISCOVERY_SHARE_USD))} per '
                     "search</span>", unsafe_allow_html=True)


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
    return {"matches": matches, "waiting": waiting, "prepared": prepared, "dismissed": dismissed, "others": others}


def jobs_section(data: dict) -> None:
    L = job_lists(data)
    sec("Your jobs")
    if ss.msg:
        getattr(st, ss.msg[0])(ss.msg[1])
    counts = {"Matches": len(L["matches"]), "Needs your answer": len(L["waiting"]), "Prepared": len(L["prepared"]),
              "Dismissed": len(L["dismissed"])}
    parts = [sy.plural(counts["Matches"], "match", "matches") + " ready to prepare",
             f"{counts['Needs your answer']} need{'s' if counts['Needs your answer'] == 1 else ''} your answer or another look",
             sy.plural(counts["Prepared"], "application") + " ready for review"]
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
                {"Matches": matches_tab, "Needs your answer": waiting_tab, "Prepared": prepared_tab,
                 "Dismissed": dismissed_tab}[name](data, L)


FIT = {"strong": ("Strong fit", "ok"), "moderate": ("Moderate fit", "info"), "partial": ("Partial fit", "warn")}


def fit_chip(r: dict) -> str:
    label, kind = FIT.get(r.get("fit_strength") or "", ("Fit not rated", ""))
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
        prev = W.preview_preparation(ss.profile_id, data["search"]["run_id"])
        blocked = bool(PROBLEMS) or prev["available"] <= 0
        act = st.container(horizontal=True, vertical_alignment="center")
        act.button("Prepare résumé & cover letter", key="prepare", type="primary", icon=":material/description:",
                   disabled=blocked,
                   on_click=lambda r=row: ss.update(pending=("prepare", r["search_dir"], r["posting_id"])))
        act.markdown('<span class="muted">' + (E(UNAVAILABLE) if PROBLEMS else "No balance left for preparing."
                                              if blocked else f"May cost up to {money(prev['available'])}. Nothing is "
                                              "ever submitted.") + "</span>", unsafe_allow_html=True)
        st.markdown(f"**Why it fits:** {E(row.get('fit_reason', ''))}", unsafe_allow_html=True)
        for fl in row.get("review_flags") or []:
            st.warning(f"Check before preparing: **{fl['requirement']}**. {fl['note']}")
        snap = W.posting(ss.profile_id, data["search"]["run_id"], row["posting_id"])
        text = (snap or {}).get("text")
        links = st.container(horizontal=True)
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
                st.warning("Assessment review: " + " ".join(notes) + " Eligibility is not changed by this note.")
            with st.expander(f"Requirements and your evidence ({met} of {len(hard)} required met)"):
                st.markdown(body, unsafe_allow_html=True)
                st.caption("Current assessment, including any later reviews. Grouped as preparation treats each item: "
                           "only required qualifications count toward eligibility.")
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


def waiting_tab(data: dict, L: dict) -> None:
    items = L["waiting"]
    if not items:
        st.caption("Nothing is waiting for you. Questions from the agents and jobs that need another look appear here.")
        return
    st.caption("Open one job at a time. Answering or skipping makes no model call; resuming a job is a separate, "
               "paid step that you start.")
    for it in items:
        r = it["row"]
        pid = r["posting_id"]
        opened = ss.ans_sel == pid
        mem = [m for m in r.get("memory") or [] if m["status"] in ("pending", "answered", "skipped")]
        cur = next((x for x in mem if x["status"] == "pending"), mem[0] if mem else None)
        if it["kind"] == "question":
            status, kind = ("Question waiting", "warn") if r.get("paused") else ("Answered: ready to resume", "ok")
            topic = f"about {question_topic(cur)}" if cur else "question"
            if cur and cur.get("linked"):
                topic += " (a question shared with another job)"
        elif r.get("current_disposition") == "held" and not r.get("returned_by_preparer"):
            status, kind = "Held—not an eligible recommendation", "warn"
            topic = ("the quoted evidence does not show a required qualifier"
                     if "support not shown" in (r.get("held_reason") or "")
                     or any("(support not shown)" in u for u in r.get("unresolved_mandatory") or [])
                     else "required items not assessed yet")
        else:
            status, kind, topic = "Needs another look", "warn", "the last preparation did not finish"
        with st.container(border=True):
            a, b = st.columns([4, 1.4], vertical_alignment="center")
            with a:
                with st.container(key=f"row-ans-{pid}"):
                    st.button(f"{r.get('title')}", key=f"ans-open-{pid}", type="tertiary",
                              on_click=lambda p=pid: ss.update(ans_sel=None if ss.ans_sel == p else p))
                muted(f"{r.get('employer')} · {topic}")
            b.markdown(chip(status, kind), unsafe_allow_html=True)
            if opened and it["kind"] == "question":
                question_panel(r)
            elif opened:
                another_look_panel(r, it.get("attention"))


def _keep_draft(cid: str) -> None:
    ss.drafts[cid] = ss.get(f"ans-{cid}", "")


ASKED_BY = {"scout": "Asked by the Scout", "preparer": "Asked by the Preparer"}


def question_panel(r: dict) -> None:
    mem = [m for m in r["memory"] if m["status"] in ("pending", "answered", "skipped")]
    m = next((x for x in mem if x["status"] == "pending"), mem[0] if mem else None)
    if m is None:
        st.markdown("No open question is recorded for this job.")
        return
    who = ASKED_BY.get(m["asked_by"], "Added when the assessment was reviewed (not asked by an agent)")
    st.markdown(f'<div class="quote">{E(m["question"])}</div>', unsafe_allow_html=True)
    muted(f"{who}, {sy.day(m['asked_at'])}. Until it is settled, this job cannot be prepared.")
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
        st.caption("Your answer is saved as additional evidence for this profile, always together with this question. "
                   "Later jobs may use it only within the question's meaning and any limit you write. Your uploaded "
                   "profile document is not changed.")
    else:
        shown = f"“{m['answer']}”" if m["status"] == "answered" else "Skipped (not used as a fact)"
        st.markdown(f"**Your answer:** {shown}" + (f" · limit: {E(m['restriction'])}" if m.get("restriction") else "")
                    + ". Edit it in History & Memory.", unsafe_allow_html=True)
        row = st.container(horizontal=True, vertical_alignment="center")
        row.button("Resume this job", key=f"resume-{r['posting_id']}", type="primary", disabled=bool(PROBLEMS),
                   on_click=lambda p=r["posting_id"]: ss.update(pending=("resume", p)))
        row.markdown('<span class="muted">' + (E(UNAVAILABLE) if PROBLEMS else "A paid step: the agent that asked "
                                              "reassesses this job with your answer.") + "</span>", unsafe_allow_html=True)


def another_look_panel(r: dict, a: dict | None) -> None:
    o = (a or {}).get("outcome") or {}
    ret = r.get("returned_by_preparer") or ((a or {}).get("return") and {"reason": a["return"].get("reason"),
                                                                           "run_id": a.get("run_id")})
    status = (a or {}).get("status")
    if status == "needs_attention" and any(x.get("issue_type") == "review_validation_failed"
                                           for x in o.get("unresolved_claims") or []):
        st.markdown("**Review could not be validated.** The Judge's output broke the review rules on every allowed "
                    "attempt, so no review covers the drafts. This is not a finding about your qualifications.")
    elif status == "needs_attention":
        st.markdown("**Some claims are still not supported by your evidence** after the last allowed review:")
        for x in o.get("unresolved_claims") or []:
            st.markdown(f"- {sy.doc_version(x.get('version'))}: “{x.get('excerpt')}” — "
                        f"{sy.ISSUES.get(x.get('issue_type'), 'a concern')}. {sy.humanize(x.get('explanation'))}")
        st.caption("If your profile is missing evidence, update it; otherwise you can try again.")
    elif status == "technical_failure":
        st.markdown("**Stopped by a technical problem**, not a problem with your evidence. You can try again.")
    elif status == "held":
        st.markdown(f"**Held when saving:** {sy.humanize(o.get('held_reason'))}")
    elif ret:
        st.markdown(f"**Needs another look.** The Preparer sent the job back without making an application: "
                    f"{sy.humanize(ret.get('reason'))}")
    elif r.get("unresolved_mandatory"):
        st.markdown("**On hold:** a required qualification is not established yet: " + "; ".join(r["unresolved_mandatory"]))
    kept = o.get("drafts_kept") or []
    if kept:
        st.caption("Unreleased drafts kept: " + ", ".join(sy.doc_version(k) for k in sorted(kept)) + " (on the Preparer page).")
    run_id = (a or {}).get("run_id") or (ret or {}).get("run_id")
    if run_id:
        st.button("See what happened", key=f"att-open-{run_id}", icon=":material/visibility:",
                  on_click=lambda x=run_id: go("Preparer", view_run=x))


def later_review_notice(run_id: str | None) -> bool:
    """A saved application whose documents a later review (outside the app's Judge) found to contain an unsupported
    claim: say so, keep the Judge's original verdict visible as history, and ask for the candidate's review."""
    hits = [m for m in sy.KNOWN_JUDGE_MISSES if run_id and m["run"] in run_id]
    for m in hits:
        st.warning(f"**Found during later review ({m['incident']}):** {m['text']} The Judge's original verdict for "
                   f"these documents was “passed” and is kept as history. Review and correct "
                   f"{sy.doc_version(m['document']).lower()} before using this application.")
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
                 "applied_confirmed": ("You recorded applying", "info")}.get(p.get("state"), ("Saved", ""))
        with st.container(border=True):
            st.markdown(f"**{E(p.get('title') or 'Application')}** · {E(p.get('employer') or '')}  \n"
                        + (chip(*state) if p.get("state") != "awaiting_review" else "")
                        + f'<span class="muted">Prepared {E(sy.when(p["queued_at"]))}</span>',
                        unsafe_allow_html=True)
            if not p.get("package_usable"):
                st.warning("The files of this application are missing; it cannot be opened.")
                continue
            if not later_review_notice(p.get("run_id")):
                st.markdown("Ready for your review. Nothing has been submitted.")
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
    if p[0] == "find":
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
                ("success", "Search continued with postings not assessed before; earlier results are kept.")
    elif p[0] == "prepare":
        r = run_with_progress("Preparing your résumé and cover letter",
                              lambda cb: W.prepare(ss.profile_id, p[1], p[2], on_event=cb))
        report_preparation(r)
    elif p[0] == "resume":
        r = run_with_progress("Resuming the paused job", lambda cb: W.resume_job(ss.profile_id, p[1], on_event=cb))
        if r:
            if r.get("status") in ("refused", "needs_answer"):
                ss.msg = ("warning", sy.humanize(r["detail"]).capitalize() + ".")
            elif "counts" in r:
                ss.msg = ("success", "The Scout reassessed the job with your answer. The Scout page shows its decision.")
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
        ss.jobs_sub = "Needs your answer"
        ss.ans_sel, ss.sel = o.get("posting_id"), None
        if st_ == "returned_to_scout":
            back = o.get("return") or {}
            ss.msg = ("warning", "Needs another look: the Preparer sent the job back without making an application. "
                                 + (f"Reason: {sy.humanize(back.get('reason'))}" if back.get("reason") else ""))
        elif st_ == "needs_attention":
            ss.msg = ("warning", "Needs another look: after the last allowed review some claims are still not supported "
                                 "by your evidence, or the review could not be validated. The drafts are kept.")
        elif st_ == "technical_failure":
            ss.msg = ("error", "Stopped by a technical problem. This is not an evidence problem; the drafts are kept and "
                               "you can try again.")
        elif st_ == "needs_answer":
            ss.msg = ("warning", "The Preparer asked you a question; answer it under Needs your answer.")
        elif st_ == "held":
            ss.msg = ("warning", f"Held when saving: {sy.humanize(o.get('held_reason'))}")
        elif st_ == "stopped_budget":
            ss.msg = ("warning", "Stopped at the spending limit. The drafts are kept.")
        else:
            ss.msg = ("warning", f"{sy.RUN_STATUS.get(st_, st_)}: {sy.humanize(r.get('detail'))}")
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
    trace = json.loads((d / "trace.json").read_text(encoding="utf-8"))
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


def mode_note(ctx: dict) -> None:
    if not ctx["live"]:
        st.markdown(chip("TEST DOUBLE", "warn") + " The choices in this run were written by a script for verification, "
                    "not made by a live model.", unsafe_allow_html=True)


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

BADGE = {sy.INFO: ("info", "Returned"), sy.RULE: ("rule", "Check")}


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
    st.markdown(f'<span class="badge choice">1</span> numbered rows are the {E(word)}\'s own choices (select one) · '
                f'<span class="badge info">Returned</span> what a tool or the Judge reported · '
                f'<span class="badge rule">Check</span> a software rule, not a model decision',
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
        st.markdown(f"**What it learned**  \n{E(v['learned'])}", unsafe_allow_html=True)
        st.markdown("**Options available**")
        if v["options"]:
            st.markdown(" ".join(chip(o, "pick" if o == v["chosen_option"] else "") for o in v["options"]),
                        unsafe_allow_html=True)
            st.caption("The actions offered to the model on this turn, as recorded. Highlighted: the one it chose.")
        else:
            st.markdown(sy.NOT_RECORDED)
        st.markdown(f"**What it chose**  \n{E(v['chose'])}"
                    + (f"  \nRecorded reason: “{E(v['reason'])}”" if v["reason"] else ""), unsafe_allow_html=True)
        st.markdown("**What happened next**  \n" + "  \n".join(E(x) for x in v["next"]), unsafe_allow_html=True)
        with tech():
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
    note = (f"You selected a preparation run. This page shows how the Scout assessed this job in the search of "
            f"{sy.day((src or {}).get('started_at'))}; the Preparer's own steps are on the Preparer page.")
    return src, run.get("posting_id"), note


def availability_for(posting_id: str) -> dict | None:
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
    page_title("Scout", "Finds U.S. jobs on employers' boards and decides, job by job, whether to recommend, skip, or "
               "ask you a question. One of the two tool-selecting agents.")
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
    mode_note(ctx)
    ev = ctx["events"]
    ds = [d for d in ctx["decisions"] if d.agent == "scout"]
    results = json.loads((ctx["dir"] / "results.json").read_text(encoding="utf-8")) if (ctx["dir"] / "results.json").exists() else {}
    outcome = results.get("outcome") or ctx["trace"].get("outcome") or {}
    sm = sy.search_summary(outcome, W.search_target(), ev)
    root = src.get("search_run_id") or src["run_id"]
    all_rows = {r["posting_id"]: r for r in W.rows(ss.profile_id, root)["rows"]}
    sec("Outcome of this run")
    total = len(all_rows)
    scope = (f"{sy.plural(sm['assessed'], 'job posting')} assessed in this run"
             + (f", of {total} in this search so far" if total > sm["assessed"] else "")
             + f" ({sy.RUN_KIND.get(src['kind'], src['kind']).lower()}, {sy.when(src['started_at'])}).")
    st.markdown(E(scope) + "  \n" + chip(f"{sm['matches']} recommended", "ok") + chip(f"{sm['questions']} questions", "warn")
                + chip(f"{sm['skipped']} skipped"), unsafe_allow_html=True)
    st.markdown(f"**Why it stopped:** {E(sm['stop'])}", unsafe_allow_html=True)
    issue = sy.run_issue(src["run_id"])
    if issue:
        st.warning(issue["text"])
    st.caption((f"{sm['fetched']} listings were fetched from the job boards without any model call; the Scout read "
                f"{sm['read']} in full." if sm["fetched"] is not None else "")
               + (f" {sm['remaining']} promising listings were not reviewed." if sm["remaining"] else "")
               + " Counts are for this run; current statuses are on the Jobs page.")
    if outcome.get("coverage"):
        with st.expander("Coverage by employer"):
            st.markdown(table(["Employer", "Board", "Fetched", "Outside U.S.", "Offered", "Read", "Assessed", "Recommended"],
                              [[E(r["employer"]), "read" if r["board_ok"] else "failed", str(r["fetched"]),
                                str(r["outside_us_excluded"]), str(r["offered_in_batches"] + r["listed_by_search"]),
                                str(r["read_in_full"]), str(r["assessed"]), str(r["recommended"])]
                               for r in outcome["coverage"]]), unsafe_allow_html=True)

    assessed = results.get("results") or []
    featured = None
    if assessed:
        sec("A job from this run")
        pids = [r["posting_id"] for r in assessed]
        key = f"scoutjob-{src['run_id']}"
        default = focus_pid if focus_pid in pids else ss.get(key) if ss.get(key) in pids else \
            next((r["posting_id"] for r in assessed if r.get("disposition") == "recommended"), pids[0])
        lab = {r["posting_id"]: f"{r.get('title')} · {r.get('employer')} — "
                                f"{sy.DISPOSITION.get(r.get('disposition'), r.get('disposition'))}" for r in assessed}
        pid = st.selectbox("Job assessed in this run", pids, index=pids.index(default), format_func=lambda x: lab[x],
                           key=key + (f"-{focus_pid}" if focus_pid else ""))
        featured = scout_job(ctx, next(r for r in assessed if r["posting_id"] == pid), all_rows.get(pid))
    discovery_comparison_section(src["run_id"])
    sec("Explore the decisions")
    decision_explorer(ctx, "scout", ds, featured, "Scout")


DECISION_LABEL = {"include": "Included", "condense": "Condensed", "omit": "Left out"}
APPROACH = {"agentic": "Agentic application", "baseline": "Rule-based baseline (no model)", "tie": "Tie",
            "neither_acceptable": "Neither acceptable"}


def _cited_refs(prep: dict) -> set[str]:
    return _cited(prep)[0]


def _cited(prep: dict) -> tuple[set[str], str]:
    """(refs the documents cite, where from): the released package, else the latest saved résumé and letter."""
    pkg = next((x for x in W.prepared(ss.profile_id) if x.get("run_id") == prep["run_id"]), None)
    if pkg and pkg.get("package_usable"):
        m = json.loads((Path(pkg["package_path"]) / "manifest.json").read_text(encoding="utf-8"))
        return {r for d in m["documents"].values() for r in d.get("evidence_refs", [])}, "the released documents"
    try:
        run_dir = W.run(prep["run_id"])[1]
    except Exception:
        return set(), ""
    from aiapply.preparer.tools import _refs_in
    refs: set[str] = set()
    for doc in ("resume", "cover_letter"):
        files = sorted((Path(run_dir) / "preparer-1" / "drafts").glob(f"{doc}-v*.json"),
                       key=lambda f: int(f.stem.rsplit("-v", 1)[1]))
        if files:
            refs |= set(_refs_in(doc, json.loads(files[-1].read_text(encoding="utf-8"))["content"]))
    return refs, ("the latest drafts (not released)" if refs else "")


def evidence_selection_section(prep: dict) -> None:
    """The Preparer's own recorded evidence selection (record_evidence_plan), never reconstructed afterwards."""
    sec("Evidence selected for this job")
    data = W.comparison(ss.profile_id, prep["run_id"])
    plans = data.get("evidence_plans") or []
    if not plans:
        muted("Not recorded for this run: the Preparer began recording its evidence selection on 2026-11-28.")
        return
    latest = plans[-1]
    cited, cited_from = _cited(prep)
    titles = record_titles(W.candidate(ss.profile_id, prep.get("profile_version")).profile)
    muted(f"Recorded by the Preparer during preparation ({latest['version']}"
          + (f", after {len(plans) - 1} earlier version{'s' if len(plans) > 2 else ''}" if len(plans) > 1 else "")
          + "). Reasons are its short decision notes, not its full reasoning. “Cited” means the saved documents cite "
            "the record; a plan alone does not show that a fact was used.")
    planned = [x["evidence_ref"] for x in latest["items"] if x["decision"] in ("include", "condense")]
    left_out = [x["evidence_ref"] for x in latest["items"] if x["decision"] == "omit"]

    def used(ref):
        return ref in cited or any(c.startswith(ref + ".") for c in cited)
    if cited_from:
        not_cited = [r for r in planned if not used(r)]
        muted(f"Planned for use: {len(planned)} · cited in {cited_from}: {len(cited)} · left out: {len(left_out)}"
              + (f" · planned but not cited: {len(not_cited)}" if not_cited else "")
              + ". Condensing or combining planned evidence in new words is legitimate; a planned item need not "
                "appear word for word.")
    cols = st.columns(3)
    for col, decision in zip(cols, ("include", "condense", "omit")):
        items = [x for x in latest["items"] if x["decision"] == decision]
        with col:
            st.markdown(f"**{DECISION_LABEL[decision]}** ({len(items)})")
            for x in items:
                eid = x["evidence_ref"].split(":")[-1]
                name = titles.get(eid) or ("your saved answer" if x["evidence_ref"].startswith("ae:") else eid)
                mark = ""
                if cited:
                    hit = used(x["evidence_ref"])
                    mark = chip("cited", "ok") if hit else (
                        chip("not cited", "warn") if decision != "omit" else "")
                st.markdown(f"{E(name)} {mark}  \n<span class=\"muted\">{E(x['reason'])}</span>",
                            unsafe_allow_html=True)
    if len(plans) > 1:
        with st.expander(f"How the selection changed ({len(plans)} versions)"):
            for pl in plans[1:]:
                st.markdown(f"**{pl['version']}**" + (f": {E(pl['change_note'])}" if pl.get("change_note") else ""),
                            unsafe_allow_html=True)
                for ch in pl.get("changes") or []:
                    eid = ch["evidence_ref"].split(":")[-1]
                    st.markdown(f"- {E(titles.get(eid, eid))}: {DECISION_LABEL.get(ch['from'], 'not listed')} → "
                                f"{DECISION_LABEL.get(ch['to'], 'not listed')}" + (f" — {E(ch['reason'])}" if ch.get("reason") else ""),
                                unsafe_allow_html=True)


def _status_chip(c: dict) -> str:
    st_ = c.get("status")
    mode = c.get("mode", "")
    if st_ == "completed":
        return chip(f"{mode} comparison", "info")
    if st_ == "not_run_budget":
        return chip("Not run: spending limit", "warn")
    if st_ == "not_run_missing_documents":
        return chip("Not run: documents missing", "warn")
    if st_ == "not_run_not_requested":
        return chip("Not run: not requested", "info")
    return chip(f"{mode} comparison failed", "bad")


def compare_section(prep: dict) -> None:
    sec("Compare approaches")
    data = W.comparison(ss.profile_id, prep["run_id"])
    b, c = data.get("baseline"), data.get("comparison")
    if b is None and c is None:
        muted("Not generated for this run.")
        return
    muted("Alongside each new application, AI Apply builds a rule-based résumé and cover letter from the same posting "
          "and evidence, with no model. The agentic application selects evidence, chooses its tools, and changes its "
          "approach after measurements and feedback; this comparison shows how much that helps on this job. It never "
          "replaces your application or its factual review.")
    a_col, b_col = st.columns(2)
    with a_col:
        st.markdown("**Agentic application**")
        pkg = next((x for x in W.prepared(ss.profile_id) if x.get("run_id") == prep["run_id"] and x.get("package_usable")), None)
        if pkg:
            download_buttons(st.container(horizontal=True), Path(pkg["package_path"]), f"cmp-{prep['run_id']}")
        else:
            muted("No application was saved in this run.")
    with b_col:
        st.markdown("**Rule-based baseline (no model)**")
        if b is None:
            muted("Not generated for this run.")
        else:
            row = st.container(horizontal=True)
            for doc, label in (("resume", "Résumé"), ("cover_letter", "Cover letter")):
                d = b["documents"].get(doc) or {}
                if d.get("pdf"):
                    path = W.document(ss.profile_id, Path(data["baseline_dir"]) / d["pdf"])
                    row.download_button(f"Baseline {label.lower()} ({sy.plural(d['measured_pages'], 'page')})",
                                        path.read_bytes(), file_name=f"baseline_{doc}.pdf", mime="application/pdf",
                                        key=f"bl-{doc}-{prep['run_id']}", on_click="ignore", icon=":material/download:")
            muted(f"Rules {b['baseline_version']}; " + ("reused for identical inputs" if b.get("reused") else "0 model calls"))
    if c is None:
        muted("Comparison: not generated for this run.")
        return
    st.markdown(_status_chip(c), unsafe_allow_html=True)
    if c["status"] == "not_run_budget":
        st.info("Comparison not run: spending limit reached.")
    elif c["status"] == "not_run_missing_documents":
        muted(c.get("detail", ""))
    elif c["status"] != "completed":
        muted("The comparison request did not produce a valid result, so it established nothing: "
              + E("; ".join(c.get("problems") or [c.get("detail") or ""]))[:300])
    else:
        key = f"reveal-{prep['run_id']}"
        revealed = ss.get(key, False)
        if not revealed:
            st.button("Show the comparison reviewer's preference", key=f"btn-{key}",
                      on_click=lambda k=key: ss.update({k: True}))
            muted("Hidden until you choose to see it, so you can record your own view first.")
        else:
            st.markdown(f"**Preference:** {E(APPROACH.get(c['preferred'], c['preferred']))}", unsafe_allow_html=True)
            for r in c.get("reasons") or []:
                st.markdown(f"- {E(r)}")
            for who in ("agentic", "baseline"):
                ok = (c.get("factually_acceptable") or {}).get(who)
                claims = (c.get("unsupported") or {}).get(who) or []
                st.markdown(f"{E(APPROACH[who])}: " + (chip("factually acceptable", "ok") if ok else
                                                      chip("factual concerns", "bad")), unsafe_allow_html=True)
                for x in claims:
                    muted(f"“{x['excerpt']}” — {x['explanation']}")
        cost = c.get("cost") or {}
        muted(f"{c.get('mode')} · blinded A/B order recorded · rubric {c['rubric_version']}"
              + (f" · ${cost['usd']:.4f}" if cost.get("usd") is not None else "")
              + (f" · {c['duration_s']} s" if c.get("duration_s") is not None else ""))
        human_review(prep["run_id"], c, revealed)
    if data.get("selection"):
        with st.expander("How the rule-based baseline selected evidence"):
            titles = record_titles(W.candidate(ss.profile_id, prep.get("profile_version")).profile)
            rows = [[E(titles.get(x["ref"].split(":")[-1], "your saved answer")), DECISION_LABEL.get(x["decision"], x["decision"]),
                     str(x["score"]), E(x["rule"])] for x in data["selection"]["ranking"][:14]]
            st.markdown(table(["Evidence", "Decision", "Score", "Rule"], rows), unsafe_allow_html=True)
            for f in data["selection"].get("fitting") or []:
                muted(f"Fitting the page limit: removed {E(f.get('removed_line') or f.get('removed_entry') or f.get('removed_paragraph') or '')}")


def human_review(run_id: str, c: dict, revealed: bool) -> None:
    fb = W.comparison(ss.profile_id, run_id).get("feedback") or []
    with st.expander(f"Your review of this comparison ({len(fb)})"):
        for f in fb:
            muted(f"{f['created_at'][:16]} · {f['verdict']} · preferred {f['preferred']}"
                  + (" · after seeing the reviewer's answer" if f["saw_judge"] else " · before seeing the reviewer's answer")
                  + (f" — {f['explanation']}" if f.get("explanation") else ""))
        v = st.radio("Compared with the reviewer's preference", ["Agree", "Disagree", "Unsure"], horizontal=True,
                     key=f"fb-v-{run_id}")
        pref = st.radio("Your preference", ["Agentic", "Baseline", "Tie", "Neither"], horizontal=True,
                        key=f"fb-p-{run_id}")
        note = st.text_input("Short explanation", key=f"fb-n-{run_id}")
        if st.button("Save my review", key=f"fb-save-{run_id}"):
            W.record_comparison_feedback(ss.profile_id, run_id, verdict=v.lower(), preferred=pref.lower(),
                                         explanation=note, saw_judge=revealed)
            st.rerun()
        st.caption("Stored beside the reviewer's verdict, never replacing it. A view recorded after seeing the "
                   "reviewer's answer is not an independent blind label.")


def discovery_comparison_section(run_id: str) -> None:
    d = W.discovery_comparison(ss.profile_id, run_id)
    with st.expander("Rule-based ranking comparison (no model)"):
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
        muted(("Software check: " + sy.availability_text(chk)[0].lower() + sy.availability_text(chk)[1:]
               + " It runs when an application is saved; it is not a model decision.") if chk else
              "Posting availability: not checked yet (a software check runs when an application is saved).")
        current = (cur or {}).get("effective_requirements") or []
        corrections = (cur or {}).get("corrections") or []
        if current:
            orig = {q["requirement"]: q for q in original}
            body, notes = requirements_html(current, titles, text, orig if corrections else None, state=cur)
            st.markdown("**Current qualification status**" + (f" (after {sy.plural(len(corrections), 'later review')})"
                                                            if corrections else ""))
            if notes:
                st.warning("Assessment review: " + " ".join(notes))
            st.markdown(body, unsafe_allow_html=True)
            if (cur or {}).get("unresolved_mandatory"):
                st.markdown("Still unresolved: " + "; ".join(E(x) for x in cur["unresolved_mandatory"]))
        st.markdown("**Original Scout assessment**" + f" ({sy.day(ctx['run'].get('started_at'))})")
        if job:
            st.markdown(f"The Scout {job['verb']} this job" + (" after reading the full posting." if job["read"] else ".")
                        + (f"  \nRecorded reason: “{E(sy.humanize(job['reason']))}”" if job["reason"] else ""),
                        unsafe_allow_html=True)
            basis = sy.scout_basis(job, original)
            if basis:
                muted(basis)
        else:
            st.markdown("The Scout's decision for this job is not recorded in this run.")
        if res_row.get("material_gap"):
            muted(f"Gap noted then: {res_row['material_gap']}")
        if original:
            with st.expander(f"Original requirement notes ({len(original)})"):
                body, _n = requirements_html(original, titles, text)
                st.markdown(body, unsafe_allow_html=True)
        if corrections:
            with st.expander(f"Later reviews of this assessment ({len(corrections)})"):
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
    if st_ == "queued":
        return "Ready for your review", "Both documents passed the Judge's review and were saved as an application. " \
                                        "Nothing has been submitted."
    if st_ == "returned_to_scout":
        why = sy.humanize((ret or {}).get("return", {}).get("reason")) if ret else sy.humanize(prep.get("detail"))
        return "Needs another look", f"The Preparer sent the job back without saving an application: {why}"
    if st_ == "needs_attention":
        return "Needs another look", "No application was saved: after the last allowed review some claims were still " \
                                     "unsupported, or the review could not be validated."
    if st_ == "held":
        return "Held when saving", f"No application was saved: {sy.humanize(prep.get('detail'))}"
    if st_ == "technical_failure":
        return "Stopped by a technical problem", "No application was saved. This is not a problem with your evidence."
    return sy.run_outcome(prep), f"No application was saved. {sy.humanize(prep.get('detail') or '')}".strip()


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
        muted("The exact sentences could not be matched in the saved drafts.")
    st.markdown(f"**The Judge's concern:** {E(sy.humanize(f.get('explanation')))}", unsafe_allow_html=True)
    st.markdown("**Recheck:** " + (chip(sy.REVIEW.get(rc.get("status")), "ok" if rc.get("status") == "clear" else "warn")
                                   + E(sy.pair(rc["reviewed"]["resume_version"], rc["reviewed"]["cover_letter_version"]))
                                   if rc else "no later review is recorded."), unsafe_allow_html=True)
    with st.expander("Evidence and full review"):
        ev_line = (f"Cited record: {evidence_words([f['evidence_ref']], titles)} — “{f.get('source_quote')}”"
                   if f.get("evidence_ref") else "No record was cited: the Judge found none that establishes this phrase.")
        st.markdown(ev_line)
        if v.get("original"):
            st.markdown(f"The original sentence cited: {evidence_words(v['original']['refs'], titles) or 'no record'}.")
        if v.get("original") and v.get("revised"):
            st.markdown(f"**Original sentence:** {v['original']['text']}  \n**Revised sentence:** {v['revised']['text']}")
        if review_summary:
            st.markdown(f"**The Judge's summary of that review:** {sy.humanize(review_summary)}")


def page_preparer() -> None:
    page_title("Preparer", "Writes the résumé and cover letter from your evidence, checks their length, asks the Judge "
               "for a review, and decides how to respond. One of the two tool-selecting agents.")
    runs = profile_runs()
    current = selected_run(runs)
    prep = prep_run_for(runs, current) if current else None
    if prep is None:
        st.info("No application has been prepared from this search yet. Open a match on the Jobs page and choose "
                "“Prepare résumé & cover letter”.")
        return
    run_bar(runs, prep, "preparer", kinds=("preparation",))
    ctx = load_run(prep)
    mode_note(ctx)
    ev = ctx["events"]
    drafts = sy.draft_contents(ev, ctx["load_json"])
    story = sy.preparer_story(ev, prep.get("status"), drafts)
    titles = record_titles(W.candidate(ss.profile_id, prep.get("profile_version")).profile)

    sec("Application result")
    label, statement = outcome_statement(prep, story)
    with st.container(border=True):
        st.markdown(chip(label, "ok" if prep.get("status") == "queued" else "warn") + " " + E(statement),
                    unsafe_allow_html=True)
        pkg = next((p for p in W.prepared(ss.profile_id) if p.get("run_id") == prep["run_id"] and p.get("package_usable")), None)
        if pkg:
            later_review_notice(prep["run_id"])
            row = st.container(horizontal=True)
            row.button("Open application", key="prep-open-app", type="primary", icon=":material/folder_open:",
                       on_click=lambda x=pkg["identity"]: go_jobs("Prepared", open_docs=x))
            download_buttons(row, Path(pkg["package_path"]), f"prep-{prep['run_id']}")
        elif story["renders"]:
            muted("The unreleased drafts are kept for inspection under Draft versions below; they are not an application.")

    evidence_selection_section(prep)

    sec("Feedback and revision")
    real = [v for v in story["revisions"] if v["revised_version"] and not v["unchanged"]]
    reviews = story["reviews"]
    if real:
        st.markdown(E(sy.repair_explanation(story, ctx["live"])), unsafe_allow_html=True)
        for i, v in enumerate(real):
            with st.container(border=True):
                revision_block(v, titles, f"prep-{i}", v["review"].get("summary"))
    elif reviews:
        for rv in reviews:
            rvd = rv.get("reviewed") or {}
            st.markdown(f"- The Judge reviewed {E(sy.pair(rvd.get('resume_version'), rvd.get('cover_letter_version')))}: "
                        f"**{E(sy.REVIEW.get(rv.get('status'), rv.get('status')))}**"
                        + (" — it established nothing about the documents." if rv.get("status") == "invalid" else ""),
                        unsafe_allow_html=True)
        if all(rv.get("status") == "clear" for rv in reviews):
            muted("No revision was needed in this run.")
        else:
            muted("No revision was saved after this feedback in this run.")
    else:
        muted("No Judge review happened in this run.")
    fixes = [lp for lp in story["loops"] if lp["name"].startswith("Software check")]
    for lp in fixes:
        muted("Also in this run: a software check refused a step. " + lp["text"])
    checks = [e for e in ev if e.get("kind") == "availability_check"]
    if checks:
        st.markdown("**Final checks**  \n" + "  \n".join(E(sy.availability_text(e)) for e in checks)
                    + '  \n<span class="muted">A software check before saving, not a model decision.</span>',
                    unsafe_allow_html=True)

    compare_section(prep)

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
        if prep.get("status") != "queued":
            st.caption("These drafts were not released: no passed review covers them. They are kept for inspection "
                       "only; they are not an application package.")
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
    page_title("Judge", "An independent reviewer that checks document claims against the candidate's evidence. It does "
               "not choose tools or edit documents.")
    runs = profile_runs()
    current = selected_run(runs)
    prep = prep_run_for(runs, current) if current else None
    if prep is None:
        st.info("The Judge reviews documents during preparation. No application has been prepared from this search yet.")
        return
    run_bar(runs, prep, "judge", kinds=("preparation",))
    st.caption("A separate model call with fresh input (the posting, the evidence records, and the exact documents). "
               "Software validates its output, and only a passed review lets the Preparer save the application.")
    ctx = load_run(prep)
    mode_note(ctx)
    ev = ctx["events"]
    drafts = sy.draft_contents(ev, ctx["load_json"])
    revs = sy.revisions(ev, drafts)
    rounds = sy.judge_rounds(ev, revs)
    sec("Review rounds")
    if not rounds:
        st.info("The Judge did not review anything in this run.")
    titles = record_titles(W.candidate(ss.profile_id, prep.get("profile_version")).profile)
    for rd in rounds:
        e = rd["event"]
        kind = "ok" if rd["status"] == "clear" else "bad" if rd["status"] == "blocked" else "warn"
        with st.container(border=True):
            st.markdown(f"#### Review {rd['n']}")
            st.markdown(chip(sy.REVIEW.get(rd["status"], rd["status"]), kind) + chip(rd["pair"], "info")
                        + (chip("Correction request", "warn") if rd["correction_of"] else ""), unsafe_allow_html=True)
            st.markdown(E(rd["summary"]), unsafe_allow_html=True)
            if rd["status"] == "invalid":
                st.markdown("What broke the review rules:\n" + "\n".join(f"- {x}" for x in rd["errors"]))
                if rd["unaccepted"]:
                    with st.expander("Unaccepted reviewer output (not findings)"):
                        for f in rd["unaccepted"]:
                            st.markdown(f"- {sy.ISSUES.get(f.get('issue_type'), 'note')}: {sy.humanize(f.get('explanation'))}")
            for i, it in enumerate(rd["items"]):
                finding_chain(it, titles, f"j{rd['n']}-{i}")
            if rd["status"] == "clear" and not rd["items"]:
                muted("No claim needed changing.")
            if rd["response"] is not None and rd["status"] != "clear":
                st.markdown(f"**The Preparer's next choice:** {E(sy.action(rd['response'].get('tool')))}"
                            + (f" — “{E(sy.humanize(rd['response'].get('why')))}”" if rd['response'].get('why') else ""),
                            unsafe_allow_html=True)
            with tech():
                rv = e.get("reviewed") or {}
                cv = e.get("code_validation") or {}
                st.markdown(f"Review `{e.get('review_id')}` · event #{e['seq']} · résumé `{rv.get('resume_version')}` "
                            f"(`{rv.get('resume_hash')}`) · cover letter `{rv.get('cover_letter_version')}` "
                            f"(`{rv.get('cover_letter_hash')}`) · profile `{rv.get('profile_version')}` · posting text "
                            f"`{rv.get('posting_text_sha256')}` · instructions `{rv.get('judge_instructions_sha256')}`")
                st.markdown(f"Code validation: {'passed' if cv.get('ok') else 'failed'} — {cv.get('checked', '')}"
                            + ("; problems: " + "; ".join(cv.get("problems") or []) if cv.get("problems") else ""))
                if e.get("correction_of"):
                    st.markdown(f"Correction of `{e['correction_of']}`; input: "
                                + json.dumps(e.get("correction_input") or {}, ensure_ascii=False))
    here = [m for m in sy.KNOWN_JUDGE_MISSES if m["run"] in prep["run_id"]]
    if here:
        sec("Found during later review")
        for m in here:
            with st.container(border=True):
                st.markdown(chip(m["incident"], "warn") + chip(f"in {sy.doc_version(m['document'])}", "info"),
                            unsafe_allow_html=True)
                st.markdown(E(m["text"]))
                muted(f"Found by {m['found_by']}. This was a later check outside the app, not another Judge; the "
                      "Judge's recorded verdict is kept as it was.")
    st.caption("A passed review does not guarantee that every claim is correct. Agreement with independent human "
               "labels is not measured yet; the incident catalogue is on Evaluation.")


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
        st.markdown("**Evidence:** " + (E(f"{evidence_words([f['evidence_ref']], titles)}: “{f.get('source_quote')}”")
                                        if f.get("evidence_ref") else "No record cited; no evidence record establishes it."),
                    unsafe_allow_html=True)
        st.markdown(f"**Feedback:** {E(sy.humanize(f.get('explanation')))}", unsafe_allow_html=True)
        resp = ("No revision of this claim is recorded." if f.get("severity") == "blocking"
                else "Not required (a suggestion).")
        st.markdown(f"**Preparer response:** {resp}")


# =========================================================================================================
# History & Memory
# =========================================================================================================

STATUS_FILTER = {"Any outcome": None, "Ready for your review": "queued", "Needs another look": "returned_to_scout",
                 "Claims still unsupported": "needs_attention", "Search finished": "search_finished",
                 "Stopped early": "stopped", "Technical problem": "technical_failure", "Deleted": "deleted"}


def page_history() -> None:
    page_title("History & Memory", "Every saved run, and the questions the agents asked with your answers.")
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


def history_tab() -> None:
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
                if r["run_id"] in prepared:
                    btns.button("Open application", key=f"h-app-{r['run_id']}", type="primary",
                                on_click=lambda x=prepared[r["run_id"]]["identity"]: go_jobs("Prepared", open_docs=x))


def open_run(r: dict) -> None:
    if r["profile_id"] != ss.profile_id:
        ss.profile_id = r["profile_id"]
        ss.pop("profile_pick", None)
        reset_selection()
    ss.view_run = r["run_id"]
    ss.page = "Preparer" if r["kind"] == "preparation" else "Scout"


EVIDENCE_STATUS = {"active": ("Active evidence", "ok"), "conflicting": ("Conflicts with another answer", "bad"),
                   "replaced": ("Superseded by a later answer", "warn")}
MEM_STATUS = {"pending": "Waiting for your answer", "answered": "Answered", "skipped": "Skipped: not used as a fact",
              "superseded": "No longer needed", "resolved_by_preference": "Settled by your search preference",
              "deleted": "Deleted"}


def memory_tab() -> None:
    st.markdown("**Additional evidence you’ve provided for this profile**")
    st.caption("Your answers to the agents' questions, each kept with its question. They are separate from your "
               "uploaded profile document, which View profile shows unchanged. The Scout, the Preparer and the Judge "
               "may use an active answer within its question's meaning and any limit you wrote. Changes reach future "
               "runs only; past runs and saved applications keep exactly what they were given.")
    names = [p["name"] + (" (selected)" if p["profile_id"] == ss.profile_id else "") for p in PROFILES]
    muted("Profiles in this account: " + ", ".join(names) + ". Each profile's answers stay with that profile.")
    mem = W.memory(ss.profile_id)
    clash = [m for m in mem if m.get("evidence_status") == "conflicting"]
    if clash:
        st.warning(f"{sy.plural(len(clash), 'answer')} disagree on the same topic, so none of them is used until you "
                   "choose which one is right.")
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
        st.caption("No questions yet.")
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


def memory_card(m: dict, editable: bool) -> None:
    cid = m["clar_id"]
    who = ASKED_BY.get(m["asked_by"], "Added when the assessment was reviewed (not asked by an agent)")
    with st.container(border=True):
        st.markdown(f"**{E(m.get('posting_title') or 'A job')}** · {E(m.get('posting_employer') or '')}  \n"
                    f'<span class="muted">{E(who)} · {E(sy.day(m["asked_at"]))}</span>', unsafe_allow_html=True)
        st.markdown(f"“{m['question']}”  \nAbout: {m['requirement']}")
        if m["status"] == "answered":
            st.markdown(f"**Your answer:** “{m['answer']}”")
            if m.get("restriction"):
                muted(f"Limit: {m['restriction']}")
            elif m.get("legacy_scope") == "job":
                muted("Saved earlier as applying to this job only; it stays limited to this job.")
        uses = m["uses"]
        label, tone = EVIDENCE_STATUS.get(m.get("evidence_status") or "", (MEM_STATUS.get(m["status"], m["status"]),
                                                                          "ok" if m["status"] == "answered" else "warn"))
        st.markdown(chip(label, tone) + (chip(f"version {m['version']}", "info") if m.get("ref") else "")
                    + (chip(f"Used in {sy.plural(len(uses), 'later decision')}", "info") if uses else ""),
                    unsafe_allow_html=True)
        if m["needs_confirmation"]:
            st.warning(sy.humanize(m["confirmation_note"]))
            st.button("Confirm it still holds", key=f"m-conf-{cid}", on_click=lambda x=cid: W.confirm_memory(ss.profile_id, x))
        if editable:
            with st.expander("Change or delete"):
                new = st.text_input("Answer", value=m.get("answer") or "", key=f"m-ans-{cid}")
                lim = st.text_input("Limits, if any", value=m.get("restriction") or "", key=f"m-lim-{cid}")
                st.caption("Saving creates a new version for future runs; past runs keep the version they used.")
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

# Fixed software defects vs model errors that code did not fix (the incident catalogue's own descriptions).
SOFTWARE_DEFECTS_FIXED = {"INC-004", "INC-009", "INC-011", "INC-012"}
MODEL_ERRORS_UNRESOLVED = {"INC-005", "INC-013"}
INCIDENTS = [("INC-004", "Induced", "A mutation experiment found that no test caught an ignored Judge stop signal; fixed "
                                    "and a test added."),
             ("INC-005", "Induced", "Live Judge run with a planted leadership claim: caught and repaired; the Judge "
                                    "missed a later unrequested plural (“measured results”)."),
             ("INC-007", "Induced", "A posting closes between discovery and saving: the application is held and the "
                                    "drafts are kept."),
             ("INC-008", "Induced", "Two processes prepare the same posting: duplicate saving prevented; duplicate "
                                    "spending fixed with a preparation reservation."),
             ("INC-009", "Discovered", "The first real search stopped after 4 assessments while results were cut off "
                                       "at 25 per employer; paging and a shared candidate pool added."),
             ("INC-011", "Discovered", "First real preparation returned the job on stale gap notes; fixed."),
             ("INC-012", "Discovered", "A malformed Judge review was treated as a finding; review validity is now "
                                       "separate, with a bounded correction."),
             ("INC-013", "Discovered", "The Judge passed one unsupported characterization in the first real "
                                       "application; recorded as an evaluation case.")]

LIVE_COSTS = [("M1a Scout smoke test", "5", "$0.009108", "fixture postings"),
              ("M1b Scout → Preparer workflow", "14", "$0.034695", "fixture posting"),
              ("M2 Judge revision cycle", "12", "$0.032466", "planted claim caught and repaired"),
              ("Real job search (3 employers)", "16", "$0.052179", "stopped early (INC-009)"),
              ("Search continued (24 employers)", "12", "$0.045407", "1 new match"),
              ("Search continued again", "28", "$0.122481", "questions and skips"),
              ("Preparation attempt 1", "5", "$0.022645", "returned (INC-011)"),
              ("Preparation attempt 2", "13", "$0.05425", "returned after an invalid review (INC-012)"),
              ("Preparation attempt 3", "14", "$0.055183", "ready for review: first real job end to end")]


def _before_fix(path: Path) -> dict:
    t = json.loads(path.read_text(encoding="utf-8"))
    tl = t.get("timeline", [])
    prep = sum(1 for e in tl if e.get("kind") == "tool_call" and e.get("actor") == "preparer model")
    judge = sum(1 for e in tl if e.get("kind") == "review")
    q = [e for e in tl if e.get("kind") == "observation" and e.get("tool") == "queue_for_review"]
    saved = any(e.get("ok") for e in q)
    outcome = "Saved the application" if saved else \
        "Ran a full preparation; saving was refused as a duplicate" if q else "No save attempted"
    return {"Preparer": prep, "Judge": judge, "outcome": outcome}


def _after_fix(path: Path) -> dict:
    s = json.loads(path.read_text(encoding="utf-8"))
    a = s["request_attempts"]
    if s.get("status") == "queued":
        outcome = "Saved the application"
    elif a.get("preparer", 0) == 0 and a.get("judge", 0) == 0 and "preparation in progress" in json.dumps(s.get("handoff_observation")):
        outcome = "Refused before any Preparer or Judge request: preparation in progress"
    else:
        outcome = sy.RUN_STATUS.get(s.get("status"), str(s.get("status")))
    return {"Preparer": a.get("preparer", 0), "Judge": a.get("judge", 0), "outcome": outcome}


def page_evaluation() -> None:
    page_title("Evaluation", "Project-level results. This page does not depend on the selected profile or run.")
    sec("Demonstrated capabilities")
    st.markdown("Each was observed in a recorded live run (traces in the repository's evidence folder):\n"
                "- The Scout chose its own next tools after seeing earlier results, and asked a focused question instead "
                "of guessing (M1a).\n"
                "- The Judge caught a planted leadership claim; the Preparer rewrote it and passed a fresh review (M2).\n"
                "- A real Flexport posting went from search to an application ready for the candidate's review, with "
                "one Judge-requested revision (preparation attempt 3).")
    pkg = REPO_ROOT / "evidence/workspace/LIVE-dana-package-20261127/summary.json"
    if pkg.exists():
        s = json.loads(pkg.read_text(encoding="utf-8"))
        with st.container(border=True):
            st.markdown("**First real job, end to end** (Global Operations Associate at Flexport, synthetic profile)")
            st.markdown(" → ".join(chip(x, "info") for x in (
                "Real job board", "Scout recommended", "Preparer drafted", "Judge: changes needed", "Preparer revised",
                "Judge: passed", "Final check: open", "Ready for review")), unsafe_allow_html=True)
            st.markdown(f"{s['outcome']['requests']} requests, ${s['outcome']['known_usd']} for the successful attempt; "
                        f"${s['spend']['journey_total_usd']} of the ${s['spend']['journey_cap_usd']:.2f} journey limit "
                        "including the search and two earlier attempts. One Judge miss was found afterwards by manual "
                        "checking (INC-013).")
    sec("Safeguards")
    st.markdown("Software, not the model, enforces these: spending is reserved before every request; a package needs "
                "in-limit renders and a valid passing review bound to the exact versions and evidence; a posting is "
                "re-checked before saving; one preparation per job at a time; the Judge's quotations and references "
                "are validated, and every passage must be covered.")
    _safeguard_experiments()
    sec("Comparison status")
    st.markdown(table(["Requirement", "Status"], [[E(a), chip(b, "ok" if b.startswith("Done") else "warn")] for a, b in [
        ("5–10 cases with expected answers written before running", "Pending"),
        ("Metric and pass threshold", "Pending"),
        ("Baseline shown next to our system", "Not measured yet"),
        ("Misses explained", "Pending"),
        ("5 independently hand-labelled Judge cases with an agreement result", "Not measured yet"),
        ("Deliberately break a behaviour and show the evaluation score drop", "Pending"),
        ("At least four documented induced incidents", "Done: INC-004, INC-005, INC-007, INC-008")]]),
        unsafe_allow_html=True)
    st.info("No model accuracy, baseline comparison, or human agreement is claimed: none has been measured yet. Passing "
            "unit tests shows that code paths behave as specified; a test that catches a code mutation is different "
            "evidence from an evaluation score that drops. A model comparison is proposed, not run "
            "(docs/model_cost_comparison.md).")
    sec("Misses")
    fixed = [x for x in INCIDENTS if x[0] in SOFTWARE_DEFECTS_FIXED]
    model = [x for x in INCIDENTS if x[0] in MODEL_ERRORS_UNRESOLVED]
    st.markdown(table(["Incident", "Kind", "What happened"], [[a, b, E(c)] for a, b, c in fixed],
                      caption="Software defects (fixed)"), unsafe_allow_html=True)
    st.markdown(table(["Incident", "Kind", "What happened"], [[a, b, E(c)] for a, b, c in model],
                      caption="Model errors (not fixed by code; recorded as evaluation cases)"), unsafe_allow_html=True)
    other = [x for x in INCIDENTS if x[0] not in SOFTWARE_DEFECTS_FIXED | MODEL_ERRORS_UNRESOLVED]
    if other:
        st.markdown(table(["Incident", "Kind", "What happened"], [[a, b, E(c)] for a, b, c in other],
                          caption="Induced safeguard experiments"), unsafe_allow_html=True)
    sec("Costs")
    st.markdown(table(["Run", "Requests", "Known cost", "Result"], [[E(a), b, c, E(d)] for a, b, c, d in LIVE_COSTS],
                      caption="Measured live costs"), unsafe_allow_html=True)


def _safeguard_experiments() -> None:
    before = {p: _before_fix(REPO_ROOT / f"evidence/m3/concurrent-queue/{p}/trace.json") for p in ("proc-a", "proc-b")}
    after = {p: _after_fix(REPO_ROOT / f"evidence/m3/concurrent-reserved/{p}.summary.json") for p in ("proc-a", "proc-b")}
    rows = [[when_, p.replace("proc-", "Process ").upper().replace("PROCESS ", "Process "), str(v["Preparer"]),
             str(v["Judge"]), E(v["outcome"])]
            for when_, group in (("Before the fix", before), ("After the reservation fix", after)) for p, v in group.items()]
    st.markdown(table(["Experiment", "Process", "Preparer requests", "Judge requests", "Outcome"], rows,
                      caption="Two processes prepare the same posting (INC-008, scripted model)"), unsafe_allow_html=True)
    exa = rp.availability_example()
    cap, chk = exa["capture"], exa["check"]
    st.markdown("**A posting that looks open but is closed (saved real observation)**")
    st.markdown(f"The employer's careers page answered HTTP {cap['employer_page']['status']} (a generic page), while the "
                f"official posting endpoint answered HTTP {cap['official_posting_endpoint']['status']}. The availability "
                f"check classified the posting as **{chk['result']}** ({sy.when(chk['checked_at'])}).")


def page_deployment() -> None:
    page_title("Deployment", "How the application is built, and what is still pending.")
    sec("Architecture")
    st.graphviz_chart("""digraph G {
        rankdir=LR; bgcolor="transparent"; node [shape=box, style="rounded,filled", fillcolor="#eef1f5", color="#9aa0a6",
        fontname="Helvetica", fontsize=11]; edge [color="#5f6368", fontname="Helvetica", fontsize=9];
        browser [label="Browser\\n(sign in)"]; app [label="Workspace app\\n(session checked\\non every action)"];
        scout [label="Scout\\n(tool-selecting agent)", fillcolor="#e8eef7"];
        prep [label="Preparer\\n(tool-selecting agent)", fillcolor="#e8eef7"];
        judge [label="Judge\\n(independent reviewer)", fillcolor="#fff4dc"];
        boards [label="Employer job boards\\n(Greenhouse, Lever;\\nread-only)"]; ledger [label="Spending protection\\n(reserve before\\nevery model call)", fillcolor="#e3f4e8"];
        store [label="Your account's storage\\n(profiles, runs,\\ndocuments, answers)"]; model [label="Model provider\\n(OpenAI)"];
        upload [label="Uploaded profile\\n(original document)", fillcolor="#f3eefa"];
        extra [label="Additional evidence\\n(your saved answers,\\nwith their questions)", fillcolor="#f3eefa"];
        snap [label="Evidence snapshot\\n(exact versions\\nused by the drafts)", fillcolor="#f3eefa"];
        browser -> app [label="HTTPS (pending)"]; app -> scout; app -> prep; scout -> boards; prep -> judge [label="review request"];
        store -> upload [style=dashed]; store -> extra [style=dashed];
        upload -> scout; upload -> prep; extra -> scout [label="applicable"]; extra -> prep [label="applicable"];
        prep -> snap [label="fixed per run"]; snap -> judge;
        scout -> ledger; prep -> ledger; judge -> ledger; ledger -> model; app -> store;
    }""", width="stretch")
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
        st.markdown("- Hosted HTTPS address (Linux deployment)\n- Linux verification\n- Hosted smoke test with synthetic "
                    "data before presenting\n- Switch paid access off after presenting\n- Sessions that survive a browser "
                    "refresh (not planned: no cookie by design)")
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

TABS = st.tabs(PAGES, key="page", on_change="rerun")
for _tab, _name in zip(TABS, PAGES):
    if _tab.open:
        with _tab:
            {"Jobs": page_jobs, "Scout": page_scout, "Preparer": page_preparer, "Judge": page_judge,
             "History & Memory": page_history, "Evaluation": page_evaluation, "Deployment": page_deployment}[_name]()
