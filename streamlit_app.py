"""AI Apply: the signed-in live workspace.

Run (from the repository root; set the key only in this process's environment):

    .venv\\Scripts\\python -m streamlit run streamlit_app.py --server.address 127.0.0.1

Journey: sign in → select or upload a named profile → Find jobs (real Greenhouse/Lever boards, the Scout)
→ preview a U.S. posting → select it → Prepare application (the Preparer and the independent Judge) →
preview and download the résumé and cover letter.

Every page call goes through ``aiapply.live.Workspace``, which re-checks the session in the database
before each operation. There is no sample mode and no silent substitution: if live execution is not
configured, the page says exactly what is missing. Accounts are assigned by the operator
(``python -m aiapply.admin``). Pages: Jobs, Scout, Preparer, Judge, History & Memory, Evaluation, Deployment.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import streamlit as st

from aiapply.envfile import load_local_env

load_local_env()  # <repo>/.env before any configuration is read; real environment variables win

from aiapply import activity as act  # noqa: E402
from aiapply import explain as ex
from aiapply import replay as rp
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
    .block-container { max-width: 1280px; padding-top: 3.2rem; }
    .tag { display:inline-block; padding:1px 9px; border-radius:6px; font-weight:600; font-size:0.82rem; }
    .live { background:#e3f4e8; color:#145a2a; } .scripted { background:#fdf0dc; color:#7a4b00; }
    .det { background:#e8eef7; color:#1f3d66; } .warn { background:#fde8e8; color:#8a1c1c; }
    .seeded { background:#f1e6f7; color:#5a2a73; }
    .muted { color:#5f6368; font-size:0.88rem; }
    .cell { font-size:0.92rem; line-height:1.3; }
    div[data-testid="stRadio"] > div[role="radiogroup"] { gap: 0.3rem 1.1rem; }
    </style>""",
    unsafe_allow_html=True,
)

TABLE_COLS = [2.4, 1.7, 1.8, 3.9, 1.5, 1.6, 1.6, 1.6]  # wide enough that the row buttons are not truncated
PAGES = ["Jobs", "Scout", "Preparer", "Judge", "History & Memory", "Evaluation", "Deployment"]
ss = st.session_state
APP = AppStore()


def tag(text: str, kind: str) -> str:
    return f'<span class="tag {kind}">{text}</span>'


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
for k, v in {"page": "Jobs", "profile_id": "dana-whitcombe", "sel": None, "preview": None, "page_no": 0,
             "view_run": None, "msg": None, "show_profile": False, "show_upload": False, "open_docs": None,
             "confirm_delete": None, "confirm_applied": None}.items():
    ss.setdefault(k, v)

PROFILES = W.profiles()
if ss.profile_id not in {p["profile_id"] for p in PROFILES}:
    ss.profile_id = PROFILES[0]["profile_id"]
PROFILE = next(p for p in PROFILES if p["profile_id"] == ss.profile_id)


def on_profile_pick() -> None:
    ss.profile_id = next(p["profile_id"] for p in PROFILES if p["name"] == ss.profile_pick)
    for k in ("sel", "preview", "view_run", "msg", "open_docs", "confirm_delete", "confirm_applied"):
        ss[k] = None
    ss.page_no = 0
    ss.show_profile = ss.show_upload = False


# --- top bar ------------------------------------------------------------------------------------------------

a, b, c = st.columns([3, 4, 2])
a.markdown("### AI Apply")
names = [p["name"] for p in PROFILES]
with b:
    # The selected profile's name appears once, in this selector (plus a short note for synthetic profiles).
    st.selectbox("Profile", names, index=names.index(PROFILE["name"]), key="profile_pick", on_change=on_profile_pick,
                 help=None if PROFILE["kind"] == "uploaded" else "Synthetic demonstration profile (fictional).")
with c:
    st.markdown(f"<span class='muted'>Signed in as **{ACCOUNT.display_name}** ({ACCOUNT.username})</span>",
                unsafe_allow_html=True)
    st.button("Sign out", key="signout", on_click=sign_out)
PROBLEMS = runtime_problems(APP)
if test_double_active():
    st.markdown(tag("TEST DOUBLE", "scripted") + " This server uses offline verification doubles (fixture boards and "
                "scripted model outputs). Results are not real jobs or model decisions.", unsafe_allow_html=True)
st.radio("Section", PAGES, key="page", horizontal=True, label_visibility="collapsed")


# =========================================================================================================
# Shared helpers
# =========================================================================================================

def money(x: float) -> str:
    return f"${x:.2f}" if x >= 0.01 or x == 0 else f"${x:.4f}"


def pdf_text_preview(path: Path, key: str) -> None:
    from pypdf import PdfReader
    pages = PdfReader(str(path)).pages
    st.caption(f"{len(pages)} page(s). Text of each page; download the PDF for the layout.")
    for i, page in enumerate(pages, 1):
        st.text_area(f"Page {i}", page.extract_text() or "", height=240, disabled=True, key=f"{key}-p{i}")


def show_profile(cand) -> None:
    prof = cand.profile
    st.caption(f"Profile version `{prof.version}` · {len(prof.records)} evidence records. The agents may use only "
               "these records; contact details are kept apart and never sent to the model.")
    for section, title in [("work", "Experience"), ("education", "Education"), ("project", "Projects"),
                           ("certification", "Certifications"), ("skill", "Skills")]:
        recs = [r for r in prof.records if r.section == section]
        if recs:
            st.markdown(f"**{title}**")
            for r in recs:
                body = "\n".join(l for l in r.text.splitlines() if not l.startswith("### "))
                st.markdown((f"*{r.title}* `{r.evidence_id}`  \n" if section != "skill" else f"`{r.evidence_id}` ") + body)
    with st.expander("Contact (printed on your documents only; never sent to the model)"):
        for k, v in prof.contact.items():
            st.write(f"{k}: {v}")


def live_status(r: dict) -> None:
    mode = r.get("mode")
    st.markdown(tag("TEST DOUBLE" if mode != "live" else "LIVE", "scripted" if mode != "live" else "live"),
                unsafe_allow_html=True)


def run_with_progress(label: str, fn):
    with st.status(label, expanded=True) as status:
        box = st.empty()
        shown: list[str] = []

        def on_event(e):
            d = act.describe(e, {})
            if d:
                shown.append(d[1])
                box.markdown("\n".join(f"- {x}" for x in shown[-8:]))
        try:
            out = fn(on_event)
        except ConfigProblem as exc:
            status.update(label="Not started: live execution is not available", state="error")
            ss.msg = ("error", str(exc))
            return None
        status.update(label=f"{label} finished", state="complete")
        return out


# =========================================================================================================
# Jobs
# =========================================================================================================

def profile_and_upload() -> None:
    cand = W.candidate(ss.profile_id)
    c1, c2, c3 = st.columns([1, 1, 2])
    c1.button("View profile", key="btn-view", on_click=lambda: ss.update(show_profile=not ss.show_profile,
                                                                         show_upload=False))
    c2.button("Upload profile", key="btn-upload", on_click=lambda: ss.update(show_upload=not ss.show_upload,
                                                                             show_profile=False))
    with c3:
        prev = W.preview_search()
        disabled = bool(PROBLEMS) or prev["available"] <= 0
        st.button("Find jobs", key="find-jobs", type="primary", disabled=disabled,
                  on_click=lambda: ss.update(pending=("find",)))
        st.caption(f"Search cost limit: {money(prev['available'])}")
        with st.expander("Balances"):
            st.markdown(f"- This search: up to {money(DISCOVERY_SHARE_USD)} (a search plus one package: "
                        f"{money(JOURNEY_CAP_USD)})\n- Your account: {money(prev['account'])} left\n"
                        f"- Whole application: {money(prev['application'])} left")
    if PROBLEMS:
        st.warning("Searching is not available right now. Your saved applications, documents, and history remain "
                   "available.")
        if ACCOUNT.is_admin:
            with st.expander("Configuration details (administrator)"):
                for prob in PROBLEMS:
                    st.markdown(f"- {prob}")
    if ss.show_profile:
        with st.container(border=True):
            show_profile(cand)
            vers = W.profile_versions(ss.profile_id)
            st.caption("Versions kept for historical runs: " + ", ".join(f"`{v['version']}` ({v['created_at'][:10]})"
                                                                          for v in vers))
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
        st.markdown(f"Parsed: {len(chk.profile.records)} evidence records, version `{chk.version}`. Check them before "
                    "saving:")
        with st.expander("Parsed evidence records"):
            for r in chk.profile.records:
                st.markdown(f"`{r.evidence_id}` *{r.title}*")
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
                ss.msg = ("info", f"Updated to version {res['new_version']}. "
                                  + (f"{len(res['memory_needing_confirmation'])} saved answer(s) need your confirmation "
                                     "in History & Memory." if res["memory_needing_confirmation"] else ""))
                st.rerun()


