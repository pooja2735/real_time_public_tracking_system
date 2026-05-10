from rest_framework.decorators import api_view, permission_classes, authentication_classes
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.authtoken.models import Token
from django.contrib.auth import get_user_model
from django.http import HttpResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_exempt
from .models import Bus, BusPosition, BusAlert
import re
import json
import asyncio
import time
import asyncio
import time


# helpers for routes that may include named stops

def _entry_latlon(entry):
    """Return (lat, lon) tuple for a route entry.
    Entry may be [lat, lon] or {'lat':…, 'lon':…, 'name':…}.
    """
    if isinstance(entry, dict):
        return entry.get('lat'), entry.get('lon')
    elif isinstance(entry, (list, tuple)) and len(entry) >= 2:
        return entry[0], entry[1]
    else:
        return None, None


def _entry_name(entry, idx):
    """Return name string for a route entry; fall back to generated label."""
    if isinstance(entry, dict):
        return entry.get('name') or f"Stop {idx}"
    else:
        return f"Stop {idx}"


# Test endpoint to verify server is working
@csrf_exempt
@api_view(['GET', 'POST'])
def test_endpoint(request):
    """Simple test endpoint"""
    return Response({'status': 'ok', 'method': request.method})
from .models import Bus, BusPosition
from django.db import transaction
from django.db.utils import OperationalError
import math
from datetime import datetime, timezone, timedelta
from .reporting import (
    get_bus_performance_stats,
    get_daily_summary,
    export_positions_csv,
    export_alerts_csv,
    generate_pdf_report,
)
from .notification_models import Notification, NotificationPreference
from .notification_service import (
    get_or_create_preference,
    get_user_notifications,
    mark_notification_as_read,
    delete_notification,
    mark_all_as_read,
)


