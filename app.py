"""📧 Email Sending Agent — Streamlit UI

Run with:  streamlit run app.py
"""

import csv
import io
import os

import streamlit as st
from dotenv import load_dotenv

from agent import read_companies, run_campaign
from memory import clear_history, history_count, load_history

load_dotenv()


def _md_table(rows: list[dict], max_rows: int = 60) -> str:
    """Render a list of dicts as a simple markdown table (no pandas needed)."""
    if not rows:
        return "_Nothing to show._"
    cols = list(rows[0].keys())
    out = ["| " + " | ".join(cols) + " |",
           "|" + "|".join([" --- "] * len(cols)) + "|"]
    for r in rows[:max_rows]:
        out.append("| " + " | ".join(
            str(r.get(c, "")).replace("|", "\\|").replace("\n", " ") for c in cols) + " |")
    if len(rows) > max_rows:
        out.append(f"_...and {len(rows) - max_rows} more — download the CSV report._")
    return "\n".join(out)


def _csv_bytes(rows: list[dict]) -> bytes:
    """Build a downloadable CSV report from a list of dicts."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")

st.set_page_config(page_title="Email Agent", page_icon="📧", layout="wide")

# ---------------------------------------------------------------- sidebar ---
st.sidebar.title("⚙️ Settings")

st.sidebar.subheader("Mailbox (Titan / secureserver)")
sender_email = st.sidebar.text_input("Your email address",
                                     value=os.getenv("EMAIL_ADDRESS", ""))
sender_password = st.sidebar.text_input("Email password / app password",
                                        type="password",
                                        value=os.getenv("EMAIL_PASSWORD", ""))
smtp_host = st.sidebar.text_input("SMTP host",
                                  value=os.getenv("SMTP_HOST", "smtp.titan.email"))
smtp_port = st.sidebar.selectbox("SMTP port", [465, 587],
                                 index=0 if os.getenv("SMTP_PORT", "465") == "465" else 1)
sender_name = st.sidebar.text_input("Your name (signature)",
                                    value=os.getenv("SENDER_NAME", ""))

# Trim accidental spaces from copy-pasted credentials (common cause of 535 auth errors)
sender_email = sender_email.strip()
sender_password = sender_password.strip()
smtp_host = smtp_host.strip()

st.sidebar.subheader("OpenRouter (AI personalization)")
use_ai = st.sidebar.checkbox("Personalize each email with AI", value=True)
openrouter_key = st.sidebar.text_input("OpenRouter API key", type="password",
                                       value=os.getenv("OPENROUTER_API_KEY", ""))
openrouter_model = st.sidebar.text_input(
    "Model",
    value=os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free"),
    help="Any model on openrouter.ai, e.g. google/gemini-2.0-flash-exp:free")

st.sidebar.divider()
st.sidebar.subheader("Sent folder copy")
save_to_sent = st.sidebar.checkbox("Save sent emails to webmail Sent folder",
                                   value=True)
imap_host = st.sidebar.text_input(
    "IMAP host (for Sent copies)",
    value=os.getenv("IMAP_HOST", "imap.secureserver.net"),
    help="GoDaddy: imap.secureserver.net | Titan direct: imap.titan.email")
if not save_to_sent:
    imap_host = ""

st.sidebar.divider()
if st.sidebar.button("🔌 Test connection"):
    if not sender_email or not sender_password:
        st.sidebar.error("Enter your email and password first.")
    else:
        with st.sidebar.spinner("Testing SMTP login + Sent-folder (IMAP)..."):
            from smtp_sender import test_login, test_sent_folder
            ok, message = test_login(smtp_host, int(smtp_port),
                                     sender_email, sender_password)
            if ok:
                st.sidebar.success("✅ " + message)
            else:
                st.sidebar.error("❌ " + message)
            if save_to_sent and imap_host:
                ok2, msg2 = test_sent_folder(imap_host, sender_email,
                                             sender_password)
                if ok2:
                    st.sidebar.success("📨 " + msg2 + " Sent copies will appear in webmail.")
                else:
                    st.sidebar.warning("⚠️ " + msg2 +
                                       " Emails still send fine — but no Sent copy.")

st.sidebar.divider()
st.sidebar.caption(f"🧠 Remembered companies: **{history_count()}**")

# ------------------------------------------------------------------- tabs ---
tab_send, tab_history, tab_help = st.tabs(
    ["📤 Send Campaign", "🕘 Sent History", "❓ Setup Help"])

with tab_send:
    st.title("📧 Email Sending Agent")
    st.caption("Upload your companies .xlsx, write the email format, and the agent "
               "sends a personalized email to each company — separately. Companies "
               "already contacted are remembered and skipped automatically.")

    # Step 1 — upload
    st.subheader("1️⃣ Upload your .xlsx file")
    st.caption("The file needs a column with **company names** and a column with **emails**.")
    uploaded = st.file_uploader("Companies list", type=["xlsx", "xls", "csv"])

    companies = []
    if uploaded is not None:
        companies = read_companies(uploaded)
        if companies:
            st.success(f"✅ Loaded **{len(companies)}** companies (duplicates removed).")
            st.markdown(_md_table(companies))
        else:
            st.error("Could not find any valid (company, email) rows. "
                     "Check the file has a company column and an email column.")

    # Step 2 — email format
    st.subheader("2️⃣ Write the email format")
    col_a, col_b = st.columns([1, 2])
    with col_b:
        st.info(
            "**Placeholders you can use:**  \n"
            "`{company_name}` — company name from the file  \n"
            "`{email}` — company email  \n"
            "`{sender_name}` — your name  \n"
            "`{date}` — today's date  \n\n"
            "**Formatting that renders in the email:**  \n"
            "`**bold**`, `*italic*`, `__underline__`  \n\n"
            "With AI personalization ON, the agent rewrites each email naturally "
            "for every company using this format."
        )

    default_subject = "Partnership opportunity with {company_name}"
    default_body = (
        "Hi {company_name} team,\n\n"
        "I hope you are doing well. My name is {sender_name} and I am reaching out "
        "because I believe we can help **{company_name} grow**.\n\n"
        "I would love to schedule a quick call this week to discuss how we can work "
        "together.\n\n"
        "Best regards,\n"
        "{sender_name}"
    )
    prev_sub = st.session_state.get("last_subject", default_subject)
    prev_body = st.session_state.get("last_body", default_body)

    subject_tpl = st.text_input("Subject", value=prev_sub)
    body_tpl = st.text_area("Email body", value=prev_body, height=260)

    if companies and all(
            p not in (subject_tpl + body_tpl) for p in ("{company_name}", "{company}")):
        st.warning(
            "⚠️ Your format doesn't use **{company_name}** — every company would receive "
            "the same greeting (e.g. one leftover from a previous email). "
            "Add `{company_name}` to the greeting line, e.g. `Dear {company_name} HR Team,`")

    # Attachments
    st.subheader("📎 Attachments (optional)")
    uploaded_pdfs = st.file_uploader(
        "Attach PDF files — they are sent with **every** company's email",
        type=["pdf"], accept_multiple_files=True)
    attachments = []
    if uploaded_pdfs:
        total_kb = 0
        for f in uploaded_pdfs:
            total_kb += f.size / 1024
            st.caption(f"📄 {f.name} — {f.size / 1024:.0f} KB")
        st.info(f"**{len(uploaded_pdfs)}** attachment(s) will be sent with each email "
                f"(total {total_kb:.0f} KB).")
        if total_kb > 15 * 1024:
            st.warning("⚠️ Total size over 15 MB — many mail servers (including Titan) "
                       "may reject it. Consider fewer or smaller files.")
        attachments = [{"name": f.name, "data": f.getvalue()} for f in uploaded_pdfs]

    uploaded_photo = st.file_uploader(
        "Photo to show on top of every email (optional)",
        type=["jpg", "jpeg", "png"], accept_multiple_files=False)
    inline_image = None
    if uploaded_photo:
        inline_image = {"name": uploaded_photo.name, "data": uploaded_photo.getvalue()}
        st.caption(f"🖼️ Photo will appear above the email text: {uploaded_photo.name}")

    # Step 3 — preview
    st.subheader("3️⃣ Preview")
    if st.button("👀 Generate preview for the first company",
                 disabled=not companies, use_container_width=True):
        st.session_state["do_preview"] = True

    if st.session_state.get("do_preview") and companies:
        first = companies[0]
        if use_ai and openrouter_key.strip():
            from openrouter_client import personalize_email
            with st.spinner("Asking the AI agent to write the email..."):
                p_sub, p_body = personalize_email(
                    openrouter_key, openrouter_model, subject_tpl, body_tpl,
                    first["company"], first["email"], sender_name)
        else:
            from openrouter_client import fill_placeholders
            p_sub = fill_placeholders(subject_tpl, first["company"], first["email"], sender_name)
            p_body = fill_placeholders(body_tpl, first["company"], first["email"], sender_name)
        st.markdown(f"**To:** `{first['email']}` ({first['company']})")
        st.markdown(f"**Subject:** {p_sub}")
        if attachments:
            st.caption("📎 Attachments: " + ", ".join(a["name"] for a in attachments))
        # Show the email EXACTLY as recipients will see it (bold/italic/underline
        # rendered — the same conversion used for the actual sent email).
        from smtp_sender import _markdown_to_html
        st.markdown("##### ✉️ How the email will look:")
        if inline_image:
            import base64
            b64 = base64.b64encode(inline_image["data"]).decode()
            ext = inline_image["name"].split(".")[-1].lower()
            mime = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png"}.get(ext, "png")
            p_body_img = (
                f'<img src="data:image/{mime};base64,{b64}" '
                f'style="display:block; max-width:100%; height:auto; '
                f'margin-bottom:16px;" alt="photo">{p_body}'
            )
            st.markdown(_markdown_to_html(p_body_img), unsafe_allow_html=True)
        else:
            st.markdown(_markdown_to_html(p_body), unsafe_allow_html=True)
        with st.expander("Show raw text (what you typed)"):
            st.text(p_body)

    # Step 4 — send
    st.subheader("4️⃣ Send")
    if st.button("🚀 Send emails to all companies",
                 disabled=not companies, use_container_width=True):
        if not sender_email or not sender_password:
            st.error("Enter your email and password in the sidebar first.")
        elif not subject_tpl.strip() or not body_tpl.strip():
            st.error("Write a subject and body format first.")
        else:
            st.session_state["last_subject"] = subject_tpl
            st.session_state["last_body"] = body_tpl

            progress = st.progress(0.0, text="Starting campaign...")
            status_box = st.empty()

            import agent as agent_mod

            def on_progress(current, total, result):
                icon = {"sent": "✅", "skipped": "⏭️", "failed": "❌"}.get(
                    result["status"], "•")
                progress.progress(
                    current / total,
                    text=f"{icon} [{current}/{total}] {result['email']} — {result['detail']}")
                status_box.write(f"{icon} **[{current}/{total}]** `{result['email']}` "
                                 f"({result['company']}) — {result['status']}: "
                                 f"{result['detail']}")

            results = run_campaign(
                companies, subject_tpl, body_tpl,
                smtp_host=smtp_host, smtp_port=int(smtp_port),
                username=sender_email, password=sender_password,
                from_name=sender_name,
                openrouter_key=openrouter_key, openrouter_model=openrouter_model,
                use_ai=use_ai, attachments=attachments,
                imap_host=imap_host, inline_image=inline_image,
                progress_cb=on_progress,
            )
            progress.progress(1.0, text="Done!")

            sent = sum(1 for r in results if r["status"] == "sent")
            skipped = sum(1 for r in results if r["status"] == "skipped")
            failed = sum(1 for r in results if r["status"] == "failed")

            status_box.success(
                f"✅ Sent: **{sent}**   ⏭️ Skipped (already sent): **{skipped}**   "
                f"❌ Failed: **{failed}**"
            )
            first_fail = next((r for r in results if r["status"] == "failed"), None)
            if first_fail:
                st.error(f"❌ Sending failed for `{first_fail['email']}` — reason:\n\n"
                         f"> {first_fail['detail']}\n\n"
                         "Tip: press **🔌 Test connection** in the sidebar to diagnose "
                         "your mailbox settings.")
            st.markdown(_md_table(results))

            # Full persistent log for debugging
            if os.path.exists(agent_mod.LOG_FILE):
                with open(agent_mod.LOG_FILE, "rb") as f:
                    log_data = f.read()
                with st.expander("📄 Full error log (email_agent.log)"):
                    st.code(log_data.decode("utf-8", errors="replace")[-5000:],
                            language=None)
                st.download_button("⬇️ Download full log", log_data,
                                   "email_agent.log", "text/plain")

            st.download_button(
                "⬇️ Download report (.csv)",
                data=_csv_bytes(results),
                file_name="campaign_report.csv", mime="text/csv")

with tab_history:
    st.title("🕘 Sent History")
    st.caption("The agent stores every email it sends in `sent_history.json` "
               "and never sends to the same company again — even after restarts.")
    history = load_history()
    if history:
        rows = [{"email": k, **v} for k, v in sorted(history.items(),
                                                     key=lambda kv: kv[1].get("sent_at", ""),
                                                     reverse=True)]
        st.markdown(_md_table(rows))
        if st.button("🗑️ Clear history (agent will contact everyone again)",
                     type="primary"):
            clear_history()
            st.rerun()
    else:
        st.info("No emails sent yet. The history will appear here after your first campaign.")

with tab_help:
    st.title("❓ Setup Help")

    st.header("1. Titan / secureserver mailbox")
    st.markdown(
        f"""