STOP_TEXT = {
    "target_reached": "The target of {target} matches was reached.",
    "candidates_exhausted": "No promising candidates remain in the configured boards.",
    "model_judged_rest_irrelevant": "The Scout judged the remaining candidates not worth reading.",
    "model_finished": "The Scout ended the search before the target.",
    "budget_limit": "The search's spending limit was reached.",
    "step_limit": "The search's step limit was reached.",
    "technical_failure": "A technical failure stopped the search.",
    "paid_execution_off": "Paid execution was switched off.",
    "invalid_actions": "The search stopped after repeated invalid actions.",
    "output_limit": "A model response was cut off at its output limit, so the search stopped without acting on it.",
}


def search_summary(data: dict) -> dict | None:
    if not data["search"]:
        st.info(f"No search yet for {PROFILE['name']}."
                + ("" if PROBLEMS else " Find jobs searches the configured employers' job boards for U.S. roles."))
        return None
    ov = W.search_overview(ss.profile_id)
    if not (data.get("counts") or {}):  # migrated pre-account run: counts were never recorded
        st.markdown(f"<span class='muted'>Earlier search {data['search']['started_at'][:10]} (migrated; details were not "
                    "recorded then).</span>", unsafe_allow_html=True)
        return ov
    stop = STOP_TEXT.get(ov.get("stop_category") or "", ov.get("stop_category") or "").format(target=ov["target"])
    rem = ov.get("remaining_candidates")
    st.markdown(f"**{ov['matches']} match{'es' if ov['matches'] != 1 else ''} found across {ov['employers']} "
                f"employer{'s' if ov['employers'] != 1 else ''}.** <span class='muted'>{stop}"
                + (f" {rem} promising candidate{'s' if rem != 1 else ''} not yet assessed." if rem else "")
                + " Details: Scout tab.</span>", unsafe_allow_html=True)
    if ov["can_continue"]:
        st.button(f"Continue search (up to {money(ov['discovery_available_usd'])} left of this search's limit)",
                  key="continue-search", on_click=lambda: ss.update(pending=("continue",)))
    return ov