def haversine_km(a, b):
    # a and b are (lat, lon) in degrees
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


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def buses_list(request):
    """
    Returns current buses and advances simulation on each poll.
    Response contains computed ETA to next stop and per-stop ETAs.
    Optional query param `stop` filters buses that pass a stop with that name (case-insensitive substring).
    """
    try:
        if Bus.objects.count() == 0:
            # Create demo buses with simple circular routes containing named stops
            demo_routes = [
                [
                    {'name': 'Central Park', 'lat': 51.505, 'lon': -0.09},
                    {'name': 'Museum Row',   'lat': 51.51,  'lon': -0.1},
                    {'name': 'Riverfront',   'lat': 51.52,  'lon': -0.08},
                    {'name': 'Old Town',     'lat': 51.51,  'lon': -0.06},
                ],
                [
                    {'name': 'South Gate',   'lat': 51.5,   'lon': -0.095},
                    {'name': 'Market St',    'lat': 51.495, 'lon': -0.09},
                    {'name': 'Harbor',       'lat': 51.49,  'lon': -0.085},
                    {'name': 'Lakeside',     'lat': 51.495, 'lon': -0.08},
                ],
                [
                    {'name': 'Hilltop',      'lat': 51.515, 'lon': -0.1},
                    {'name': 'Greenway',     'lat': 51.52,  'lon': -0.11},
                    {'name': 'Tech Park',    'lat': 51.525, 'lon': -0.095},
                    {'name': 'East End',     'lat': 51.52,  'lon': -0.08},
                ],
                [
                    {'name': 'Northfield',   'lat': 51.495, 'lon': -0.092},
                    {'name': 'University',   'lat': 51.49,  'lon': -0.095},
                    {'name': 'Stadium',      'lat': 51.485, 'lon': -0.09},
                    {'name': 'Botanic',      'lat': 51.488, 'lon': -0.085},
                ],
                [
                    {'name': 'Airport',      'lat': 51.508, 'lon': -0.085},
                    {'name': 'Convention',   'lat': 51.512, 'lon': -0.09},
                    {'name': 'Sunset Blvd',  'lat': 51.516, 'lon': -0.082},
                    {'name': 'Downtown',     'lat': 51.513, 'lon': -0.077},
                ],
            ]
            for i, route in enumerate(demo_routes, start=1):
                Bus.objects.create(
                    name=f'Bus {100+i}',
                    lat=route[0]['lat'],
                    lon=route[0]['lon'],
                    route=route
                )
    except OperationalError:
        # Database/tables not ready (migrations not applied). Return empty list instead of 500.
        return Response([])

    stop_query = (request.GET.get('stop') or '').strip().lower()

    buses = Bus.objects.all()
    updated = []
    # how frequently to persist history (seconds)
    HISTORY_SAVE_INTERVAL = 5

    with transaction.atomic():
        for bus in buses.select_for_update():
            route = bus.route or []
            if not route:
                continue
            # Advance simulation a bit
            idx = bus.next_stop_index % len(route)
            tgt_lat, tgt_lon = _entry_latlon(route[idx])
            cur = (bus.lat, bus.lon)
            # distance in degrees approx via haversine
            dist_km = haversine_km(cur, (tgt_lat, tgt_lon))
            if dist_km < 0.05:  # within ~50 meters
                bus.next_stop_index = (bus.next_stop_index + 1) % len(route)
                bus.status = 'at_stop'
            else:
                bus.status = 'running'
                # move a bit toward target based on speed (convert to fraction)
                # fraction chosen to make visible movement per poll
                newlat, newlon = _step_towards(cur, (tgt_lat, tgt_lon), fraction=0.06)
                bus.lat = newlat
                bus.lon = newlon
            bus.save()
            # persist position for history (lightweight), but limit writes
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
                pass
            updated.append(bus)

    # Build response with computed ETAs
    out = []
    for bus in updated:
        route = bus.route or []
        curpos = (bus.lat, bus.lon)
        # compute distance along route from current position to each stop (forward order)
        eta_list = []
        total_km = 0.0
        # Start with distance from current position to next stop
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
            # speed in km/h -> minutes = distance_km / speed_kmh * 60
            speed = max(bus.speed_kmh or 20.0, 1e-6)
            minutes = (total_km / speed) * 60.0
            eta_list.append(round(minutes, 1))

        # next ETA is first element
        next_eta = eta_list[0] if eta_list else None

        # compute absolute ETA timestamps (UTC) for each stop and for next stop
        now_utc = datetime.utcnow().replace(tzinfo=timezone.utc)
        eta_ts_list = []
        for minutes in eta_list:
            if minutes is None:
                eta_ts_list.append(None)
            else:
                eta_time = now_utc + timedelta(minutes=float(minutes))
                eta_ts_list.append(eta_time.isoformat())

        next_eta_ts = eta_ts_list[0] if eta_ts_list else None

        # formatted ETA/ETD strings (HH:MM)
        def fmt_time_iso(iso_ts):
            try:
                t = datetime.fromisoformat(iso_ts)
                return t.strftime('%H:%M')
            except Exception:
                return '--:--'

        eta_str = fmt_time_iso(next_eta_ts) if next_eta_ts else None
        etd_str = now_utc.strftime('%H:%M')

        # determine status: if running but next ETA > 5 min -> delayed
        status = bus.status
        if status == 'running' and next_eta is not None and next_eta > 5:
            status = 'delayed'
        
        # Store next_eta_min for alert checking
        bus._next_eta_min = next_eta
        _check_and_create_alerts(bus)

        # prepare stops list (use provided names when available)
        stops_named = []
        for idx, s in enumerate(route, start=1):
            lat, lon = _entry_latlon(s)
            stops_named.append({
                'name': _entry_name(s, idx),
                'lat': lat,
                'lon': lon,
            })

        # apply stop query filter: match against generated stop names
        if stop_query:
            found = False
            for s in stops_named:
                if stop_query in s['name'].lower():
                    found = True
                    break
            if not found:
                continue

        out.append({
            'id': bus.id,
            'name': bus.name,
            'lat': bus.lat,
            'lon': bus.lon,
            'route': [[_entry_latlon(r)[0], _entry_latlon(r)[1]] for r in route],
            'stops': stops_named,
            'next_stop_index': bus.next_stop_index % len(route) if route else 0,
            'status': status,
            'speed_kmh': bus.speed_kmh,
            'eta_per_stop_min': eta_list,
            'eta_per_stop_iso': eta_ts_list,
            'next_eta_min': next_eta,
            'next_eta_iso': next_eta_ts,
            'next_eta_ts': int(datetime.fromisoformat(next_eta_ts).timestamp()) if next_eta_ts else None,
            'eta': eta_str,
            'etd': etd_str,
        })

    return Response(out)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def bus_history(request, bus_id):
    """Return recent stored positions for a bus (most recent first)."""
    try:
        qs = BusPosition.objects.filter(bus_id=bus_id).order_by('-ts')[:500]
    except Exception:
        return Response([])

    data = []
    for p in reversed(list(qs)):
        data.append({'lat': p.lat, 'lon': p.lon, 'ts': p.ts.isoformat()})
    return Response(data)


