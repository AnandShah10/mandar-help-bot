from django.db import models
import uuid
# Create your models here.
class BotConversation(models.Model):
    id = models.UUIDField(primary_key=True,default=uuid.uuid4, editable=False, unique=True, db_index=True)
    # customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='bot_conversations')
    created_at = models.DateTimeField(auto_now_add=True)
    
class BotMessage(models.Model):
    conversation = models.ForeignKey(BotConversation, on_delete=models.CASCADE, related_name='bot_messages')
    # customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='bot_messages')
    content = models.TextField()
    reply_of = models.TextField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)
    feedback = models.CharField(max_length=10, blank=True, null=True)
    flagged_for_review = models.BooleanField(default=False)
    embedding = models.JSONField(null=True)
    def __str__(self):
        return self.content
