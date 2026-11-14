"""OpenRouter API client — generates a personalized email for each company."""

import json
import re
import time

import requests

API_URL = "https://openrouter.ai/api/v1/chat/completions"

SYSTEM_PROMPT = """You are an email outreach agent. You will receive an email \
template (subject + body) and details about ONE target company. Your job is to \
personalize the email for that company.

Rules:
1. Keep the same meaning, tone, structure and ALL links/phone numbers from the template.
2. Replace placeholders like {company_name}, {email}, {sender_name}, {date} with real values.
3. The template may accidentally contain a SPECIFIC company name (copied from a \
previous email) — replace EVERY company mention in the greeting and body with the \
TARGET company name given to you.
4. Address the company naturally in the greeting and body (do not sound robotic).
5. Keep the signature at the end exactly as in the template.
6. You MAY use markdown for emphasis: **bold**, *italic*, __underline__ (they render in the email).
7. Keep the template's bullet points, links, and line breaks — do not remove structure.
8. Reply with ONLY a JSON object in exactly this format:
{"subject": "<personalized subject>", "body": "<personalized email body>"}"""


def fill_placeholders(text: str, company_name: str, email: str,
                      sender_name: str = "") -> str:
    """Simple template substitution (no AI) — also used as a fallback."""
    from datetime import date
    replacements = {
        "{company_name}": company_name or "there",
        "{company}": company_name or "there",
        "{email}": email or "",
        "{sender_name}": sender_name or "",
        "{date}": date.today().strftime("%B %d, %Y"),
    }
    for key, value in replacements.items():
        text = text.replace(key, value)
    return text


def _extract_json(content):
    """Try hard to pull a JSON object out of the model's reply."""
    if not content or not isinstance(content, str):
        return None
    # Strip markdown code fences like ```json ... ```
    content = re.sub(r"```(?:json)?", "", content).strip()

    # Fast path
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass

    # Grab from the first { to the last }
    start, end = content.find("{"), content.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(content[start:end + 1])
        except json.JSONDecodeError:
            pass
    return None


def personalize_email(api_key: str, model: str, subject_tpl: str, body_tpl: str,
                      company_name: str, email: str, sender_name: str = "",
                      timeout: int = 90) -> tuple[str, str]:
    """Ask OpenRouter to write a personalized subject + body for one company.

    Returns (subject, body). Falls back to plain placeholder substitution if
    the API fails or the reply can't be parsed.
    """
    user_prompt = (
        f"Email template\nSubject: {subject_tpl}\n\nBody:\n{body_tpl}\n\n"
        f"Target company name: {company_name}\n"
        f"Company contact email: {email}\n"
        f"Sender name (for the signature): {sender_name}\n"
        f"Today's date: {__import__('datetime').date.today().strftime('%B %d, %Y')}\n\n"
        "Write the personalized subject and body now. Reply with JSON only."
    )

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "temperature": 0.7,
        "max_tokens": 2000,
        # This model "thinks" in a hidden reasoning field that can consume the
        # whole token budget before writing the answer — disable it.
        "reasoning": {"enabled": False},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }

    # Free models on OpenRouter are often rate-limited (429) — retry a few
    # times with growing pauses before falling back to plain templates.
    for attempt in range(3):
        try:
            resp = requests.post(API_URL, headers=headers, json=payload, timeout=timeout)
            resp.raise_for_status()
            message = resp.json()["choices"][0]["message"]
            content = message.get("content") or ""
            if not content.strip():
                # Reasoning models sometimes put the whole answer in "reasoning"
                content = message.get("reasoning") or ""
            data = _extract_json(content)
            if data and data.get("subject") and data.get("body"):
                return str(data["subject"]).strip(), str(data["body"]).strip()
        except Exception:  # noqa: BLE001 — retry, then fall back to templates
            if attempt < 2:
                time.sleep(10 * (attempt + 1))  # 10s, then 20s

    # Fallback: no AI — just fill the placeholders
    return (
        fill_placeholders(subject_tpl, company_name, email, sender_name),
        fill_placeholders(body_tpl, company_name, email, sender_name),
    )