@csrf_exempt
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def api_logout(request):
    """Logout by deleting the token presented in Authorization header."""
    try:
        # request.auth is the Token instance when using TokenAuthentication
        if hasattr(request, 'auth') and request.auth:
            try:
                request.auth.delete()
            except Exception:
                pass
        return Response({'detail': 'logged out'})
    except Exception:
        return Response({'detail': 'error logging out'}, status=500)


@csrf_exempt
@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def api_signup(request):
    """
    Register a new user.
    Expected JSON: {username, email, password}
    Returns: {token, user_id, username, email}
    """
    try:
        data = request.data or {}
        username = (data.get('username') or '').strip()
        email = (data.get('email') or '').strip()
        password = data.get('password') or ''
        
        # Validation
        if not username or len(username) < 3:
            return Response({'error': 'Username must be at least 3 characters'}, status=400)
        if not email or '@' not in email:
            return Response({'error': 'Invalid email'}, status=400)
        if not password or len(password) < 6:
            return Response({'error': 'Password must be at least 6 characters'}, status=400)
        
        User = get_user_model()
        
        # Check if username/email already exists
        if User.objects.filter(username=username).exists():
            return Response({'error': 'Username already taken'}, status=400)
        if User.objects.filter(email=email).exists():
            return Response({'error': 'Email already registered'}, status=400)
        
        # Create user
        user = User.objects.create_user(username=username, email=email, password=password)
        
        # Create token
        token, created = Token.objects.get_or_create(user=user)
        
        return Response({
            'token': token.key,
            'user_id': user.id,
            'username': user.username,
            'email': user.email,
        }, status=201)
    except Exception as e:
        return Response({'error': str(e)}, status=500)


@csrf_exempt
@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def api_login(request):
    """
    Login endpoint that returns auth token.
    Expected JSON: {username, password}
    Returns: {token, user_id, username, email}
    """
    try:
        from django.contrib.auth import authenticate
        data = request.data or {}
        username = (data.get('username') or '').strip()
        password = data.get('password') or ''
        
        if not username or not password:
            return Response({'error': 'Username and password required'}, status=400)
        
        user = authenticate(username=username, password=password)
        if not user:
            return Response({'error': 'Invalid credentials'}, status=401)
        
        token, created = Token.objects.get_or_create(user=user)
        
        return Response({
            'token': token.key,
            'user_id': user.id,
            'username': user.username,
            'email': user.email,
        }, status=200)
    except Exception as e:
        return Response({'error': str(e)}, status=500)


def _check_and_create_alerts(bus):
    """Check bus status and create alerts if needed (delay, off-route)."""
    try:
        # Check for delay: if ETA to next stop > 5 minutes, mark as delayed
        if bus.status == 'running' and hasattr(bus, '_next_eta_min'):
            eta = bus._next_eta_min
            if eta and eta > 5.0:
                # Check if we already have an unresolved delay alert
                existing = BusAlert.objects.filter(bus=bus, alert_type='delay', resolved=False).first()
                if not existing:
                    desc = f'Bus is {round(eta, 1)} minutes late to next stop'
                    BusAlert.objects.create(bus=bus, alert_type='delay', description=desc)
    except Exception as e:
        pass  # don't let alert creation break the main simulation


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def bus_alerts(request):
    """Return active (unresolved) alerts for all buses."""
    try:
        alerts = BusAlert.objects.filter(resolved=False).select_related('bus').order_by('-created_at')[:50]
        data = []
        for alert in alerts:
            data.append({
                'id': alert.id,
                'bus_id': alert.bus.id,
                'bus_name': alert.bus.name,
                'alert_type': alert.alert_type,
                'description': alert.description,
                'created_at': alert.created_at.isoformat(),
            })
        return Response(data)
    except Exception as e:
        return Response({'error': str(e)}, status=500)


