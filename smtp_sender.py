"""SMTP sender for Titan / secureserver.net mailboxes.

Titan (secureserver.titan.email) settings:
  - Host: smtp.titan.email   Port: 465 (SSL)  or 587 (STARTTLS)
  - Username: your full email address
  - Password: the mailbox password (or app password if enabled)

For GoDaddy-hosted secureserver accounts, smtpout.secureserver.net also works.

Formatting in the email body:
  **bold**   *italic*   __underline__   -> rendered in the HTML part,
  while the plain-text part keeps the same words without the markers.
"""

import html
import mimetypes
import re
import smtplib
import ssl
from email.mime.application import MIMEApplication
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

_BOLD_RE = re.compile(r"\*\*(.+?)\*\*", re.S)
_UNDERLINE_RE = re.compile(r"(?<!\w)__(.+?)__(?!\w)", re.S)
_ITALIC_RE = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", re.S)


def _markdown_to_html(text: str) -> str:
    """Convert a simple markdown subset to safe HTML for the HTML part."""
    out = html.escape(text)                       # make raw <, >, & safe
    out = _BOLD_RE.sub(r"<b>\1</b>", out)
    out = _UNDERLINE_RE.sub(r"<u>\1</u>", out)
    out = _ITALIC_RE.sub(r"<i>\1</i>", out)
    out = out.replace("\n", "<br>")
    return out


def _strip_markdown(text: str) -> str:
    """Remove the formatting markers for the plain-text version."""
    out = _BOLD_RE.sub(r"\1", text)
    out = _UNDERLINE_RE.sub(r"\1", out)
    out = _ITALIC_RE.sub(r"\1", out)
    return out


def _build_message(from_name: str, from_addr: str, to_addr: str,
                   subject: str, body_text: str,
                   attachments: list[dict] | None = None,
                   inline_image: dict | None = None) -> MIMEMultipart:
    """Build a MIME message: text (plain + HTML) plus optional attachments.

    `attachments` is a list of {"name": "file.pdf", "data": b"..."} dicts.
    `inline_image` is {"name": ..., "data": bytes} — embedded at the TOP of the
    email body so recipients see the photo above the text.
    """
    msg = MIMEMultipart("mixed")
    body_part = MIMEMultipart("alternative")
    body_part.attach(MIMEText(_strip_markdown(body_text), "plain", "utf-8"))

    # HTML part (bold/italic/underline actually render)
    html_body = _markdown_to_html(body_text)
    if inline_image and inline_image.get("data"):
        cid = inline_image.get("cid") or inline_image.get("name") or "photo.png"
        html_body = (
            f'<img src="cid:{cid}" style="display:block; max-width:100%; '
            f'height:auto; margin-bottom:16px;" alt="photo">{html_body}'
        )
    html = (
        '<html><body style="font-family: Arial, sans-serif; font-size: 14px; '
        f'line-height: 1.6;">{html_body}</body></html>'
    )
    body_part.attach(MIMEText(html, "html", "utf-8"))

    if inline_image and inline_image.get("data"):
        # related part so <img src="cid:..."> resolves inside this message
        related = MIMEMultipart("related")
        related.attach(body_part)
        data, name = inline_image["data"], inline_image.get("name") or "photo.png"
        ctype, _ = mimetypes.guess_type(name)
        maintype, _, subtype = (ctype or "image/png").partition("/")
        image_part = MIMEImage(data, _subtype=subtype, Name=name)
        image_part.add_header("Content-ID",
                              f"<{inline_image.get('cid') or inline_image.get('name') or 'photo.png'}>")
        image_part.add_header("Content-Disposition", "inline", filename=name)
        related.attach(image_part)
        msg.attach(related)
    else:
        msg.attach(body_part)

    # Attachments (PDFs etc.) — same files go to every recipient
    for att in attachments or []:
        data, name = att.get("data"), att.get("name") or "attachment.pdf"
        if not data:
            continue
        ctype, _ = mimetypes.guess_type(name)
        maintype, _, subtype = (ctype or "application/octet-stream").partition("/")
        part = MIMEApplication(data, Name=name,
                               _subtype=subtype if maintype == "application" else "octet-stream")
        part["Content-Disposition"] = f'attachment; filename="{name}"'
        msg.attach(part)

    msg["From"] = formataddr((from_name or from_addr, from_addr))
    msg["To"] = to_addr
    msg["Subject"] = subject
    return msg


def test_sent_folder(imap_host: str, username: str, password: str) -> tuple[bool, str]:
    """Verify IMAP login works and a Sent folder exists (for Sent copies)."""
    import imaplib

    try:
        m = imaplib.IMAP4_SSL(imap_host, 993, timeout=20)
        m.login(username, password)
        try:
            for name in ("Sent", "Sent Items", "Sent Messages", "INBOX.Sent",
                         '"Sent Items"', "INBOX/Sent"):
                try:
                    if m.select(name)[0] == "OK":
                        return True, f"IMAP login OK — Sent folder found ('{name}')."
                except Exception:  # noqa: BLE001
                    continue
            typ, boxes = m.list()
            for box in boxes or []:
                text = box.decode(errors="replace")
                if "sent" in text.lower():
                    candidate = text.split("/")[-1].strip().strip('"')
                    if m.select(candidate)[0] == "OK":
                        return True, f"IMAP login OK — Sent folder found ('{candidate}')."
            return False, "IMAP login OK but no Sent folder found."
        finally:
            try:
                m.logout()
            except Exception:  # noqa: BLE001
                pass
    except Exception as exc:  # noqa: BLE001
        return False, f"IMAP {type(exc).__name__}: {exc}"


