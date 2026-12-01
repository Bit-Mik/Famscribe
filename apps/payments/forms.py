from django import forms


class FundingForm(forms.Form):
    amount = forms.DecimalField(
        min_value=10,
        max_value=2000,
        max_digits=6,
        decimal_places=2,
        label='Amount in rupees',
        widget=forms.NumberInput(attrs={'class': 'dashboard-field', 'step': '0.01'}),
    )
    request_key = forms.UUIDField(widget=forms.HiddenInput)