def bus_updates_stream(request):
    """Server-Sent Events endpoint for real-time bus updates."""
    # Authentication via token in query string
    token_str = request.GET.get('token')
    if not token_str:
        return HttpResponse('Unauthorized', status=401)
    
    try:
        token = Token.objects.select_related('user').get(key=token_str)
        user = token.user
    except Token.DoesNotExist:
        return HttpResponse('Unauthorized', status=401)
    
    def event_generator():
        while True:
            try:
                data = get_and_advance_buses()
                yield f"data: {json.dumps({'type': 'buses_update', 'data': data})}\n\n"
                time.sleep(2)
            except Exception as e:
                yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
                break
    
    response = StreamingHttpResponse(event_generator(), content_type='text/event-stream')
    response['Cache-Control'] = 'no-cache'
    response['Access-Control-Allow-Origin'] = '*'  # Adjust as needed
    return response


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def bus_detail(request, bus_id):
    """Get a specific bus by ID."""
    try:
        bus = Bus.objects.get(id=bus_id)
        # Compute ETA same way as buses_list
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
        now_utc = datetime.utcnow().replace(tzinfo=timezone.utc)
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
        
        return Response({
            'id': bus.id,
            'name': bus.name,
            'lat': bus.lat,
            'lon': bus.lon,
            'route': [[_entry_latlon(r)[0], _entry_latlon(r)[1]] for r in route],
            'stops': stops_named,
            'next_stop_index': bus.next_stop_index % len(route) if route else 0,
            'status': bus.status,
            'speed_kmh': bus.speed_kmh,
            'next_eta_min': next_eta,
            'next_eta_iso': next_eta_ts,
        })
    except Bus.DoesNotExist:
        return Response({'error': 'Bus not found'}, status=404)
    except Exception as e:
        return Response({'error': str(e)}, status=500)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def bus_create(request):
    """Create a new bus. Expected JSON: {name, lat, lon, route, speed_kmh}"""
    try:
        data = request.data or {}
        name = (data.get('name') or '').strip()
        lat = data.get('lat')
        lon = data.get('lon')
        # route can be a list of [lat, lon] pairs or dicts with 'lat','lon','name'
        route = data.get('route') or [[lat, lon]]
        # normalize simple lists to dicts? we keep whatever user sends, helpers will cope.
        speed_kmh = data.get('speed_kmh') or 20.0
        
        if not name:
            return Response({'error': 'Bus name is required'}, status=400)
        if lat is None or lon is None:
            return Response({'error': 'Latitude and longitude are required'}, status=400)
        
        bus = Bus.objects.create(
            name=name,
            lat=float(lat),
            lon=float(lon),
            route=route,
            speed_kmh=float(speed_kmh),
            status='running',
            next_stop_index=0
        )
        
        return Response({
            'id': bus.id,
            'name': bus.name,
            'lat': bus.lat,
            'lon': bus.lon,
            'route': bus.route,
            'speed_kmh': bus.speed_kmh,
            'status': bus.status,
        }, status=201)
    except Exception as e:
        return Response({'error': str(e)}, status=500)


