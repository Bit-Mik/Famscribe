from django import template

register = template.Library()


@register.filter
def split_lines(value):
    """Splits a text block by newlines into a list, ignoring empty lines."""
    if not value:
        return []
    return [line.strip() for line in value.split('\n') if line.strip()]
