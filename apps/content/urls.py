from django.urls import path

from apps.content import views

app_name = 'content'

urlpatterns = [
    path('dashboard/posts/', views.post_dashboard_view, name='post_list'),
    path('dashboard/posts/<int:post_id>/edit/', views.post_edit_view, name='post_edit'),
    path('dashboard/posts/<int:post_id>/delete/', views.post_delete_view, name='post_delete'),
]
