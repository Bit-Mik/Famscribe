from django import forms

from apps.common.utils import money_to_paise, validate_image_file, validate_price
from apps.products.models import DigitalProduct, MembershipTier


class PriceForm(forms.ModelForm):
    price_in_inr = forms.DecimalField(min_value=0, max_digits=8, decimal_places=2, required=True)

    def __init__(self, *args, creator=None, **kwargs):
        super().__init__(*args, **kwargs)
        if creator:
            self.instance.creator = creator
        if self.instance.pk:
            self.fields['price_in_inr'].initial = self.instance.price_in_paise / 100

    def clean_price_in_inr(self):
        price = self.cleaned_data['price_in_inr']
        validate_price(money_to_paise(price))
        self.instance.price_in_paise = money_to_paise(price)
        return price

    def clean_cover_image(self):
        image = self.cleaned_data.get('cover_image')
        validate_image_file(image)
        return image


class MembershipTierForm(PriceForm):
    class Meta:
        model = MembershipTier
        fields = ['title', 'description', 'benefits', 'cover_image', 'is_active']
        widgets = {
            'description': forms.Textarea(attrs={'rows': 2}),
            'benefits': forms.Textarea(attrs={'rows': 3}),
        }


class DigitalProductForm(PriceForm):
    class Meta:
        model = DigitalProduct
        fields = [
            'title',
            'description',
            'cover_image',
            'preview_image',
            'digital_file',
            'is_active',
        ]
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}

    def clean_preview_image(self):
        image = self.cleaned_data.get('preview_image')
        validate_image_file(image)
        return image
