"""Owner review of saved invoices. This module never writes to the ledger."""
import os
import re
from datetime import datetime

from .messages import is_authorized, normalize_phone


def owner_phone():
    phone = normalize_phone(os.getenv("WHATSAPP_OWNER_PHONE") or os.getenv("BOSS_PHONE_1", ""))
    return phone if phone and is_authorized(phone) else None


def extract_invoice(text):
    """Require one unambiguous labeled value per field, in whole CDF."""
    lines = [" ".join(line.split()) for line in text.splitlines()]

    def field(label):
        pattern = re.compile(rf"(?:{label})(?:\s*[:=-]\s*|\s+)(.+)", re.I)
        values = {m[1] for line in lines if (m := pattern.fullmatch(line))}
        return values.pop() if len(values) == 1 else ""

    supplier = field("supplier|vendor|fournisseur")
    date = field("date(?: de facture)?|invoice date")
    total = field("amount(?: due)?|grand total|total(?: ttc)?|montant(?: total)?|net à payer")
    if not supplier or len(supplier) > 120 or not supplier.isprintable():
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            date = datetime.strptime(date, fmt).date().isoformat()
            break
        except ValueError:
            continue
    else:
        return None
    match = re.fullmatch(
        r"(?:(?:CDF|FC) *)?([0-9]+|[0-9]{1,3}(?: [0-9]{3})+|[0-9]{1,3}(?:,[0-9]{3})+)"
        r"(?:[.,]00)?(?: *(?:CDF|FC))?", total, re.I
    )
    if not match or len(total) > 32:
        return None
    amount = int(re.sub("[ ,]", "", match[1]))
    if not 0 < amount < 2**63:
        return None
    return {"supplier": supplier, "date": date, "amount": amount}


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS invoice_reviews(
            digest TEXT PRIMARY KEY, job TEXT UNIQUE, owner TEXT NOT NULL,
            supplier TEXT, invoice_date TEXT, amount INTEGER,
            state TEXT NOT NULL, prompted INTEGER
        );
        CREATE UNIQUE INDEX IF NOT EXISTS one_review ON invoice_reviews(owner)
            WHERE state IN ('sending','pending');
        CREATE TABLE IF NOT EXISTS approval_responses(
            mid TEXT PRIMARY KEY, reply TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS dry_run_entries(
            digest TEXT PRIMARY KEY, approval_id TEXT UNIQUE, supplier TEXT,
            transaction_date TEXT, exit_amount INTEGER, currency TEXT, recorded_by TEXT
        );
    """)


def reserve(db, digest, job, invoice, owner):
    initialize(db)
    db.execute("""
        INSERT OR IGNORE INTO invoice_reviews
        VALUES (?, ?, ?, ?, ?, ?, 'sending', NULL)
    """, (digest, job, owner, invoice["supplier"], invoice["date"], invoice["amount"]))
    row = db.execute("SELECT * FROM invoice_reviews WHERE digest=?", (digest,)).fetchone()
    if not row:
        return "waiting"
    if row["job"] != job or row["state"] != "sending":
        return "duplicate"
    if row["owner"] != owner:
        raise ValueError("Owner changed during review")
    return (f"Supplier: {row['supplier']}\nDate: {row['invoice_date']}\n"
            f"Amount: {row['amount']} CDF\nDry run only. Is this correct? Reply YES or NO.")


def decide(db, message):
    """Record the decision and its replayable reply in a single transaction."""
    initialize(db)
    db.execute("BEGIN IMMEDIATE")
    try:
        previous = db.execute("SELECT reply FROM approval_responses WHERE mid=?",
                              (message.message_id,)).fetchone()
        if previous:
            db.commit()
            return previous[0]
        owner = owner_phone()
        row = db.execute("SELECT * FROM invoice_reviews WHERE owner=? AND state='pending'",
                         (owner,)).fetchone()
        reply = "No pending invoice for this reply."
        if (row and message.text.strip().upper() in ("YES", "NO")
                and normalize_phone(message.sender) == owner
                and (not message.timestamp or (message.timestamp.isdecimal()
                     and int(message.timestamp) >= row["prompted"]))):
            approved = message.text.strip().upper() == "YES"
            if approved:
                db.execute("""
                    INSERT INTO dry_run_entries VALUES (?, ?, ?, ?, ?, 'CDF', ?)
                """, (row["digest"], message.message_id, row["supplier"],
                      row["invoice_date"], row["amount"], owner))
                reply = "Approved in dry run. No ledger changes."
            else:
                reply = "Invoice declined. No entry created."
            db.execute("UPDATE invoice_reviews SET state=? WHERE digest=?",
                       ("approved" if approved else "declined", row["digest"]))
        db.execute("INSERT INTO approval_responses VALUES (?, ?)", (message.message_id, reply))
    except BaseException:
        db.rollback()
        raise
    else:
        db.commit()
    return reply
