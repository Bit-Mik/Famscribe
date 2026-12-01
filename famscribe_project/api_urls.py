from django.urls import include, path

app_name = 'api_v1'

urlpatterns = [
    path('accounts/', include('apps.accounts.api_urls')),
    path('payments/', include('apps.payments.api_urls')),
]
