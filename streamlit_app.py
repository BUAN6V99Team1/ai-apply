"""AI Apply: the signed-in live workspace.

Run (from the repository root; set the key only in this process's environment):

    .venv\\Scripts\\python -m streamlit run streamlit_app.py --server.address 127.0.0.1

Journey: sign in → select or upload a named profile → Find jobs (real Greenhouse/Lever boards, the Scout)
→ open a U.S. match → Prepare résumé & cover letter (the Preparer and the independent Judge) → preview and
download the documents.

Every page call goes through ``aiapply.live.Workspace``, which re-checks the session in the database before
each operation. There is no sample mode and no silent substitution: if live execution is not configured, the
page says what is missing (configuration names only for administrators). Explanations are built from recorded
events by ``aiapply.story``; no model is called to explain anything. Pages: Jobs, Scout, Preparer, Judge,
History & Memory, Evaluation, Deployment.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import streamlit as st

from aiapply.envfile import load_local_env

load_local_env()  # <repo>/.env before any configuration is read; real environment variables win

from aiapply import replay as rp  # noqa: E402
from aiapply import story as sy
from aiapply import workspace as ws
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
    html, body, [class*="css"] { font-size: 16px; }
    .block-container { max-width: 1180px; padding-top: 2.4rem; padding-bottom: 4rem; }
    h3 { margin-top: 0.4rem; }
    .eyebrow { font-size: 0.78rem; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase;
               color: #5f6368; margin: 1.4rem 0 0.2rem 0; }
    .muted { color: #5f6368; font-size: 0.92rem; }
    .chip { display:inline-block; padding: 2px 10px; border-radius: 999px; font-size: 0.82rem; font-weight: 600;
            margin: 2px 4px 2px 0; background:#eef1f5; color:#263238; }
    .chip.ok { background:#e3f4e8; color:#145a2a; } .chip.warn { background:#fdecea; color:#8a1c1c; }
    .chip.note { background:#fff4dc; color:#6b4500; } .chip.info { background:#e8eef7; color:#1f3d66; }
    .chip.pick { background:#1f3d66; color:#fff; }
    .steps { display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin: 0.3rem 0 0.8rem 0; }
    .steps .arrow { color:#9aa0a6; }
    .quote { border-left: 3px solid #c5cbd3; padding: 2px 0 2px 12px; margin: 4px 0 8px 0; }
    .del { background:#fdecea; text-decoration: line-through; padding: 0 2px; }
    .ins { background:#e3f4e8; padding: 0 2px; }
    .row-info { color:#3c4043; font-size:0.92rem; padding: 2px 0 2px 6px; }
    div[data-testid="stButton"] button[kind="tertiary"] { justify-content: flex-start; text-align: left; }
    div[data-testid="stButton"] button p { white-space: normal; text-align: left; }
    @media (max-width: 640px) { .block-container { padding-left: 1rem; padding-right: 1rem; } }
    </style>""",
    unsafe_allow_html=True,
)

PAGES = ["Jobs", "Scout", "Preparer", "Judge", "History & Memory", "Evaluation", "Deployment"]
JOB_TABS = ["Matches", "Needs your answer", "Prepared", "Dismissed"]
ss = st.session_state
APP = AppStore()


def chip(text: str, kind: str = "") -> str:
    return f'<span class="chip {kind}">{text}</span>'


def eyebrow(text: str) -> None:
    st.markdown(f'<div class="eyebrow">{text}</div>', unsafe_allow_html=True)


def money(x: float) -> str:
    return f"${x:.2f}" if x >= 0.01 or x == 0 else f"${x:.4f}"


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
             "hist_sub": "History"}.items():
    ss.setdefault(k, v)

PROFILES = W.profiles()
if ss.profile_id not in {p["profile_id"] for p in PROFILES}:
    ss.profile_id = PROFILES[0]["profile_id"]
PROFILE = next(p for p in PROFILES if p["profile_id"] == ss.profile_id)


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


# --- header -----------------------------------------------------------------------------------------------

h1, h2, h3 = st.columns([2, 3, 2], vertical_alignment="center")
h1.markdown("### AI Apply")
names = [p["name"] for p in PROFILES]
with h2:
    # The selected profile's name appears once, in this selector.
    st.selectbox("Profile", names, index=names.index(PROFILE["name"]), key="profile_pick", on_change=on_profile_pick,
                 help=None if PROFILE["kind"] == "uploaded" else "A synthetic demonstration profile (fictional person).")
with h3:
    with st.popover(f"{ACCOUNT.display_name}", icon=":material/account_circle:", width="stretch"):
        st.markdown(f"Signed in as **{ACCOUNT.display_name}** ({ACCOUNT.username})")
        st.button("Sign out", key="signout", on_click=sign_out)
