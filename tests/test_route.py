import io
from decimal import Decimal

import pytest

from invoicegate import extract, second, synth
from invoicegate.invoice import CRITICAL, flat
from invoicegate.route import decide
from invoicegate.second import Second


@pytest.fixture(scope="module")
def note():
    return synth.make("route", letters=True)


@pytest.fixture(scope="module")
def digital(note):
    return second.read(synth.danfe(note.xml))


@pytest.fixture
def invoice(note):
    return note.truth.model_copy(deep=True)


def reasons(decision):
    return [(r.code, r.field) for r in decision.reasons]


def test_right_invoice_is_approved_and_every_critical_amount_is_confirmed(invoice, digital, note):
    decision = decide(invoice, digital)
    assert decision.approved
    assert digital.barcode == note.truth.access_key
    unchecked = [f for f in CRITICAL if decision.states[f] == "not_checked"]
    assert all(not flat(invoice)[f] for f in unchecked)  # only zeros and empty boxes
    for old in (synth.make("old", new_layout=False), synth.make("top", tax_on_top=True)):
        assert decide(old.truth, second.read(synth.danfe(old.xml))).approved


def test_the_text_catches_what_no_rule_sees(invoice, digital):
    invoice.issue_date = invoice.issue_date.replace(day=invoice.issue_date.day % 26 + 1)
    invoice.totals.icms += 1
    invoice.items[0].description = "Outro produto"
    assert decide(invoice).approved
    assert reasons(decide(invoice, digital)) == [
        ("text_mismatch", "issue_date"), ("text_mismatch", "totals.icms"),
        ("text_mismatch", "items.0.description"),
    ]


def test_barcode_contradicts_the_key(invoice):
    found = "1" * 44
    [reason] = decide(invoice, Second(None, found)).reasons
    assert (reason.code, reason.expected) == ("barcode_mismatch", found)


def test_a_picture_with_a_barcode_is_approved_with_fields_not_checked(invoice):
    decision = decide(invoice, Second(None, invoice.access_key))
    assert decision.approved
    assert decision.states["issue_date"] == decision.states["totals.icms"] == "not_checked"
    assert decision.states["access_key"] == decision.states["totals.total"] == "ok"


def test_a_picture_without_a_barcode_goes_to_review(invoice):
    assert reasons(decide(invoice, Second(None, None))) == [("no_second_reading", "access_key")]


def test_nothing_read_is_never_approved():
    assert reasons(decide(None)) == reasons(decide(None, Second("text", None))) == [("not_read", "")]


def test_missing_critical_fields_and_items(invoice, note):
    invoice.totals.total = invoice.items[0].quantity = None
    invoice.recipient.name = None  # not critical
    assert set(reasons(decide(invoice))) == {("missing", "totals.total"), ("missing", "items.0.quantity")}
    invoice = note.truth.model_copy(deep=True)
    invoice.items = []
    assert ("missing", "items") in reasons(decide(invoice))


def test_empty_new_taxes_are_not_missing():
    old = synth.make("old", new_layout=False).truth
    assert old.totals.cbs is None and decide(old).approved


def test_picture_files_have_no_text(note):
    buffer = io.BytesIO()
    extract.open_image(synth.danfe(note.xml)).save(buffer, "JPEG")
    assert second.read(buffer.getvalue()) == Second(None, note.truth.access_key)


def test_amounts_are_compared_as_numbers(invoice):
    text = Second("Total 1.234,5000", None)
    invoice.totals.icms = Decimal("1234.50")
    assert "totals.icms" in second.compare(invoice, text)[0]
