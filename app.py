"""Streamlit workbench for the LangGraph outreach agent."""

import os, re, json, ast
from bs4 import BeautifulSoup
import streamlit as st
from graph import execute, model_name, generate, EmailDraft, WebsiteIssues, problem
from tools import clean, domain, excel_bytes, load_from_excel, save_to_excel

st.set_page_config(
    page_title="Outreach Studio",
    page_icon="✉",
    layout="wide",
    initial_sidebar_state="collapsed",
)
st.markdown(
    """
<style>
.block-container {max-width:1180px;padding:3.6rem 2rem 3rem}
.hero{background:radial-gradient(ellipse at 96% 120%,#357c67,transparent 55%),#13342c;
border:1px solid #336353;border-radius:20px;padding:1.65rem 2rem;margin:0 0 .45rem;color:white}
.label{font:600 .74rem monospace;letter-spacing:.14em;color:#9de6cb}
.hero h1{font:normal clamp(2rem,4vw,3rem) Georgia;color:#fff;padding:.5rem 0}
.hero p{color:#c0ded5;margin:0}
[data-testid="stMetricValue"]{font-size:1.9rem;color:#81dfbf}
[data-testid="stMetric"]{background:#142824;padding:.8rem 1.1rem;border-radius:14px;color:#e4f8f3}
[data-testid="stTabs"] button p{font-weight:600}
</style>
<div class="hero"><div class="label">HARIS ATTIQUE &nbsp; / &nbsp; NLP SEMESTER PROJECT</div>
<h1>Outreach Studio</h1><p>Discover leads, review website content and draft personalized emails with LangGraph.</p></div>
""",
    unsafe_allow_html=True,
)


def redact(value):
    text = str(clean(value))
    text = re.sub(r"(?i)[\w.+%-]+@[\w.-]+", "[email hidden]", text)
    return re.sub(r"(?<!\w)\+?\d[\d ().-]{6,}\d", "[number hidden]", text)


def notes(value):
    for parse in (json.loads, ast.literal_eval):
        try:
            obj = parse(str(value))
            if isinstance(obj, dict):
                return obj
        except (SyntaxError, ValueError, TypeError):
            pass
    return {}


def results(rows, key):
    if not rows:
        st.info("No leads in this view yet.")
        return

    def has(r, k):
        return bool(str(clean(r.get(k))).strip())

    counts = [
        len(rows),
        sum(has(r, "email") for r in rows),
        sum(has(r, "email_draft") for r in rows),
        sum(str(r.get("email_sent")).lower() in ("true", "1", "yes") for r in rows),
    ]
    for col, title, count in zip(
        st.columns(4), ["Leads", "Contacts found", "Drafts", "Sent incl. tests"], counts
    ):
        col.metric(title, count)
    st.dataframe(
        [
            {
                "Business": redact(r.get("name")),
                "Domain": redact(domain(r.get("website"))),
                "Contact": "Found" if has(r, "email") else "Missing",
                "Status": r.get("status") or "Historical",
            }
            for r in rows
        ],
        hide_index=True,
        use_container_width=True,
        height=min(265, 38 + 36 * len(rows)),
    )
    i = st.selectbox(
        "Review a lead",
        range(len(rows)),
        format_func=lambda i: f"{i + 1}  ·  " + redact(rows[i].get("name")),
        key=key,
    )
    r = rows[i]
    left, right = st.columns([2, 3])
    with left, st.container(border=True):
        st.subheader("Website review")
        info = notes(r.get("website_issues"))
        if not info or info.get("overall_score") == 0:
            st.caption("No usable analysis for this record.")
        else:
            if info.get("overall_score"):
                st.caption(f"Model estimate · {info['overall_score']} / 10")
            st.text(
                redact(info.get("top_recommendation") or info.get("website_concept"))
            )
            for field in (
                "design_issues",
                "functional_issues",
                "seo_issues",
                "key_features",
            ):
                if info.get(field):
                    st.caption(field.replace("_", " ").title())
                    st.text(redact(" • ".join(map(str, info[field]))))
    with right, st.container(border=True):
        st.subheader("Email preview")
        st.caption(
            "Contact hidden for privacy" if has(r, "email") else "No contact recorded"
        )
        if has(r, "email_subject"):
            st.text(redact(r["email_subject"]))
        if has(r, "email_draft"):
            st.text(
                redact(
                    BeautifulSoup(str(r["email_draft"]), "html.parser").get_text(
                        " ", strip=True
                    )
                )
            )
        else:
            st.caption("No draft available. Check the run log.")
    st.download_button(
        "Download Excel · includes contact details",
        excel_bytes(rows),
        file_name=key + ".xlsx",
        key=key + "download",
    )


