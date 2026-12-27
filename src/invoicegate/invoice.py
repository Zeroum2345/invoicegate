"""The invoice as printed on the DANFE. The model copies text; this file turns it into values."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field, WithJsonSchema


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


# The model always answers with the printed text, never with a converted value.
PRINTED = WithJsonSchema({"anyOf": [{"type": "string"}, {"type": "null"}]})
Number = Annotated[Decimal | None, BeforeValidator(parse_number), PRINTED]
Day = Annotated[date | None, BeforeValidator(parse_date), PRINTED]
Code = Annotated[str | None, BeforeValidator(parse_code), PRINTED]
Integer = Annotated[int | None, BeforeValidator(parse_integer), PRINTED]
Text = Annotated[str | None, BeforeValidator(parse_text), PRINTED]


class Party(BaseModel):
    name: Text = Field(description="Nome / razão social")
    tax_id: Code = Field(description="CNPJ ou CPF")
    address: Text = Field(description="Logradouro e número, sem bairro")
    city: Text = Field(description="Município")
    state: Text = Field(description="UF, duas letras")


class Totals(BaseModel):
    products: Number = Field(description="VALOR TOTAL DOS PRODUTOS")
    freight: Number = Field(description="VALOR DO FRETE")
    insurance: Number = Field(description="VALOR DO SEGURO")
    discount: Number = Field(description="DESCONTO")
    other: Number = Field(description="OUTRAS DESPESAS ACESSÓRIAS")
    icms_base: Number = Field(description="BASE DE CÁLCULO DO ICMS")
    icms: Number = Field(description="VALOR DO ICMS")
    icms_st: Number = Field(description="VALOR DO ICMS ST (substituição)")
    ipi: Number = Field(description="VALOR DO IPI")
    cbs: Number = Field(description="VALOR DA CBS; null se o campo não existir")
    ibs_state: Number = Field(description="VALOR DO IBS UF; null se o campo não existir")
    ibs_city: Number = Field(description="VALOR DO IBS MUNICÍPIO; null se o campo não existir")
    selective_tax: Number = Field(description="VALOR DO IMPOSTO SELETIVO; null se não existir")
    total: Number = Field(description="VALOR TOTAL DA NOTA")


class Item(BaseModel):
    description: Text = Field(description="Descrição do produto, sem o código antes dela e sem os códigos entre colchetes")
    quantity: Number = Field(description="Quantidade")
    unit_price: Number = Field(description="Valor unitário")
    total: Number = Field(description="Valor total do item")


class Invoice(BaseModel):
    access_key: Code = Field(description="CHAVE DE ACESSO, 44 caracteres")
    number: Integer = Field(description="Número da nota (Nº)")
    series: Integer = Field(description="Série")
    issue_date: Day = Field(description="Data da emissão, DD/MM/AAAA")
    issuer: Party = Field(description="Emitente, no topo da nota")
    recipient: Party = Field(description="Destinatário / remetente")
    totals: Totals
    items: list[Item] = Field(description="Todas as linhas de produtos, na ordem impressa")


def comparable(value):
    """Form used to compare a reading with the answer key."""
    if isinstance(value, str):
        # The new layout prints "12345: Product [NCM 1] [cClassTrib 2]"; only the name counts.
        return " ".join(re.sub(r"^\d+:|\[[^\]]*\]", " ", value).split()).casefold()
    return value


def differences(read: Invoice, truth: Invoice) -> list[str]:
    """Paths of the fields that do not match, such as 'totals.icms' or 'items.0.total'."""

    def flat(value, path=""):
        if isinstance(value, dict | list):
            pairs = value.items() if isinstance(value, dict) else enumerate(value)
            return {k: v for key, item in pairs for k, v in flat(item, f"{path}.{key}").items()}
        return {path[1:]: comparable(value)}

    a, b = flat(read.model_dump()), flat(truth.model_dump())
    return [path for path in b | a if path not in a or path not in b or a[path] != b[path]]
