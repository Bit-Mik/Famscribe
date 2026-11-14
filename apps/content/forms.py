from django import forms
from django.db.models import Q
from apps.content.models import Post
from apps.products.models import MembershipTier

class PostForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = ['title', 'body', 'tier', 'media_file']
        widgets = {
            'body': forms.Textarea(attrs={'rows': 5}),
        }

    def __init__(self, *args, **kwargs):
        creator = kwargs.pop('creator', None)
        super().__init__(*args, **kwargs)
        
        if creator:
            self.fields['tier'].queryset = MembershipTier.objects.filter(creator=creator).filter(Q(is_active=True) | Q(pk=self.instance.tier_id))
            self.fields['tier'].empty_label = "Free / Public"

    def clean_media_file(self):
        from apps.common.utils import validate_post_file
        media_file = self.cleaned_data.get('media_file')
        validate_post_file(media_file)
        return media_file
