from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from django import template

register = template.Library()

@register.filter
def inr(value, signed=False):
    """Use Indian digit grouping and consistent paise/signs."""
    try:
        amount=Decimal(str(value)).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)
        if not amount.is_finite():return "\u2014"
    except (InvalidOperation,ValueError,TypeError):
        return "\u2014"
    whole,paise=format(abs(amount),".2f").split(".")
    tail=whole[-3:];head=whole[:-3];groups=[]
    while head:
        groups.insert(0,head[-2:]);head=head[:-2]
    grouped=",".join(groups+[tail])
    sign="-" if amount<0 else "+" if signed and amount>0 else ""
    return f"{sign}\u20b9{grouped}.{paise}"
