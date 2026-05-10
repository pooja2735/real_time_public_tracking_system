from django.contrib import admin
from .models import Bus, BusPosition, BusAlert


@admin.register(Bus)
class BusAdmin(admin.ModelAdmin):
    """Admin interface for managing buses"""
    
    list_display = ('name', 'status', 'latitude', 'longitude', 'speed_display', 'next_stop', 'bus_id')
    list_filter = ('status', 'speed_kmh')
    search_fields = ('name',)
    ordering = ('name',)
    
    fieldsets = (
        ('Bus Information', {
            'fields': ('name', 'status', 'speed_kmh')
        }),
        ('Location', {
            'fields': ('lat', 'lon'),
            'description': 'Current latitude and longitude of the bus'
        }),
        ('Route Information', {
            'fields': ('route', 'next_stop_index'),
            'description': 'Route waypoints and current stop index'
        }),
    )
    
    readonly_fields = ('latitude', 'longitude', 'bus_id')
    
    def latitude(self, obj):
        return f"{obj.lat:.4f}"
    latitude.short_description = 'Latitude'
    
    def longitude(self, obj):
        return f"{obj.lon:.4f}"
    longitude.short_description = 'Longitude'
    
    def speed_display(self, obj):
        return f"{obj.speed_kmh} km/h"
    speed_display.short_description = 'Speed'
    
    def next_stop(self, obj):
        if obj.route:
            return f"Stop {(obj.next_stop_index % len(obj.route)) + 1}"
        return "N/A"
    next_stop.short_description = 'Next Stop'
    
    def bus_id(self, obj):
        return obj.id
    bus_id.short_description = 'Bus ID'
    
    def get_readonly_fields(self, request, obj=None):
        """Make certain fields read-only when editing"""
        if obj:  # Editing existing object
            return self.readonly_fields + ['name']  # Don't allow renaming after creation
        return self.readonly_fields
    
    actions = ['mark_running', 'mark_at_stop', 'reset_position']
    
    def mark_running(self, request, queryset):
        """Action to mark buses as running"""
        updated = queryset.update(status='running')
        self.message_user(request, f'{updated} bus(es) marked as running.')
    mark_running.short_description = "Mark selected buses as running"
    
    def mark_at_stop(self, request, queryset):
        """Action to mark buses as at_stop"""
        updated = queryset.update(status='at_stop')
        self.message_user(request, f'{updated} bus(es) marked as at stop.')
    mark_at_stop.short_description = "Mark selected buses as at stop"
    
    def reset_position(self, request, queryset):
        """Action to reset buses to first stop"""
        updated = queryset.update(next_stop_index=0)
        self.message_user(request, f'{updated} bus(es) reset to first stop.')
    reset_position.short_description = "Reset buses to first stop"


@admin.register(BusPosition)
class BusPositionAdmin(admin.ModelAdmin):
    """Admin interface for viewing bus position history"""
    
    list_display = ('bus', 'latitude', 'longitude', 'timestamp')
    list_filter = ('bus', 'ts')
    search_fields = ('bus__name',)
    ordering = ('-ts',)
    readonly_fields = ('latitude', 'longitude', 'timestamp', 'bus')
    
    def latitude(self, obj):
        return f"{obj.lat:.6f}"
    latitude.short_description = 'Latitude'
    
    def longitude(self, obj):
        return f"{obj.lon:.6f}"
    longitude.short_description = 'Longitude'
    
    def timestamp(self, obj):
        return obj.ts.strftime('%Y-%m-%d %H:%M:%S')
    timestamp.short_description = 'Time'
    
    def has_add_permission(self, request):
        """Prevent manual creation of positions (auto-generated)"""
        return False
    
    def has_delete_permission(self, request, obj=None):
        """Allow deletion only for superusers"""
        return request.user.is_superuser


@admin.register(BusAlert)
class BusAlertAdmin(admin.ModelAdmin):
    """Admin interface for managing bus alerts"""
    
    list_display = ('bus', 'alert_type_display', 'description_short', 'status_display', 'created_at_display')
    list_filter = ('alert_type', 'resolved', 'created_at')
    search_fields = ('bus__name', 'description')
    ordering = ('-created_at',)
    readonly_fields = ('created_at', 'resolved_at')
    
    fieldsets = (
        ('Alert Information', {
            'fields': ('bus', 'alert_type', 'description')
        }),
        ('Status', {
            'fields': ('resolved', 'created_at', 'resolved_at'),
        }),
    )
    
    def alert_type_display(self, obj):
        colors = {
            'delay': '⏱️ Delay',
            'off_route': '🗺️ Off Route',
            'breakdown': '🔧 Breakdown',
            'other': '⚠️ Other'
        }
        return colors.get(obj.alert_type, obj.get_alert_type_display())
    alert_type_display.short_description = 'Alert Type'
    
    def description_short(self, obj):
        return obj.description[:50] + '...' if len(obj.description) > 50 else obj.description
    description_short.short_description = 'Description'
    
    def status_display(self, obj):
        if obj.resolved:
            return '✅ Resolved'
        return '🔴 Active'
    status_display.short_description = 'Status'
    
    def created_at_display(self, obj):
        return obj.created_at.strftime('%Y-%m-%d %H:%M:%S')
    created_at_display.short_description = 'Created'
    
    actions = ['mark_resolved', 'mark_unresolved']
    
    def mark_resolved(self, request, queryset):
        """Mark alerts as resolved"""
        from django.utils import timezone
        updated = queryset.update(resolved=True, resolved_at=timezone.now())
        self.message_user(request, f'{updated} alert(s) marked as resolved.')
    mark_resolved.short_description = "Mark selected alerts as resolved"
    
    def mark_unresolved(self, request, queryset):
        """Mark alerts as unresolved"""
        updated = queryset.update(resolved=False, resolved_at=None)
        self.message_user(request, f'{updated} alert(s) marked as unresolved.')
    mark_unresolved.short_description = "Mark selected alerts as unresolved"
