"""
Notification service for sending and managing notifications.
Handles in-app, email, and other notification channels.
"""

from datetime import datetime, timezone
from django.core.mail import send_mail
from django.conf import settings
from django.template.loader import render_to_string
from .notification_models import Notification, NotificationPreference, EmailLog
from .models import Bus


def get_or_create_preference(user):
    """Get or create notification preference for user"""
    preference, created = NotificationPreference.objects.get_or_create(user=user)
    return preference


def should_notify(user, alert_type):
    """Check if user should be notified based on preferences"""
    try:
        preference = get_or_create_preference(user)
        
        if not preference.in_app_notifications:
            return False
        
        if preference.alert_level == 'none':
            return False
        elif preference.alert_level == 'critical_only':
            return alert_type in ['breakdown', 'off_route']
        elif preference.alert_level == 'delay_only':
            return alert_type == 'delay'
        
        return True  # 'all'
    except:
        return False


def create_notification(user, notification_type, title, message, bus_id=None, alert_id=None):
    """Create an in-app notification for a user"""
    try:
        bus = Bus.objects.filter(id=bus_id).first() if bus_id else None
        
        notification = Notification.objects.create(
            user=user,
            notification_type=notification_type,
            title=title,
            message=message,
            bus_id=bus_id,
            bus_name=bus.name if bus else None,
            alert_id=alert_id,
        )
        
        return notification
    except Exception as e:
        print(f"Error creating notification: {str(e)}")
        return None


def send_email_notification(user, subject, message, bus_name=None):
    """Send email notification to user"""
    try:
        preference = get_or_create_preference(user)
        
        if not preference.email_notifications or not user.email:
            return False
        
        # Create email log entry
        email_log = EmailLog.objects.create(
            user=user,
            recipient_email=user.email,
            subject=subject,
            status='pending'
        )
        
        # Try to send email
        try:
            html_message = f"""
            <html>
                <body style="font-family: Arial, sans-serif; background: #f5f5f5; padding: 20px;">
                    <div style="background: white; padding: 20px; border-radius: 8px; max-width: 600px; margin: 0 auto;">
                        <h2 style="color: #2d6cdf; margin-bottom: 10px;">🚍 {subject}</h2>
                        <p style="font-size: 14px; color: #666; line-height: 1.6;">{message}</p>
                        {f'<p style="color: #666;"><strong>Bus:</strong> {bus_name}</p>' if bus_name else ''}
                        <p style="font-size: 12px; color: #999; margin-top: 20px; border-top: 1px solid #eee; padding-top: 10px;">
                            Sent at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}<br/>
                            Smart City Bus Tracker
                        </p>
                    </div>
                </body>
            </html>
            """
            
            send_mail(
                subject=subject,
                message=message,
                from_email=settings.DEFAULT_FROM_EMAIL or 'noreply@bustracke.com',
                recipient_list=[user.email],
                html_message=html_message,
                fail_silently=False,
            )
            
            email_log.status = 'sent'
            email_log.sent_at = datetime.now(timezone.utc)
            email_log.save()
            
            return True
        except Exception as e:
            email_log.status = 'failed'
            email_log.error_message = str(e)
            email_log.save()
            return False
    
    except Exception as e:
        print(f"Error sending email notification: {str(e)}")
        return False


def notify_delay_alert(bus_id, bus_name, delay_minutes, users_list):
    """Notify users about a bus delay"""
    title = f"🚨 {bus_name} is Delayed"
    message = f"Bus {bus_name} is running {delay_minutes} minutes late to next stop."
    
    for user in users_list:
        if should_notify(user, 'delay'):
            notification = create_notification(
                user=user,
                notification_type='delay',
                title=title,
                message=message,
                bus_id=bus_id,
            )
            
            # Also send email
            send_email_notification(user, title, message, bus_name)


def notify_breakdown_alert(bus_id, bus_name, description, users_list):
    """Notify users about a bus breakdown"""
    title = f"⚠️ {bus_name} Breakdown"
    message = f"Bus {bus_name} has reported a breakdown. Details: {description}"
    
    for user in users_list:
        if should_notify(user, 'breakdown'):
            notification = create_notification(
                user=user,
                notification_type='breakdown',
                title=title,
                message=message,
                bus_id=bus_id,
            )
            
            # Also send email
            send_email_notification(user, title, message, bus_name)


def notify_off_route_alert(bus_id, bus_name, users_list):
    """Notify users about a bus going off-route"""
    title = f"📍 {bus_name} Off Route"
    message = f"Bus {bus_name} has deviated from its planned route."
    
    for user in users_list:
        if should_notify(user, 'off_route'):
            notification = create_notification(
                user=user,
                notification_type='off_route',
                title=title,
                message=message,
                bus_id=bus_id,
            )
            
            # Also send email
            send_email_notification(user, title, message, bus_name)


def get_user_notifications(user, unread_only=False, limit=50):
    """Get notifications for a user"""
    query = Notification.objects.filter(user=user)
    
    if unread_only:
        query = query.filter(is_read=False)
    
    return query[:limit]


def mark_notification_as_read(notification_id, user):
    """Mark a notification as read"""
    try:
        notification = Notification.objects.get(id=notification_id, user=user)
        notification.is_read = True
        notification.read_at = datetime.now(timezone.utc)
        notification.save()
        return True
    except Notification.DoesNotExist:
        return False


def delete_notification(notification_id, user):
    """Delete a notification"""
    try:
        notification = Notification.objects.get(id=notification_id, user=user)
        notification.delete()
        return True
    except Notification.DoesNotExist:
        return False


def mark_all_as_read(user):
    """Mark all notifications as read for a user"""
    now = datetime.now(timezone.utc)
    Notification.objects.filter(user=user, is_read=False).update(
        is_read=True,
        read_at=now
    )
    return True
