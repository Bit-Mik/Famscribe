from django import forms
from django.conf import settings
from django.utils.text import slugify

from apps.accounts.models import BankAccount, Creator
from apps.accounts.page_addresses import RESERVED_SLUGS
from apps.common.utils import money_to_paise, validate_kyc_file, validate_price


class CreatorSettingsForm(forms.ModelForm):
    name = forms.CharField(max_length=150, required=False, help_text='Your display name.')

    chat_price_in_inr = forms.DecimalField(
        min_value=0, max_digits=8, decimal_places=2, required=False, initial=0
    )

    class Meta:
        model = Creator
        fields = [
            'slug',
            'bio',
            'profile_picture',
            'banner_image',
            'twitter_url',
            'instagram_url',
            'youtube_url',
            'website_url',
            'is_chat_enabled',
        ]
        widgets = {
            'bio': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['slug'].label = 'Your page address'
        self.fields['chat_price_in_inr'].widget.attrs.update(
            {
                'class': 'dashboard-field',
                'inputmode': 'decimal',
                'data-min-paid-price': settings.MIN_PAID_PRICE_PAISE // 100,
            }
        )
        if self.instance and self.instance.user:
            self.fields['chat_price_in_inr'].initial = self.instance.chat_price_in_paise / 100
            self.fields['name'].initial = (
                self.instance.user.get_full_name() or self.instance.user.username
            )

    def clean_slug(self):
        """
        Validate slug uniqueness and ensure it's not a reserved system name.
        """
        slug = slugify(self.cleaned_data.get('slug', ''))

        if not slug:
            raise forms.ValidationError('Page address cannot be empty.')

        if len(slug) < 3:
            raise forms.ValidationError('Page address must be at least 3 characters.')

        if len(slug) > 50:
            raise forms.ValidationError('Page address must be 50 characters or fewer.')

        if slug in RESERVED_SLUGS:
            raise forms.ValidationError('This page address is reserved and cannot be used.')

        # Check DB uniqueness, excluding the current instance
        qs = Creator.objects.filter(slug=slug)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('This page address is already taken.')

        return slug

    def clean_chat_price_in_inr(self):
        value = self.cleaned_data.get('chat_price_in_inr') or 0
        validate_price(money_to_paise(value))
        return value

    def save(self, commit=True):
        from apps.accounts.services import save_creator_settings

        creator = super().save(commit=False)
        if commit:
            return save_creator_settings(creator, self.cleaned_data)
        return creator


class BankAccountForm(forms.ModelForm):
    class Meta:
        model = BankAccount
        fields = [
            'account_holder_name',
            'bank_name',
            'account_number',
            'ifsc_code',
            'account_type',
            'branch_name',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['account_holder_name'].label = 'Account holder name'
        self.fields['bank_name'].label = 'Bank name'
        self.fields['branch_name'].label = 'Branch name (optional)'
        self.fields['account_type'].label = 'Account type'
        self.fields['account_number'].label = 'Account number'
        self.fields['ifsc_code'].label = 'IFSC code'
        for field in self.fields.values():
            field.widget.attrs['class'] = 'dashboard-field'
        self.fields['account_number'].widget.attrs.update(
            {
                'inputmode': 'numeric',
                'autocomplete': 'off',
                'data-digits-only': '',
                'pattern': '[0-9]{9,18}',
                'minlength': '9',
                'maxlength': '18',
            }
        )
        self.fields['ifsc_code'].widget.attrs.update(autocomplete='off')
        self.fields['account_type'].choices = [
            (value, label.upper()) for value, label in self.fields['account_type'].choices
        ]
        for name in ('account_holder_name', 'bank_name', 'branch_name', 'ifsc_code'):
            self.fields[name].widget.attrs['class'] += ' uppercase'
            self.fields[name].widget.attrs.update(
                {'data-uppercase': '', 'autocapitalize': 'characters', 'spellcheck': 'false'}
            )

    def clean(self):
        cleaned = super().clean()
        for name in ('account_holder_name', 'bank_name', 'branch_name'):
            if name in cleaned:
                cleaned[name] = cleaned[name].strip().upper()
        return cleaned

    def clean_account_number(self):
        import re

        number = self.cleaned_data['account_number'].strip()
        if not re.fullmatch(r'[0-9]{9,18}', number):
            raise forms.ValidationError('Enter a valid bank account number.')
        return number

    def clean_ifsc_code(self):
        import re

        code = self.cleaned_data['ifsc_code'].strip().upper()
        if not re.fullmatch(r'[A-Z]{4}0[A-Z0-9]{6}', code):
            raise forms.ValidationError('Enter a valid IFSC code.')
        return code


class KycSubmissionForm(forms.ModelForm):
    class Meta:
        model = Creator
        fields = ['kyc_id_type', 'kyc_id_number', 'kyc_id_document']

    def clean_kyc_id_type(self):
        value = self.cleaned_data['kyc_id_type']
        if value not in {'pan', 'aadhaar', 'passport'}:
            raise forms.ValidationError('Select a supported identity document.')
        return value

    def clean_kyc_id_number(self):
        value = (self.cleaned_data.get('kyc_id_number') or '').strip().upper()
        if not 6 <= len(value) <= 30 or not value.isalnum():
            raise forms.ValidationError('Enter a valid identity document number.')
        return value

    def clean_kyc_id_document(self):
        document = self.cleaned_data.get('kyc_id_document')
        if not document:
            raise forms.ValidationError('Upload an identity document.')
        validate_kyc_file(document)
        return document
