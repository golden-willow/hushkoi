"""Deterministic rules, configuration, and span reconciliation."""

from dataclasses import dataclass
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
import regex

CATEGORIES = {
    "person": "Personal name", "address": "Street address", "ssn": "Social Security number",
    "tin": "Taxpayer ID", "ein": "Employer ID", "account": "Bank account",
    "routing": "Routing number", "card": "Credit card", "phone": "Phone number",
    "email": "Email address", "dob": "Date of birth", "gov": "Government ID",
    "insurance": "Insurance ID", "medical": "Medical record ID", "password": "Password",
    "api": "API key", "secret": "Secret", "url": "Private URL",
    "signature": "Signature", "qr": "QR code", "barcode": "Barcode",
    "custom": "Custom match", "institution": "Institution", "employer": "Employer",
    "manual": "Manual region",
}
PLACEHOLDERS = {
    "ssn": "SSN", "tin": "TAX ID", "ein": "EIN", "account": "ACCOUNT",
    "routing": "ROUTING NUMBER", "card": "CARD NUMBER", "dob": "DATE OF BIRTH",
    "gov": "GOVERNMENT ID", "insurance": "INSURANCE ID", "medical": "MEDICAL ID",
    "api": "API KEY", "url": "PRIVATE URL", "manual": "REGION",
}


class Alias(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=40, pattern=r"^[\w][\w .&-]*$")
    kind: Literal["person", "institution", "employer"] = "person"
    values: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("values")
    @classmethod
    def value_lengths(cls, values):
        if any(not 2 <= len(value.strip()) <= 160 for value in values):
            raise ValueError("Identity variations must contain 2–160 characters.")
        return [value.strip() for value in values]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: list[str] = Field(default_factory=lambda: list(CATEGORIES), max_length=len(CATEGORIES))
    sensitivity: Literal["high", "balanced", "low"] = "high"
    exact: list[str] = Field(default_factory=list, max_length=50)
    phrases: list[str] = Field(default_factory=list, max_length=50)
    patterns: list[str] = Field(default_factory=list, max_length=20)
    allow: list[str] = Field(default_factory=list, max_length=100)
    aliases: list[Alias] = Field(default_factory=list, max_length=30)
    ocr: Literal["auto", "always"] = "auto"

    @field_validator("enabled")
    @classmethod
    def known_categories(cls, values):
        if any(value not in CATEGORIES for value in values):
            raise ValueError("Unknown detection category.")
        return values

    @field_validator("exact", "phrases", "allow", "patterns")
    @classmethod
    def rule_lengths(cls, values):
        if any(not 1 <= len(value.strip()) <= 240 for value in values):
            raise ValueError("Custom rules must contain 1–240 characters.")
        return [value.strip() for value in values]

    @field_validator("patterns")
    @classmethod
    def valid_regex(cls, values):
        for value in values:
            try:
                regex.compile(value)
            except regex.error:
                raise ValueError("A custom regular expression is invalid.") from None
        return values

    @model_validator(mode="after")
    def anonymous_labels(self):
        labels = [alias.label.casefold() for alias in self.aliases]
        names = [norm(value) for alias in self.aliases for value in alias.values]
        if len(labels) != len(set(labels)) or len(names) != len(set(names)):
            raise ValueError("Use unique aliases and variations.")
        if any(label in names for label in labels) or any(label in names for label in
                                                         ("person a", "person b", "joint", "unassigned")):
            raise ValueError("Anonymous labels must differ from identity values.")
        return self

    def recipients(self):
        return list(dict.fromkeys(["Person A", "Person B", "Joint", "Unassigned", *(
            alias.label for alias in self.aliases if alias.kind == "person"
        )]))


@dataclass(frozen=True)
class Hit:
    start: int
    end: int
    category: str
    source: str
    alias: str = ""


def norm(value):
    return re.sub(r"\s+", " ", value.casefold()).strip()


def literal(value):
    return r"(?<!\w)" + r"\s+".join(re.escape(word) for word in value.split()) + r"(?!\w)"


