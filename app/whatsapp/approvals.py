"""Owner review and posting of saved invoices."""
import os
import re
from datetime import datetime

from app.database.connection import get_database_path

from .messages import is_authorized, normalize_phone


def owner_phone():
    phone = normalize_phone(os.getenv("WHATSAPP_OWNER_PHONE") or os.getenv("BOSS_PHONE_1", ""))
    return phone if phone and is_authorized(phone) else None


def _fuel_details(invoice, text):
    supplier = invoice["supplier"]
    station = re.search(
        r"\b(?:station[- ]service|(?:fuel|gas|petrol) station|"
        r"total ?energies|shell|engen|puma energy|obil|cobil|obilibya|ola energy|mobil)\b", supplier, re.I
    )
    fuel = re.search(r"\b(?:mazout|gasoil|diesel|carburant)\b", text, re.I)
    if not (fuel or station or any(str(invoice.get(k)).lower() == "mazout"
                                   for k in ("category", "type"))):
        return {}
    # Only explicit volumes count. Conflicting quantities need owner review.
    unit = r"(?:litres?|liters?|ltrs?|l)\b"
    number = r"([0-9]{1,9}(?:[.,][0-9]{1,3})?)"
    values = re.findall(r"(?<![\w.,/+-])" + number + r"[ \t]*" + unit, text, re.I)
    values += re.findall(r"\b" + unit + r"[ \t]*[:=][ \t]*" + number + r"(?![\w.,])", text, re.I)
    volumes = {float(v.replace(",", ".")) for v in values}
    litres = volumes.pop() if len(volumes) == 1 else None
    return {"category": "mazout", "litres": litres or None}


def extract_invoice(text, message_text=""):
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
    invoice = {"supplier": supplier, "date": date, "amount": amount}
    invoice.update(_fuel_details(invoice, text + "\n" + message_text))
    return invoice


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
        CREATE TABLE IF NOT EXISTS invoice_posting_details(
            digest TEXT PRIMARY KEY, category TEXT, litres REAL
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
    category = invoice.get("category")
    if _fuel_details(invoice, invoice["supplier"]):
        category = "mazout"
    litres = invoice.get("litres")
    db.execute("INSERT OR IGNORE INTO invoice_posting_details VALUES (?, ?, ?)",
               (digest, category, litres))
    detail = ""
    if category == "mazout":
        detail = (f"Mazout: {litres:g} L at {row['amount'] / litres:,.2f} CDF/L\n"
                  if litres else "Mazout: litres missing. Confirm separately. Stock unchanged.\n")
    return (f"Supplier: {row['supplier']}\nDate: {row['invoice_date']}\n"
            f"Amount: {row['amount']} CDF\n{detail}YES records this expense. Is this correct? Reply YES or NO.")


def _post_expense(db, row):
    period = db.execute("""
        SELECT id FROM ledger.financial_periods
        WHERE status='OPEN' AND currency='CDF' AND ? BETWEEN start_date AND end_date
    """, (row["invoice_date"],)).fetchone()
    if not period:
        return False
    cursor = db.execute("""
        INSERT INTO ledger.transactions
            (period_id, transaction_date, transaction_type, description,
             exit_amount, currency, reference, recorded_by, notes)
        VALUES (?, ?, 'SORTIE', ?, ?, 'CDF', ?, ?, ?)
    """, (period["id"], row["invoice_date"], row["supplier"], row["amount"],
          "invoice:" + row["digest"], row["owner"], row["category"]))
    if row["category"] == "mazout":
        # Create on first use so existing ledgers need no manual migration.
        db.execute("""
            CREATE TABLE IF NOT EXISTS ledger.mazout_purchases(
                transaction_id INTEGER PRIMARY KEY REFERENCES transactions(id) ON DELETE CASCADE,
                litres REAL CHECK(litres > 0),
                litres_missing INTEGER GENERATED ALWAYS AS (litres IS NULL) STORED
            )
        """)
        db.execute("""
            CREATE VIEW IF NOT EXISTS ledger.mazout_stock AS
            SELECT t.id AS transaction_id, t.transaction_date, t.exit_amount AS cost_cdf,
                   m.litres, m.litres_missing, t.exit_amount / m.litres AS price_per_litre,
                   TOTAL(m.litres) OVER (ORDER BY t.transaction_date, t.id) AS stock_litres
            FROM mazout_purchases m JOIN transactions t ON t.id = m.transaction_id
        """)
        db.execute("INSERT INTO ledger.mazout_purchases(transaction_id, litres) VALUES (?, ?)",
                   (cursor.lastrowid, row["litres"]))
    return True


def decide(db, message):
    """Record the decision and its replayable reply in a single transaction."""
    initialize(db)
    owner = owner_phone()
    approved = message.text.strip().upper() == "YES"
    attached = approved and owner and normalize_phone(message.sender) == owner and get_database_path().is_file()
    if attached:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("ATTACH DATABASE ? AS ledger", (str(get_database_path()),))
    db.execute("BEGIN IMMEDIATE")
    try:
        previous = db.execute("SELECT reply FROM approval_responses WHERE mid=?",
                              (message.message_id,)).fetchone()
        if previous:
            db.commit()
            return previous[0]
        row = db.execute("""SELECT r.*, d.digest AS live_digest, d.category, d.litres
                            FROM invoice_reviews r LEFT JOIN invoice_posting_details d USING(digest)
                            WHERE owner=? AND state='pending'""",
                         (owner,)).fetchone()
        reply = "No pending invoice for this reply."
        if (row and message.text.strip().upper() in ("YES", "NO")
                and normalize_phone(message.sender) == owner
                and (not message.timestamp or (message.timestamp.isdecimal()
                     and int(message.timestamp) >= row["prompted"]))):
            if approved and not row["live_digest"]:
                reply = "This review was for a dry run. No entry created."
                state = "expired"
            elif approved and (not attached or not _post_expense(db, row)):
                reply = "No open CDF period for this date. Invoice still pending. Reply YES after opening it."
                state = "pending"
            elif approved:
                reply = "Approved. Expense recorded."
                if row["category"] == "mazout" and row["litres"] is None:
                    reply += " Please confirm missing mazout litres. Stock unchanged."
                state = "approved"
            else:
                reply = "Invoice declined. No entry created."
                state = "declined"
            db.execute("UPDATE invoice_reviews SET state=? WHERE digest=?",
                       (state, row["digest"]))
        db.execute("INSERT INTO approval_responses VALUES (?, ?)", (message.message_id, reply))
    except BaseException:
        db.rollback()
        raise
    else:
        db.commit()
    finally:
        if attached:
            db.execute("DETACH DATABASE ledger")
    return reply
