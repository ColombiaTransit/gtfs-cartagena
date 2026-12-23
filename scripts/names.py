"""Names for passengers: accents, capitals and typing errors in the names of the API.

The API marks the stop on the other side of the road with "*", "V" or "Vuelta".
That mark is not on the street, so it is left out. Accents and corrections come
from data/name_words.csv (whole words).
"""
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SMALL = ("de", "del", "la", "las", "los", "el", "y", "en", "al", "a")


def words() -> dict[str, str]:
    with (ROOT / "data" / "name_words.csv").open(encoding="utf-8", newline="") as fh:
        return {r["source"]: r["name"] for r in csv.DictReader(fh)}


WORDS = words()
PATTERN = re.compile(r"(?<!\w)(" + "|".join(re.escape(w) for w in sorted(WORDS, key=len, reverse=True)) + r")(?!\w)")


def clean(name: str, others: frozenset = frozenset()) -> str:
    """`others`: all names of the API; a final "V" goes only when the name without it exists."""
    s = " ".join(name.replace("*", " ").split())
    s = re.sub(r"\s+Vuelta$", "", s)
    if s.endswith(" V") and s[:-2] in others:
        s = s[:-2]
    s = PATTERN.sub(lambda m: WORDS[m[1]], s)
    # "Parque De La Marina" -> "Parque de la Marina"; "La Popa" and "Olaya - El Tancón" stay
    s = re.sub(r"(?<=\w )(De|Del|Y)(?= )", lambda m: m[1].lower(), s)
    s = re.sub(r"(?<= de )(La|Las|Los|El)(?= )", lambda m: m[1].lower(), s)
    return s[:1].upper() + s[1:]
