from django.urls import path

from apps.products import views

app_name = 'products'

urlpatterns = [
    path('dashboard/tiers/', views.tier_list_view, name='tier_list'),
    path(
        'dashboard/memberships/<int:tier_id>/edit/',
        views.membership_edit_view,
        name='membership_edit',
    ),
    path(
        'dashboard/memberships/<int:tier_id>/delete/',
        views.membership_delete_view,
        name='membership_delete',
    ),
    path('dashboard/products/', views.product_list_view, name='product_list'),
    path('dashboard/products/<int:product_id>/edit/', views.product_edit_view, name='product_edit'),
    path(
        'dashboard/products/<int:product_id>/delete/',
        views.product_delete_view,
        name='product_delete',
    ),
    path(
        'products/<int:product_id>/download/', views.download_product_view, name='download_product'
    ),
]