def recommendations_table(recs: list[dict]) -> None:
    n = len(recs)
    pages = max(1, -(-n // PAGE_SIZE))
    ss.page_no = min(ss.page_no, pages - 1)
    start = ss.page_no * PAGE_SIZE
    page = recs[start:start + PAGE_SIZE]
    st.markdown(f"**Recommended jobs** · showing {start + 1 if n else 0}–{start + len(page)} of {n} assessed matches")
    with st.container(height=470, border=True):
        hdr = st.columns(TABLE_COLS)
        for col, label in zip(hdr, ["Title", "Employer", "Location", "Why it fits", "Posting", "Preview", "Select",
                                    "Dismiss"]):
            col.markdown(f"**{label}**")
        for r in page:
            pid = r["posting_id"]
            cols = st.columns(TABLE_COLS)
            cols[0].markdown(f"<div class='cell'>{r['title']}</div>", unsafe_allow_html=True)
            cols[1].markdown(f"<div class='cell'>{r['employer']}</div>", unsafe_allow_html=True)
            el = r.get("us_location_eligibility")
            loc, _n = concise_location(r.get("location"))
            cols[2].markdown(f"<div class='cell'>{loc}"
                             + (f"<br>{tag('U.S. eligibility unknown', 'warn')}" if el == "unknown" else "")
                             + "</div>", unsafe_allow_html=True)
            reason = r.get("fit_reason", "")
            reason = reason if len(reason) <= 130 else reason[:127].rsplit(" ", 1)[0] + "…"
            unconfirmed = [fl["requirement"] for fl in r.get("review_flags") or []] + (r.get("required_unconfirmed") or [])
            cols[3].markdown(f"<div class='cell'>{reason}"
                             + (f"<br>{tag('Check: ' + unconfirmed[0][:60], 'warn')}" if unconfirmed else "")
                             + "</div>", unsafe_allow_html=True)
            if r.get("posting_url"):
                cols[4].link_button("Open ↗", r["posting_url"])
            else:
                cols[4].markdown("<span class='muted'>saved only</span>", unsafe_allow_html=True)
            cols[5].button("Preview", key=f"pv-{pid}", on_click=lambda p=pid: ss.update(preview=p))
            chosen = ss.sel == pid
            cols[6].button("Selected ✓" if chosen else "Select", key=f"sel-{pid}", type="primary" if chosen else "secondary",
                           on_click=lambda p=pid: ss.update(sel=p, preview=p, msg=None))
            cols[7].button("Dismiss", key=f"dis-{pid}", on_click=dismiss, args=(r,))
    a, b, c = st.columns([1, 3, 1])
    a.button("← Previous", key="pg-prev", disabled=ss.page_no == 0, on_click=lambda: ss.update(page_no=ss.page_no - 1))
    b.markdown(f"<div style='text-align:center'>Page {ss.page_no + 1} of {pages}</div>", unsafe_allow_html=True)
    c.button("Next →", key="pg-next", disabled=ss.page_no >= pages - 1, on_click=lambda: ss.update(page_no=ss.page_no + 1))


def dismiss(row: dict) -> None:
    W.dismiss(ss.profile_id, row)
    if ss.sel == row["posting_id"]:
        ss.sel = None
    if ss.preview == row["posting_id"]:
        ss.preview = None


def posting_preview(data: dict) -> None:
    if not ss.preview:
        return
    row = next((r for r in data["rows"] if r["posting_id"] == ss.preview), None)
    snap = W.posting(ss.profile_id, data["search"]["run_id"], ss.preview) if row else None
    if not snap:
        return
    with st.container(border=True):
        a, b = st.columns([5, 1])
        a.markdown(f"#### {snap.get('title')} · {snap.get('employer')}")
        b.button("Close preview", key="pv-close", on_click=lambda: ss.update(preview=None))
        src = snap.get("source") or {}
        locs = [x.strip() for x in (snap.get("location") or "").replace("|", ";").split(";") if x.strip()]
        st.markdown(f"**Location{'s' if len(locs) > 1 else ''}:** " + ("; ".join(locs) or "not stated")
                    + f" · {ELIGIBILITY.get(snap.get('us_location_eligibility') or row.get('us_location_eligibility'), '')}")
        if row.get("disposition") == "recommended":
            st.markdown(f"**Why it fits ({row.get('fit_strength', '–')}):** {row.get('fit_reason', '')}"
                        + (f"  \n**Material gap:** {row['material_gap']}" if row.get("material_gap") else ""))
            for fl in row.get("review_flags") or []:
                st.warning(f"Unresolved mandatory qualification: **{fl['requirement']}**. {fl['note']}")
            brief = W.brief(ss.profile_id, row)
            if brief and brief.get("requirements"):
                with st.expander("The Scout's requirement assessment"):
                    st.table([{"Requirement": q["requirement"], "Required": "yes" if q.get("required") else "preferred",
                               "Status": q["status"].replace("_", " "),
                               "Evidence": ", ".join(x.split(":")[-1] for x in q.get("evidence_refs") or []) or "—"}
                              for q in brief["requirements"]])
        st.markdown(f"<span class='muted'>Posting text as read by the Scout"
                    f"{' at ' + src['retrieved_at'] if src.get('retrieved_at') else ''} "
                    f"({src.get('retrieval', snap.get('source_label', 'saved posting'))}).</span>", unsafe_allow_html=True)
        l1, l2, _ = st.columns([1, 1, 3])
        if src.get("posting_url"):
            l1.link_button("Employer posting ↗", src["posting_url"])
        if src.get("application_url") and src.get("application_url") != src.get("posting_url"):
            l2.link_button("Application page ↗", src["application_url"])
        with st.container(height=360):
            st.markdown(snap.get("text", ""))


def prepare_panel(data: dict, recs: list[dict]) -> None:
    row = next((r for r in recs if r["posting_id"] == ss.sel), None)
    st.markdown("#### Prepare application")
    if row is None:
        st.button("Prepare application", key="prepare", disabled=True)
        st.caption("Select a recommended job above. Selecting or previewing makes no model call.")
        return
    prev = W.preview_preparation(ss.profile_id, data["search"]["run_id"])
    st.markdown(f"For: **{row['title']}** at **{row['employer']}**")
    for fl in row.get("review_flags") or []:
        st.warning(f"Unresolved mandatory qualification: **{fl['requirement']}**. {fl['note']} "
                   f"(flagged {fl['created_at'][:10]} by {fl['source']}; the Scout's original assessment is unchanged.)")
    for q in row.get("required_unconfirmed") or []:
        st.warning(f"Hard requirement not confirmed by your evidence: **{q}**.")
    st.caption(prev.get("policy", "") + f" Available now: {money(prev['available'])}.")
    st.button("Prepare application", key="prepare", type="primary", disabled=bool(PROBLEMS) or prev["available"] <= 0,
              on_click=lambda r=row: ss.update(pending=("prepare", r["search_dir"], r["posting_id"])))


def handle_pending() -> None:
    p = ss.pop("pending", None)
    if not p:
        return
    if p[0] == "find":
        r = run_with_progress(f"Finding jobs for {PROFILE['name']}",
                              lambda cb: W.find_jobs(ss.profile_id, on_event=cb))
        if r:
            ss.sel = ss.preview = None
            ss.page_no = 0
            ss.view_run = None
            kind = "success" if r["status"] != "stopped" else "warning"
            ss.msg = (kind, ("Search finished." if kind == "success" else "Search stopped early; results so far are kept.")
                      + " Its decisions are available in the Scout tab.")
    elif p[0] == "continue":
        r = run_with_progress(f"Continuing the search for {PROFILE['name']}",
                              lambda cb: W.continue_search(ss.profile_id, on_event=cb))
        if r:
            ss.msg = ("warning", r["detail"]) if r.get("status") == "refused" else \
                ("success", "Search continued from candidates not yet assessed; earlier results are kept.")
    elif p[0] == "prepare":
        r = run_with_progress("Preparing the application", lambda cb: W.prepare(ss.profile_id, p[1], p[2], on_event=cb))
        report_preparation(r)
    elif p[0] == "resume":
        r = run_with_progress("Resuming the paused job", lambda cb: W.resume_job(ss.profile_id, p[1], on_event=cb))
        if r:
            if r.get("status") in ("refused", "needs_answer"):
                ss.msg = ("warning", r["detail"])
            elif "counts" in r:
                ss.msg = ("success", "The Scout reassessed the job with your answer; see the list above and the Scout tab.")
            else:
                report_preparation(r)


def report_preparation(r: dict | None) -> None:
    if not r:
        return
    st_ = r["status"]
    o = r.get("outcome") or {}
    if st_ == "existing_package":
        ss.msg = ("success", f"Opened the saved application · $0 new spend · prepared {r['existing']['queued_at']}. "
                             "No model was called.")
        ss.open_docs = r["existing"]["identity"]
    elif st_ == "queued":
        ss.msg = ("success", "Prepared: the résumé and cover letter are ready for your review (an unapproved draft; "
                             "nothing was submitted). Its decisions are available in the Scout, Preparer, and Judge tabs.")
        ss.open_docs, ss.sel = o.get("posting_id"), None
    elif st_ == "needs_attention":
        ss.msg = ("warning", "Needs attention: the independent judge still found unsupported claims after its last "
                             "allowed review. The drafts are kept; see Needs attention below.")
    elif st_ == "technical_failure":
        ss.msg = ("error", f"Technical failure ({o.get('stop_reason')}): {r['detail']}. This is not an evidence problem; "
                           "drafts are kept and you can try again.")
    elif st_ == "needs_answer":
        ss.msg = ("warning", "The Preparer asked you a question; answer it under Needs your answer.")
    elif st_ == "held":
        ss.msg = ("warning", f"Held, not prepared: {o.get('held_reason')}")
    elif st_ in ("stopped_budget",):
        ss.msg = ("warning", f"Stopped because the spending limit was reached: {r['detail']}. Drafts are kept.")
    else:
        ss.msg = ("warning", f"{st_}: {r.get('detail')}")


def needs_answer_section(data: dict) -> None:
    rows = [r for r in data["rows"] if r["paused"] or r.get("current_disposition") in ("needs_answer", "held")
            or (r["memory"] and any(m["asked_by"] == "preparer" for m in r["memory"]) and not r["prepared"]
                and r["disposition"] == "recommended")]
    rows = [r for r in rows if not r["prepared"] and not r["dismissed"] and r.get("current_disposition") != "skipped"
            and not r.get("returned_by_preparer")]  # a returned job is shown under Needs attention
    if not rows:
        return
    st.markdown("#### Needs your answer")
    for r in rows:
        with st.container(border=True):
            st.markdown(f"**{r['title']}** · {r['employer']}"
                        + (" · not eligible to prepare yet" if r.get("current_disposition") in ("needs_answer", "held") else ""))
            if r.get("unresolved_mandatory"):
                st.markdown("Unresolved hard requirement(s): " + "; ".join(r["unresolved_mandatory"]))
            for c in r.get("corrections") or []:
                st.caption(f"Review note ({c['created_at'][:10]}, {c['source']}): {c['note']}")
            for m in r["memory"]:
                st.markdown(f"Question from the {m['asked_by'].title()} ({m['asked_at'][:16].replace('T', ' ')}): "
                            f"“{m['question']}”  \n<span class='muted'>About: {m['requirement']}</span>",
                            unsafe_allow_html=True)
                if m["status"] == "resolved_by_preference":
                    st.markdown(f"Settled by your search preference: {m.get('confirmation_note') or ''} (not an answer "
                                "from you; never used as a document claim).")
                    continue
                if m["status"] == "pending":
                    ans = st.text_input("Your answer", key=f"ans-{m['clar_id']}")
                    scope = st.radio("Applies to", ["This job only", "Any job for this profile"], horizontal=True,
                                     key=f"scope-{m['clar_id']}")
                    a, b = st.columns([1, 1])
                    if a.button("Save answer", key=f"save-{m['clar_id']}", disabled=not ans.strip()):
                        W.answer(ss.profile_id, m["clar_id"], ans, "job" if scope == "This job only" else "profile")
                        st.rerun()
                    if b.button("Skip this question", key=f"skip-{m['clar_id']}"):
                        W.skip(ss.profile_id, m["clar_id"])
                        st.rerun()
                    st.caption("This job is paused until you answer or skip. Answering makes no model call.")
                else:
                    shown = f"“{m['answer']}”" if m["status"] == "answered" else "skipped (not used as a fact)"
                    st.markdown(f"Saved: {shown} · {m['scope']} scope · candidate-provided assertion. "
                                "Edit or delete it in History & Memory.")
            if not r["paused"]:
                st.button("Resume this job", key=f"resume-{r['posting_id']}", disabled=bool(PROBLEMS),
                          on_click=lambda p=r["posting_id"]: ss.update(pending=("resume", p)))
                st.caption("Resuming is a paid action: the agent that asked reassesses this job with your answer.")


def documents_panel(pkg_dir: Path, item: dict) -> None:
    manifest = json.loads((pkg_dir / "manifest.json").read_text(encoding="utf-8"))
    post = manifest["posting"]
    st.markdown(f"**{post['title']} · {post['employer']}** · profile **{PROFILE['name']}** "
                f"(`{manifest['profile_version']}`) · run `{manifest['workflow_run_id']}` · "
                f"judge {manifest['independent_judge']['status'] if isinstance(manifest['independent_judge'], dict) else manifest['independent_judge']}")
    st.caption(manifest["approval"])
    for doc, label in (("resume", "Résumé"), ("cover_letter", "Cover letter")):
        d = manifest["documents"][doc]
        path = W.document(ss.profile_id, pkg_dir / d["pdf"])
        a, b = st.columns([3, 2])
        a.markdown(f"**{label}** · {d['version']} · {d['measured_pages']} page(s)")
        safe = "".join(ch if ch.isalnum() else "_" for ch in f"{PROFILE['name']}_{post['employer']}")[:60]
        b.download_button(f"Download {label.lower()} (PDF)", path.read_bytes(), file_name=f"{doc}_{safe}.pdf",
                          mime="application/pdf", key=f"dl-{doc}-{item['identity']}", on_click="ignore")
        if st.toggle("Preview", key=f"pvdoc-{doc}-{item['identity']}"):
            pdf_text_preview(path, f"pp-{doc}-{item['identity']}")


def prepared_section() -> None:
    items = W.prepared(ss.profile_id)
    st.markdown("#### Prepared applications")
    if not items:
        st.caption("None yet. Prepared means the documents are ready for your review; nothing is ever submitted.")
        return
    hdr = st.columns([3, 2, 2, 2, 1.5, 1.5, 1.7])
    for col, label in zip(hdr, ["Title", "Employer", "Prepared", "Status", "Documents", "Applied?", "Delete"]):
        col.markdown(f"**{label}**")
    for p in items:
        pid = p["identity"]
        cols = st.columns([3, 2, 2, 2, 1.5, 1.5, 1.7])
        cols[0].markdown(p.get("title") or pid)
        cols[1].markdown(p.get("employer") or "")
        cols[2].markdown(p["queued_at"][:16].replace("T", " "))
        status = {"awaiting_review": "Ready for your review", "approved": "Approved by you",
                  "applied_confirmed": "You confirmed applying"}.get(p.get("state"), p.get("state"))
        cols[3].markdown(status)
        cols[4].button("Open documents", key=f"open-{pid}",
                       on_click=lambda x=pid: ss.update(open_docs=None if ss.open_docs == x else x))
        cols[5].button("Mark applied", key=f"applied-{pid}", disabled=p.get("state") == "applied_confirmed",
                       on_click=lambda x=pid: ss.update(confirm_applied=x))
        cols[6].button("Delete application", key=f"del-{pid}", on_click=lambda x=pid: ss.update(confirm_delete=x))
        if ss.confirm_applied == pid:
            with st.container(border=True):
                st.markdown(f"Record that you applied to **{p.get('title')}** at **{p.get('employer')}** yourself, "
                            "outside AI Apply? This is only your own record; AI Apply never submits anything.")
                a, b = st.columns(2)
                if a.button("Yes, I applied", key=f"applied-yes-{pid}"):
                    W.mark_applied(ss.profile_id, pid)
                    ss.confirm_applied = None
                    st.rerun()
                a2 = b.button("Cancel", key=f"applied-no-{pid}")
                if a2:
                    ss.confirm_applied = None
                    st.rerun()
        if ss.confirm_delete == pid:
            delete_confirmation(pid)
        if ss.open_docs == pid and p.get("package_usable"):
            with st.container(border=True):
                documents_panel(Path(p["package_path"]), p)


def delete_confirmation(pid: str) -> None:
    plan = W.delete_plan(ss.profile_id, pid)
    if plan is None:
        ss.confirm_delete = None
        return
    with st.container(border=True):
        st.markdown(f"**Delete {plan['profile_name']}'s application for {plan['title']} at {plan['employer']}?**")
        st.markdown(f"This removes run `{plan['run_id']}` (prepared {plan['queued_at']}): its {len(plan['files'])} "
                    "generated files (drafts, PDFs, the package, and the run trace) and its saved-application entry, so "
                    "a new preparation can be started.  \nIt keeps: your spending record (no refund), your answers and "
                    "memory, the job's history (including any “applied” record), other runs and profiles, and the "
                    "tracked classroom evidence. Deleting makes no model call.")
        a, b = st.columns(2)
        if a.button("Delete application", key=f"del-yes-{pid}", type="primary"):
            res = W.delete_application(ss.profile_id, pid, plan["run_id"], plan["manifest_sha256"])
            ss.confirm_delete = None
            ss.msg = ("info" if res.status == "purged" else "warning", res.detail[:1].upper() + res.detail[1:] + ".")
            st.rerun()
        if b.button("Cancel", key=f"del-no-{pid}"):
            ss.confirm_delete = None
            st.rerun()


def attention_section() -> None:
    items = W.needs_attention(ss.profile_id)
    if not items:
        return
    st.markdown("#### Needs attention")
    for r in items:
        o = r.get("outcome") or {}
        with st.container(border=True):
            st.markdown(f"**{r['title']}** · {r['employer']} · {r['status'].replace('_', ' ')} · "
                        f"{r['started_at'][:16].replace('T', ' ')}")
            if r["status"] == "needs_attention" and any(x.get("issue_type") == "review_validation_failed"
                                                         for x in o.get("unresolved_claims") or []):
                x = next(x for x in o["unresolved_claims"] if x.get("issue_type") == "review_validation_failed")
                st.markdown(f"Held after {o.get('judge_calls') or o.get('reviews')} of {o.get('max_reviews')} judge calls: "
                            f"{x.get('explanation')}")
                st.caption(f"Drafts kept: {', '.join(o.get('drafts_kept') or [])} (open in Preparer).")
            elif r["status"] == "needs_attention":
                st.markdown(f"After {o.get('reviews')} of {o.get('max_reviews')} judge reviews these claims are still "
                            "not supported by your evidence:")
                for x in o.get("unresolved_claims") or []:
                    st.markdown(f"- {x.get('document')} {x.get('version')}: “{x.get('excerpt')}” — "
                                f"{str(x.get('issue_type')).replace('_', ' ')}"
                                + (f" (cited {x['evidence_ref']})" if x.get("evidence_ref") else "")
                                + f". {x.get('explanation') or ''}")
                st.caption(f"Drafts kept: {', '.join(o.get('drafts_kept') or [])}. Edit your profile if the evidence is "
                           "incomplete, or try again.")
            elif r["status"] == "technical_failure":
                st.markdown(f"Technical failure: {o.get('stop_reason')}: {o.get('detail')}. Not an evidence problem.")
            elif r["status"] == "held":
                st.markdown(f"Held at release: {o.get('held_reason')}")
            elif r["status"] == "returned_to_scout":
                back = r.get("return") or o.get("return") or {}
                st.markdown(f"Returned by the Preparer, no package was made. Reason: {back.get('reason') or o.get('detail')}"
                            + (f"  \nRequirement it cited: {back['gap_requirement']}" if back.get("gap_requirement") else ""))
                after = o.get("scout_after_return") or {}
                reviews = o.get("reviews") or 0
                kept = o.get("drafts_kept") or []
                st.caption(f"Judge reviews before the return: {reviews}. Scout afterwards: {after.get('stop_reason')} "
                           f"({after.get('detail') or ''}). The job is not eligible to prepare again until it is reviewed. "
                           + (f"Unreleased drafts kept: {', '.join(kept)} (open in Preparer; the Judge tab shows the review)."
                              if kept else "No drafts were saved in this attempt."))
            else:
                st.markdown(f"Stopped: {o.get('stop_reason')}: {o.get('detail')}")
            st.button("Open in Preparer", key=f"att-open-{r['run_id']}",
                      on_click=lambda x=r["run_id"]: ss.update(view_run=x, page="Preparer"))


def trash_section() -> None:
    items = W.trash(ss.profile_id)
    with st.expander(f"Trash ({len(items)})"):
        if not items:
            st.caption("Dismissed recommendations appear here. Dismissing keeps their history.")
        for t in items:
            a, b = st.columns([5, 1])
            a.markdown(f"{t['title']} · {t['employer']} <span class='muted'>dismissed {t['dismissed_at'][:10]}</span>",
                       unsafe_allow_html=True)
            b.button("Restore", key=f"restore-{t['posting_id']}",
                     on_click=lambda p=t["posting_id"]: W.restore(ss.profile_id, p))


def page_jobs() -> None:
    handle_pending()
    profile_and_upload()
    if ss.msg:
        getattr(st, ss.msg[0])(ss.msg[1])
    data = W.rows(ss.profile_id)
    search_summary(data)
    recs = W.recommendations(ss.profile_id)
    if data["search"]:
        if recs:
            recommendations_table(recs)
        else:
            st.info("No recommendations remain in this search (prepared, dismissed, or waiting for an answer)."
                    + ("" if PROBLEMS else " A further search runs only when you start it; nothing runs in the background."))
        posting_preview(data)
        prepare_panel(data, recs)
        needs_answer_section(data)
    attention_section()
    prepared_section()
    trash_section()


# =========================================================================================================
# Agent tabs: the latest run for this profile, or a run opened from History
# =========================================================================================================

def current_run() -> dict | None:
    if ss.view_run:
        r, d = W.run(ss.view_run)
        if r and r["profile_id"] == ss.profile_id and d is not None and d.exists():
            return {**r, "_dir": d, "_saved": True}
        ss.view_run = None
    runs = [r for r in W.history(ss.profile_id) if r["status"] != "deleted" and r.get("dir")]
    if not runs:
        return None
    r, d = W.run(runs[0]["run_id"])
    return {**r, "_dir": d, "_saved": False} if d is not None and d.exists() else None


def run_context() -> dict | None:
    run = current_run()
    if run is None:
        return None
    d: Path = run["_dir"]
    if run["kind"] == "preparation":
        search_dir, prep_dir = d.parent, d
    else:
        search_dir, prep_dir = d, None
    events, sets = ws.combined_timeline(search_dir, prep_dir)
    trace = json.loads((search_dir / "trace.json").read_text(encoding="utf-8"))
    ds = rp.decisions_for_trace({"timeline": events, "mode": trace["mode"],
                                 "decision_points": trace.get("decision_points")}, sets)
    posting = run.get("posting_id")
    brief = None
    if posting:
        res = json.loads((search_dir / "results.json").read_text(encoding="utf-8"))
        row = next((r for r in res["results"] if r["posting_id"] == posting), None)
        if row and row.get("brief_file"):
            brief = json.loads((search_dir / row["brief_file"]).read_text(encoding="utf-8"))["brief"]
    cand = W.candidate(ss.profile_id, run.get("profile_version"))

    def resolve(ref, dirs=(search_dir,) + ((prep_dir,) if prep_dir else ())):
        for base in dirs:
            p = (base / str(ref).replace("\\", "/")).resolve()
            if base.resolve() in p.parents and p.is_file() and p.suffix in (".pdf", ".json", ".md"):
                return W.document(ss.profile_id, p)
        return None
    run_trace = json.loads((d / "trace.json").read_text(encoding="utf-8")) if (d / "trace.json").exists() else trace
    return {"outcome": (run_trace.get("outcome") if run["kind"] != "preparation" else trace.get("outcome")) or {},
            "run": run, "events": events, "decisions": ds, "brief": brief, "posting_id": posting, "profile": cand.profile,
            "role_focus": cand.role_focus, "resolve": resolve, "key": run["run_id"],
            "mode": "LIVE" if run.get("mode") == "live" else "TEST DOUBLE"}


def run_banner(ctx: dict | None) -> bool:
    if ctx is None:
        st.info(f"No run yet for {PROFILE['name']}. Find jobs on the Jobs page; its decisions then appear here.")
        return False
    r = ctx["run"]
    label = f"{r['kind']} run `{r['run_id']}` · {r['started_at'][:16].replace('T', ' ')} UTC" + \
            (f" · {r['title']} at {r['employer']}" if r.get("title") else "")
    if r["_saved"]:
        a, b = st.columns([5, 1])
        a.markdown(tag("Viewing saved run", "det") + " " + label, unsafe_allow_html=True)
        b.button("Back to latest", key="latest", on_click=lambda: ss.update(view_run=None))
    else:
        st.markdown(tag("Latest run", "det") + " " + label, unsafe_allow_html=True)
    st.markdown(tag(ctx["mode"], "live" if ctx["mode"] == "LIVE" else "scripted") +
                (" model choices made by the live model" if ctx["mode"] == "LIVE" else
                 " model outputs written by a script for verification"), unsafe_allow_html=True)
    return True


def three_steps(d: rp.Decision, agent_word: str) -> None:
    p = d.preceding
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**1. What it had just learned**")
        if p:
            st.markdown(tag(p["origin"], "det") + f" event #{p.get('seq') or '–'}", unsafe_allow_html=True)
            st.markdown(p["summary"][:600])
        else:
            st.markdown("_not recorded in this run_")
    with c2:
        st.markdown("**2. What it chose to do next**")
        st.markdown(f"{agent_word} selected **`{d.tool}`** ({'live model' if d.selected_by == 'LIVE' else 'scripted'})")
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


def inspect(d: rp.Decision, ctx: dict) -> None:
    with st.expander(f"Inspect decision #{d.seq}: {d.tool}"):
        st.markdown("**Tools available:** " + (", ".join(f"`{t}`" for t in d.offered) if d.offered else rp.NOT_RECORDED))
        st.markdown(f"**Selected:** `{d.tool}` by {d.selected_by} · **reason:** {d.why or '_none recorded_'}")
        st.markdown(f"**Events:** observation seen #{(d.preceding or {}).get('seq', '–')} → selection #{d.seq} → result "
                    f"#{(d.result or {}).get('seq', '–')} · **loop:** `{d.loop}` (`# >>> MODEL DECISION`)")
        st.json({"arguments": d.arguments}, expanded=False)
        if d.result:
            st.json({"result": d.result.get("raw")}, expanded=False)
        for i, ref in enumerate(d.artifacts):
            path = ctx["resolve"](ref)
            if path:
                st.download_button(f"Download {ref.split('/')[-1]}", path.read_bytes(), file_name=path.name,
                                   key=f"art-{d.id}-{i}", on_click="ignore")


def sequence(ctx: dict, agent: str, ds: list) -> None:
    """The actual sequence: observations, selected tools, results, next actions; memory, handoff, return events."""
    st.markdown("#### What happened, in order")
    mem = {e["seq"]: e for e in ctx["events"] if e.get("kind") == "memory_retrieval" and e.get("agent") == agent}
    flow = {e["seq"]: e for e in ctx["events"] if e.get("kind") in ("handoff", "return")}
    calls = {d.seq: d for d in ds}
    lines = []
    for seq in sorted(set(mem) | set(flow) | set(calls)):
        if seq in calls:
            d = calls[seq]
            res = (d.result or {})
            lines.append(f"#{seq} **{d.tool}** — {('refused: ' if not res.get('ok', True) else '')}"
                         f"{res.get('summary', '')[:150]}")
        elif seq in mem:
            e = mem[seq]
            nxt = next((d for d in ds if d.seq and d.seq > seq), None)
            items = "; ".join(f"{m['status']}: “{m.get('answer') or m['question']}”"[:120] for m in e["supplied"]) or "none"
            lines.append(f"#{seq} 🧠 memory supplied via {e.get('via')} ({items})"
                         + (f" → next action #{nxt.seq} `{nxt.tool}`" if nxt else ""))
        else:
            e = flow[seq]
            lines.append(f"#{seq} ↔ {e['kind']}: " + (f"you selected this job; the Preparer received the Scout's brief"
                                                     if e["kind"] == "handoff" else e["return"]["reason"]))
    with st.container(height=300):
        st.markdown("\n".join(f"- {x}" for x in lines) or "_none_")


def stepper(ctx: dict, tab: str, ds: list, featured) -> rp.Decision:
    key = f"focus-{tab}-{ctx['key']}"
    ids = [d.seq for d in ds]
    cur = ss.get(key, featured.seq if featured else ids[0])
    i = ids.index(cur) if cur in ids else 0
    a, b, c = st.columns([1, 4, 1])
    a.button("← Previous", key=f"prev-{tab}", disabled=i == 0, on_click=lambda: ss.update({key: ids[i - 1]}))
    b.markdown(f"<div style='text-align:center'>Decision {i + 1} of {len(ds)}: #{ds[i].seq} `{ds[i].tool}`</div>",
               unsafe_allow_html=True)
    c.button("Next →", key=f"next-{tab}", disabled=i == len(ds) - 1, on_click=lambda: ss.update({key: ids[i + 1]}))
    return ds[i]


def dic(block: dict | None) -> None:
    if not block:
        return
    st.markdown("#### Decision · Input · Comparison")
    for k, v in block.items():
        st.markdown(f"**{k}.** {v}")
    st.caption("Generated from this run's recorded events without a model call.")


def availability_block(ctx: dict, brief: dict) -> None:
    checks = [e for e in ctx["events"] if e.get("kind") == "availability_check" and e.get("posting_id") == brief.get("posting_id")]
    src = brief.get("source") or {}
    l1, l2, _ = st.columns([1, 1, 3])
    if src.get("posting_url"):
        l1.link_button("Employer posting ↗", src["posting_url"])
    if src.get("application_url"):
        l2.link_button("Application page ↗", src["application_url"])
    if not src:
        st.markdown(tag("Saved posting", "scripted") + " a saved posting, not a live job-board opening.",
                    unsafe_allow_html=True)
        return
    st.caption(f"Model action: the Scout found and assessed this posting from the {src.get('provider')} board "
               f"`{src.get('board')}` ({src.get('retrieval')}, retrieved {src.get('retrieved_at')}).")
    if not checks:
        st.markdown(tag("Not yet checked", "det") + " Availability is verified by deterministic code when a package is "
                    "released, after preparation.", unsafe_allow_html=True)
        return
    e = checks[-1]
    sim = "SIMULATED " if str(e.get("mode", "")).startswith("SIM") else ""
    if e.get("result") == "open" and len(e.get("checks") or []) >= 2:
        st.markdown(tag(f"{sim}Open when checked at {e.get('checked_at')}", "live"), unsafe_allow_html=True)
        st.markdown("The employer's board listed this exact opening, and its job-specific application page was available.")
    elif e.get("result") == "closed":
        st.markdown(tag(f"{sim}Closed when checked at {e.get('checked_at')}", "warn"), unsafe_allow_html=True)
        st.markdown(e.get("reason", ""))
    else:
        st.markdown(tag(f"{sim}Could not be verified at {e.get('checked_at')}", "scripted"), unsafe_allow_html=True)
        st.markdown(e.get("reason", ""))
    with st.expander(f"Verification evidence (deterministic check, event #{e.get('seq')})"):
        for c in e.get("checks") or []:
            st.markdown(f"- {c['step']}: `{c['url']}` → HTTP {c.get('status')} ({c.get('finding')})")
        st.caption(e.get("corroboration", ""))


def coverage_section(ctx: dict) -> None:
    o = ctx.get("outcome") or {}
    c = o.get("counts") or {}
    if not c:
        return
    stop = STOP_TEXT.get(o.get("stop_category") or "", o.get("stop_category") or o.get("stop_reason") or "")
    with st.expander("Search coverage and stop reason", expanded=not ctx["posting_id"]):
        st.markdown(f"**Stop reason:** {stop.format(target=W.search_target())} "
                    f"<span class='muted'>(recorded: {o.get('status')}, {o.get('stop_reason')}; {o.get('detail', '')[:160]})</span>",
                    unsafe_allow_html=True)
        st.markdown(f"Fetched listings: **{c.get('fetched_from_boards', 0)}** (no model involved) · outside the U.S. excluded: "
                    f"{c.get('excluded_outside_us', 0)} · read in full by the Scout: {c.get('read_in_full', 0)} · "
                    f"assessed by the Scout: **{c.get('assessed', 0)}** · recommended: **{c.get('recommended', 0)}** · "
                    f"questions: {c.get('needs_answer', 0)} · skipped: {c.get('skipped', 0)}"
                    + (f" · promising candidates not yet assessed: {o['remaining_candidates']}"
                       if o.get("remaining_candidates") is not None else ""))
        if o.get("coverage"):
            st.table([{"Employer": r["employer"], "Board": ("cached " if r["from_cache"] else "") + ("ok" if r["board_ok"]
                                                                                                  else f"failed: {r['error']}"),
                           "Fetched": r["fetched"], "Outside U.S.": r["outside_us_excluded"],
                           "U.S./unknown": r["us_or_unknown"], "Title matches": r["title_matches"],
                           "Offered to Scout": r["offered_in_batches"] + r["listed_by_search"],
                           "Read": r["read_in_full"], "Assessed": r["assessed"], "Recommended": r["recommended"]}
                      for r in o["coverage"]])
            st.caption("Fetched and title matches come from the job boards and a local ranking (no model). Offered, "
                       "read, assessed, and recommended are what the Scout actually received and decided.")
        for b in o.get("batches") or []:
            st.markdown(f"<span class='muted'>Batch {b['batch']} (event #{b.get('event')}): {len(b['postings'])} "
                        f"candidates from {', '.join(b['employers'])}</span>", unsafe_allow_html=True)


def page_scout() -> None:
    ctx = run_context()
    if not run_banner(ctx):
        return
    coverage_section(ctx)
    ds = [d for d in ctx["decisions"] if d.agent == "scout"]
    brief = ctx["brief"]
    if brief:
        st.markdown(f"### {brief.get('title')} · {brief.get('employer')}"
                    + (f" · {brief['location']}" if brief.get("location") else ""))
        st.markdown(f"**Fit ({brief.get('fit_strength', '–')}):** {brief.get('fit_reason') or brief.get('recommendation_reason')}"
                    + (f"  \n**Material gap:** {brief['material_gap']}" if brief.get("material_gap") else ""))
        availability_block(ctx, brief)
    if not ds:
        st.info("No Scout decision was recorded in this run.")
        return
    featured = next((d for d in reversed(ds) if d.tool in ("recommend_posting", "skip_posting", "ask_candidate")
                     and json.dumps((d.result or {}).get("raw") or {}).find(str(ctx["posting_id"])) >= 0), ds[-1])
    sequence(ctx, "scout", ds)
    st.markdown("#### One decision, step by step")
    d = stepper(ctx, "Scout", ds, featured)
    three_steps(d, "The Scout")
    inspect(d, ctx)
    pid = ctx["posting_id"] or next(((d.arguments or {}).get("posting_id") for d in reversed(ds)
                                     if d.tool in ("recommend_posting", "skip_posting", "ask_candidate")), None)
    dic(ex.scout(ctx["events"], pid, ctx["role_focus"]))


def page_preparer() -> None:
    ctx = run_context()
    if not run_banner(ctx):
        return
    ds = [d for d in ctx["decisions"] if d.agent == "preparer"]
    if not ds:
        st.info("The Preparer has not run in this run. Select a job on the Jobs page and click “Prepare application”.")
        return
    featured = next((d for d in ds if d.preceding and "judge" in d.preceding["origin"]), None) or ds[0]
    sequence(ctx, "preparer", ds)
    st.markdown("#### One decision, step by step")
    d = stepper(ctx, "Preparer", ds, featured)
    three_steps(d, "The Preparer")
    inspect(d, ctx)
    renders = [e for e in ctx["events"] if e.get("kind") == "observation" and e.get("tool") == "render_draft" and e.get("ok")]
    if renders:
        st.markdown("#### Draft versions and measured page counts")
        st.table([{"Event": f"#{e['seq']}", "Version": e["result"]["version"], "Pages": e["result"]["measured_pages"],
                   "Limit": e["result"]["page_limit"], "Within limit": "yes" if e["result"]["within_limit"] else "no"}
                  for e in renders])
        if ctx["run"].get("status") != "queued":
            st.caption("These drafts were not released: no clear Judge review covers them. They are kept for inspection "
                       "only; they are not an application package.")
        cols = st.columns(min(len(renders), 4))
        for i, e in enumerate(renders):
            path = next((ctx["resolve"](a) for a in e.get("artifacts") or [] if str(a).endswith(".pdf")), None)
            if path is not None:
                cols[i % len(cols)].download_button(f"Draft {e['result']['version']} (PDF)", path.read_bytes(),
                                                    file_name=f"DRAFT-{e['result']['version']}.pdf", mime="application/pdf",
                                                    key=f"draft-{ctx['key']}-{e['seq']}")
    dic(ex.preparer(ctx["events"]))


def page_judge() -> None:
    ctx = run_context()
    if not run_banner(ctx):
        return
    st.caption("The Scout and the Preparer are the two tool-selecting agents. The Judge is an independent LLM reviewer: "
               "a separate API call with fresh input that selects no tools; code validates its output.")
    reviews = [e for e in ctx["events"] if e.get("kind") == "review"]
    if not reviews:
        st.info("The Judge has not reviewed anything in this run.")
        return
    labels = [f"#{e['seq']} {e['review_id']}: {str(e['status']).upper()}" for e in reviews]
    picked = st.radio("Review", labels, horizontal=True, key=f"judge-{ctx['key']}")
    e = reviews[labels.index(picked)]
    rv = e.get("reviewed", {})
    c1, c2 = st.columns(2)
    c1.markdown("**Exact versions and evidence context**")
    c1.markdown(f"- Résumé **{rv.get('resume_version')}** (`{rv.get('resume_hash')}`)\n- Cover letter "
                f"**{rv.get('cover_letter_version')}** (`{rv.get('cover_letter_hash')}`)\n- Evidence version "
                f"`{rv.get('profile_version')}`\n- Posting text hash `{str(rv.get('posting_text_sha256'))[:16]}…`")
    c2.markdown("**Verdict**")
    c2.markdown(f"**{str(e['status']).upper()}**: {e.get('summary', '')}")
    cv = e.get("code_validation") or {}
    c2.caption(f"Code validation: {'passed' if cv.get('ok') else 'failed'}"
               + ("" if cv.get("ok") else " — " + "; ".join(cv.get("problems") or [])
                  + ". An invalid review cannot release a package."))
    if e.get("correction_of"):
        c2.caption(f"Correction request for {e['correction_of']}: the Judge received its previous output and these "
                   f"errors: {'; '.join((e.get('correction_input') or {}).get('validation_errors') or [])}")
    invalid = e.get("status") == "invalid"
    shown = (e.get("unaccepted_findings") or e.get("findings") or []) if invalid else (e.get("findings") or [])
    if invalid and shown:
        st.markdown("**Unaccepted reviewer output** (failed validation; these are not findings and say nothing about "
                    "the candidate's qualifications):")
    for f in shown:
        with st.container(border=True):
            st.markdown(("Unaccepted · " if invalid else "")
                        + f"**{f['severity'].title()} · {f['issue_type'].replace('_', ' ')}** in {f['document']} {f['version']}")
            st.markdown(f"Affected text: “{f['excerpt']}”")
            if f.get("evidence_ref"):
                st.markdown(f"Source `{f['evidence_ref']}`: “{f.get('source_quote', '')}”")
            st.markdown(f"Feedback to the Preparer: {f['explanation']}")
    nxt = next((d for d in ctx["decisions"] if d.agent == "preparer" and d.seq and d.seq > e["seq"]), None)
    if shown and nxt:
        st.markdown(f"**Correction:** the Preparer then chose `{nxt.tool}` (event #{nxt.seq}).")
        recheck = next((r for r in reviews if r["seq"] > e["seq"]), None)
        if recheck:
            st.markdown(f"**Recheck:** #{recheck['seq']} {str(recheck['status']).upper()} for "
                        f"{recheck['reviewed']['resume_version']} + {recheck['reviewed']['cover_letter_version']}.")
    dic(ex.judge(e))


# =========================================================================================================
# History & Memory
# =========================================================================================================

def page_history() -> None:
    st.markdown("### History")
    a, b, c = st.columns([3, 2, 2])
    q = a.text_input("Search title, employer, date, status, or run", key="hist_q")
    scope = b.radio("Profiles", ["This profile", "All my profiles"], horizontal=True, key="hist_scope")
    status = c.selectbox("Status", ["any", "queued", "search_finished", "search_complete", "needs_attention",
                                    "needs_answer", "technical_failure", "stopped", "held", "deleted"], key="hist_status")
    runs = W.history(ss.profile_id if scope == "This profile" else None, q, None if status == "any" else status)
    names = {p["profile_id"]: p["name"] for p in PROFILES}
    if not runs:
        st.caption("No saved runs match.")
    with st.container(height=380):
        for r in runs:
            cols = st.columns([2, 2, 3, 2, 2, 1.2])
            cols[0].markdown(r["started_at"][:16].replace("T", " "))
            cols[1].markdown(names.get(r["profile_id"], r["profile_id"]))
            cols[2].markdown(f"{r['kind']}: {r.get('title') or '—'}" + (f" · {r['employer']}" if r.get("employer") else ""))
            cols[3].markdown(r["status"])
            cols[4].markdown(f"<span class='muted'>{r['run_id']}</span>", unsafe_allow_html=True)
            cols[5].button("Open", key=f"h-open-{r['run_id']}", disabled=r["status"] == "deleted" or not r.get("dir"),
                           on_click=open_run, args=(r,))
    st.markdown("### Memory")
    st.caption("Questions the agents asked and your answers. Answers are candidate-provided assertions (not evidence). "
               "Edits change future runs only; past run traces keep what they were given.")
    for m in W.memory(ss.profile_id):
        with st.container(border=True):
            st.markdown(f"**{m.get('posting_title') or m['posting_id']}** · {m.get('posting_employer') or ''} · asked by "
                        f"the {m['asked_by']} on {m['asked_at'][:16].replace('T', ' ')} (run `{m['asked_in_run']}`, "
                        f"profile version `{m['profile_version']}`)")
            st.markdown(f"Question: “{m['question']}”  \nRequirement: {m['requirement']}")
            st.markdown(f"Status: **{m['status']}** · scope: {m['scope']}"
                        + (f" · answer: “{m['answer']}”" if m.get("answer") else ""))
            if m["needs_confirmation"]:
                st.warning(m["confirmation_note"])
                st.button("Confirm it still holds", key=f"m-conf-{m['clar_id']}",
                          on_click=lambda x=m["clar_id"]: W.confirm_memory(ss.profile_id, x))
            uses = m["uses"]
            st.caption("Used: " + ("; ".join(f"{u['agent']} in run {u['run_id']} at event #{u['event_seq']} "
                                             f"({u['used_at'][:16].replace('T', ' ')})" for u in uses) or "not yet"))
            with st.expander("Correct or delete"):
                new = st.text_input("Answer", value=m.get("answer") or "", key=f"m-ans-{m['clar_id']}")
                sc = st.radio("Applies to", ["This job only", "Any job for this profile"], horizontal=True,
                              index=0 if m["scope"] == "job" else 1, key=f"m-scope-{m['clar_id']}")
                x, y = st.columns(2)
                if x.button("Save correction", key=f"m-save-{m['clar_id']}", disabled=not new.strip()):
                    W.answer(ss.profile_id, m["clar_id"], new, "job" if sc == "This job only" else "profile")
                    st.rerun()
                if y.button("Delete answer", key=f"m-del-{m['clar_id']}"):
                    W.delete_memory(ss.profile_id, m["clar_id"])
                    st.rerun()


def open_run(r: dict) -> None:
    if r["profile_id"] != ss.profile_id:
        ss.profile_id = r["profile_id"]
        ss.pop("profile_pick", None)
    ss.view_run = r["run_id"]
    if r["kind"] == "preparation" and r["status"] == "queued":
        ss.open_docs = r["posting_id"]
    ss.page = "Preparer" if r["kind"] == "preparation" else "Scout"


# =========================================================================================================
# Evaluation and Deployment (project level; independent of the selected run)
# =========================================================================================================

INCIDENTS = [("INC-004", "Mutation experiment: no test caught an ignored judge stop signal (fixed; test added)."),
             ("INC-005", "LIVE judge run: the planted leadership claim was caught and repaired; the revision added an "
                         "unflagged plural (“measured results”), which the judge missed."),
             ("INC-007", "A job-board posting closes between discovery and queueing: the package is held, drafts kept."),
             ("INC-008", "Two processes prepare the same posting: duplicate release prevented; duplicate spending fixed "
                         "with a preparation reservation.")]


def _requests(path: Path) -> dict:
    t = json.loads(path.read_text(encoding="utf-8"))
    tl = t.get("timeline", [])
    return {"Preparer": sum(1 for e in tl if e.get("kind") == "tool_call" and e.get("actor") == "preparer model"),
            "Judge": sum(1 for e in tl if e.get("kind") == "review"), "outcome": (t.get("outcome") or {}).get("status")}


def page_evaluation() -> None:
    st.markdown("### Project evaluation")
    st.caption("Project-level report; it does not depend on the selected profile or run.")
    st.markdown("#### Formal evaluation (pending: a later milestone)")
    dev = json.loads((REPO_ROOT / "evals/judge_cases.json").read_text(encoding="utf-8"))
    st.table([
        {"Requirement": "5–10 cases with expected answers written before running", "Status": "Pending (not written yet)"},
        {"Requirement": "Metric and pass threshold", "Status": "Pending"},
        {"Requirement": "Baseline next to our system", "Status": "Not measured yet"},
        {"Requirement": "Explained misses", "Status": "Pending"},
        {"Requirement": "5 independently hand-labelled judge cases + agreement", "Status": "Not measured yet"},
        {"Requirement": "Deliberate break makes the evaluation score drop", "Status": "Pending"},
        {"Requirement": "At least four induced incidents", "Status": f"Done: {len(INCIDENTS)} (below)"},
    ])
    st.caption(f"Existing development fixture: {len(dev.get('cases', dev))} frozen judge development cases "
               "(evals/judge_cases.json). They are not a held-out measurement. Passing unit tests show code paths behave as "
               "specified; they are not an accuracy score, and a test catching a code mutation is different evidence "
               "from an evaluation score that drops.")
    st.markdown("#### Induced incidents")
    for inc, text in INCIDENTS:
        st.markdown(f"- **{inc}**: {text}")
    st.markdown("#### Before and after: concurrent preparation of one posting (INC-008)")
    before = {p: _requests(REPO_ROOT / f"evidence/m3/concurrent-queue/{p}/trace.json") for p in ("proc-a", "proc-b")}
    after = {p: json.loads((REPO_ROOT / f"evidence/m3/concurrent-reserved/{p}.summary.json").read_text(encoding="utf-8"))
             for p in ("proc-a", "proc-b")}
    st.table([*[{"Experiment": "Before the fix", "Process": p, "Preparer requests": v["Preparer"],
                 "Judge requests": v["Judge"], "Outcome": v["outcome"]} for p, v in before.items()],
              *[{"Experiment": "After the reservation fix", "Process": p, "Preparer requests": a["request_attempts"]["preparer"],
                 "Judge requests": a["request_attempts"]["judge"], "Outcome": a["status"]} for p, a in after.items()]])
    exa = rp.availability_example()
    cap, chk = exa["capture"], exa["check"]
    st.markdown("#### Release-time availability (saved real observation)")
    st.markdown(f"Employer careers page `{cap['employer_page']['url']}`: HTTP {cap['employer_page']['status']} (a generic "
                f"page). Official posting endpoint `{cap['official_posting_endpoint']['url']}`: HTTP "
                f"{cap['official_posting_endpoint']['status']}. Classified **{chk['result'].upper()}** "
                f"({chk['checked_at']}).")
    st.markdown("#### Measured live costs so far")
    st.table([{"Run": "M1a Scout smoke (LIVE)", "Requests": "5", "Known cost": "$0.009108"},
              {"Run": "M1b workflow (LIVE)", "Requests": "14", "Known cost": "$0.034695"},
              {"Run": "M2 judge cycle (LIVE)", "Requests": "12", "Known cost": "$0.032466"},
              {"Run": "Live workspace smoke ($0.15 cap)", "Requests": "–", "Known cost": "not run yet"}])


def page_deployment() -> None:
    st.markdown("### Deployment")
    st.caption("Project-level page: what is actually built and what is still pending.")
    st.markdown("#### Architecture")
    st.code("browser ──HTTPS (pending)──▶ Streamlit server (streamlit_app.py)\n"
            "   └─ aiapply/live.py Workspace: authorize(session) before every operation\n"
            "        ├─ Scout loop (aiapply/scout/agent.py::run_scout)  ── tools ──▶ Greenhouse / Lever (read-only HTTP)\n"
            "        ├─ Preparer loop (aiapply/preparer/agent.py::run_preparer) ── request_review ──▶ Judge (separate call)\n"
            "        ├─ every model request ─▶ aiapply/ledger.py reservation (journey, account, application caps)\n"
            "        └─ storage: <data root>/app.sqlite3 + accounts/<id>/workspace.sqlite3 + runs/", language="text")
    st.markdown("#### Authentication")
    st.markdown("Assigned username/password accounts (no registration), Argon2id hashes (argon2-cffi 25.1.0, RFC 9106 "
                "low-memory defaults), random session tokens stored as SHA-256 and re-checked in the database on every "
                "operation, sign-out revocation, throttled failures. Created with `python -m aiapply.admin add-user`.")
    st.markdown("#### Storage")
    st.markdown("Configurable data root (`AIAPPLY_DATA_ROOT`, default `runs/app`, outside Git). Each account has its own "
                "workspace database and directory; two accounts using the same synthetic profile are separate.")
    st.markdown("#### Spending controls")
    led = W.spending()
    st.markdown(f"Per journey {money(JOURNEY_CAP_USD)} (search ≤ {money(DISCOVERY_SHARE_USD)}); further preparation from a "
                f"search {money(ADDITIONAL_PREPARATION_CAP_USD)}; your account {money(led['account_allowance'])} "
                f"(charged {money(led['account']['charged_usd'])}); application {money(led['application_allowance'])} "
                f"(charged {money(led['application']['charged_usd'])}). Every request reserves its worst-case cost "
                "atomically before it is sent; uncertain costs stay charged.")
    st.markdown("#### Status")
    st.table([{"Item": "Paid execution switch", "Status": "ON" if APP.paid_enabled() else "OFF"},
              {"Item": "Model key on this server", "Status": "present" if os.environ.get("OPENAI_API_KEY") else "absent"},
              {"Item": "Verification doubles active", "Status": "yes" if test_double_active() else "no"},
              {"Item": "Configured live job boards", "Status": ", ".join(live_employers())},
              {"Item": "Hosted URL", "Status": "Pending (separate Linux deployment milestone)"},
              {"Item": "Linux verification", "Status": "Pending"},
              {"Item": "Hosted smoke test before presenting", "Status": "Pending"},
              {"Item": "Disable paid access after presenting", "Status": "Planned (`python -m aiapply.admin paid off`)"}])
    if ACCOUNT.is_admin:
        st.markdown("#### Administrator")
        on = APP.paid_enabled()
        if st.button("Switch paid execution OFF" if on else "Switch paid execution ON", key="paid-toggle"):
            APP.set_setting("paid_enabled", not on)
            st.rerun()


{"Jobs": page_jobs, "Scout": page_scout, "Preparer": page_preparer, "Judge": page_judge,
 "History & Memory": page_history, "Evaluation": page_evaluation, "Deployment": page_deployment}[ss.page]()