def test_login(host: str, port: int, username: str, password: str,
               timeout: int = 20) -> tuple[bool, str]:
    """Try connecting + logging in WITHOUT sending anything.

    Returns (ok, message). The message is a friendly explanation on failure.
    """
    try:
        server = _connect(host, int(port), timeout)
        try:
            server.login(username, password)
            return True, "Login successful — the mailbox is ready to send."
        finally:
            try:
                server.quit()
            except Exception:  # noqa: BLE001
                pass
    except smtplib.SMTPAuthenticationError as exc:
        return False, (
            f"Wrong username or password ({exc}).\n\n"
            "- Username must be your **full email address**.\n"
            "- If 2FA/two-step verification is enabled on your mailbox, you must use an "
            "**app password** (created in your Titan/GoDaddy account security settings), "
            "not your normal password.")
    except smtplib.SMTPConnectError as exc:
        return False, f"Server refused the connection ({exc}). Check the SMTP host/port."
    except (smtplib.SMTPException, TimeoutError, ConnectionError, OSError) as exc:
        return False, f"Connection failed: {exc}"


def _make_ssl_context(verified: bool = True) -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    if not verified:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _connect(host: str, port: int, timeout: int) -> smtplib.SMTP:
    """Connect to the SMTP server with certificate verification.

    If the local machine is missing the CA certificate chain (common on some
    Windows setups), fall back to an unverified TLS connection so sending
    still works (the connection stays encrypted).
    """
    try:
        if int(port) == 465:
            return smtplib.SMTP_SSL(host, int(port), timeout=timeout,
                                    context=_make_ssl_context(True))
        server = smtplib.SMTP(host, int(port), timeout=timeout)
        server.starttls(context=_make_ssl_context(True))
        return server
    except ssl.SSLError as exc:
        # Certificate could not be verified locally — retry unverified
        if int(port) == 465:
            server = smtplib.SMTP_SSL(host, int(port), timeout=timeout,
                                      context=_make_ssl_context(False))
        else:
            server = smtplib.SMTP(host, int(port), timeout=timeout)
            server.starttls(context=_make_ssl_context(False))
        return server


def save_copy_to_sent(imap_host: str, imap_port: int, username: str, password: str,
                      message_bytes: bytes) -> tuple[bool, str]:
    """Append a sent message to the mailbox's Sent folder via IMAP.

    SMTP sending does not automatically copy messages to the webmail Sent
    folder, so we do it ourselves. Returns (ok, detail). Never raises.
    """
    import imaplib
    import time

    try:
        m = imaplib.IMAP4_SSL(imap_host, int(imap_port), timeout=20)
        m.login(username, password)
        try:
            # Find the Sent folder (name varies by provider)
            sent_folder = None
            for name in ("Sent", "Sent Items", "Sent Messages", "INBOX.Sent",
                         '"Sent Items"', "INBOX/Sent"):
                try:
                    if m.select(name)[0] == "OK":
                        sent_folder = name
                        break
                except Exception:  # noqa: BLE001
                    continue
            if sent_folder is None:
                typ, boxes = m.list()
                for box in boxes or []:
                    text = box.decode(errors="replace")
                    if "sent" in text.lower():
                        candidate = text.split("/")[-1].strip().strip('"')
                        if m.select(candidate)[0] == "OK":
                            sent_folder = candidate
                            break
            if sent_folder is None:
                return False, "No Sent folder found on the IMAP server."
            m.append(sent_folder, "\\Seen",
                     imaplib.Time2Internaldate(time.time()), message_bytes)
            return True, f"Copy saved to the {sent_folder} folder."
        finally:
            try:
                m.logout()
            except Exception:  # noqa: BLE001
                pass
    except Exception as exc:  # noqa: BLE001 — a Sent-copy failure must not stop sending
        return False, f"{type(exc).__name__}: {exc}"


class SmtpSession:
    """One authenticated SMTP connection, reused for many emails.

    Reusing a single connection is faster and avoids triggering the
    server's per-connection rate limits during bulk sending.
    """

    def __init__(self, host: str, port: int, username: str, password: str,
                 timeout: int = 30):
        self.host, self.port = host, int(port)
        self.username, self.password = username, password
        self.timeout = timeout
        self.server = None

    def connect(self):
        """Connect and log in. Raises smtplib errors on bad credentials."""
        self.server = _connect(self.host, self.port, self.timeout)
        self.server.login(self.username, self.password)
        return self.server

    def send(self, from_name: str, to_addr: str, subject: str, body_text: str,
             attachments: list[dict] | None = None,
             inline_image: dict | None = None) -> bytes:
        if self.server is None:
            raise smtplib.SMTPServerDisconnected("Not connected")
        msg = _build_message(from_name or self.username, self.username, to_addr,
                             subject, body_text, attachments, inline_image)
        self.server.sendmail(self.username, [to_addr], msg.as_string())
        return msg.as_string().encode("utf-8")

    def close(self):
        if self.server is not None:
            try:
                self.server.quit()
            except Exception:  # noqa: BLE001
                pass
            self.server = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def send_email(host: str, port: int, username: str, password: str,
               from_name: str, to_addr: str, subject: str, body_text: str,
               attachments: list[dict] | None = None,
               inline_image: dict | None = None,
               timeout: int = 30) -> None:
    """Send one email. Raises an exception on failure so the agent can log it."""
    with SmtpSession(host, port, username, password, timeout) as session:
        session.send(from_name, to_addr, subject, body_text, attachments,
                       inline_image)
