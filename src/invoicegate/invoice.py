"""The invoice as printed on the DANFE. The model copies text; this file turns it into values."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, WithJsonSchema


def parse_number(value):
    """'1.234,56' -> Decimal. Unreadable -> None, so the field counts as missing."""
    if value is None or isinstance(value, Decimal):
        return value
    text = re.sub(r"R\$|\s", "", str(value))
    if "," in text or re.fullmatch(r"-?\d{1,3}(\.\d{3})+", text):
        text = text.replace(".", "").replace(",", ".")
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def parse_date(value):
    if value is None or isinstance(value, date):
        return value
    for pattern in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(value).strip(), pattern).date()
        except ValueError:
            pass
    return None


def parse_code(value):
    """Access key and tax ids: only letters and digits matter."""
    return re.sub(r"[^0-9A-Z]", "", str(value).upper()) or None if value is not None else None


def parse_integer(value):
    """'000.001.234' -> 1234"""
    digits = re.sub(r"\D", "", str(value)) if value is not None else ""
    return int(digits) if digits else None


def parse_text(value):
    return " ".join(str(value).split()) or None if value is not None else None


# The model always answers with the printed text, never with a converted value. Empty is "":
# when null was allowed, the model once answered null for every amount of an invoice.
PRINTED = WithJsonSchema({"type": "string"})
Number = Annotated[Decimal | None, BeforeValidator(parse_number), PRINTED]
Day = Annotated[date | None, BeforeValidator(parse_date), PRINTED]
Code = Annotated[str | None, BeforeValidator(parse_code), PRINTED]
Integer = Annotated[int | None, BeforeValidator(parse_integer), PRINTED]
Text = Annotated[str | None, BeforeValidator(parse_text), PRINTED]


class Party(BaseModel):
    name: Text
    tax_id: Code
    address: Text
    city: Text
    state: Text


class Totals(BaseModel):
    products: Number
    freight: Number
    insurance: Number
    discount: Number
    other: Number
    icms_base: Number
    icms: Number
    icms_st: Number
    ipi: Number
    cbs: Number
    ibs_state: Number
    ibs_city: Number
    selective_tax: Number
    total: Number


class Item(BaseModel):
    description: Text
    quantity: Number
    unit_price: Number
    total: Number


class Invoice(BaseModel):
    access_key: Code
    number: Integer
    series: Integer
    issue_date: Day
    issuer: Party
    recipient: Party
    totals: Totals
    items: list[Item]


# An error here is what the study counts as escaped. The other fields are reported apart.
CRITICAL = (
    "access_key", "number", "series", "issue_date", "issuer.tax_id", "recipient.tax_id", "totals.icms",
    "totals.icms_st", "totals.ipi", "totals.cbs", "totals.ibs_state", "totals.ibs_city",
    "totals.selective_tax", "totals.total",
)
# Old invoices do not have these, and companies under some tax regimes leave them empty.
MAY_BE_EMPTY = ("totals.cbs", "totals.ibs_state", "totals.ibs_city", "totals.selective_tax")


def flat(value, path="") -> dict:
    """{'totals.icms': ..., 'items.0.total': ...}"""
    if isinstance(value, BaseModel):
        value = value.model_dump()
    if isinstance(value, dict | list):
        pairs = value.items() if isinstance(value, dict) else enumerate(value)
        return {k: v for key, item in pairs for k, v in flat(item, f"{path}.{key}").items()}
    return {path[1:]: value}


def comparable(value):
    """Form used to compare a reading with the answer key."""
    if isinstance(value, str):
        # The new layout prints "12345: Product [NCM 1] [cClassTrib 2]"; only the name counts.
        return " ".join(re.sub(r"^\d+:|\[[^\]]*\]", " ", value).split()).casefold()
    return value


def differences(read: Invoice, truth: Invoice) -> list[str]:
    """Paths of the fields that do not match, such as 'totals.icms' or 'items.0.total'."""

    def ready(invoice):
        # An empty tax box and a printed 0,00 are the same amount.
        return {path: value or 0 if path.startswith("totals.") else comparable(value)
                for path, value in flat(invoice).items()}

    a, b = ready(read), ready(truth)
    return [path for path in b | a if path not in a or path not in b or a[path] != b[path]]
