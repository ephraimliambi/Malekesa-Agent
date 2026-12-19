"""Keep request URLs, transport details and PDF contents out of service logs."""
import logging


def configure_logging():
    # Werkzeug access lines include the GET verification token. HTTP retries
    # can include signed media URLs, and PDF diagnostics can quote file bytes.
    for name in ("werkzeug", "urllib3", "pypdf"):
        logging.getLogger(name).setLevel(logging.CRITICAL + 1)
