from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
import smtplib

from flask import Flask, flash, redirect, render_template, request, url_for

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "invoices.db"

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-change-me")


@dataclass
class InvoiceItem:
    description: str
    quantity: float
    rate: float

    @property
    def amount(self) -> float:
        return self.quantity * self.rate


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_db()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_name TEXT NOT NULL,
            client_email TEXT NOT NULL,
            invoice_date TEXT NOT NULL,
            due_date TEXT NOT NULL,
            notes TEXT,
            total REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS invoice_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER NOT NULL,
            description TEXT NOT NULL,
            quantity REAL NOT NULL,
            rate REAL NOT NULL,
            amount REAL NOT NULL,
            FOREIGN KEY(invoice_id) REFERENCES invoices(id)
        );
        """
    )
    conn.commit()
    conn.close()


def parse_items(raw_items: str) -> list[InvoiceItem]:
    items: list[InvoiceItem] = []
    for line in raw_items.splitlines():
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != 3:
            raise ValueError(
                "Each line item must use: description, quantity, rate"
            )
        description, qty_raw, rate_raw = parts
        quantity = float(qty_raw)
        rate = float(rate_raw)
        if quantity <= 0 or rate < 0:
            raise ValueError("Quantity must be > 0 and rate must be >= 0")
        items.append(InvoiceItem(description=description, quantity=quantity, rate=rate))

    if not items:
        raise ValueError("Add at least one line item")

    return items


def fetch_invoice(invoice_id: int) -> tuple[sqlite3.Row, list[sqlite3.Row]]:
    conn = get_db()
    invoice = conn.execute(
        "SELECT * FROM invoices WHERE id = ?", (invoice_id,)
    ).fetchone()
    if invoice is None:
        conn.close()
        raise LookupError("Invoice not found")

    items = conn.execute(
        "SELECT * FROM invoice_items WHERE invoice_id = ? ORDER BY id ASC", (invoice_id,)
    ).fetchall()
    conn.close()
    return invoice, items


def build_invoice_email(invoice: sqlite3.Row, items: list[sqlite3.Row]) -> tuple[str, str]:
    subject = f"Invoice #{invoice['id']} from {invoice['client_name']}"

    item_rows = "\n".join(
        f"- {item['description']}: {item['quantity']} x ${item['rate']:.2f} = ${item['amount']:.2f}"
        for item in items
    )

    body = (
        f"Hello,\n\n"
        f"Please find your invoice details below:\n\n"
        f"Invoice ID: {invoice['id']}\n"
        f"Invoice Date: {invoice['invoice_date']}\n"
        f"Due Date: {invoice['due_date']}\n\n"
        f"Items:\n{item_rows}\n\n"
        f"Total: ${invoice['total']:.2f}\n\n"
        f"Notes: {invoice['notes'] or 'N/A'}\n\n"
        f"Thank you."
    )
    return subject, body


def send_invoice_email(to_email: str, subject: str, body: str) -> None:
    smtp_host = os.getenv("SMTP_HOST")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER")
    smtp_password = os.getenv("SMTP_PASSWORD")
    smtp_from = os.getenv("SMTP_FROM", smtp_user or "")

    if not smtp_host or not smtp_user or not smtp_password or not smtp_from:
        raise RuntimeError(
            "SMTP settings are missing. Set SMTP_HOST, SMTP_USER, SMTP_PASSWORD, SMTP_FROM."
        )

    message = EmailMessage()
    message["From"] = smtp_from
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body)

    with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
        server.starttls()
        server.login(smtp_user, smtp_password)
        server.send_message(message)


@app.route("/")
def index() -> str:
    conn = get_db()
    invoices = conn.execute(
        "SELECT * FROM invoices ORDER BY created_at DESC"
    ).fetchall()
    conn.close()
    return render_template("index.html", invoices=invoices)


@app.route("/invoices/new", methods=["GET", "POST"])
def create_invoice() -> str:
    if request.method == "POST":
        client_name = request.form.get("client_name", "").strip()
        client_email = request.form.get("client_email", "").strip()
        notes = request.form.get("notes", "").strip()
        raw_items = request.form.get("items", "")

        invoice_date = datetime.utcnow().date()
        due_date = invoice_date + timedelta(days=14)

        if not client_name or not client_email:
            flash("Client name and email are required.", "error")
            return render_template("new_invoice.html")

        try:
            items = parse_items(raw_items)
        except ValueError as err:
            flash(str(err), "error")
            return render_template("new_invoice.html")

        total = sum(item.amount for item in items)

        conn = get_db()
        cursor = conn.execute(
            """
            INSERT INTO invoices (client_name, client_email, invoice_date, due_date, notes, total, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                client_name,
                client_email,
                str(invoice_date),
                str(due_date),
                notes,
                total,
                datetime.utcnow().isoformat(),
            ),
        )
        invoice_id = cursor.lastrowid

        conn.executemany(
            """
            INSERT INTO invoice_items (invoice_id, description, quantity, rate, amount)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (invoice_id, item.description, item.quantity, item.rate, item.amount)
                for item in items
            ],
        )
        conn.commit()
        conn.close()

        flash("Invoice created.", "success")
        return redirect(url_for("view_invoice", invoice_id=invoice_id))

    return render_template("new_invoice.html")


@app.route("/invoices/<int:invoice_id>")
def view_invoice(invoice_id: int) -> str:
    try:
        invoice, items = fetch_invoice(invoice_id)
    except LookupError:
        flash("Invoice not found", "error")
        return redirect(url_for("index"))

    return render_template("invoice_detail.html", invoice=invoice, items=items)


@app.route("/invoices/<int:invoice_id>/send", methods=["POST"])
def email_invoice(invoice_id: int) -> str:
    try:
        invoice, items = fetch_invoice(invoice_id)
        subject, body = build_invoice_email(invoice, items)
        send_invoice_email(invoice["client_email"], subject, body)

        conn = get_db()
        conn.execute(
            "UPDATE invoices SET status = 'sent' WHERE id = ?",
            (invoice_id,),
        )
        conn.commit()
        conn.close()

        flash(f"Invoice emailed to {invoice['client_email']}", "success")
    except Exception as err:  # noqa: BLE001
        flash(f"Could not send invoice: {err}", "error")

    return redirect(url_for("view_invoice", invoice_id=invoice_id))


if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5000)
