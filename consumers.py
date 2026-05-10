import asyncio
import json
import math
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from .models import Bus, BusPosition
from django.db import transaction
from django.db.utils import OperationalError
from datetime import datetime, timezone, timedelta
from rest_framework.authtoken.models import Token
from django.contrib.auth import get_user_model


User = get_user_model()


def haversine_km(a, b):
    R = 6371.0
    lat1 = math.radians(a[0])
    lon1 = math.radians(a[1])
    lat2 = math.radians(b[0])
    lon2 = math.radians(b[1])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    x = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    c = 2 * math.atan2(math.sqrt(x), math.sqrt(1 - x))
    return R * c


def _step_towards(cur, target, fraction=0.02):
    lat = cur[0] + (target[0] - cur[0]) * fraction
    lon = cur[1] + (target[1] - cur[1]) * fraction
    return lat, lon


@database_sync_to_async
def get_and_advance_buses():
    try:
        if Bus.objects.count() == 0:
            demo_routes = [
                [[51.505, -0.09], [51.51, -0.1], [51.52, -0.08], [51.51, -0.06]],
                [[51.5, -0.095], [51.495, -0.09], [51.49, -0.085], [51.495, -0.08]],
                [[51.515, -0.1], [51.52, -0.11], [51.525, -0.095], [51.52, -0.08]],
                [[51.495, -0.092], [51.49, -0.095], [51.485, -0.09], [51.488, -0.085]],
                [[51.508, -0.085], [51.512, -0.09], [51.516, -0.082], [51.513, -0.077]],
            ]
            for i, route in enumerate(demo_routes, start=1):
                Bus.objects.create(name=f'Bus {100+i}', lat=route[0][0], lon=route[0][1], route=route)
    except OperationalError:
        return []

    buses = list(Bus.objects.all())
    updated = []
    # how frequently to persist history (seconds)
    HISTORY_SAVE_INTERVAL = 5

    with transaction.atomic():
        for bus in Bus.objects.select_for_update():
            route = bus.route or []
            if not route:
                continue
            idx = bus.next_stop_index % len(route)
            target = route[idx]
            cur = (bus.lat, bus.lon)
            dist_km = haversine_km(cur, tuple(target))
            if dist_km < 0.05:
                bus.next_stop_index = (bus.next_stop_index + 1) % len(route)
                bus.status = 'at_stop'
            else:
                bus.status = 'running'
                newlat, newlon = _step_towards(cur, tuple(target), fraction=0.06)
                bus.lat = newlat
                bus.lon = newlon
            bus.save()
            # persist position for history, but only every HISTORY_SAVE_INTERVAL seconds
            try:
                now_utc = datetime.utcnow().replace(tzinfo=timezone.utc)
                last = BusPosition.objects.filter(bus=bus).order_by('-ts').first()
                should_save = False
                if not last:
                    should_save = True
                else:
                    try:
                        delta = (now_utc - last.ts).total_seconds()
                        if delta >= HISTORY_SAVE_INTERVAL:
                            should_save = True
                    except Exception:
                        should_save = True
                if should_save:
                    BusPosition.objects.create(bus=bus, lat=bus.lat, lon=bus.lon)
            except Exception:
                # don't let history write errors break the realtime loop
                pass
            updated.append(bus)

    out = []
    now_utc = datetime.utcnow().replace(tzinfo=timezone.utc)
    for bus in updated:
        route = bus.route or []
        curpos = (bus.lat, bus.lon)
        eta_list = []
        total_km = 0.0
        for i in range(len(route)):
            stop_idx = (bus.next_stop_index + i) % len(route)
            lat, lon = _entry_latlon(route[stop_idx])
            stop = (lat, lon)
            if i == 0:
                d = haversine_km(curpos, stop)
            else:
                prev_lat, prev_lon = _entry_latlon(route[(bus.next_stop_index + i - 1) % len(route)])
                prev = (prev_lat, prev_lon)
                d = haversine_km(prev, stop)
            total_km += d
            speed = max(bus.speed_kmh or 20.0, 1e-6)
            minutes = (total_km / speed) * 60.0
            eta_list.append(round(minutes, 1))

        next_eta = eta_list[0] if eta_list else None
        # compute ISO timestamps
        eta_ts_list = []
        for minutes in eta_list:
            if minutes is None:
                eta_ts_list.append(None)
            else:
                eta_time = now_utc + timedelta(minutes=float(minutes))
                eta_ts_list.append(eta_time.isoformat())
        next_eta_ts = eta_ts_list[0] if eta_ts_list else None

        stops_named = []
        for idx, s in enumerate(route, start=1):
            lat, lon = _entry_latlon(s)
            stops_named.append({
                'name': _entry_name(s, idx),
                'lat': lat,
                'lon': lon,
            })

        out.append({
            'id': bus.id,
            'name': bus.name,
            'lat': bus.lat,
            'lon': bus.lon,
            'route': [[_entry_latlon(r)[0], _entry_latlon(r)[1]] for r in route],
            'stops': stops_named,
            'next_stop_index': bus.next_stop_index % len(route) if route else 0,
            'status': bus.status,
            'speed_kmh': bus.speed_kmh,
            'eta_per_stop_min': eta_list,
            'eta_per_stop_iso': eta_ts_list,
            'next_eta_min': next_eta,
            'next_eta_iso': next_eta_ts,
            'next_eta_ts': int(datetime.fromisoformat(next_eta_ts).timestamp()) if next_eta_ts else None,
            'eta': (datetime.fromisoformat(next_eta_ts).strftime('%H:%M') if next_eta_ts else None),
            'etd': now_utc.strftime('%H:%M'),
        })

    return out


class BusConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        # Extract token from URL query string or headers
        token_str = None
        query_string = self.scope.get('query_string', b'').decode()
        
        # Try to get token from query string: ?token=xxx
        if 'token=' in query_string:
            token_str = query_string.split('token=')[1].split('&')[0]
        
        # Alternative: try to get from headers (if supported by client)
        if not token_str and 'headers' in self.scope:
            for header_name, header_value in self.scope['headers']:
                if header_name.lower() == b'authorization':
                    auth_header = header_value.decode()
                    if auth_header.startswith('Token '):
                        token_str = auth_header.split('Token ')[1]
                    break
        
        # Validate token
        if token_str:
            user = await self.get_user_from_token(token_str)
            if user:
                self.user = user
                await self.accept()
                self.task = asyncio.create_task(self.send_updates())
            else:
                await self.close(code=4001)  # Unauthorized
        else:
            await self.close(code=4001)  # No token provided
    
    @database_sync_to_async
    def get_user_from_token(self, token_str):
        """Validate token and return associated user, or None if invalid"""
        try:
            token = Token.objects.select_related('user').get(key=token_str)
            return token.user
        except Token.DoesNotExist:
            return None

    async def disconnect(self, close_code):
        if hasattr(self, 'task'):
            self.task.cancel()

    async def send_updates(self):
        try:
            while True:
                data = await get_and_advance_buses()
                await self.send(json.dumps({'type':'buses_update','data': data}))
                await asyncio.sleep(2)
        except asyncio.CancelledError:
            return