from datetime import date
from decimal import Decimal

import pytest

from invoicegate import synth
from invoicegate.rules import check, tax_id_is_valid, with_digits


@pytest.fixture
def invoice():
    return synth.make("rules").truth


def codes(invoice):
    return {f.code for f in check(invoice)}


def test_check_digits_match_published_examples():
    assert with_digits("000000000001", 2) == "00000000000191"
    assert with_digits("12ABC34501DE", 2) == "12ABC34501DE35"  # the Receita's example with letters
    # the key used as the example in the NF-e manual
    assert with_digits("5206043300991100250655012000000780026730161", 1)[-1] == "5"


@pytest.mark.parametrize("tax_id, valid", [
    ("00000000000191", True), ("12ABC34501DE35", True), ("52998224725", True),
    ("00000000000192", False), ("12ABC34501DE53", False), ("52998224752", False),
    ("00000000000000", False), ("11111111111", False),  # the arithmetic accepts them
    ("12ABC34501DEAB", False), ("123", False), ("5299822472A", False),
])
def test_tax_ids(tax_id, valid):
    assert tax_id_is_valid(tax_id) is valid


def test_every_kind_of_correct_invoice_passes():
    for i in range(50):
        for kind in ({}, {"letters": True}, {"new_layout": False}, {"tax_on_top": True}):
            assert check(synth.make(f"ok-{i}", **kind).truth) == []


def test_recipients_cnpj_in_the_issuers_place_is_caught_only_by_the_key(invoice):
    """The mistake the model made in 3 of 10 invoices of the short test."""
    invoice.issuer.tax_id = invoice.recipient.tax_id
    [failure] = check(invoice)
    assert (failure.code, failure.field) == ("key_mismatch", "issuer.tax_id")
    assert failure.found == invoice.recipient.tax_id and failure.expected == invoice.access_key[6:20]


@pytest.mark.parametrize("field, value", [
    ("number", 7), ("series", 77), ("issue_date", date(2025, 12, 5)),
])
def test_fields_repeated_in_the_key(invoice, field, value):
    setattr(invoice, field, value)
    [failure] = check(invoice)
    assert (failure.code, failure.field) == ("key_mismatch", field)


def test_state_is_compared_with_the_key(invoice):
    invoice.issuer.state = "AC"
    assert [(f.code, f.field) for f in check(invoice)] == [("key_mismatch", "issuer.state")]
    invoice.issuer.state = "XX"
    assert codes(invoice) == {"key_mismatch"}


def test_issuer_with_cpf_is_padded_in_the_key(invoice):
    invoice.issuer.tax_id = "52998224725"
    invoice.access_key = with_digits(invoice.access_key[:6] + "00052998224725" + invoice.access_key[20:43], 1)
    assert check(invoice) == []


@pytest.mark.parametrize("change, code", [
    (lambda k: k[:-1] + str((int(k[-1]) + 1) % 10), "key_digit"),
    (lambda k: k[:-1], "key_format"),
    (lambda k: "A" + k[1:], "key_format"),
    (lambda k: with_digits(k[:20] + "65" + k[22:43], 1), "key_model"),  # NFC-e
])
def test_broken_keys(invoice, change, code):
    invoice.access_key = change(invoice.access_key)
    assert codes(invoice) == {code}


def test_sums(invoice):
    item = invoice.items[0]
    item.unit_price += 1
    assert [(f.code, f.field) for f in check(invoice)] == [("item_total", "items.0.total")]
    item.unit_price -= 1

    missing = invoice.items.pop()
    assert codes(invoice) == {"items_sum"}
    invoice.items.append(missing)

    invoice.totals.freight += Decimal("0.02")
    assert codes(invoice) == {"invoice_total"}
    invoice.totals.freight -= Decimal("0.01")
    assert check(invoice) == []  # one cent of rounding


def test_item_total_allows_for_a_unit_price_rounded_on_paper(invoice):
    # 1.23456 x 1000 = 1234.56, but the paper shows 1,2346
    invoice.items[0].quantity, invoice.items[0].unit_price = Decimal(1000), Decimal("1.2346")
    invoice.items[0].total = Decimal("1234.56")
    assert "item_total" not in codes(invoice)
    invoice.items[0].total = Decimal("1234.40")
    assert "item_total" in codes(invoice)


def test_missing_fields_are_not_reported_as_wrong(invoice):
    """A missing field is a reason of its own, decided when routing."""
    invoice.access_key = invoice.issuer.tax_id = invoice.recipient.tax_id = None
    invoice.totals.total = invoice.items[0].quantity = invoice.items[0].total = None
    assert check(invoice) == []


def test_an_empty_amount_counts_as_zero_in_the_total(invoice):
    invoice.totals.icms_st = None
    assert check(invoice) == []