DATE = r"(?:\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}|[A-Z][a-z]{2,8}\s+\d{1,2},?\s+\d{4})"
SEPARATOR = r"[ \t]*(?:[:#=][ \t]*)?\n?[ \t]*"
NUMERIC_ID = r"(?<![$.])(?:[A-Z]{0,4}[\dX*][\dX* -]{2,30}[\dX*])(?:[ \t]*\n[ \t]*[\dX*]{3,16})?(?!\d|[.,]\d)"
MIXED_ID = r"(?=[A-Z0-9* -]{0,26}\d)[A-Z0-9*]+(?:[- ][A-Z0-9*]+){0,3}"
PERSON_LABEL = r"(?:employee|patient|recipient|policyholder|account holder|insured|subscriber|full)\s+name"
PERSON_VALUE = r"[^\W\d_][\w'’.-]*(?:[ \t]+[^\W\d_][\w'’.-]*){1,5}"
RULES = [
    ("ssn", r"(?<![\d.,])\d{3}\s*[-–]\s*\d{2}\s*[-–]\s*\d{4}(?!\d)", None),
    ("email", r"(?<![\w.+-])[\w.+-]+@[\w.-]+\.[A-Z]{2,63}\b", None),
    ("phone", r"(?<![\d.,])(?:\+1[ .-]?)?(?:\(\d{3}\)[ \t]*|\d{3}[ .-])\d{3}[ .-]\d{4}(?!\d)", None),
    ("address", r"(?<![\w$])\d{1,7}[ \t]+(?:[\w.'’-]+[ \t]+){1,6}(?:street|avenue|road|boulevard|drive|lane|court|way|place|st\.?|ave\.?|rd\.?|blvd\.?|dr\.?|ln\.?|ct\.?)(?!\w)(?:[ \t]+(?:apt\.?|unit|suite)[ \t]+[\w-]+)?", None),
    ("person", rf"\b{PERSON_LABEL}\b{SEPARATOR}({PERSON_VALUE})(?=\s*(?:$|\n|[,;|]))", 1),
    ("url", r"\bhttps?://[^\s<>\]\"']+(?:\?[^\s<>\]\"']+|/[^\s<>\]\"']+/[^\s<>\]\"']+)", None),
    ("api", r"\b(?:sk-[\w-]{12,}|gh[pousr]_[A-Za-z0-9]{12,}|AKIA[A-Z0-9]{16})\b", None),
    ("secret", r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]{1,8000}?-----END [A-Z ]*PRIVATE KEY-----", None),
]
CONTEXT = [
    ("ssn", r"ssn|social security(?: number)?", r"[\d*X]{3}\s*-?\s*[\d*X]{2}\s*-?\s*[\d*X]{4}(?!\d)"),
    ("tin", r"(?:i?tin|tax(?:payer)?\s+(?:id(?:entification)?(?: number)?|number))", NUMERIC_ID),
    ("ein", r"(?:fein|ein|employer identification(?: number)?)", r"\d{2}\s*-?\s*\d{7}(?!\d)"),
    ("account", r"(?:bank |checking |savings |brokerage )?account\s*(?:number|no\.?|#|ending in)|(?:bank |checking |savings )?account(?=[ \t]*[:=])", NUMERIC_ID),
    ("routing", r"(?:aba\s+)?routing(?:\s+number|\s+no\.?|\s*#)?", r"(?:\d[ \t-]?){8}\d(?!\d)"),
    ("card", r"(?:credit |debit )?card\s+(?:number|no\.?|ending in)|credit card(?=[ \t]*[:=])", NUMERIC_ID),
    ("phone", r"phone(?: number)?|telephone|mobile", r"\+?(?:\d[ .()\-]*){9,14}\d(?!\d)"),
    ("dob", r"dob|date of birth|birth date|born(?: on)?", DATE),
    ("gov", r"(?:passport|driver'?s licen[cs]e|government id|national id|state id)(?:\s*(?:number|no\.?|#))?", MIXED_ID),
    ("insurance", r"(?:insurance|member(?:ship)?|policy|subscriber)\s+(?:id|number|no\.?|#)", MIXED_ID),
    ("medical", r"(?:mrn|medical record(?:\s+(?:id|number|no\.?|#))?|patient id)", MIXED_ID),
    ("password", r"password|passcode|pin code", r"[^\s]{3,150}"),
    ("api", r"api[ _-]?key|access token|auth token", r"[^\s]{5,200}"),
    ("secret", r"client secret|secret key|recovery code|private key", r"[^\s]{5,200}"),
    ("signature", r"signature|signed by", r"/s/[ \t]*[^\n]{2,80}|[\w'’-]+(?:[ \t]+[\w'’-]+){1,4}(?=\s*(?:$|\n))"),
]
RULES += [
    (key, rf"\b(?:{label})(?!\w){SEPARATOR}({value})", 1) for key, label, value in CONTEXT
]
COMPILED = [(key, re.compile(pattern, re.I | re.M), group) for key, pattern, group in RULES]
CARD = re.compile(r"(?<![\d.$,])(?:\d[ -]?){12,18}\d(?![\d.,])")
FINANCIAL = re.compile(r"^(?:[$€£]\s*|\(?-?\d{1,3}(?:,\d{3})+|\(?-?\d{1,10}\.\d{2}\)?\s*$)")
FORM = re.compile(r"\b(?:1099[-– ](?:INT|DIV|B|R|NEC|MISC|SSA|OID|K|G|SA)|W[-– ]2|1098(?:[-– ]T)?|1040)\b", re.I)


def luhn(value):
    digits = [int(char) for char in value if char.isdigit()]
    return len(set(digits)) > 1 and sum(
        (2 * digit - 9 if digit >= 5 else 2 * digit) if (len(digits) - i) % 2 == 0 else digit
        for i, digit in enumerate(digits)
    ) % 10 == 0