@api_view(['PUT'])
@permission_classes([IsAuthenticated])
def bus_update(request, bus_id):
    """Update a bus. Can update: name, lat, lon, route, speed_kmh, status."""
    try:
        bus = Bus.objects.get(id=bus_id)
        data = request.data or {}
        
        if 'name' in data:
            bus.name = (data.get('name') or '').strip() or bus.name
        if 'lat' in data:
            bus.lat = float(data.get('lat'))
        if 'lon' in data:
            bus.lon = float(data.get('lon'))
        if 'route' in data:
            bus.route = data.get('route') or bus.route
        if 'speed_kmh' in data:
            bus.speed_kmh = float(data.get('speed_kmh'))
        if 'status' in data:
            bus.status = (data.get('status') or '').strip() or bus.status
        if 'next_stop_index' in data:
            bus.next_stop_index = int(data.get('next_stop_index'))
        
        bus.save()
        
        return Response({
            'id': bus.id,
            'name': bus.name,
            'lat': bus.lat,
            'lon': bus.lon,
            'route': bus.route,
            'speed_kmh': bus.speed_kmh,
            'status': bus.status,
            'next_stop_index': bus.next_stop_index,
        })
    except Bus.DoesNotExist:
        return Response({'error': 'Bus not found'}, status=404)
    except Exception as e:
        return Response({'error': str(e)}, status=500)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def bus_delete(request, bus_id):
    """Delete a bus by ID."""
    try:
        bus = Bus.objects.get(id=bus_id)
        bus_name = bus.name
        bus.delete()
        return Response({'detail': f'Bus {bus_name} deleted successfully'})
    except Bus.DoesNotExist:
        return Response({'error': 'Bus not found'}, status=404)
    except Exception as e:
        return Response({'error': str(e)}, status=500)

