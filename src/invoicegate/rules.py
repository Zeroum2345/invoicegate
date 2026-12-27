"""Checks that need only the invoice itself."""


def check_digit(text: str) -> str:
    """Modulo 11 with weights 2 to 9. Letters count as their ASCII code minus 48 (NT 2025.001)."""
    total = sum((ord(c) - 48) * (2 + i % 8) for i, c in enumerate(reversed(text)))
    return str(0 if total % 11 < 2 else 11 - total % 11)


def with_digits(base: str, count: int) -> str:
    """CNPJ takes two check digits, the access key takes one."""
    for _ in range(count):
        base += check_digit(base)
    return base
