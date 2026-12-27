"""Checks that need only the invoice itself. A missing field is skipped: routing deals with it."""

import re
from dataclasses import dataclass
from decimal import Decimal

from .invoice import Invoice

KEY = re.compile(r"[0-9]{6}[0-9A-Z]{12}[0-9]{26}")
CENT = Decimal("0.01")
UNIT_PRICE_ROUNDING = Decimal("0.00005")  # the DANFE shows 4 decimals, the XML may have more
STATES = {
    "RO": "11", "AC": "12", "AM": "13", "RR": "14", "PA": "15", "AP": "16", "TO": "17", "MA": "21",
    "PI": "22", "CE": "23", "RN": "24", "PB": "25", "PE": "26", "AL": "27", "SE": "28", "BA": "29",
    "MG": "31", "ES": "32", "RJ": "33", "SP": "35", "PR": "41", "SC": "42", "RS": "43", "MS": "50",
    "MT": "51", "GO": "52", "DF": "53",
}


@dataclass(frozen=True)
class Failure:
    code: str  # the screen turns it into a sentence
    field: str
    found: str
    expected: str | None = None


def check_digit(text: str, longest_weight: int = 9) -> str:
    """Modulo 11, weights from 2 up. Letters count as their ASCII code minus 48 (NT 2025.001)."""
    weights = longest_weight - 1
    total = sum((ord(c) - 48) * (2 + i % weights) for i, c in enumerate(reversed(text)))
    return str(0 if total % 11 < 2 else 11 - total % 11)


def with_digits(base: str, count: int, longest_weight: int = 9) -> str:
    """CNPJ and CPF take two check digits, the access key takes one."""
    for _ in range(count):
        base += check_digit(base, longest_weight)
    return base


def tax_id_is_valid(tax_id: str) -> bool:
    if len(set(tax_id)) == 1:
        return False  # 000... and 111... pass the arithmetic
    if re.fullmatch(r"[0-9A-Z]{12}[0-9]{2}", tax_id):
        return with_digits(tax_id[:12], 2) == tax_id
    if re.fullmatch(r"[0-9]{11}", tax_id):
        return with_digits(tax_id[:9], 2, longest_weight=11) == tax_id
    return False


def check(invoice: Invoice) -> list[Failure]:
    return [*check_key(invoice), *check_tax_ids(invoice), *check_amounts(invoice)]


def check_key(invoice: Invoice):
    key = invoice.access_key
    if key is None:
        return
    if not KEY.fullmatch(key):
        yield Failure("key_format", "access_key", key)
        return
    if with_digits(key[:43], 1) != key:
        yield Failure("key_digit", "access_key", key)
    if key[20:22] != "55":
        yield Failure("key_model", "access_key", key[20:22], "55")
    issuer, day = invoice.issuer, invoice.issue_date
    for field, value, found, expected in (
        ("issuer.state", issuer.state, STATES.get((issuer.state or "").upper()), key[:2]),
        ("issue_date", day, day and f"{day:%y%m}", key[2:6]),
        # An issuer with CPF fills the CNPJ's place with zeros on the left.
        ("issuer.tax_id", issuer.tax_id, (issuer.tax_id or "").zfill(14), key[6:20]),
        ("series", invoice.series, invoice.series, int(key[22:25])),
        ("number", invoice.number, invoice.number, int(key[25:34])),
    ):
        if value is not None and found != expected:
            yield Failure("key_mismatch", field, str(value), str(expected))


def check_tax_ids(invoice: Invoice):
    for who in ("issuer", "recipient"):
        tax_id = getattr(invoice, who).tax_id
        if tax_id is not None and not tax_id_is_valid(tax_id):
            yield Failure("tax_id_invalid", f"{who}.tax_id", tax_id)


def check_amounts(invoice: Invoice):
    for i, item in enumerate(invoice.items):
        if None not in (item.quantity, item.unit_price, item.total):
            total = item.quantity * item.unit_price
            if abs(total - item.total) > CENT + abs(item.quantity) * UNIT_PRICE_ROUNDING:
                yield Failure("item_total", f"items.{i}.total", str(item.total), str(total.quantize(CENT)))

    t = invoice.totals
    item_totals = [item.total for item in invoice.items]
    if t.products is not None and None not in item_totals:
        products = sum(item_totals, Decimal(0))
        if abs(products - t.products) > CENT:
            yield Failure("items_sum", "totals.products", str(t.products), str(products))

    if t.products is not None and t.total is not None:
        def add(*amounts):
            return sum((a or Decimal(0) for a in amounts), Decimal(0))

        total = add(t.products, t.freight, t.insurance, t.other, t.icms_st, t.ipi) - add(t.discount)
        # The new layout may print the total with the new taxes in it, and does not say which one it shows.
        with_new_taxes = total + add(t.cbs, t.ibs_state, t.ibs_city, t.selective_tax)
        if min(abs(total - t.total), abs(with_new_taxes - t.total)) > CENT:
            yield Failure("invoice_total", "totals.total", str(t.total), str(total))


def covered(invoice: Invoice) -> set[str]:
    """Fields that some rule compares with other data. The day of the date and most taxes are not."""
    t, fields = invoice.totals, set()
    if invoice.access_key:
        fields |= {"access_key", "issuer.state", "issuer.tax_id", "series", "number"}
    if invoice.recipient.tax_id:
        fields.add("recipient.tax_id")
    for i, item in enumerate(invoice.items):
        if None not in (item.quantity, item.unit_price, item.total):
            fields |= {f"items.{i}.{name}" for name in ("quantity", "unit_price", "total")}
    if None not in (t.products, t.total):
        fields |= {f"totals.{name}" for name in
                   ("products", "freight", "insurance", "discount", "other", "icms_st", "ipi", "total")}
    return fields
