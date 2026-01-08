from django.shortcuts import render, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods, require_POST
from django.db.models import Q, Max, Count, Case, When, IntegerField
from django.utils import timezone
from django.core.paginator import Paginator
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.middleware.csrf import get_token
from apps.accounts.models import CustomUser
from .models import Conversation, Message, UserPresence


@login_required
@ensure_csrf_cookie
@require_http_methods(["GET"])
def chat_panel(request):
    """Render chat panel (for AJAX loading)"""
    # Update user presence
    UserPresence.update_presence(request.user)

    # Get all conversations for current user
    conversations = Conversation.objects.filter(
        Q(user1=request.user) | Q(user2=request.user)
    ).select_related('user1', 'user2').prefetch_related('messages')

    # Prepare conversation list with metadata
    conversation_list = []
    total_unread = 0

    for conv in conversations:
        other_user = conv.get_other_user(request.user)
        last_message = conv.get_last_message()
        unread_count = conv.get_unread_count(request.user)
        total_unread += unread_count

        # Get user presence
        try:
            presence = UserPresence.objects.get(user=other_user)
            is_online = presence.is_online()
        except UserPresence.DoesNotExist:
            is_online = False

        conversation_list.append({
            'id': conv.id,
            'other_user': other_user,
            'is_online': is_online,
            'last_message': last_message,
            'unread_count': unread_count,
            'updated_at': conv.last_message_at or conv.updated_at,
        })

    context = {
        'conversations': conversation_list,
        'total_unread': total_unread,
        'csrf_token': get_token(request),  # ← ADD THIS
    }

    return render(request, 'chat/chat_panel.html', context)


@login_required
@require_http_methods(["GET"])
def get_conversation_messages(request, conversation_id):
    """Get messages for a conversation (AJAX)"""
    conversation = get_object_or_404(
        Conversation,
        Q(user1=request.user) | Q(user2=request.user),
        id=conversation_id
    )

    # Get last 50 messages
    messages = conversation.messages.select_related(
        'sender', 'receiver').order_by('-created_at')[:50]
    messages = list(reversed(messages))  # Reverse to chronological order

    # Mark received messages as read
    unread_messages = [
        msg for msg in messages if msg.receiver == request.user and not msg.is_read]
    for msg in unread_messages:
        msg.mark_as_read()

    # Get other user info
    other_user = conversation.get_other_user(request.user)
    try:
        presence = UserPresence.objects.get(user=other_user)
        is_online = presence.is_online()
    except UserPresence.DoesNotExist:
        is_online = False

    # Prepare response
    messages_data = []
    for msg in messages:
        messages_data.append({
            'id': msg.id,
            'sender_id': msg.sender.id,
            'sender_name': msg.sender.full_name,
            'text': msg.text,
            'created_at': msg.created_at.isoformat(),
            'is_read': msg.is_read,
            'is_mine': msg.sender == request.user,
        })

    return JsonResponse({
        'success': True,
        'conversation_id': conversation.id,
        'other_user': {
            'id': other_user.id,
            'name': other_user.full_name,
            'avatar': other_user.avatar.url if other_user.avatar else None,
            'is_online': is_online,
        },
        'messages': messages_data,
    })


@login_required
@require_POST
def send_message(request, conversation_id):
    """Send a message (AJAX)"""
    conversation = get_object_or_404(
        Conversation,
        Q(user1=request.user) | Q(user2=request.user),
        id=conversation_id
    )

    text = request.POST.get('text', '').strip()

    if not text:
        return JsonResponse({
            'success': False,
            'error': 'Message cannot be empty'
        }, status=400)

    # Get receiver
    receiver = conversation.get_other_user(request.user)

    # Create message
    message = Message.objects.create(
        conversation=conversation,
        sender=request.user,
        receiver=receiver,
        text=text
    )

    # Update user presence
    UserPresence.update_presence(request.user)

    return JsonResponse({
        'success': True,
        'message': {
            'id': message.id,
            'sender_id': message.sender.id,
            'sender_name': message.sender.full_name,
            'text': message.text,
            'created_at': message.created_at.isoformat(),
            'is_mine': True,
        }
    })


@login_required
@require_POST
def start_conversation(request):
    """Start new conversation with user (AJAX)"""
    other_user_id = request.POST.get('user_id')

    if not other_user_id:
        return JsonResponse({
            'success': False,
            'error': 'User ID required'
        }, status=400)

    try:
        other_user = CustomUser.objects.get(id=other_user_id)
    except CustomUser.DoesNotExist:
        return JsonResponse({
            'success': False,
            'error': 'User not found'
        }, status=404)

    if other_user == request.user:
        return JsonResponse({
            'success': False,
            'error': 'Cannot start conversation with yourself'
        }, status=400)

    # Get or create conversation
    conversation = Conversation.get_or_create_conversation(
        request.user, other_user)

    # Get user presence
    try:
        presence = UserPresence.objects.get(user=other_user)
        is_online = presence.is_online()
    except UserPresence.DoesNotExist:
        is_online = False

    return JsonResponse({
        'success': True,
        'conversation_id': conversation.id,
        'other_user': {
            'id': other_user.id,
            'name': other_user.full_name,
            'avatar': other_user.avatar.url if other_user.avatar else None,
            'is_online': is_online,
        }
    })


