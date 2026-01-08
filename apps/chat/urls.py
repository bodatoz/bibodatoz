from django.urls import path
from . import views

app_name = 'chat'

urlpatterns = [
    # Main panel
    path('panel/', views.chat_panel, name='chat_panel'),
    path('conversations-list/', views.get_conversations_list,
         name='get_conversations_list'),

    # Conversation management
    path('conversation/<int:conversation_id>/messages/',
         views.get_conversation_messages, name='get_conversation_messages'),
    path('conversation/<int:conversation_id>/send/',
         views.send_message, name='send_message'),
    path('conversation/start/', views.start_conversation,
         name='start_conversation'),

    # Search & polling
    path('search-users/', views.search_users, name='search_users'),
    path('unread-count/', views.get_unread_count, name='get_unread_count'),
    path('poll-messages/', views.poll_new_messages, name='poll_new_messages'),
]