def document_type(text):
    form = FORM.search(text[:2000])
    if form:
        return form[0].upper().replace(" ", "-").replace("–", "-")
    for pattern, title in [
        ("brokerage statement", "Brokerage statement"), ("(?:bank|account) statement", "Bank statement"),
        ("insurance|explanation of benefits", "Insurance document"), ("medical record", "Medical record"),
    ]:
        if re.search(pattern, text[:1500], re.I):
            return title
    return "Document"


def private_date(text, start):
    return bool(re.search(r"\b(?:dob|date of birth|birth date|born(?: on)?)\b[\s:=#-]*$",
                          text[max(0, start - 42):start], re.I))


def detect(text, settings, model=None, final=False):
    hits, warnings = [], []
    markers = []
    if final:
        aliases = [re.escape(alias.label.upper()) for alias in settings.aliases]
        builtins = [r"REDACTED [A-Z0-9 -]+", r"PERSON (?:[AB]|\d{2,4})", r"VISUAL REDACTION(?: — NO CORRESPONDING TEXT)?"]
        markers = list(re.finditer(r"\[(?:" + "|".join(builtins + aliases) + r")\]", text))
    enabled = set(settings.enabled)
    allow = {norm(value) for value in settings.allow}
    for category, pattern, group in COMPILED:
        for match in pattern.finditer(text):
            a, b = match.span(group or 0)
            hits.append(Hit(a, b, category, "Rule"))
    hits.extend(Hit(m.start(), m.end(), "card", "Checksum") for m in CARD.finditer(text) if luhn(m[0]))
    for alias in settings.aliases:
        for value in alias.values:
            hits.extend(Hit(m.start(), m.end(), alias.kind, "Identity", alias.label)
                        for m in re.finditer(literal(value), text, re.I))
    for value in settings.exact + settings.phrases:
        hits.extend(Hit(m.start(), m.end(), "custom", "Custom match")
                    for m in re.finditer(literal(value), text, re.I))
    for pattern in settings.patterns:
        try:
            hits.extend(Hit(m.start(), m.end(), "custom", "Custom rule")
                        for m in regex.finditer(pattern, text, timeout=0.035) if m.start() < m.end())
        except TimeoutError:
            warnings.append("A custom rule timed out. Review this text manually.")
    if model:
        for hit in model.detect(text, settings.sensitivity):
            value = text[hit.start:hit.end]
            if hit.category == "dob" and not private_date(text, hit.start):
                continue
            if hit.category == "address" and not re.search(r"\d", value):
                # A jurisdiction field on a tax form supplies public context.
                # Also avoid isolated words labeled as a full street address.
                left = text[max(0, hit.start - 45):hit.start]
                if re.search(r"\b(?:state|province|jurisdiction|territory)\b[ \t:=#]*$", left, re.I):
                    continue
                if re.fullmatch(r"[A-Z][A-Za-z]+", value):
                    continue
            if hit.category in {"account", "phone", "secret"} and (
                FINANCIAL.match(value) or re.fullmatch(r"(?:19|20)\d{2}", value)
                or re.fullmatch(DATE, value)
                or (hit.start > 0 and text[hit.start - 1] in "$€£")
            ):
                continue
            hits.append(hit)

    filtered = []
    for hit in hits:
        if not (hit.source == "Identity" and final):
            if hit.category not in enabled or norm(text[hit.start:hit.end]) in allow:
                continue
        if final and hit.source != "Identity" and any(
            match.start() <= hit.start and hit.end <= match.end() for match in markers
        ):
            continue
        filtered.append(hit)
    # Structural rules win the label, while overlapping evidence expands the covered span.
    priority = {"Identity": 0, "Custom match": 1, "Custom rule": 1, "Rule": 2, "Checksum": 3, "Model": 4}
    resolved = []
    for hit in sorted(filtered, key=lambda item: (item.start, item.end)):
        if resolved and hit.start < resolved[-1].end:
            previous = resolved.pop()
            winner = min((previous, hit), key=lambda item: (
                -1 if item.category == "signature" and not final else priority[item.source]
            ))
            # Avoid letting a coarse model guess consume adjacent labels or financial values.
            if (previous.source == "Model") != (hit.source == "Model"):
                resolved.append(winner)
            else:
                resolved.append(Hit(previous.start, max(previous.end, hit.end), winner.category,
                                    winner.source, winner.alias))
        else:
            resolved.append(hit)
    if final:
        keys = {(hit.start, hit.end, hit.source) for hit in resolved}
        resolved.extend(hit for hit in filtered if hit.source == "Identity"
                        and (hit.start, hit.end, hit.source) not in keys)
        resolved.sort(key=lambda hit: hit.start)
    return resolved, list(dict.fromkeys(warnings))
