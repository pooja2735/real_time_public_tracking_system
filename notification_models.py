"""
Notification models for bus tracking system.
Stores in-app notifications, preferences, and delivery logs.
"""

from django.db import models
from django.contrib.auth import get_user_model

User = get_user_model()


class NotificationPreference(models.Model):
    """User notification preferences"""
    
    NOTIFY_CHOICES = [
        ('all', 'All Alerts'),
        ('delay_only', 'Delays Only'),
        ('critical_only', 'Critical Only'),
        ('none', 'None'),
    ]
    
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='notification_preference')
    email_notifications = models.BooleanField(default=True)
    in_app_notifications = models.BooleanField(default=True)
    alert_level = models.CharField(max_length=32, choices=NOTIFY_CHOICES, default='delay_only')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"{self.user.username}'s Preferences"


class Notification(models.Model):
    """In-app notifications for users"""
    
    NOTIFICATION_TYPES = [
        ('delay', 'Bus Delayed'),
        ('breakdown', 'Bus Breakdown'),
        ('off_route', 'Bus Off Route'),
        ('arrival', 'Bus Arrived'),
        ('departure', 'Bus Departed'),
        ('alert_resolved', 'Alert Resolved'),
        ('system', 'System Message'),
    ]
    
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    notification_type = models.CharField(max_length=32, choices=NOTIFICATION_TYPES)
    title = models.CharField(max_length=128)
    message = models.TextField()
    bus_id = models.IntegerField(null=True, blank=True)
    bus_name = models.CharField(max_length=128, null=True, blank=True)
    alert_id = models.IntegerField(null=True, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', '-created_at']),
            models.Index(fields=['is_read']),
        ]
    
    def __str__(self):
        return f"{self.notification_type} - {self.title}"


class EmailLog(models.Model):
    """Log of sent email notifications"""
    
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('sent', 'Sent'),
        ('failed', 'Failed'),
    ]
    
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='email_logs')
    notification = models.ForeignKey(Notification, on_delete=models.SET_NULL, null=True, blank=True)
    recipient_email = models.EmailField()
    subject = models.CharField(max_length=256)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default='pending')
    error_message = models.TextField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return f"Email to {self.recipient_email} - {self.status}"
