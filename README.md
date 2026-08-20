# Narc - Simple Invoice App

A lightweight Flask invoice tool for freelancers and small businesses.

## What it does
- Create invoices in a simple form.
- Add line items quickly (`description, quantity, rate`).
- Track invoice status (`draft` / `sent`).
- Email invoices directly to clients through SMTP.

## Quick start
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Then open `http://127.0.0.1:5000`.

## SMTP setup (for emailing invoices)
Set environment variables before running:

```bash
export SMTP_HOST="smtp.example.com"
export SMTP_PORT="587"
export SMTP_USER="you@example.com"
export SMTP_PASSWORD="your-password"
export SMTP_FROM="billing@example.com"
```

Optional for production-ish sessions:

```bash
export FLASK_SECRET_KEY="replace-me"
```

## Notes
- Invoice data is stored in `invoices.db` (SQLite).
- Due date defaults to 14 days after creation.
