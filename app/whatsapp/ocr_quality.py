"""Conservative screening for French cash-book OCR, never amount correction."""
import re
import unicodedata


KEYWORDS = set("""FICHE SUIVI CAISSE DATE JOUR CLIENTS POIDS ENTREE SORTIE SOLDE
LUNDI MARDI MERCREDI JEUDI VENDREDI SAMEDI DIMANCHE TOTAUX""".split())
CJK = re.compile(r"[\u2e80-\u312f\u31a0-\u31ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff\uff65-\uff9f\U00020000-\U000323af]")
NUMBER = re.compile(r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)(?:,[0-9]{1,2})?")


def metrics(text, confidence):
    words = text.split()
    normalized = unicodedata.normalize("NFD", text.upper())
    tokens = re.findall("[A-Z]+", "".join(c for c in normalized if not unicodedata.combining(c)))
    numbers = [w for w in words if re.search("[0-9]", w)]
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
    if re.search(r"\b(?:MARCERDI|DIMANCE|VENTILLER|SOLDEA)\b|[0-9][0-9.,]*[a-z]|[a-z][.,]?[0-9]", text, re.I):
        reasons.append("garbled")
    return dict(result, text=text, passed=not reasons, reasons=reasons)
