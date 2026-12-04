from django.contrib import admin
from django_softdelete.admin import GlobalObjectsModelAdmin

from .models import ChatRole, ChatRoom, VoiceRoom


class ChatRoleAdmin(admin.ModelAdmin):
    list_display = ["hunt", "name", "role_id"]
    list_filter = ["hunt"]


class VoiceRoomAdmin(admin.ModelAdmin):
    list_display = ["name", "hunt", "position", "channel_id", "invite_url"]
    list_filter = ["hunt"]
    search_fields = ["name"]


admin.site.register(ChatRoom, GlobalObjectsModelAdmin)
admin.site.register(ChatRole, ChatRoleAdmin)
admin.site.register(VoiceRoom, VoiceRoomAdmin)
