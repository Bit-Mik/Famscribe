from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def page_url(context, number, parameter='page', anchor=''):
    params = context['request'].GET.copy()
    params[parameter] = number
    return '?' + params.urlencode() + ('#' + anchor if anchor else '')
