"""A second reading without AI: the text inside a digital PDF and the barcode."""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pypdfium2
import zxingcpp
from PIL import Image

from .extract import open_image
from .invoice import Invoice, comparable, flat, parse_number
from .rules import KEY, Failure, with_digits

BARCODE_SIDE = 4000  # pixels; the bars need more detail than the text


@dataclass(frozen=True)
class Second:
    text: str | None  # None when the file is only a picture
    barcode: str | None


def read(data: bytes) -> Second:
    """The file must already have passed extract.open_image."""
    text = None
    if data.startswith(b"%PDF"):
        text = pypdfium2.PdfDocument(data)[0].get_textpage().get_text_range().strip() or None
    return Second(text, read_barcode(open_image(data, BARCODE_SIDE)))


def read_barcode(page: Image.Image) -> str | None:
    """The access key, or None."""
    page = page.convert("L")
    # Blur and noise defeat the reader at one size and not at another. Flattening averages the noise.
    for width, height in ((1, 1), (1, 0.25), (0.8, 0.8), (1.5, 0.5), (0.65, 0.65)):
        image = page.resize((int(page.width * width), int(page.height * height)))
        found = {b.text for b in zxingcpp.read_barcodes(image, formats=zxingcpp.BarcodeFormat.Code128)}
        # A noisy scan once passed the barcode's own check digit with a wrong key, so check the key's too.
        keys = {text for text in found if KEY.fullmatch(text) and with_digits(text[:43], 1) == text}
        if len(keys) == 1:
            return keys.pop()
    return None


def squash(text: str) -> str:
    """Only letters and digits, so line breaks and punctuation do not matter."""
    return re.sub(r"[\W_]", "", text).casefold()


def compare(invoice: Invoice, second: Second) -> tuple[set[str], list[Failure]]:
    """Fields the second reading confirms, and fields it contradicts."""
    confirmed, failures = set(), []
    if second.barcode and invoice.access_key:
        if second.barcode == invoice.access_key:
            confirmed.add("access_key")
        else:
            failures.append(Failure("barcode_mismatch", "access_key", invoice.access_key, second.barcode))
    if second.text is None:
        return confirmed, failures

    squashed = squash(second.text)
    numbers = {parse_number(n) for n in re.findall(r"\d[\d.]*(?:,\d+)?", second.text)}
    for field, value in flat(invoice).items():
        # Zero and a state's two letters are in the text of any invoice: finding them proves nothing.
        if not value or field.endswith(".state"):
            continue
        # shortcut: looks anywhere on the page, so two swapped fields pass; read by position if that escapes
        if isinstance(value, Decimal):
            present = value in numbers
        elif isinstance(value, date):
            present = f"{value:%d/%m/%Y}" in second.text
        else:
            present = squash(str(comparable(value))) in squashed
        if present:
            confirmed.add(field)
        else:
            failures.append(Failure("text_mismatch", field, str(value)))
    return confirmed, failures
