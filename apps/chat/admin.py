from django.contrib import admin

from apps.chat.models import ChatMessage, ChatThread


class ChatMessageInline(admin.TabularInline):
    model = ChatMessage
    extra = 0
    readonly_fields = ('created_at',)


@admin.register(ChatThread)
class ChatThreadAdmin(admin.ModelAdmin):
    list_display = ('id', 'creator', 'buyer_email', 'is_active', 'updated_at')
    list_filter = ('is_active', 'created_at')
    search_fields = ('creator__user__username', 'buyer_email')
    inlines = [ChatMessageInline]


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ('id', 'thread', 'sender_type', 'is_paid', 'is_read', 'created_at')
    list_filter = ('sender_type', 'is_paid', 'is_read')
    search_fields = ('thread__creator__user__username', 'thread__buyer_email', 'body')
    readonly_fields = ('created_at',)
