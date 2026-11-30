from django import template

register = template.Library()


@register.filter
def brl(valor):
    """1234.5 -> 'R$ 1.234,50'"""
    if valor is None or valor == "":
        return "—"
    texto = f"{float(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"