PROBLEMS = runtime_problems(APP)
if test_double_active():
    st.markdown(chip("TEST DOUBLE", "note") + " This server uses offline verification doubles (fixture boards and "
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
    return {r.evidence_id: r.title for r in profile.records}


def evidence_words(refs: list[str], titles: dict[str, str]) -> str:
    out = []
    for ref in refs or []:
        eid = str(ref).split(":")[-1]
        if eid.startswith("mem-") or eid.startswith("clar-"):
            out.append("your saved answer")
        else:
            out.append(titles.get(eid, eid))
    return "; ".join(dict.fromkeys(out)) or "—"


def requirement_rows(reqs: list[dict], titles: dict[str, str], original: dict[str, dict] | None = None) -> list[dict]:
    rows = []
    for q in reqs:
        row = {"Requirement": q["requirement"], "Type": "Required" if q.get("required") else "Preferred",
               "Status": sy.requirement_status(q.get("status")), "Supporting evidence": evidence_words(q.get("evidence_refs"), titles)}
        if original is not None:
            o = original.get(q["requirement"])
            row["Changed later"] = ("Yes: " + (q.get("corrected") or "corrected")[:140]) if q.get("corrected") or \
                (o is not None and (o.get("status") != q.get("status") or bool(o.get("required")) != bool(q.get("required")))) else ""
        rows.append(row)
    return rows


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
    with st.expander("Technical details"):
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


# =========================================================================================================
# Jobs
# =========================================================================================================

def profile_section() -> None:
    eyebrow("Your profile")
    cand = W.candidate(ss.profile_id)
    row = st.container(horizontal=True)
    row.button("Hide profile" if ss.show_profile else "View profile", key="btn-view", icon=":material/person:",
               on_click=lambda: ss.update(show_profile=not ss.show_profile, show_upload=False))
    row.button("Upload profile", key="btn-upload", icon=":material/upload:",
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
        st.markdown("**Upload a profile** (.md or .txt). Sections: Contact, Education, Work experience, Projects, "
                    "Certifications, Skills. " + FORMAT_HELP)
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
        if chk.status == "invalid":
            for e in chk.errors:
                st.error(e)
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
                    pid = W.create_profile(name, chk.text, f.name)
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
                res = W.update_profile(pid, chk.text, f.name)
                ss.profile_id, ss.show_upload = pid, False
                ss.pop("profile_pick", None)
                ss.msg = ("info", "Profile updated. "
                                  + (f"{sy.plural(len(res['memory_needing_confirmation']), 'saved answer')} need your "
                                     "confirmation in History & Memory." if res["memory_needing_confirmation"] else ""))
                st.rerun()


def find_section(data: dict) -> dict | None:
    eyebrow("Find jobs")
    ov = W.search_overview(ss.profile_id) if data["search"] else None
    prev = W.preview_search()
    if not data["search"]:
        st.markdown(f"No search yet for {PROFILE['name']}."
                    + ("" if PROBLEMS else " A search reads the configured employers' job boards for U.S. roles and "
                       "assesses the promising ones against this profile."))
    elif not (data.get("counts") or {}):
        st.markdown(f"Earlier search on {sy.day(data['search']['started_at'])} (details were not recorded then).")
    else:
        rem = ov.get("remaining_candidates")
        st.markdown(f"Latest search: **{sy.day(data['search']['started_at'])}** · "
                    f"{sy.plural(ov['assessed'], 'job')} assessed"
                    + (f" · {rem} more candidate{'s' if rem != 1 else ''} not assessed yet" if rem else "")
                    + ". The Scout page shows how it decided.")
    row = st.container(horizontal=True, vertical_alignment="center")
    disabled = bool(PROBLEMS) or prev["available"] <= 0
    row.button("Find jobs", key="find-jobs", type="primary", icon=":material/search:", disabled=disabled,
               on_click=lambda: ss.update(pending=("find",)))
    if ov and ov["can_continue"]:
        row.button("Continue this search", key="continue-search", icon=":material/playlist_add:",
                   on_click=lambda: ss.update(pending=("continue",)))
    row.markdown(f'<span class="muted">Search cost limit: {money(min(prev["available"], DISCOVERY_SHARE_USD))}</span>',
                 unsafe_allow_html=True)
    with st.expander("Spending details"):
        st.markdown(f"- A search may use up to {money(DISCOVERY_SHARE_USD)}; a search plus one prepared application "
                    f"is limited to {money(JOURNEY_CAP_USD)}.\n- Your account has {money(prev['account'])} left.\n"
                    f"- The whole application has {money(prev['application'])} left.\n- Browsing, opening, downloading, "
                    "and deleting never call a model and cost nothing.")
        if ov and ov["can_continue"]:
            st.markdown(f"- Continuing this search may use up to {money(ov['discovery_available_usd'])}.")
    if PROBLEMS:
        st.warning("Searching is not available right now. Your saved applications, documents, and history remain "
                   "available.")
        if ACCOUNT.is_admin:
            with st.expander("Configuration details (administrator)"):
                for prob in PROBLEMS:
                    st.markdown(f"- {prob}")
    return ov


def job_lists(data: dict) -> dict:
    rows = data["rows"]
    matches = [r for r in rows if r["current_disposition"] == "recommended" and not r["prepared"] and not r["dismissed"]
               and not r["paused"]]
    attention = {a["posting_id"]: a for a in W.needs_attention(ss.profile_id)}
    waiting = []
    for r in rows:
        if r["prepared"] or r["dismissed"]:
            continue
        live_q = [m for m in r["memory"] if m["status"] in ("pending", "answered", "skipped")]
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
    eyebrow("Your jobs")
    L = job_lists(data)
    if ss.msg:
        getattr(st, ss.msg[0])(ss.msg[1])
    counts = {"Matches": len(L["matches"]), "Needs your answer": len(L["waiting"]), "Prepared": len(L["prepared"]),
              "Dismissed": len(L["dismissed"])}
    parts = [sy.plural(counts["Matches"], "available match", "available matches"),
             f"{counts['Needs your answer']} waiting for your answer or another look",
             sy.plural(counts["Prepared"], "prepared application")]
    st.markdown(" · ".join(parts) + (f'<br><span class="muted">{sy.plural(len(L["others"]), "assessed job")} '
                                     f'{"was" if len(L["others"]) == 1 else "were"} not a match (see the Scout page).</span>'
                                     if L["others"] else ""), unsafe_allow_html=True)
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
    st.caption(f"Showing {start + 1}–{start + len(page)} of {sy.plural(n, 'match', 'matches')}. Each was assessed by "
               "the Scout against your evidence.")
    for r in page:
        match_card(data, r)
    if pages > 1:
        nav = st.container(horizontal=True, horizontal_alignment="center", vertical_alignment="center")
        nav.button("Previous page", key="pg-prev", icon=":material/chevron_left:", disabled=ss.page_no == 0,
                   on_click=lambda: ss.update(page_no=ss.page_no - 1))
        nav.markdown(f"Page {ss.page_no + 1} of {pages}")
        nav.button("Next page", key="pg-next", icon=":material/chevron_right:", icon_position="right",
                   disabled=ss.page_no >= pages - 1, on_click=lambda: ss.update(page_no=ss.page_no + 1))


def match_card(data: dict, r: dict) -> None:
    pid = r["posting_id"]
    loc, _n = concise_location(r.get("location"))
    reason = r.get("fit_reason", "")
    short = reason if len(reason) <= 150 else reason[:147].rsplit(" ", 1)[0] + "…"
    opened = ss.sel == pid
    with st.container(border=True):
        st.markdown(f"**{r['title']}**  \n{r['employer']} · {loc}"
                    + (" · " + chip("U.S. eligibility unknown", "note") if r.get("us_location_eligibility") == "unknown" else ""),
                    unsafe_allow_html=True)
        st.markdown(f'<span class="muted">{short}</span>', unsafe_allow_html=True)
        row = st.container(horizontal=True)
        if r.get("posting_url"):
            row.link_button("Open posting", r["posting_url"], icon=":material/open_in_new:")
        row.button("Hide details" if opened else "View details", key=f"pv-{pid}", type="primary" if not opened else "secondary",
                   on_click=lambda p=pid: ss.update(sel=None if ss.sel == p else p, msg=None))
        row.button("Dismiss", key=f"dis-{pid}", on_click=dismiss, args=(r,))
        if opened:
            match_detail(data, r)


def dismiss(row: dict) -> None:
    W.dismiss(ss.profile_id, row)
    if ss.sel == row["posting_id"]:
        ss.sel = None


def match_detail(data: dict, row: dict) -> None:
    st.divider()
    prev = W.preview_preparation(ss.profile_id, data["search"]["run_id"])
    blocked = bool(PROBLEMS) or prev["available"] <= 0
    st.button("Prepare résumé & cover letter", key="prepare", type="primary", icon=":material/description:",
              disabled=blocked, on_click=lambda r=row: ss.update(pending=("prepare", r["search_dir"], r["posting_id"])))
    st.caption(f"Uses up to {money(prev['available'])} of the remaining allowance. The Preparer writes both documents, "
               "the Judge checks them, and nothing is ever submitted. Opening and reading cost nothing.")
    st.markdown(f"**Why it fits** ({row.get('fit_strength') or 'strength not recorded'}): {row.get('fit_reason', '')}")
    for fl in row.get("review_flags") or []:
        st.warning(f"Check before preparing: **{fl['requirement']}**. {fl['note']}")
    titles = record_titles(W.candidate(ss.profile_id).profile)
    if row.get("effective_requirements"):
        st.markdown("**Requirements and your evidence** (current assessment)")
        st.dataframe(requirement_rows(row["effective_requirements"], titles), hide_index=True, width="stretch")
    snap = W.posting(ss.profile_id, data["search"]["run_id"], row["posting_id"])
    if snap:
        src = snap.get("source") or {}
        locs = [x.strip() for x in (snap.get("location") or "").replace("|", ";").split(";") if x.strip()]
        st.markdown(f"**Location{'s' if len(locs) > 1 else ''}:** " + ("; ".join(locs) or "not stated")
                    + f" · {ELIGIBILITY.get(snap.get('us_location_eligibility') or row.get('us_location_eligibility'), '')}")
        with st.expander("Full job description"):
            st.caption(f"As read by the Scout{' on ' + sy.when(src['retrieved_at']) if src.get('retrieved_at') else ''}.")
            st.markdown(snap.get("text", ""))
        if src.get("application_url") and src.get("application_url") != src.get("posting_url"):
            st.link_button("Application page", src["application_url"], icon=":material/open_in_new:")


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
        status = "Question waiting" if it["kind"] == "question" else "Needs another look"
        if it["kind"] == "question" and not r.get("paused"):
            status = "Answered — ready to resume"
        with st.container(border=True):
            st.markdown(f"**{r.get('title')}** · {r.get('employer')}  \n" + chip(status, "note" if "waiting" in status or
                                                                                  "look" in status else "ok"),
                        unsafe_allow_html=True)
            st.button("Close" if opened else "Open", key=f"ans-open-{pid}", type="secondary" if opened else "primary",
                      on_click=lambda p=pid: ss.update(ans_sel=None if ss.ans_sel == p else p))
            if opened and it["kind"] == "question":
                question_panel(r)
            elif opened:
                another_look_panel(r, it.get("attention"))


def _keep_draft(cid: str) -> None:
    ss.drafts[cid] = ss.get(f"ans-{cid}", "")


def question_panel(r: dict) -> None:
    mem = [m for m in r["memory"] if m["status"] in ("pending", "answered", "skipped")]
    m = next((x for x in mem if x["status"] == "pending"), mem[0] if mem else None)
    if m is None:
        st.markdown("No open question is recorded for this job.")
        return
    who = {"scout": "the Scout", "preparer": "the Preparer"}.get(m["asked_by"], "a review of the Scout's assessment")
    st.markdown(f"**Question** (asked by {who}, {sy.day(m['asked_at'])})")
    st.markdown(f'<div class="quote">{m["question"]}</div>', unsafe_allow_html=True)
    st.markdown(f"**Why it matters:** it decides whether this requirement is met — “{m['requirement']}”. "
                "Until then the job cannot be prepared.")
    cid = m["clar_id"]
    if m["status"] == "pending":
        st.text_input("Your answer", key=f"ans-{cid}", value=ss.drafts.get(cid, ""), on_change=_keep_draft, args=(cid,))
        scope = st.radio("Applies to", ["This job only", "Any job for this profile"], horizontal=True, key=f"scope-{cid}")
        row = st.container(horizontal=True)
        text = ss.get(f"ans-{cid}") or ss.drafts.get(cid, "")
        if row.button("Save answer", key=f"save-{cid}", type="primary", disabled=not text.strip()):
            W.answer(ss.profile_id, cid, text, "job" if scope == "This job only" else "profile")
            ss.drafts.pop(cid, None)
            st.rerun()
        if row.button("Skip this question", key=f"skip-{cid}"):
            W.skip(ss.profile_id, cid)
            st.rerun()
        st.caption("Your answer is your own statement, not evidence; documents never present it as a verified fact.")
    else:
        shown = f"“{m['answer']}”" if m["status"] == "answered" else "Skipped (not used as a fact)"
        st.markdown(f"**Your answer:** {shown} · applies to {'this job' if m['scope'] == 'job' else 'any job for this profile'}. "
                    "Edit it in History & Memory.")
        st.button("Resume this job", key=f"resume-{r['posting_id']}", type="primary", disabled=bool(PROBLEMS),
                  on_click=lambda p=r["posting_id"]: ss.update(pending=("resume", p)))
        st.caption("Resuming is a paid step: the agent that asked reassesses this job with your answer.")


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
        st.markdown("**Stopped by a technical problem** — not a problem with your evidence. You can try again.")
    elif status == "held":
        st.markdown(f"**Held when saving:** {sy.humanize(o.get('held_reason'))}")
    elif ret:
        st.markdown(f"**Needs another look.** The Preparer sent the job back without making an application: "
                    f"{sy.humanize(ret.get('reason'))}")
    elif r.get("unresolved_mandatory"):
        st.markdown("**On hold:** a required qualification is not established yet: " + "; ".join(r["unresolved_mandatory"]))
    kept = o.get("drafts_kept") or []
    if kept:
        st.caption("Unreleased drafts kept: " + ", ".join(sy.doc_version(k) for k in sorted(kept)) + " (in the Preparer page).")
    run_id = (a or {}).get("run_id") or (ret or {}).get("run_id")
    if run_id:
        st.button("See what happened", key=f"att-open-{run_id}", icon=":material/visibility:",
                  on_click=lambda x=run_id: go("Preparer", view_run=x))


def prepared_tab(data: dict, L: dict) -> None:
    items = L["prepared"]
    if not items:
        st.caption("No prepared applications yet. A prepared application is a résumé and cover letter ready for your "
                   "review; nothing is ever submitted.")
        return
    for p in items:
        pid = p["identity"]
        opened = ss.open_docs == pid
        status = {"awaiting_review": "Ready for your review", "approved": "Approved by you",
                  "applied_confirmed": "You recorded applying"}.get(p.get("state"), "Saved")
        with st.container(border=True):
            st.markdown(f"**{p.get('title') or 'Application'}** · {p.get('employer') or ''}  \n"
                        f'<span class="muted">Prepared {sy.when(p["queued_at"])}</span> ' + chip(status, "ok"),
                        unsafe_allow_html=True)
            row = st.container(horizontal=True)
            row.button("Close" if opened else "Open application", key=f"open-{pid}", type="secondary" if opened else "primary",
                       icon=":material/folder_open:", on_click=lambda x=pid: ss.update(open_docs=None if ss.open_docs == x else x))
            row.button("Mark as applied", key=f"applied-{pid}", disabled=p.get("state") == "applied_confirmed",
                       on_click=lambda x=pid: ss.update(confirm_applied=x))
            row.button("Delete application", key=f"del-{pid}", icon=":material/delete:",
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
            if opened and p.get("package_usable"):
                documents_panel(Path(p["package_path"]), p)


def documents_panel(pkg_dir: Path, item: dict) -> None:
    manifest = json.loads((pkg_dir / "manifest.json").read_text(encoding="utf-8"))
    post = manifest["posting"]
    judge = manifest["independent_judge"]
    jstat = (judge.get("status") if isinstance(judge, dict) else str(judge)) or ""
    st.success("Ready for your review. Nothing has been submitted.", icon=":material/task_alt:")
    st.markdown(chip("Passed the Judge's review", "ok") if jstat.upper() == "CLEAR" else chip("Judge: " + jstat.title(), "note"),
                unsafe_allow_html=True)
    for doc, label in (("resume", "Résumé"), ("cover_letter", "Cover letter")):
        d = manifest["documents"][doc]
        path = W.document(ss.profile_id, pkg_dir / d["pdf"])
        with st.container(border=True):
            row = st.container(horizontal=True, vertical_alignment="center")
            row.markdown(f"**{label}** · {sy.plural(d['measured_pages'], 'page')}")
            safe = "".join(ch if ch.isalnum() else "_" for ch in f"{PROFILE['name']}_{post['employer']}")[:60]
            row.download_button(f"Download {label.lower()} (PDF)", path.read_bytes(), file_name=f"{doc}_{safe}.pdf",
                                mime="application/pdf", key=f"dl-{doc}-{item['identity']}", on_click="ignore",
                                icon=":material/download:")
            if st.toggle("Show text preview", key=f"pvdoc-{doc}-{item['identity']}"):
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
            row.markdown(f"**{t['title']}** · {t['employer']} <span class='muted'>dismissed {sy.day(t['dismissed_at'])}</span>",
                         unsafe_allow_html=True)
            row.button("Restore", key=f"restore-{t['posting_id']}",
                       on_click=lambda p=t["posting_id"]: W.restore(ss.profile_id, p))


def handle_pending() -> None:
    p = ss.pop("pending", None)
    if not p:
        return
    if p[0] == "find":
        r = run_with_progress(f"Finding jobs for {PROFILE['name']}", lambda cb: W.find_jobs(ss.profile_id, on_event=cb))
        if r:
            ss.sel, ss.page_no, ss.view_run, ss.focus = None, 0, None, {}
            ok = r["status"] != "stopped"
            ss.msg = ("success" if ok else "warning",
                      ("Search finished." if ok else "The search stopped early; results so far are kept.")
                      + " The Scout page shows how it decided.")
            ss.jobs_sub, ss.jobs_force = "Matches", True
    elif p[0] == "continue":
        r = run_with_progress(f"Continuing the search for {PROFILE['name']}",
                              lambda cb: W.continue_search(ss.profile_id, on_event=cb))
        if r:
            ss.msg = ("warning", sy.humanize(r["detail"])) if r.get("status") == "refused" else \
                ("success", "Search continued with candidates not assessed before; earlier results are kept.")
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
        ss.ans_sel = o.get("posting_id")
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
    profile_section()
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
        st.markdown(chip("TEST DOUBLE", "note") + " The choices in this run were written by a script for verification, "
                    "not made by a live model.", unsafe_allow_html=True)


def run_header(title: str, subtitle: str, runs: list[dict], current: dict, page: str, kinds=None) -> None:
    st.markdown(f"### {title}")
    st.markdown(f'<span class="muted">{subtitle}</span>', unsafe_allow_html=True)
    with st.container(border=True):
        a, b = st.columns([3, 2], vertical_alignment="center")
        with a:
            what = f"**{current['title']}** at **{current['employer']}**" if current.get("title") else "**Job search**"
            st.markdown(f"{what}  \n{sy.RUN_KIND.get(current['kind'], current['kind'])} · {sy.when(current['started_at'])} · "
                        f"{sy.run_outcome(current)}")
        with b:
            run_picker(runs, current, page, kinds=kinds)


# --- the decision view (Scout and Preparer) ---------------------------------------------------------------------

ICON = {sy.CHOICE: ":material/psychology:", sy.INFO: ":material/move_to_inbox:", sy.RULE: ":material/shield:"}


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
    st.markdown("#### What happened, step by step")
    st.markdown(f"{chip('Model choice', 'pick')} the {word} chose an action (select one to inspect) · "
                f"{chip('Information returned', 'info')} a tool or the Judge reported back · "
                f"{chip('Software rule', 'note')} a check enforced by code", unsafe_allow_html=True)
    left, right = st.columns([1, 1.25], gap="large")
    with left:
        n = 0
        for it in items:
            if it["kind"] == sy.CHOICE:
                n += 1
                st.button(f"{n}. {it['text']}", key=f"tl-{fkey}-{it['seq']}", icon=ICON[sy.CHOICE], width="stretch",
                          type="primary" if it["index"] == idx else "tertiary",
                          on_click=lambda i=it["index"]: ss.focus.update({fkey: i}))
            else:
                prefix = "Information returned" if it["kind"] == sy.INFO else "Software rule"
                st.markdown(f'<div class="row-info">{ICON[it["kind"]]} <b>{prefix}:</b> {it["text"]}</div>',
                            unsafe_allow_html=True)
    with right:
        d = ds[idx]
        v = sy.decision_view(d, ctx["events"])
        with st.container(border=True):
            st.markdown(f"**Decision {idx + 1} of {len(ds)}** · {v['chose']}")
            nav = st.container(horizontal=True)
            nav.button("Earlier decision", key=f"prev-{fkey}", icon=":material/chevron_left:", disabled=idx == 0,
                       on_click=lambda: ss.focus.update({fkey: idx - 1}))
            nav.button("Next decision", key=f"next-{fkey}", icon=":material/chevron_right:", icon_position="right",
                       disabled=idx == len(ds) - 1, on_click=lambda: ss.focus.update({fkey: idx + 1}))
            st.markdown("**What it learned**")
            st.markdown(v["learned"])
            st.markdown("**Options available**")
            if v["options"]:
                st.markdown(" ".join(chip(o, "pick" if o == sy.action(d.tool) else "") for o in v["options"]),
                            unsafe_allow_html=True)
                st.caption("The actions offered to the model on this turn, as recorded.")
            else:
                st.markdown(sy.NOT_RECORDED)
            st.markdown("**What it chose**")
            st.markdown(v["chose"] + (f"  \nRecorded reason: “{v['reason']}”" if v["reason"] else ""))
            st.markdown("**What happened next**")
            st.markdown("\n".join(f"- {x}" for x in v["next"]))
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
                                           key=f"art-{fkey}-{d.id}-{i}", on_click="ignore")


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
    note = (f"You selected a preparation run. This page shows how the Scout assessed **{run.get('title')}** in the "
            f"search of {sy.day((src or {}).get('started_at'))}; the Preparer's own steps are on the Preparer page.")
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
    runs = profile_runs()
    current = selected_run(runs)
    if current is None:
        st.markdown("### Scout")
        st.info(f"No run yet for {PROFILE['name']}. Find jobs on the Jobs page; the Scout's decisions then appear here.")
        return
    run_header("Scout", "Finds U.S. jobs on employers' boards and decides, job by job, whether to recommend, skip, or "
               "ask you a question.", runs, current, "scout")
    src, focus_pid, note = scout_source(current)
    if note:
        st.markdown(note)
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
    eyebrow("This search")
    m = st.columns(4)
    m[0].metric("Jobs assessed", sm["assessed"])
    m[1].metric("Recommended", sm["matches"])
    m[2].metric("Questions", sm["questions"])
    m[3].metric("Skipped", sm["skipped"])
    st.markdown(f"**Why it stopped:** {sm['stop']}")
    st.caption((f"{sm['fetched']} listings were fetched from the job boards (no model involved); the Scout read "
                f"{sm['read']} in full." if sm["fetched"] is not None else "")
               + (f" {sm['remaining']} promising candidates were not assessed." if sm["remaining"] else "")
               + " Numbers for this run only; current statuses are on the Jobs page.")
    if outcome.get("coverage"):
        with st.expander("Coverage by employer"):
            st.dataframe([{"Employer": r["employer"], "Board": "ok" if r["board_ok"] else "failed",
                           "Fetched": r["fetched"], "Outside U.S.": r["outside_us_excluded"],
                           "Offered to the Scout": r["offered_in_batches"] + r["listed_by_search"],
                           "Read": r["read_in_full"], "Assessed": r["assessed"], "Recommended": r["recommended"]}
                          for r in outcome["coverage"]], hide_index=True, width="stretch")

    assessed = results.get("results") or []
    featured = None
    if assessed:
        eyebrow("Selected job")
        all_rows = {r["posting_id"]: r for r in W.rows(ss.profile_id, src.get("search_run_id") or src["run_id"])["rows"]}
        pids = [r["posting_id"] for r in assessed]
        key = f"scoutjob-{src['run_id']}"
        default = focus_pid if focus_pid in pids else ss.get(key) if ss.get(key) in pids else \
            next((r["posting_id"] for r in assessed if r.get("disposition") == "recommended"), pids[0])
        lab = {r["posting_id"]: f"{r.get('title')} · {r.get('employer')} — "
                                f"{sy.DISPOSITION.get(r.get('disposition'), r.get('disposition'))}" for r in assessed}
        pid = st.selectbox("Job assessed in this search", pids, index=pids.index(default), format_func=lambda x: lab[x],
                           key=key + (f"-{focus_pid}" if focus_pid else ""))
        featured = scout_job(ctx, next(r for r in assessed if r["posting_id"] == pid), all_rows.get(pid), sm)
    decision_explorer(ctx, "scout", ds, featured, "Scout")


def scout_job(ctx: dict, res_row: dict, cur: dict | None, sm: dict) -> int | None:
    ev = ctx["events"]
    pid = res_row["posting_id"]
    job = sy.job_decision(ev, pid)
    titles = record_titles(W.candidate(ss.profile_id, ctx["run"].get("profile_version")).profile)
    brief = None
    if res_row.get("brief_file") and (ctx["dir"] / res_row["brief_file"]).exists():
        brief = json.loads((ctx["dir"] / res_row["brief_file"]).read_text(encoding="utf-8")).get("brief")
    original = (brief or {}).get("requirements") or (job or {}).get("record", {}).get("requirements") or []
    with st.container(border=True):
        st.markdown(f"#### {res_row.get('title')} · {res_row.get('employer')}")
        row = st.container(horizontal=True, vertical_alignment="center")
        if res_row.get("posting_url"):
            row.link_button("Open posting", res_row["posting_url"], icon=":material/open_in_new:")
        disp = (cur or {}).get("current_disposition") or res_row.get("disposition")
        row.markdown("Current status: " + chip(sy.DISPOSITION.get(disp, disp), "ok" if disp == "recommended" else "note")
                     + (" " + chip("Application prepared", "ok") if (cur or {}).get("prepared") else ""),
                     unsafe_allow_html=True)
        chk = availability_for(pid)
        if chk:
            st.markdown(f"{ICON[sy.RULE]} {sy.availability_text(chk)} " + '<span class="muted">This is a software check at '
                        "the moment an application is saved, not a model decision.</span>", unsafe_allow_html=True)
        else:
            st.markdown(f"{ICON[sy.RULE]} Posting availability check: not run yet. "
                        '<span class="muted">It runs when an application is saved.</span>', unsafe_allow_html=True)
        st.markdown("**Original Scout assessment**" + (f" ({sy.day(ctx['run'].get('started_at'))})"))
        if job:
            st.markdown(f"The Scout {job['verb']} this job"
                        + (" after reading the full posting." if job["read"] else ".")
                        + (f"  \nRecorded reason: “{sy.humanize(job['reason'])}”" if job["reason"] else ""))
        else:
            st.markdown("The Scout's decision for this job is not recorded in this run.")
        corrections = (cur or {}).get("corrections") or []
        if res_row.get("material_gap"):
            st.markdown(f"Gap noted then: {res_row['material_gap']}"
                        + ("  \n" + chip("Later reviewed — see the current assessment", "note") if corrections else ""),
                        unsafe_allow_html=True)
        if original:
            with st.expander(f"Original requirement notes ({len(original)})"):
                st.dataframe(requirement_rows(original, titles), hide_index=True, width="stretch")
        current = (cur or {}).get("effective_requirements") or []
        if current:
            st.markdown("**Current assessment**" + (f" (after {sy.plural(len(corrections), 'later review')})" if corrections else ""))
            orig = {q["requirement"]: q for q in original}
            st.dataframe(requirement_rows(current, titles, orig if corrections else None), hide_index=True, width="stretch")
            if (cur or {}).get("unresolved_mandatory"):
                st.markdown("Still unresolved: " + "; ".join(cur["unresolved_mandatory"]))
        if corrections:
            with st.expander(f"Later reviews of this assessment ({len(corrections)})"):
                for c in corrections:
                    st.markdown(f"- {sy.day(c['created_at'])} · {sy.humanize(c['note'])}")
        st.markdown("**Why an agent helps here**")
        st.markdown(sy.why_scout(ev, sm, job, original))
    return job["event"]["seq"] if job else None


# =========================================================================================================
# Preparer and Judge
# =========================================================================================================

def prep_run_for(runs: list[dict], current: dict) -> dict | None:
    if current["kind"] == "preparation":
        return current
    root = current.get("search_run_id") or current["run_id"]
    return next((r for r in runs if r["kind"] == "preparation" and r.get("search_run_id") == root), None)


def page_preparer() -> None:
    runs = profile_runs()
    current = selected_run(runs)
    st_title = "Writes the résumé and cover letter from your evidence, checks their length, asks the Judge for a " \
               "review, and decides how to respond."
    prep = prep_run_for(runs, current) if current else None
    if prep is None:
        st.markdown("### Preparer")
        st.markdown(f'<span class="muted">{st_title}</span>', unsafe_allow_html=True)
        st.info("No application has been prepared from this search yet. Open a match on the Jobs page and choose "
                "“Prepare résumé & cover letter”.")
        return
    run_header("Preparer", st_title, runs, prep, "preparer", kinds=("preparation",))
    ctx = load_run(prep)
    mode_note(ctx)
    ev = ctx["events"]
    drafts = sy.draft_contents(ev, ctx["load_json"])
    story = sy.preparer_story(ev, prep.get("status"), drafts)
    eyebrow("Outcome")
    st.markdown(f"**{story['headline']}**")
    if story["milestones"]:
        st.markdown('<div class="steps">' + '<span class="arrow">→</span>'.join(
            chip(m, "ok" if m in ("Passed review", "Saved application") else "warn" if "feedback" in m or "not" in m
                 else "info") for m in story["milestones"]) + "</div>", unsafe_allow_html=True)
    titles = record_titles(W.candidate(ss.profile_id, prep.get("profile_version")).profile)
    for v in [x for x in story["revisions"] if x["revised_version"]]:
        revision_card(v, titles)
    if story["loops"]:
        eyebrow("Feedback loops in this run")
        for lp in story["loops"]:
            st.markdown(f"- **{lp['name']}** — {lp['text']}")
        st.caption("Only loops that actually happened in this run are listed.")
    eyebrow("Why an agent helps here")
    st.markdown(sy.why_preparer(story))
    ds = [d for d in ctx["decisions"] if d.agent == "preparer"]
    featured = next((d.seq for d in ds if d.preceding and (d.preceding.get("raw") or {}).get("tool") == "request_review"
                     and ((d.preceding.get("raw") or {}).get("result") or {}).get("status") in ("blocked", "invalid")), None)
    if featured is None:
        featured = next((d.seq for d in ds if d.result and not d.result.get("ok", True)), ds[0].seq if ds else None)
    decision_explorer(ctx, "preparer", ds, featured, "Preparer")
    drafts_section(ctx, story, prep)


def revision_card(v: dict, titles: dict[str, str]) -> None:
    f = v["finding"]
    with st.container(border=True):
        st.markdown(f"#### Revision after Judge feedback · {sy.doc_version(f.get('version'))} → {sy.doc_version(v['revised_version'])}")
        st.markdown(f"**The Judge's concern** ({sy.ISSUES.get(f.get('issue_type'), 'a concern')}): “{f.get('excerpt')}”  \n"
                    f"{sy.humanize(f.get('explanation'))}")
        ev_line = (f"Cited record: {evidence_words([f['evidence_ref']], titles)} — “{f.get('source_quote')}”"
                   if f.get("evidence_ref") else "No record was cited: the Judge found none that establishes this phrase.")
        if v.get("original"):
            ev_line += f"  \nThe original sentence cited: {evidence_words(v['original']['refs'], titles)}."
        st.markdown("**Relevant evidence**  \n" + ev_line)
        if v.get("original") and v.get("revised"):
            a, rem, add, z = sy.word_diff(v["original"]["text"], v["revised"]["text"])
            st.markdown(f"**Original sentence** ({v['original']['where']})")
            st.markdown(f'<div class="quote">{a} <span class="del">{rem}</span> {z}</div>', unsafe_allow_html=True)
            st.markdown("**Revised sentence** (chosen by the Preparer)")
            st.markdown(f'<div class="quote">{a} <span class="ins">{add}</span> {z}</div>', unsafe_allow_html=True)
        elif v.get("removed"):
            st.markdown("The Preparer removed the sentence in the revision.")
        else:
            st.markdown("The exact sentences could not be matched in the saved drafts.")
        rc = v.get("recheck")
        st.markdown("**Next review:** " + (f"{sy.REVIEW.get(rc.get('status'))} for "
                                           f"{sy.pair(rc['reviewed']['resume_version'], rc['reviewed']['cover_letter_version'])}."
                                           if rc else "no later review is recorded."))


def drafts_section(ctx: dict, story: dict, prep: dict) -> None:
    renders = story["renders"]
    if not renders:
        return
    eyebrow("Draft versions and page counts")
    if prep.get("status") != "queued":
        st.caption("These drafts were not released: no passed review covers them. They are kept for inspection only; "
                   "they are not an application package.")
    final = set()
    for e in ev_queue(ctx["events"]):
        final |= {x["version"] for x in (((e.get("result") or {}).get("package") or {}).get("documents") or {}).values()}
    for e in renders:
        r = e["result"]
        row = st.container(horizontal=True, vertical_alignment="center")
        row.markdown(f"**{sy.doc_version(r['version'])}** · {sy.plural(r['measured_pages'], 'page')} · "
                     + ("within the limit" if r["within_limit"] else "over the limit")
                     + (" · " + chip("in your application", "ok") if r["version"] in final else ""), unsafe_allow_html=True)
        path = next((ctx["resolve"](a) for a in e.get("artifacts") or [] if str(a).endswith(".pdf")), None)
        if path is not None:
            row.download_button(f"Draft {sy.doc_version(r['version'])} (PDF)", path.read_bytes(),
                                file_name=f"DRAFT-{r['version']}.pdf", mime="application/pdf",
                                key=f"draft-{ctx['run']['run_id']}-{e['seq']}", on_click="ignore", type="tertiary",
                                icon=":material/download:")


def ev_queue(events: list[dict]) -> list[dict]:
    return [e for e in events if e.get("kind") == "observation" and e.get("tool") == "queue_for_review" and e.get("ok")]


def page_judge() -> None:
    runs = profile_runs()
    current = selected_run(runs)
    sub = "Checks document claims against the candidate's evidence."
    prep = prep_run_for(runs, current) if current else None
    if prep is None:
        st.markdown("### Judge")
        st.markdown(f'<span class="muted">{sub}</span>', unsafe_allow_html=True)
        st.info("The Judge reviews documents during preparation. No application has been prepared from this search yet.")
        return
    run_header("Judge", sub, runs, prep, "judge", kinds=("preparation",))
    st.caption("An independent reviewer: a separate model call with fresh input (the posting, the evidence records, and "
               "the exact documents). It does not choose tools or edit documents; software validates its output, and "
               "only a passed review lets the Preparer save the application.")
    ctx = load_run(prep)
    mode_note(ctx)
    ev = ctx["events"]
    drafts = sy.draft_contents(ev, ctx["load_json"])
    revs = sy.revisions(ev, drafts)
    rounds = sy.judge_rounds(ev, revs)
    if not rounds:
        st.info("The Judge did not review anything in this run.")
    titles = record_titles(W.candidate(ss.profile_id, prep.get("profile_version")).profile)
    for rd in rounds:
        e = rd["event"]
        kind = "ok" if rd["status"] == "clear" else "warn" if rd["status"] == "blocked" else "note"
        with st.container(border=True):
            st.markdown(f"#### {rd['title']}")
            st.markdown(chip(rd["pair"], "info") + (" " + chip("Correction request", "note") if rd["correction_of"] else ""),
                        unsafe_allow_html=True)
            st.markdown(rd["summary"])
            if rd["status"] == "invalid":
                st.markdown("What broke the rules:\n" + "\n".join(f"- {x}" for x in rd["errors"]))
                if rd["unaccepted"]:
                    with st.expander("Unaccepted reviewer output (not findings)"):
                        for f in rd["unaccepted"]:
                            st.markdown(f"- {sy.ISSUES.get(f.get('issue_type'), 'note')}: {sy.humanize(f.get('explanation'))}")
            for it in rd["items"]:
                finding_chain(it, ev, rounds, titles)
            if rd["status"] == "clear" and not rd["items"]:
                st.markdown("No claim needed changing.")
            if rd["response"] is not None and rd["status"] != "clear":
                st.markdown(f"**The Preparer's next choice:** {sy.action(rd['response'].get('tool'))}"
                            + (f" — “{sy.humanize(rd['response'].get('why'))}”" if rd['response'].get('why') else ""))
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
    eyebrow("Known limitations")
    st.markdown("A passed review does not guarantee that every claim is correct. Documented misses:")
    for m in sy.KNOWN_JUDGE_MISSES:
        here = " " + chip("this run", "warn") if m["run"] in prep["run_id"] else ""
        st.markdown(f"- **{m['incident']}**{here}: {m['text']}", unsafe_allow_html=True)
    st.caption("Agreement with independent human labels is not measured yet (see Evaluation).")


def finding_chain(it: dict, events: list[dict], rounds: list[dict], titles: dict[str, str]) -> None:
    f, v = it["finding"], it.get("revision")
    sev = "Must change" if f.get("severity") == "blocking" else "Suggestion"
    with st.container(border=True):
        st.markdown(chip(sev, "warn" if sev == "Must change" else "info") + " "
                    + chip(sy.ISSUES.get(f.get("issue_type"), "Concern"), ""), unsafe_allow_html=True)
        cols = st.columns(5)
        cols[0].markdown(f"**Claim**  \n“{f.get('excerpt') or '(whole document)'}”  \n"
                         f'<span class="muted">{sy.doc_version(f.get("version"))}</span>', unsafe_allow_html=True)
        cols[1].markdown("**Evidence**  \n" + (f"{evidence_words([f['evidence_ref']], titles)}: “{f.get('source_quote')}”"
                                               if f.get("evidence_ref") else "No record cited; none establishes it."))
        cols[2].markdown(f"**Feedback**  \n{sy.humanize(f.get('explanation'))}")
        if v and v.get("revised_version"):
            resp = f"Wrote {sy.doc_version(v['revised_version'])}" + (
                f": “{sy._short(v['revised']['text'], 110)}”" if v.get("revised") else "")
        elif f.get("severity") == "blocking":
            resp = "No revision of this claim is recorded."
        else:
            resp = "Not required (a suggestion)."
        cols[3].markdown(f"**Preparer's response**  \n{resp}")
        rc = (v or {}).get("recheck")
        cols[4].markdown("**Recheck**  \n" + (sy.REVIEW.get(rc.get("status")) if rc else "No recheck recorded."))


# =========================================================================================================
# History & Memory
# =========================================================================================================

STATUS_FILTER = {"Any outcome": None, "Ready for your review": "queued", "Needs another look": "returned_to_scout",
                 "Claims still unsupported": "needs_attention", "Search finished": "search_finished",
                 "Stopped early": "stopped", "Technical problem": "technical_failure", "Deleted": "deleted"}


def page_history() -> None:
    st.markdown("### History & Memory")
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
            what = f"**{r['title']}** at {r['employer']}" if r.get("title") else "**Job search**"
            a.markdown(f"{what}  \n{sy.RUN_KIND.get(r['kind'], r['kind'])} · {sy.when(r['started_at'])}"
                       + (f" · {names.get(r['profile_id'], 'another profile')}" if scope != "This profile" else "")
                       + "  \n" + chip(sy.run_outcome(r), "ok" if r["status"] in ("queued", "search_finished") else "note"),
                       unsafe_allow_html=True)
            with b:
                btns = st.container(horizontal=True)
                btns.button("Open run", key=f"h-open-{r['run_id']}", disabled=r["status"] == "deleted" or not r.get("dir"),
                            on_click=open_run, args=(r,), help=f"Run {r['run_id']}")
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


MEM_STATUS = {"pending": "Waiting for your answer", "answered": "Answered", "skipped": "Skipped — not used as a fact",
              "superseded": "No longer needed", "resolved_by_preference": "Settled by your search preference",
              "deleted": "Deleted"}


def memory_tab() -> None:
    st.caption("Questions the agents asked and your answers. An answer is your own statement, not evidence. Changes "
               "affect future runs only; past runs keep what they were given.")
    mem = W.memory(ss.profile_id)
    pending = [m for m in mem if m["status"] == "pending"]
    answered = [m for m in mem if m["status"] == "answered"]
    skipped = [m for m in mem if m["status"] == "skipped"]
    older = [m for m in mem if m["status"] not in ("pending", "answered", "skipped")]
    if not mem:
        st.caption("No questions yet.")
    if pending:
        st.markdown(f"#### Waiting for your answer ({len(pending)})")
        for m in pending:
            memory_card(m, editable=False)
        st.caption("Answer these on the Jobs page under Needs your answer.")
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
    who = {"scout": "the Scout", "preparer": "the Preparer"}.get(m["asked_by"], "a review of the Scout's assessment")
    with st.container(border=True):
        st.markdown(f"**{m.get('posting_title') or 'A job'}** · {m.get('posting_employer') or ''}  \n"
                    f'<span class="muted">Asked by {who} · {sy.day(m["asked_at"])}</span>', unsafe_allow_html=True)
        st.markdown(f"“{m['question']}”  \nAbout: {m['requirement']}")
        scope = "this job" if m["scope"] == "job" else "any job for this profile"
        if m["status"] == "answered":
            st.markdown(f"**Your answer:** “{m['answer']}” · applies to {scope}")
        uses = m["uses"]
        st.markdown(chip(MEM_STATUS.get(m["status"], m["status"]), "ok" if m["status"] == "answered" else "note") + " "
                    + chip(f"Reused {sy.plural(len(uses), 'time')}" if uses else "Not reused yet", "info"),
                    unsafe_allow_html=True)
        if m["needs_confirmation"]:
            st.warning(sy.humanize(m["confirmation_note"]))
            st.button("Confirm it still holds", key=f"m-conf-{cid}", on_click=lambda x=cid: W.confirm_memory(ss.profile_id, x))
        if editable:
            with st.expander("Change or delete"):
                new = st.text_input("Answer", value=m.get("answer") or "", key=f"m-ans-{cid}")
                sc = st.radio("Applies to", ["This job only", "Any job for this profile"], horizontal=True,
                              index=0 if m["scope"] == "job" else 1, key=f"m-scope-{cid}")
                x, y = st.columns(2)
                if x.button("Save change", key=f"m-save-{cid}", disabled=not new.strip()):
                    W.answer(ss.profile_id, cid, new, "job" if sc == "This job only" else "profile")
                    st.rerun()
                if y.button("Delete answer", key=f"m-del-{cid}"):
                    W.delete_memory(ss.profile_id, cid)
                    st.rerun()
        with tech():
            st.markdown(f"Question `{cid}` · asked in run `{m.get('asked_in_run') or 'not recorded'}` · profile version "
                        f"`{m['profile_version']}` · status `{m['status']}` · scope `{m['scope']}`")
            for u in uses:
                st.markdown(f"- used by the {u['agent']} in run `{u['run_id']}` at event #{u['event_seq']} ({sy.when(u['used_at'])})")
            for rv in m.get("revisions") or []:
                st.markdown(f"- revision: {json.dumps(rv, ensure_ascii=False)[:200]}")


# =========================================================================================================
# Evaluation and Deployment (project level; independent of the selected run)
# =========================================================================================================

INCIDENTS = [("INC-004", "Induced", "A mutation experiment found that no test caught an ignored Judge stop signal; fixed "
                                    "and a test added."),
             ("INC-005", "Induced", "Live Judge run with a planted leadership claim: caught and repaired; the Judge "
                                    "missed a later unrequested plural (“measured results”)."),
             ("INC-007", "Induced", "A posting closes between discovery and saving: the application is held and the "
                                    "drafts are kept."),
             ("INC-008", "Induced", "Two processes prepare the same posting: duplicate saving prevented; duplicate "
                                    "spending fixed with a preparation reservation."),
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


def _requests(path: Path) -> dict:
    t = json.loads(path.read_text(encoding="utf-8"))
    tl = t.get("timeline", [])
    return {"Preparer": sum(1 for e in tl if e.get("kind") == "tool_call" and e.get("actor") == "preparer model"),
            "Judge": sum(1 for e in tl if e.get("kind") == "review"), "outcome": (t.get("outcome") or {}).get("status")}


def page_evaluation() -> None:
    st.markdown("### Evaluation")
    st.markdown('<span class="muted">Project-level results. This page does not depend on the selected profile or run.'
                "</span>", unsafe_allow_html=True)
    eyebrow("Formal evaluation")
    st.dataframe([
        {"Requirement": "5–10 cases with expected answers written before running", "Status": "Pending"},
        {"Requirement": "Metric and pass threshold", "Status": "Pending"},
        {"Requirement": "Baseline shown next to our system", "Status": "Not measured yet"},
        {"Requirement": "Misses explained", "Status": "Pending"},
        {"Requirement": "5 independently hand-labelled Judge cases with an agreement result", "Status": "Not measured yet"},
        {"Requirement": "Deliberately break a behaviour and show the evaluation score drop", "Status": "Pending"},
        {"Requirement": "At least four documented induced incidents", "Status": "Done (INC-004, INC-005, INC-007, INC-008)"},
    ], hide_index=True, width="stretch")
    st.info("Passing unit tests shows that code paths behave as specified; it is not a measure of model accuracy. A test "
            "that catches a code mutation is different evidence from an evaluation score that drops.")
    eyebrow("Development evidence")
    pkg = REPO_ROOT / "evidence/workspace/LIVE-dana-package-20261127/summary.json"
    if pkg.exists():
        s = json.loads(pkg.read_text(encoding="utf-8"))
        with st.container(border=True):
            st.markdown("**First real job, end to end** (Global Operations Associate at Flexport, synthetic profile)")
            st.markdown('<div class="steps">' + '<span class="arrow">→</span>'.join(chip(x, "info") for x in (
                "Real job board", "Scout recommended", "Preparer drafted", "Judge: changes needed", "Preparer revised",
                "Judge: passed", "Availability check: open", "Ready for review")) + "</div>", unsafe_allow_html=True)
            st.markdown(f"{s['outcome']['requests']} requests, ${s['outcome']['known_usd']} for the successful attempt; "
                        f"${s['spend']['journey_total_usd']} of the ${s['spend']['journey_cap_usd']:.2f} journey limit "
                        "including the search and two earlier attempts. One Judge miss was found by manual checking "
                        "(INC-013).")
    st.markdown("**Measured live costs**")
    st.dataframe([{"Run": a, "Requests": b, "Known cost": c, "Result": d} for a, b, c, d in LIVE_COSTS],
                 hide_index=True, width="stretch")
    eyebrow("Known misses and incidents")
    st.dataframe([{"Incident": a, "Kind": b, "What happened": c} for a, b, c in INCIDENTS], hide_index=True, width="stretch")
    eyebrow("Deliberate failure tests")
    before = {p: _requests(REPO_ROOT / f"evidence/m3/concurrent-queue/{p}/trace.json") for p in ("proc-a", "proc-b")}
    after = {p: json.loads((REPO_ROOT / f"evidence/m3/concurrent-reserved/{p}.summary.json").read_text(encoding="utf-8"))
             for p in ("proc-a", "proc-b")}
    st.markdown("**Two processes prepare the same posting (INC-008)**")
    st.dataframe([*[{"Experiment": "Before the fix", "Process": p, "Preparer requests": v["Preparer"],
                     "Judge requests": v["Judge"], "Outcome": sy.RUN_STATUS.get(v["outcome"], v["outcome"])}
                    for p, v in before.items()],
                  *[{"Experiment": "After the reservation fix", "Process": p,
                     "Preparer requests": a["request_attempts"]["preparer"], "Judge requests": a["request_attempts"]["judge"],
                     "Outcome": sy.RUN_STATUS.get(a["status"], str(a["status"]).replace("_", " "))} for p, a in after.items()]],
                 hide_index=True, width="stretch")
    exa = rp.availability_example()
    cap, chk = exa["capture"], exa["check"]
    st.markdown("**A posting that looks open but is closed (saved real observation)**")
    st.markdown(f"The employer's careers page answered HTTP {cap['employer_page']['status']} (a generic page), while the "
                f"official posting endpoint answered HTTP {cap['official_posting_endpoint']['status']}. The availability "
                f"check classified the posting as **{chk['result']}** ({sy.when(chk['checked_at'])}).")


def page_deployment() -> None:
    st.markdown("### Deployment")
    st.markdown('<span class="muted">How the application is built, and what is still pending.</span>', unsafe_allow_html=True)
    eyebrow("Architecture")
    st.graphviz_chart("""digraph G {
        rankdir=LR; bgcolor="transparent"; node [shape=box, style="rounded,filled", fillcolor="#eef1f5", color="#9aa0a6",
        fontname="Helvetica", fontsize=11]; edge [color="#5f6368", fontname="Helvetica", fontsize=9];
        browser [label="Browser\\n(sign in)"]; app [label="Workspace app\\n(session checked\\non every action)"];
        scout [label="Scout\\n(tool-selecting agent)", fillcolor="#e8eef7"];
        prep [label="Preparer\\n(tool-selecting agent)", fillcolor="#e8eef7"];
        judge [label="Judge\\n(independent reviewer)", fillcolor="#fff4dc"];
        boards [label="Employer job boards\\n(Greenhouse, Lever;\\nread-only)"]; ledger [label="Spending protection\\n(reserve before\\nevery model call)", fillcolor="#e3f4e8"];
        store [label="Your account's storage\\n(profiles, runs,\\ndocuments, answers)"]; model [label="Model provider\\n(OpenAI)"];
        browser -> app [label="HTTPS (pending)"]; app -> scout; app -> prep; scout -> boards; prep -> judge [label="review request"];
        scout -> ledger; prep -> ledger; judge -> ledger; ledger -> model; app -> store;
    }""", width="stretch")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Sign-in** — Accounts are assigned by the course operator; there is no public registration. "
                    "Passwords are stored only as Argon2id hashes. Each sign-in creates a random session that the server "
                    "checks before every action; signing out ends it, and repeated failures are slowed down.")
        st.markdown("**Account isolation** — Every account has its own profiles, searches, documents, and answers. Two "
                    "accounts using the same synthetic profile still see only their own work.")
        st.markdown("**Storage** — Each account has its own database and folder on the server, outside the code "
                    "repository. Deleting an application removes its files but keeps the spending record.")
    with c2:
        st.markdown("**API secrets** — The model key lives only in the server's environment. It is never shown in the "
                    "app, written to files, or sent to the browser.")
        led = W.spending()
        st.markdown(f"**Spending protection** — Before each model request, its worst-case cost is reserved against "
                    f"several limits at once: {money(JOURNEY_CAP_USD)} per search plus one application (the search "
                    f"itself up to {money(DISCOVERY_SHARE_USD)}), {money(ADDITIONAL_PREPARATION_CAP_USD)} for each further "
                    f"application from a search, your account's allowance ({money(led['account_allowance'])}), and the "
                    "whole application's allowance. A request that does not fit is never sent; uncertain costs stay "
                    "charged.")
    eyebrow("Status")
    a, b = st.columns(2)
    with a:
        st.markdown("**Implemented**")
        st.markdown("- Assigned accounts, server-side sessions, account isolation\n- Real job boards (read-only) with "
                    "U.S. filtering\n- Scout, Preparer, and Judge with spending protection\n- Clarification memory you "
                    "can view and edit\n- Release-time posting availability check\n- Browsing, downloads, and history "
                    "without model calls")
    with b:
        st.markdown("**Pending**")
        st.markdown("- Hosted HTTPS address (Linux deployment)\n- Linux verification\n- Hosted smoke test with synthetic "
                    "data before presenting\n- Switch paid access off after presenting\n- Sessions that survive a browser "
                    "refresh (not planned: no cookie by design)")
    if ACCOUNT.is_admin:
        eyebrow("Administrator")
        with st.container(border=True):
            on = APP.paid_enabled()
            st.dataframe([{"Item": "Paid execution switch", "Status": "On" if on else "Off"},
                          {"Item": "Model key on this server", "Status": "Present" if os.environ.get("OPENAI_API_KEY") else "Absent"},
                          {"Item": "Verification doubles active", "Status": "Yes" if test_double_active() else "No"},
                          {"Item": "Configured live job boards", "Status": ", ".join(live_employers())},
                          {"Item": "Account spend", "Status": money(led["account"]["charged_usd"])},
                          {"Item": "Application spend", "Status": money(led["application"]["charged_usd"])}],
                         hide_index=True, width="stretch")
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
