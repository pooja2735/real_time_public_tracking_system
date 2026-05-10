from django.db import models
from django.core.serializers.json import DjangoJSONEncoder


class Bus(models.Model):
    name = models.CharField(max_length=64)
    lat = models.FloatField()
    lon = models.FloatField()
    # route: list of [lat, lon] stops/waypoints
    route = models.JSONField(encoder=DjangoJSONEncoder, default=list)
    speed_kmh = models.FloatField(default=20.0)
    next_stop_index = models.IntegerField(default=0)
    status = models.CharField(max_length=32, default='running')

    def __str__(self):
        return self.name


class BusPosition(models.Model):
    bus = models.ForeignKey(Bus, on_delete=models.CASCADE, related_name='positions')
    lat = models.FloatField()
    lon = models.FloatField()
    ts = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-ts']

    def __str__(self):
        return f"{self.bus.name} @ {self.ts.isoformat()} ({self.lat},{self.lon})"


class BusAlert(models.Model):
    ALERT_TYPES = [
        ('delay', 'Delayed'),
        ('off_route', 'Off Route'),
        ('breakdown', 'Breakdown'),
        ('other', 'Other'),
    ]
    
    bus = models.ForeignKey(Bus, on_delete=models.CASCADE, related_name='alerts')
    alert_type = models.CharField(max_length=32, choices=ALERT_TYPES, default='delay')
    description = models.CharField(max_length=256, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    resolved = models.BooleanField(default=False)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.bus.name} - {self.get_alert_type_display()} ({self.created_at.isoformat()})"
