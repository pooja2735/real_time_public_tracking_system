from rest_framework import serializers
from .models import Bus


class BusSerializer(serializers.ModelSerializer):
    class Meta:
        model = Bus
        fields = ('id', 'name', 'lat', 'lon', 'route', 'speed_kmh', 'next_stop_index', 'status')
