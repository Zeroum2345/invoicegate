"""A pretend model with known mistakes. It proves the study's arithmetic; it says nothing about real models."""

import json
import random
from decimal import Decimal

from .extract import Reading, parse
from .invoice import Invoice

# What goes wrong, how often, and what each layer should see (checked in tests/test_study.py).
MISTAKES = ["none"] * 12 + ["swap", "key", "day", "icms", "accent", "garbage"]


def printed(value):
    """An invoice in the form asked from the model: only text, empty as ""."""
    if isinstance(value, dict):
        return {k: printed(v) for k, v in value.items()}
    if isinstance(value, list):
        return [printed(v) for v in value]
    if isinstance(value, Decimal):
        return f"{value:,.4f}".translate(str.maketrans(",.", ".,"))
    return "" if value is None else str(value)


def answer(truth: Invoice, mistake: str = "none") -> str:
    """The raw answer of a provider."""
    invoice = truth.model_copy(deep=True)
    if mistake == "swap":
        invoice.issuer.tax_id = invoice.recipient.tax_id
    elif mistake == "key":
        last = int(invoice.access_key[-1])
        invoice.access_key = invoice.access_key[:-1] + str((last + 1) % 10)
    elif mistake == "day":
        invoice.issue_date = invoice.issue_date.replace(day=invoice.issue_date.day % 28 + 1)
    elif mistake == "icms":
        invoice.totals.icms += Decimal("1234567.89")
    elif mistake == "accent":
        invoice.recipient.name += " Xis"
    content = "not json" if mistake == "garbage" else json.dumps(printed(invoice.model_dump()))
    return json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": content}}]})


def mistake_for(note: str, file_format: str) -> str:
    return random.Random(f"{note} {file_format}").choice(MISTAKES)


def read(truth: Invoice, mistake: str) -> Reading:
    raw = answer(truth, mistake)
    invoice, problem = parse(raw)
    return Reading(invoice, problem, raw, seconds=0.0, answered=True)
