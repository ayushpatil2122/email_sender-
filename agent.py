"""The email agent: Excel in -> personalized emails out, one per company.

Flow:
1. Read companies (.xlsx with company name + email columns)
2. Skip any company/email we already sent to (memory.py)
3. Personalize the email format for each company (OpenRouter, or plain templates)
4. Send each email separately via Titan SMTP
5. Remember every successful send
"""

import csv
import io
import os
import re
import smtplib
import time
import traceback
from datetime import datetime

import memory
from openpyxl import load_workbook
from openrouter_client import personalize_email
from smtp_sender import SmtpSession

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "email_agent.log")


def _log(line: str) -> None:
    """Append a timestamped line to email_agent.log (best effort)."""
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {line}\n")
    except OSError:
        pass


def _cell(row: list[str], idx: int) -> str:
    """Safe cell access — short rows are padded with empty strings."""
    return row[idx].strip() if 0 <= idx < len(row) else ""


def _load_rows(file) -> list[list[str]]:
    """Load every row of an .xlsx/.csv file as lists of strings.

    Works with a file path or a file-like object (e.g. Streamlit upload).
    """
    fname = str(getattr(file, "name", "") or file)

    if fname.lower().endswith(".csv"):
        if hasattr(file, "read"):
            raw = file.read()
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8-sig", errors="replace")
            reader = csv.reader(io.StringIO(raw))
        else:
            fh = open(file, newline="", encoding="utf-8-sig")
            reader = csv.reader(fh)
        return [row for row in reader if any(c.strip() for c in row)]

    # Excel file
    wb = load_workbook(file, read_only=True, data_only=True)
    try:
        ws = wb.active
        rows = []
        for values in ws.iter_rows(values_only=True):
            cells = [("" if v is None else str(v).strip()) for v in values]
            if any(cells):
                rows.append(cells)
        return rows
    finally:
        wb.close()


def read_companies(file) -> list[dict]:
    """Read a companies file and return [{'company': ..., 'email': ...}, ...].

    Column names are detected automatically (anything containing
    'company'/'name' and 'email'/'mail'). Duplicate rows and invalid
    addresses are removed.
    """
    rows = _load_rows(file)
    if not rows:
        return []

    header = rows[0]
    lowered = [h.lower() for h in header]
    company_col = next(
        (i for i, low in enumerate(lowered) if "company" in low or "name" in low), 0)
    email_col = next(
        (i for i, low in enumerate(lowered) if "email" in low or "mail" in low),
        1 if len(header) > 1 else 0)

    # If the first row already contains a real email it is data, not a header
    data_rows = rows if EMAIL_RE.match(_cell(rows[0], email_col)) else rows[1:]

    companies, seen = [], set()
    for row in data_rows:
        name = _cell(row, company_col)
        email = _cell(row, email_col).lower()
        if not email or not EMAIL_RE.match(email):
            continue
        if email in seen:  # skip duplicate rows inside the file
            continue
        seen.add(email)
        companies.append({"company": name, "email": email})
    return companies


