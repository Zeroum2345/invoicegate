"""Approve an invoice alone or send it to a person, always with the reasons."""

from dataclasses import dataclass

from . import rules, second
from .invoice import CRITICAL, MAY_BE_EMPTY, Invoice, flat
from .rules import Failure


@dataclass(frozen=True)
class Decision:
    reasons: list[Failure]  # empty = approved
    states: dict[str, str]  # field -> "ok", "failed" or "not_checked"

    @property
    def approved(self) -> bool:
        return not self.reasons


def missing(invoice: Invoice) -> list[Failure]:
    fields = flat(invoice)
    required = [f for f in CRITICAL if f not in MAY_BE_EMPTY]
    required += [f for f in fields if f.startswith("items.")]
    absent = [f for f in required if fields[f] is None] + ([] if invoice.items else ["items"])
    return [Failure("missing", field, "") for field in absent]


def decide(invoice: Invoice | None, other: second.Second | None = None) -> Decision:
    """Without `other`, only the rules decide. The study uses that to tell what each layer is worth."""
    if invoice is None:
        return Decision([Failure("not_read", "", "")], {})
    reasons = missing(invoice) + rules.check(invoice)
    confirmed = rules.covered(invoice)
    if other is not None:
        more, contradicted = second.compare(invoice, other)
        confirmed, reasons = confirmed | more, reasons + contradicted
        if other.text is None and other.barcode is None:
            reasons.append(Failure("no_second_reading", "access_key", invoice.access_key or ""))
    failed = {r.field for r in reasons}
    states = {f: "failed" if f in failed else "ok" if f in confirmed else "not_checked" for f in flat(invoice)}
    return Decision(reasons, states)