- **SMTP host:** `{smtp_host or 'smtp.titan.email'}` — port **465** (SSL) or **587** (STARTTLS)
- **Username:** your full email address (e.g. `you@yourdomain.com`)
- **Password:** your mailbox password. If you have 2FA enabled, create an
  **app password** in your Titan/GoDaddy security settings and use that instead.
- GoDaddy-hosted accounts can also use `smtpout.secureserver.net`.
"""
    )

    st.header("2. OpenRouter API key")
    st.markdown(
        """
1. Create an account at [openrouter.ai](https://openrouter.ai)
2. Go to **Keys** → **Create key** and copy it (`sk-or-v1-...`)
3. Paste it in the sidebar. Free models (names ending in `:free`) work fine.
"""
    )

    st.header("3. The .xlsx file format")
    st.markdown(
        """
| Company Name | Email |
|---|---|
| Acme Corp | info@acme.com |
| Globex | contact@globex.com |

Column names are detected automatically — just make sure one column has
company names and one has email addresses.
"""
    )

    st.header("4. Run the app")
    st.code("streamlit run app.py", language="bash")

    st.header("5. Tips")
    st.markdown(
        """
- Emails are sent **one by one with a short delay** to protect deliverability.
- A company is recorded as *sent* only when the SMTP server accepts it.
- Use the **Sent History** tab to review or reset the memory.
"""
    )
