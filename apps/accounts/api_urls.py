from django.urls import path

from apps.accounts.authentication.views import password_check_view
from apps.accounts.views.setup import page_address_suggestion_view

app_name = 'accounts'

urlpatterns = [
    path('page-address/', page_address_suggestion_view, name='page_address_suggestion'),
    path('password-check/', password_check_view, name='password_check'),
]
