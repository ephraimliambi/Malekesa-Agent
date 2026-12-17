"""Send a weekly PDF to the configured WhatsApp test recipient."""

import argparse
import logging
import os
from pathlib import Path

import requests
from dotenv import load_dotenv

logger = logging.getLogger(__name__)
CAPTION = "Rapport hebdomadaire de Malekesa Agent"

def send_weekly_report(pdf: Path) -> str | None:
    """Return the accepted message ID, or None for a tokenless dry run."""
    load_dotenv(Path(__file__).with_name(".env"))
    # Accept BOTH new (.env) and old (.env.example) names
    token = (os.getenv("WHATSAPP_ACCESS_TOKEN") or os.getenv("WHATSAPP_TOKEN") or "").strip()
    recipient = (os.getenv("WHATSAPP_TEST_PHONE_NUMBER") or os.getenv("WHATSAPP_TEST_NUMBER") or "").strip().removeprefix("+")
    if not token:
        logger.info("WhatsApp dry run to %s: %s (%s)",
                    "***" + recipient[-4:] if recipient else "unset", CAPTION, pdf.name)
        return None

    app_id = os.getenv("META_APP_ID", "").strip()
    phone_id = (os.getenv("WHATSAPP_PHONE_NUMBER_ID") or os.getenv("WHATSAPP_PHONE_ID") or "").strip()
    for key, value in (("META_APP_ID", app_id), ("WHATSAPP_PHONE_NUMBER_ID", phone_id),
                       ("WHATSAPP_TEST_PHONE_NUMBER", recipient)):
        if not value.isascii() or not value.isdigit():
            raise ValueError(f"{key} must contain digits")

    # Cloud API routes both operations by sender phone ID.
    url = f"https://graph.facebook.com/v27.0/{phone_id}"
    headers = {"Authorization": f"Bearer {token}"}
    with pdf.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            raise ValueError("Expected a PDF report")
        stream.seek(0)
        upload = requests.post(
            f"{url}/media", headers=headers, timeout=60,
            data={"messaging_product": "whatsapp", "type": "application/pdf"},
            files={"file": (pdf.name, stream, "application/pdf")},
        )
    upload.raise_for_status()
    response = requests.post(
        f"{url}/messages", headers=headers, timeout=30,
        json={
            "messaging_product": "whatsapp",
            "to": recipient,
            "type": "document",
            "document": {"id": upload.json()["id"], "filename": pdf.name, "caption": CAPTION},
        },
    )
    response.raise_for_status()
    message_id = response.json()["messages"][0]["id"]
    logger.info("WhatsApp accepted %s for Meta app %s", pdf.name, app_id)
    return message_id

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, nargs="?", default="Rapport_Semaine_49.pdf")
    args = parser.parse_args()
    try:
        send_weekly_report(args.pdf)
    except (OSError, ValueError, KeyError, IndexError) as error:
        parser.exit(1, f"WhatsApp delivery failed: {error}\n")