# ==================== REPORTING & ANALYTICS ENDPOINTS ====================

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def report_bus_performance(request, bus_id):
    """
    Get performance statistics for a specific bus.
    Optional query params: days (default 7)
    Returns: {bus_name, total_distance_km, total_alerts, active_position_count,
              delay_alerts, breakdown_alerts, off_route_alerts, avg_delay_minutes, on_time_percentage}
    """
    try:
        days = int(request.query_params.get('days', 7))
        stats = get_bus_performance_stats(bus_id, days=days)
        
        if stats is None:
            return Response({'error': 'Bus not found'}, status=404)
        if 'error' in stats:
            return Response(stats, status=400)
        
        return Response(stats)
    except Exception as e:
        return Response({'error': str(e)}, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def report_daily_summary(request):
    """
    Get summary statistics across all buses.
    Optional query params: days (default 7)
    Returns: {total_buses, total_distance_km, total_alerts, buses_with_alerts,
              on_time_percentage, alert_breakdown}
    """
    try:
        days = int(request.query_params.get('days', 7))
        stats = get_daily_summary(days=days)
        
        if 'error' in stats:
            return Response(stats, status=400)
        
        return Response(stats)
    except Exception as e:
        return Response({'error': str(e)}, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def export_positions(request):
    """
    Export bus positions to CSV.
    Optional query params: bus_id, days (default 30)
    """
    try:
        bus_id = request.query_params.get('bus_id')
        days = int(request.query_params.get('days', 30))
        
        if bus_id:
            try:
                bus_id = int(bus_id)
                Bus.objects.get(id=bus_id)
            except (Bus.DoesNotExist, ValueError):
                return Response({'error': 'Bus not found'}, status=404)
        
        csv_content = export_positions_csv(bus_id=bus_id, days=days)
        
        response = HttpResponse(csv_content, content_type='text/csv')
        filename = f"positions_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response
    except Exception as e:
        return Response({'error': str(e)}, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def export_alerts(request):
    """
    Export bus alerts to CSV.
    Optional query params: bus_id, days (default 30)
    """
    try:
        bus_id = request.query_params.get('bus_id')
        days = int(request.query_params.get('days', 30))
        
        if bus_id:
            try:
                bus_id = int(bus_id)
                Bus.objects.get(id=bus_id)
            except (Bus.DoesNotExist, ValueError):
                return Response({'error': 'Bus not found'}, status=404)
        
        csv_content = export_alerts_csv(bus_id=bus_id, days=days)
        
        response = HttpResponse(csv_content, content_type='text/csv')
        filename = f"alerts_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response
    except Exception as e:
        return Response({'error': str(e)}, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def export_pdf_report(request):
    """
    Generate a report in JSON format.
    Optional query params: bus_id (specific bus), days (default 7)
    If no bus_id provided, generates fleet summary report.
    """
    try:
        bus_id = request.query_params.get('bus_id')
        days = int(request.query_params.get('days', 7))
        
        if bus_id:
            try:
                bus_id = int(bus_id)
                Bus.objects.get(id=bus_id)
            except (Bus.DoesNotExist, ValueError):
                return Response({'error': 'Bus not found'}, status=404)
        
        report_json = generate_pdf_report(bus_id=bus_id, days=days)
        
        if report_json is None:
            return Response({'error': 'Failed to generate report'}, status=500)
        
        report_data = json.loads(report_json)
        return Response(report_data)
    except Exception as e:
        return Response({'error': str(e)}, status=500)


# ============================================================================
# NOTIFICATION ENDPOINTS
# ============================================================================

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def list_notifications(request):
    """
    List user's notifications.
    Optional query params: 
    - unread_only (false): Only unread notifications
    - limit (50): Max number of notifications to return
    """
    try:
        unread_only = request.query_params.get('unread_only', 'false').lower() == 'true'
        limit = int(request.query_params.get('limit', 50))
        
        notifications = get_user_notifications(request.user, unread_only=unread_only, limit=limit)
        
        data = [{
            'id': n.id,
            'type': n.notification_type,
            'title': n.title,
            'message': n.message,
            'bus_id': n.bus_id,
            'bus_name': n.bus_name,
            'is_read': n.is_read,
            'created_at': n.created_at.isoformat(),
            'read_at': n.read_at.isoformat() if n.read_at else None,
        } for n in notifications]
        
        return Response({
            'count': len(data),
            'notifications': data
        })
    except Exception as e:
        return Response({'error': str(e)}, status=500)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def notification_count(request):
    """Get count of unread notifications"""
    try:
        unread_count = Notification.objects.filter(user=request.user, is_read=False).count()
        total_count = Notification.objects.filter(user=request.user).count()
        
        return Response({
            'unread_count': unread_count,
            'total_count': total_count
        })
    except Exception as e:
        return Response({'error': str(e)}, status=500)


@api_view(['PUT'])
@permission_classes([IsAuthenticated])
def mark_notification_read(request, notification_id):
    """Mark a notification as read"""
    try:
        success = mark_notification_as_read(notification_id, request.user)
        if success:
            return Response({'status': 'marked as read'})
        else:
            return Response({'error': 'Notification not found'}, status=404)
    except Exception as e:
        return Response({'error': str(e)}, status=500)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def delete_notification_view(request, notification_id):
    """Delete a notification"""
    try:
        success = delete_notification(notification_id, request.user)
        if success:
            return Response({'status': 'deleted'})
        else:
            return Response({'error': 'Notification not found'}, status=404)
    except Exception as e:
        return Response({'error': str(e)}, status=500)


@api_view(['PUT'])
@permission_classes([IsAuthenticated])
def mark_all_notifications_read(request):
    """Mark all notifications as read for the user"""
    try:
        mark_all_as_read(request.user)
        return Response({'status': 'all marked as read'})
    except Exception as e:
        return Response({'error': str(e)}, status=500)


@api_view(['GET', 'PUT'])
@permission_classes([IsAuthenticated])
def notification_preferences(request):
    """
    GET: Get notification preferences for current user
    PUT: Update notification preferences
    """
    try:
        preference = get_or_create_preference(request.user)
        
        if request.method == 'GET':
            return Response({
                'email_notifications': preference.email_notifications,
                'in_app_notifications': preference.in_app_notifications,
                'alert_level': preference.alert_level,
            })
        
        elif request.method == 'PUT':
            data = request.data
            
            if 'email_notifications' in data:
                preference.email_notifications = data['email_notifications']
            if 'in_app_notifications' in data:
                preference.in_app_notifications = data['in_app_notifications']
            if 'alert_level' in data:
                alert_level = data['alert_level']
                if alert_level in ['all', 'critical_only', 'delay_only', 'none']:
                    preference.alert_level = alert_level
                else:
                    return Response({'error': 'Invalid alert_level'}, status=400)
            
            preference.save()
            
            return Response({
                'status': 'preferences updated',
                'email_notifications': preference.email_notifications,
                'in_app_notifications': preference.in_app_notifications,
                'alert_level': preference.alert_level,
            })
    except Exception as e:
        return Response({'error': str(e)}, status=500)