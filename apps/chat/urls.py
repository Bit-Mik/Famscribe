from django.urls import path

from apps.chat import views

app_name = 'chat'

urlpatterns = [
    path('dashboard/messages/', views.creator_inbox_view, name='inbox'),
    path('dashboard/messages/<int:thread_id>/', views.creator_inbox_view, name='inbox_thread'),
    path(
        'dashboard/messages/<int:thread_id>/send/',
        views.creator_send_message_view,
        name='creator_send',
    ),
    path('creator/<slug:creator_slug>/chat/', views.buyer_chat_view, name='buyer_chat'),
    path(
        'creator/<slug:creator_slug>/chat/send/', views.buyer_send_message_view, name='buyer_send'
    ),
    path(
        'chat/thread/<int:thread_id>/messages/',
        views.thread_messages_fragment,
        name='thread_fragment',
    ),
]
