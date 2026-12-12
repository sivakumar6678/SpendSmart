from decimal import Decimal, InvalidOperation

CENT = Decimal('0.01')
ZERO_MONEY = Decimal('0.00')
MAX_MONEY = Decimal('9999999999999999.99')


def finite_amount(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or abs(amount) > MAX_MONEY:
            raise ValueError("Amount is outside the supported range")
        if amount != amount.quantize(CENT):
            raise ValueError("Amounts support at most two decimal places")
        return amount.quantize(CENT)
    except InvalidOperation as error:
        raise ValueError("Enter a valid monetary amount") from error


def positive_amount(value):
    amount = finite_amount(value)
    if amount <= 0:
        raise ValueError("Amount must be positive")
    return amount


def nonnegative_amount(value):
    amount = finite_amount(value)
    if amount < 0:
        raise ValueError("Amount cannot be negative")
    return amount
