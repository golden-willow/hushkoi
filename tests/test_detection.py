from hushkoi.detection import Alias, Hit, Settings, detect


class SilentModel:
    def detect(self, text, sensitivity):
        return []


def test_labels_exact_variants_and_multiline_identifiers():
    settings = Settings(
        aliases=[Alias(label="Person A", values=["Avery Linden", "A. Linden"])],
        phrases=["internal note"], exact=["ZX-884"], patterns=[r"REF-\d{3}"],
        allow=["support@example.invalid"],
    )
    source = """Employee Name: Avery
Linden
A. Linden
Account number:
   000782519436
SSN: 123-
45-6789
EIN: 12-3456789
TIN: 123456781
Routing number: 111000025
Card number: 4111 1111 1111 1111
Phone: (202) 555-0142
Date of birth: 04/13/1984
Passport: X00012345
Member ID: M-7788123
Medical record number: ZX019283
Password: violet-test
API Key: sample-token-test
Client secret: a-long-fictional-token
Signature: /s/ Avery Linden
Member contact: paper@example.invalid
Support: support@example.invalid
Address: 842 Fictional Grove Avenue
https://example.invalid/login/start?token=abc
Internal note ZX-884 REF-345
"""
    hits, notes = detect(source, settings, SilentModel())
    kinds = {h.category for h in hits}
    assert {"person", "account", "ssn", "ein", "tin", "routing", "card", "phone", "dob", "gov",
            "insurance", "medical", "password", "api", "secret", "signature", "email", "address",
            "url", "custom"} <= kinds
    matches = {source[hit.start:hit.end] for hit in hits}
    assert {"Avery\nLinden", "A. Linden", "000782519436", "123-\n45-6789", "ZX-884", "REF-345"} <= matches
    assert "support@example.invalid" not in matches
    assert not notes


def test_financial_values_are_preserved_even_if_model_flags_them():
    source = "Box 1: $125,000.00\nBox 2: $21,500.00\nYear: 2026\nPosting date: 01/14/2026\nState: VA\nAccount: $50.00\nFictional text from Hushkoi"
    values = ["$125,000.00", "$21,500.00", "2026", "01/14/2026", "$50.00", "VA", "Hushkoi"]

    class Overeager:
        def detect(self, text, sensitivity):
            return [Hit(text.index(value), text.index(value) + len(value),
                        "dob" if "/" in value else "address" if value in {"VA", "Hushkoi"} else "account",
                        "Model") for value in values]

    assert detect(source, Settings(), Overeager()) == ([], [])


def test_category_controls_and_final_identity_guard():
    rules = Settings(enabled=["ssn"], aliases=[Alias(label="Person A", values=["Avery Linden"])],
                     allow=["Avery Linden"])
    assert not detect("Avery Linden avery@example.invalid", rules)[0]
    hits, _ = detect("Avery Linden avery@example.invalid", rules, final=True)
    assert [item.source for item in hits] == ["Identity"]


def test_custom_regex_has_time_budget():
    hits, warnings = detect("a" * 12000 + "!", Settings(patterns=["^(a+)+$"]))
    assert not hits
    assert warnings
