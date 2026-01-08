from django.db import models
from django.utils import timezone
from apps.accounts.models import CustomUser
from datetime import timedelta


class UserPresence(models.Model):
    """Track user online status"""
    user = models.OneToOneField(
        CustomUser, on_delete=models.CASCADE, related_name='presence')
    last_seen = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'chat_user_presence'

    def is_online(self):
        """User online if active in last 5 minutes"""
        return timezone.now() - self.last_seen < timedelta(minutes=5)

    @classmethod
    def update_presence(cls, user):
        """Update user presence"""
        presence, created = cls.objects.get_or_create(user=user)
        presence.last_seen = timezone.now()
        presence.save()
        return presence


class Conversation(models.Model):
    """Direct message conversation between 2 users"""
    user1 = models.ForeignKey(
        CustomUser, on_delete=models.CASCADE, related_name='conversations_as_user1')
    user2 = models.ForeignKey(
        CustomUser, on_delete=models.CASCADE, related_name='conversations_as_user2')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_message_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'chat_conversations'
        unique_together = [['user1', 'user2']]
        ordering = ['-last_message_at', '-updated_at']

    def get_other_user(self, current_user):
        """Get the other user in conversation"""
        return self.user2 if self.user1 == current_user else self.user1

    def get_last_message(self):
        """Get last message in conversation"""
        return self.messages.order_by('-created_at').first()

    def get_unread_count(self, user):
        """Get unread message count for user"""
        return self.messages.filter(
            receiver=user,
            is_read=False
        ).count()

    @classmethod
    def get_or_create_conversation(cls, user1, user2):
        """Get or create conversation between 2 users (order independent)"""
        # Ensure consistent ordering
        if user1.id > user2.id:
            user1, user2 = user2, user1

        conversation, created = cls.objects.get_or_create(
            user1=user1,
            user2=user2
        )
        return conversation


class Message(models.Model):
    """Individual message in conversation"""
    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name='messages')
    sender = models.ForeignKey(
        CustomUser, on_delete=models.CASCADE, related_name='sent_messages')
    receiver = models.ForeignKey(
        CustomUser, on_delete=models.CASCADE, related_name='received_messages')

    text = models.TextField()

    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'chat_messages'
        ordering = ['created_at']

    def mark_as_read(self):
        """Mark message as read"""
        if not self.is_read:
            self.is_read = True
            self.read_at = timezone.now()
            self.save(update_fields=['is_read', 'read_at'])

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # Update conversation's last_message_at
        self.conversation.last_message_at = self.created_at
        self.conversation.save(update_fields=['last_message_at', 'updated_at'])
