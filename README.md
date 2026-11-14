# 📧 Email Sending Agent (Streamlit)

An agent that takes a **.xlsx file of companies** and an **email format**, then
uses **OpenRouter AI** to personalize and send a separate email to every company
via your **Titan / secureserver.net** mailbox — and it **remembers** every
company it already emailed so it never sends twice.

## ✨ Features
- Upload `.xlsx` (or `.csv`) with company name + email columns (auto-detected)
- Write your email format once — placeholders supported:
  `{company_name}`, `{email}`, `{sender_name}`, `{date}`
- AI personalization per company through the OpenRouter API
- Each company gets its **own separate email**
- 🧠 Persistent memory (`sent_history.json`) — already-contacted companies are skipped
- Live progress, downloadable CSV report, and a sent-history viewer
- Friendly Streamlit UI

## 🚀 Quick start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. (Optional) save credentials in .env — see .env.example
copy .env.example .env

# 3. Run the app
streamlit run app.py
```

## 🔐 Mailbox settings (Titan / secureserver)

| Setting | Value |
|---|---|
| SMTP host | `smtp.titan.email` |
| SMTP port | `465` (SSL) or `587` (STARTTLS) |
| Username | your full email address |
| Password | mailbox password (or **app password** if 2FA is on) |

> GoDaddy-hosted accounts can also use `smtpout.secureserver.net`.

## 🤖 OpenRouter key

1. Sign up at [openrouter.ai](https://openrouter.ai)
2. Go to **Keys → Create key**, copy the `sk-or-v1-...` value
3. Paste it into the app sidebar

Default model: `meta-llama/llama-3.3-70b-instruct:free` (free). You can change it
to any model on OpenRouter, e.g. `google/gemini-2.0-flash-exp:free`.

## 📄 Excel file format

| Company Name | Email |
|---|---|
| Acme Corp | info@acme.com |
| Globex Ltd | contact@globex.com |

Column names are detected automatically — one column with company names and one
with emails is all it takes.

## 🧪 Test file
Generate a sample companies file:

```bash
python create_sample_xlsx.py   # -> companies.xlsx
```

## 🧠 How memory works
Every successful send is written to `sent_history.json`. On any later run the
agent checks this file and marks those companies as **skipped**. To start fresh,
open the **Sent History** tab and click *Clear history*.
