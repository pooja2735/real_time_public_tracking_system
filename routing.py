from django.urls import re_path
from channels.routing import ProtocolTypeRouter, URLRouter
from tracker import consumers

websocket_urlpatterns = [
    re_path(r'ws/buses/$', consumers.BusConsumer.as_asgi()),
]