def run_campaign(companies: list[dict], subject_tpl: str, body_tpl: str,
                 smtp_host: str, smtp_port: int, username: str, password: str,
                 from_name: str = "", openrouter_key: str = "",
                 openrouter_model: str = "", use_ai: bool = True,
                 delay: float = 1.0, attachments: list[dict] | None = None,
                 imap_host: str = "", inline_image: dict | None = None,
                 progress_cb=None) -> list[dict]:
    """Run the campaign over all companies.

    progress_cb(current, total, result) is called after each company.
    attachments: optional list of {"name": ..., "data": bytes} sent with every email.
    imap_host: if set, a copy of each sent email is saved to the mailbox's
    Sent folder via IMAP (so it shows in webmail too).
    inline_image: optional {"name": ..., "data": bytes} photo embedded at top.
    Returns a list of result dicts: {company, email, status, detail}.
    Status is one of: sent, skipped (already sent), failed.
    """
    results = []
    total = len(companies)
    _log(f"CAMPAIGN START — {total} companies | host={smtp_host}:{smtp_port} | "
         f"user={username} | AI={'on' if use_ai and openrouter_key.strip() else 'off'} | "
         f"attachments={[a.get('name') for a in (attachments or [])]}")

    def finish(result: dict) -> None:
        results.append(result)
        if progress_cb:
            progress_cb(len(results), total, result)

    # --- First pass: memory + template checks (nothing is sent yet)
    pending = []
    for c in companies:
        company, email = c["company"], c["email"]
        if memory.has_been_sent(email):
            finish({"company": company, "email": email, "status": "skipped",
                    "detail": "Already sent previously"})
            _log(f"SKIPPED {email} ({company}) — already sent previously")
            continue
        if not subject_tpl.strip() or not body_tpl.strip():
            finish({"company": company, "email": email, "status": "failed",
                    "detail": "Email format is empty"})
            _log(f"FAILED {email} ({company}) — email format is empty")
            continue
        pending.append(c)

    if not pending:
        return results

    # --- Sending phase: ONE authenticated connection reused for every email
    session = SmtpSession(smtp_host, smtp_port, username, password)
    auth_fails = 0
    stop_reason = None
    try:
        try:
            session.connect()
        except smtplib.SMTPAuthenticationError as exc:
            _log(f"ABORTED — wrong username/password: {exc}")
            for c in pending:
                finish({"company": c["company"], "email": c["email"],
                        "status": "failed",
                        "detail": f"Wrong username or password ({exc}). "
                                  "Reset the mailbox password, then run again."})
            return results
        except (smtplib.SMTPException, TimeoutError, ConnectionError, OSError) as exc:
            _log(f"ABORTED — cannot connect: {type(exc).__name__}: {exc}")
            for c in pending:
                finish({"company": c["company"], "email": c["email"],
                        "status": "failed",
                        "detail": f"{type(exc).__name__}: {exc} — the server is not "
                                  "accepting connections (likely a temporary block "
                                  "after failed logins). Wait ~1 hour and retry."})
            return results

        for j, c in enumerate(pending):
            company, email = c["company"], c["email"]
            try:
                # --- Personalize (AI or plain template)
                if use_ai and openrouter_key.strip():
                    subject, body = personalize_email(
                        openrouter_key,
                        openrouter_model or "meta-llama/llama-3.3-70b-instruct:free",
                        subject_tpl, body_tpl, company, email, from_name,
                    )
                else:
                    from openrouter_client import fill_placeholders
                    subject = fill_placeholders(subject_tpl, company, email, from_name)
                    body = fill_placeholders(body_tpl, company, email, from_name)

                # --- Send this company its own separate email
                raw_message = session.send(from_name, email, subject, body,
                                           attachments, inline_image)

                # --- Save a copy to the webmail Sent folder (optional)
                if imap_host.strip():
                    from smtp_sender import save_copy_to_sent
                    okc, msgc = save_copy_to_sent(imap_host.strip(), 993,
                                                  username, password, raw_message)
                    _log(f"SENT-COPY {email} — {msgc}")

                memory.record_sent(email, company, subject)  # remember forever
                finish({"company": company, "email": email,
                        "status": "sent", "detail": subject})
                _log(f"SENT {email} ({company}) — subject: {subject}")
                auth_fails = 0
                if j < len(pending) - 1 and delay > 0:
                    time.sleep(delay)

            except smtplib.SMTPAuthenticationError as exc:
                auth_fails += 1
                detail = f"Wrong username or password ({exc})"
                finish({"company": company, "email": email,
                        "status": "failed", "detail": detail})
                _log(f"FAILED {email} ({company}) — {detail}")
                if auth_fails >= 3:
                    stop_reason = ("Stopped: the server rejected the password "
                                   "3 times. Reset your mailbox password, then "
                                   "start the campaign again.")
                    break

            except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError,
                    TimeoutError, ConnectionError, OSError) as exc:
                detail = f"{type(exc).__name__}: {exc}"
                finish({"company": company, "email": email,
                        "status": "failed", "detail": detail})
                _log(f"FAILED {email} ({company}) — {detail}")
                # Try one reconnect so a dropped connection doesn't kill the run
                try:
                    session.close()
                    time.sleep(5)
                    session.connect()
                except Exception as exc2:  # noqa: BLE001 — reconnect also failed
                    stop_reason = ("Stopped: the mail server is not accepting "
                                   f"connections ({type(exc2).__name__}: {exc2}). "
                                   "This is usually a temporary block after failed "
                                   "logins — wait ~1 hour, make sure the password "
                                   "is correct, then retry.")
                    break

        if stop_reason:
            _log(f"ABORTED — {stop_reason}")
            for c in pending[j + 1:]:
                finish({"company": c["company"], "email": c["email"],
                        "status": "failed", "detail": stop_reason})

    finally:
        session.close()

    return results