run, review, schedule, about = st.tabs(["New run", "Results", "Schedule", "About"])
with run:
    left, right = st.columns([1.18, 1])
    with left, st.container(border=True):
        st.subheader("Find businesses")
        a, b = st.columns(2)
        niche = a.text_input("Business niche", "Dental Clinics")
        place = b.text_input("Location", "Islamabad, Pakistan")
        limit = st.slider("Maximum leads", 1, 20, 2)
        options = ["Preview only", "Demo inbox"]
        if os.getenv("ALLOW_LIVE_SEND") == "YES":
            options.append("Live")
        choice = st.radio("Delivery", options, horizontal=True)
        mode = {"Preview only": "preview", "Demo inbox": "demo", "Live": "live"}[choice]
        confirmed = True
        if mode == "preview":
            st.caption("Search and AI calls are active. Email sending is off.")
        elif mode == "demo":
            confirmed = st.checkbox("I verified my DEMO_TEST_EMAIL inbox in .env")
        else:
            st.warning(
                "Sends automatically to discovered contacts. Verify authorization first."
            )
            confirmed = st.checkbox("I authorize live email delivery for this run.")
        valid = bool(niche.strip() and place.strip() and os.getenv("GROQ_API_KEY"))
        if mode != "preview":
            valid = valid and all(
                os.getenv(k, "").strip()
                for k in ["SENDER_EMAIL", "SENDER_APP_PASSWORD"]
                + (["DEMO_TEST_EMAIL"] if mode == "demo" else [])
            )
        if not valid:
            st.warning("Check inputs and required .env settings.")
        start = st.button(
            "Start agent",
            type="primary",
            disabled=not (valid and confirmed),
            use_container_width=True,
        )
    with right, st.container(border=True):
        st.subheader("Agent workflow")
        st.caption(
            "GROQ   /   "
            + model_name()
            + "   ·   "
            + ("Key loaded" if os.getenv("GROQ_API_KEY") else "Key missing")
        )
        for title, desc in [
            ("01   Discover", "Group search results by website domain."),
            ("02   Analyze", "Review page content or propose a website concept."),
            ("03   Compose", "Generate a subject and a personalized draft."),
            ("04   Validate", "Check contact details and apply delivery settings."),
        ]:
            st.markdown("**" + title + "**")
            st.caption(desc)
        if st.button(
            "Test Groq",
            disabled=not os.getenv("GROQ_API_KEY"),
            help="Two small model calls using fictional data. No search or email.",
        ):
            try:
                with st.spinner("Checking structured output…"):
                    audit = generate(
                        WebsiteIssues,
                        "Review this fictional page excerpt.",
                        {
                            "title": "Sample Studio",
                            "text": "Open weekdays. Appointments available.",
                        },
                    )
                    generate(
                        EmailDraft,
                        "Write a sample website improvement email for fictional Sample Studio.",
                        audit,
                    )
                st.success("Groq passed · analysis and draft. No email sent.")
            except Exception as exc:
                st.error("Groq test failed · " + problem(exc))
    log = st.empty()
    if start:
        st.session_state.pop("last", None)
        try:
            with st.spinner("Processing leads…"):
                st.session_state.last = execute(
                    niche.strip(),
                    place.strip(),
                    limit,
                    mode,
                    lambda lines: log.code("\n".join(lines[-6:]), language=None),
                )
        except Exception as exc:
            st.error(
                "Run interrupted · "
                + type(exc).__name__
                + " · check configuration before retrying."
            )
        log.empty()
    if "last" in st.session_state:
        last = st.session_state.last
        if not last["saved"]:
            st.warning(
                "History was not saved. Close the workbook and retry without running the agent again."
            )
            if st.button("Retry save"):
                try:
                    save_to_excel(last["rows"])
                    last["saved"] = True
                    st.rerun()
                except Exception:
                    st.error("Workbook still unavailable.")
        if not last["rows"]:
            st.warning("No matches. Check the connection or try another search.")
        elif any("failed" in r["status"].lower() for r in last["rows"]):
            st.warning("Some steps failed. Review the log before recording.")
        else:
            st.success("Run complete. Open Results to review the drafts.")
        st.code("\n".join(last["logs"]), language=None)
with review:
    view = st.radio("Show", ["Latest run", "Saved history"], horizontal=True)
    if view == "Latest run":
        results(st.session_state.get("last", {}).get("rows", []), "latest")
    else:
        st.button("Refresh history")
        try:
            history = load_from_excel()
        except Exception:
            history = []
            st.error(
                "Cannot read the workbook. Check that the file is valid and unlocked."
            )
        results(history, "history")
with schedule:
    st.subheader("Weekday schedule")
    st.write("Monday to Friday · 9:00 AM Pakistan time")
    st.write(
        "Use New run for a one-time search. For recurring searches, set SCHEDULED_NICHE, SCHEDULED_LOCATION and SCHEDULED_MAX_LEADS in .env."
    )
    st.caption(
        "Scheduler delivery setting · " + os.getenv("SCHEDULED_DELIVERY", "preview")
    )
    st.code("python scheduler.py")
    st.caption("Run in a separate terminal. Keep it open. Ctrl+C stops the scheduler.")
with about:
    st.subheader("Lead research & email drafting")
    st.write(
        "Two-person NLP semester project · Quaid-i-Azam University, Islamabad · June 2026"
    )
    st.write(
        "Hafiz Muhammad Haris Attique implemented and tested the software. His teammate contributed the idea, architecture and workflow design."
    )
    st.caption("Python  /  LangGraph  /  LangChain  /  Groq  /  Streamlit")
    st.write(
        "AI suggestions use page excerpts. Review each claim before use. Contact details are hidden in the interface but included in Excel exports."
    )
