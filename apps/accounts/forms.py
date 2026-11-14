from django import forms
from django.utils.text import slugify
from apps.accounts.models import Creator, BankAccount
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from apps.common.security import normalize_email
from apps.common.utils import validate_kyc_file, validate_price, money_to_paise
from apps.accounts.bloom import RESERVED_SLUGS

class CreatorSettingsForm(forms.ModelForm):
    name = forms.CharField(
        max_length=150, 
        required=False, 
        help_text="Your display name."
    )
    
    chat_price_in_inr = forms.DecimalField(min_value=0, max_digits=8, decimal_places=2, required=False, initial=0)

    class Meta:
        model = Creator
        fields = [
            'slug', 'bio', 'profile_picture', 'banner_image',
            'twitter_url', 'instagram_url', 'youtube_url', 'website_url', 'is_chat_enabled'
        ]
        widgets = {
            'bio': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.user:
            self.fields['chat_price_in_inr'].initial = self.instance.chat_price_in_paise / 100
            self.fields['name'].initial = self.instance.user.get_full_name() or self.instance.user.username

    def clean_slug(self):
        """
        Validate slug uniqueness and ensure it's not a reserved system name.
        """
        slug = slugify(self.cleaned_data.get('slug', ''))

        if not slug:
            raise forms.ValidationError('Username cannot be empty.')

        if len(slug) < 3:
            raise forms.ValidationError('Username must be at least 3 characters.')

        if len(slug) > 50:
            raise forms.ValidationError('Username must be 50 characters or fewer.')

        if slug in RESERVED_SLUGS:
            raise forms.ValidationError('This username is reserved and cannot be used.')

        # Check DB uniqueness, excluding the current instance
        qs = Creator.objects.filter(slug=slug)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('This username is already taken.')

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


class CreatorSignupForm(UserCreationForm):
    email = forms.EmailField(max_length=254)
    slug = forms.SlugField(min_length=3, max_length=50)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ['username', 'email', 'slug', 'password1', 'password2']

    def clean_email(self):
        email = normalize_email(self.cleaned_data['email'])
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('This email is already registered. Use sign-in or password recovery.')
        return email

    def clean_slug(self):
        slug = slugify(self.cleaned_data['slug'])
        if slug in RESERVED_SLUGS or Creator.objects.filter(slug=slug).exists():
            raise forms.ValidationError('This profile address is unavailable.')
        return slug


class BankAccountForm(forms.ModelForm):
    class Meta:
        model = BankAccount
        fields = ['account_holder_name', 'account_number', 'ifsc_code']

    def clean_account_number(self):
        number = self.cleaned_data['account_number'].strip()
        if not number.isdigit() or not 9 <= len(number) <= 18:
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
