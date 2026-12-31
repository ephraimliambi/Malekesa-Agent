"""Conservative screening for French cash-book OCR, never amount correction."""
import re
import unicodedata
from datetime import datetime


KEYWORDS = set("""FICHE SUIVI CAISSE DATE JOUR CLIENTS POIDS ENTREE SORTIE SOLDE
LUNDI MARDI MERCREDI JEUDI VENDREDI SAMEDI DIMANCHE TOTAUX""".split())
CJK = re.compile(r"[\u2e80-\u312f\u31a0-\u31ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff\uff65-\uff9f\U00020000-\U000323af]")
SPACE_GROUP = r"[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+"
NUMBER = re.compile(
    rf"[+-]?(?:(?:[0-9]+|{SPACE_GROUP})(?:[.,][0-9]{{1,2}})?"
    r"|[0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]{1,2})?)"
)
TOKEN = re.compile(rf"[+-]?{SPACE_GROUP}(?:[.,][0-9]{{1,2}})?(?!\S)|\S+")
DAY = r"(?:LUNDI|MARDI|MERCREDI|JEUDI|VENDREDI|SAMEDI|DIMANCHE)"
DATE = re.compile(rf"{DAY}?([0-9]{{2}}/[0-9]{{2}}/(?:[0-9]{{4}}|[0-9]{{2}})){DAY}?", re.I)


def money_tokens(text):
    # RapidOCR can join labels to values and weekdays to dates. Only split
    # known labels. Exclude real dates so they cannot inflate amount accuracy.
    text = re.sub(r"\b(DATE|POIDS|ENTREE|ENTRÉE|SORTIE|SOLDE|TOTAUX):", r"\1: ", text, flags=re.I)
    for token in TOKEN.findall(text):
        if not re.search("[0-9]", token):
            continue
        match = DATE.fullmatch(token)
        if match:
            date = match[1]
            try:
                datetime.strptime(date, "%d/%m/%Y" if len(date) == 10 else "%d/%m/%y")
            except ValueError:
                pass  # Impossible dates remain invalid numeric tokens.
            else:
                continue
        yield token


def metrics(text, confidence):
    words = text.split()
    normalized = unicodedata.normalize("NFD", text.upper())
    tokens = re.findall("[A-Z]+", "".join(c for c in normalized if not unicodedata.combining(c)))
    numbers = list(money_tokens(text))
    valid = sum(bool(NUMBER.fullmatch(w)) for w in numbers)
    return dict(characters=len(text), words=len(words), hits=sorted(KEYWORDS.intersection(tokens)),
                cjk=len(CJK.findall(text)), confidence=confidence,
                numeric_pct=100 * valid / len(numbers) if numbers else None)


def assess(text, confidence):
    result = metrics(text, confidence)
    reasons = []
    if len(text.strip()) < 50:
        reasons.append("short")
    if confidence is None or not 80 <= confidence <= 100:
        reasons.append("confidence")
    if len(result["hits"]) < 5:
        reasons.append("keywords")
    if result["cjk"]:
        reasons.append("cjk")
    if (result["numeric_pct"] or 0) < 80:
        reasons.append("numbers")
    if (re.search(r"\b(?:MARCERDI|DIMANCE|VENTILLER|SOLDEA)\b", text, re.I)
            or any(re.search(r"[0-9][0-9.,]*[a-z]|[a-z][.,]?[0-9]", token, re.I)
                   for token in money_tokens(text))):
        reasons.append("garbled")
    return dict(result, text=text, passed=not reasons, reasons=reasons)