@login_required
@require_http_methods(["GET"])
def search_users(request):
    """Search users for starting conversation (AJAX)"""
    query = request.GET.get('q', '').strip()

    # Get all users if no query (for browsing)
    if not query:
        users = CustomUser.objects.filter(
            status='active'
            # Limit to 100
        ).exclude(id=request.user.id).order_by('full_name')[:100]
    else:
        # Search with query
        if len(query) < 2:
            return JsonResponse({
                'success': False,
                'error': 'Query too short'
            }, status=400)

        users = CustomUser.objects.filter(
            Q(full_name__icontains=query) | Q(username__icontains=query),
            status='active'
        ).exclude(id=request.user.id).order_by('full_name')[:20]

    # Prepare results
    results = []
    for user in users:
        # Check if conversation exists
        conversation = Conversation.objects.filter(
            Q(user1=request.user, user2=user) | Q(
                user1=user, user2=request.user)
        ).first()

        # Get presence
        try:
            presence = UserPresence.objects.get(user=user)
            is_online = presence.is_online()
        except UserPresence.DoesNotExist:
            is_online = False

        results.append({
            'id': user.id,
            'name': user.full_name,
            'username': user.username,
            'role': user.get_role_display(),
            'avatar': user.avatar.url if user.avatar else None,
            'is_online': is_online,
            'conversation_exists': conversation is not None,
            'conversation_id': conversation.id if conversation else None,
        })

    return JsonResponse({
        'success': True,
        'results': results,
    })


@login_required
@require_http_methods(["GET"])
def get_unread_count(request):
    """Get total unread message count (AJAX for polling)"""
    # Update presence
    UserPresence.update_presence(request.user)

    unread_count = Message.objects.filter(
        receiver=request.user,
        is_read=False
    ).count()

    # Get conversations with unread messages
    conversations_with_unread = Conversation.objects.filter(
        Q(user1=request.user) | Q(user2=request.user)
    ).annotate(
        unread=Count(
            Case(
                When(
                    messages__receiver=request.user,
                    messages__is_read=False,
                    then=1
                ),
                output_field=IntegerField()
            )
        )
    ).filter(unread__gt=0).values_list('id', 'unread')

    unread_by_conversation = {
        conv_id: count for conv_id, count in conversations_with_unread}

    return JsonResponse({
        'success': True,
        'total_unread': unread_count,
        'unread_by_conversation': unread_by_conversation,
    })


@login_required
@require_http_methods(["GET"])
def poll_new_messages(request):
    """Poll for new messages in active conversation (AJAX)"""
    conversation_id = request.GET.get('conversation_id')
    last_message_id = request.GET.get('last_message_id')

    if not conversation_id:
        return JsonResponse({
            'success': False,
            'error': 'Conversation ID required'
        }, status=400)

    conversation = get_object_or_404(
        Conversation,
        Q(user1=request.user) | Q(user2=request.user),
        id=conversation_id
    )

    # Get new messages
    messages_query = conversation.messages.select_related('sender')

    if last_message_id:
        messages_query = messages_query.filter(id__gt=last_message_id)

    new_messages = messages_query.order_by('created_at')

    # Mark received messages as read
    for msg in new_messages:
        if msg.receiver == request.user and not msg.is_read:
            msg.mark_as_read()

    # Prepare response
    messages_data = []
    for msg in new_messages:
        messages_data.append({
            'id': msg.id,
            'sender_id': msg.sender.id,
            'sender_name': msg.sender.full_name,
            'text': msg.text,
            'created_at': msg.created_at.isoformat(),
            'is_mine': msg.sender == request.user,
        })

    # Get other user online status
    other_user = conversation.get_other_user(request.user)
    try:
        presence = UserPresence.objects.get(user=other_user)
        is_online = presence.is_online()
    except UserPresence.DoesNotExist:
        is_online = False

    return JsonResponse({
        'success': True,
        'messages': messages_data,
        'other_user_online': is_online,
    })


@login_required
@require_http_methods(["GET"])
def get_conversations_list(request):
    """Get conversations list as JSON (AJAX)"""
    # Update presence
    UserPresence.update_presence(request.user)

    # Get conversations
    conversations = Conversation.objects.filter(
        Q(user1=request.user) | Q(user2=request.user)
    ).select_related('user1', 'user2').prefetch_related('messages')

    conversation_list = []
    total_unread = 0

    for conv in conversations:
        other_user = conv.get_other_user(request.user)
        last_message = conv.get_last_message()
        unread_count = conv.get_unread_count(request.user)
        total_unread += unread_count

        # Get presence
        try:
            presence = UserPresence.objects.get(user=other_user)
            is_online = presence.is_online()
        except UserPresence.DoesNotExist:
            is_online = False

        # Last message preview
        last_message_preview = ''
        if last_message:
            prefix = 'You: ' if last_message.sender == request.user else ''
            last_message_preview = f"{prefix}{last_message.text[:50]}"

        conversation_list.append({
            'id': conv.id,
            'other_user': {
                'id': other_user.id,
                'name': other_user.full_name,
                'avatar': other_user.avatar.url if other_user.avatar else None,
            },
            'is_online': is_online,
            'last_message_preview': last_message_preview,
            'unread_count': unread_count,
            'updated_at': (conv.last_message_at or conv.updated_at).isoformat(),
        })

    return JsonResponse({
        'success': True,
        'conversations': conversation_list,
        'total_unread': total_unread,
    })
