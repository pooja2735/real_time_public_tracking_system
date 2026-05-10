"""
Reporting and analytics utilities for bus tracking.
Generates performance metrics and exports data to CSV/JSON.
"""

from datetime import datetime, timedelta, timezone
from io import StringIO
import csv
import math
import json
from django.db.models import Count, Avg, Q, F
from .models import Bus, BusPosition, BusAlert


def haversine_km(a, b):
    """Calculate distance between two (lat, lon) points in kilometers."""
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


def calculate_total_distance(positions):
    """Calculate total distance traveled from position history."""
    if not positions or len(positions) < 2:
        return 0.0
    
    total_distance = 0.0
    for i in range(len(positions) - 1):
        p1 = (positions[i].lat, positions[i].lon)
        p2 = (positions[i + 1].lat, positions[i + 1].lon)
        total_distance += haversine_km(p1, p2)
    
    return round(total_distance, 2)


def get_bus_performance_stats(bus_id, days=7):
    """
    Get performance stats for a bus over the last N days.
    Returns: {
        bus_name, total_distance_km, total_alerts, active_position_count,
        delay_alerts, breakdown_alerts, off_route_alerts,
        avg_delay_minutes, on_time_percentage
    }
    """
    try:
        bus = Bus.objects.get(id=bus_id)
        start_date = datetime.now(timezone.utc) - timedelta(days=days)
        
        # Get positions
        positions = BusPosition.objects.filter(
            bus_id=bus_id,
            ts__gte=start_date
        ).order_by('ts')
        
        position_count = positions.count()
        total_distance = calculate_total_distance(list(positions))
        
        # Get alerts
        alerts = BusAlert.objects.filter(
            bus_id=bus_id,
            created_at__gte=start_date
        )
        total_alerts = alerts.count()
        
        # Alert breakdown
        delay_alerts = alerts.filter(alert_type='delay').count()
        breakdown_alerts = alerts.filter(alert_type='breakdown').count()
        off_route_alerts = alerts.filter(alert_type='off_route').count()
        
        # Calculate average delay
        delay_alert_descs = alerts.filter(alert_type='delay').values_list('description', flat=True)
        delays = []
        for desc in delay_alert_descs:
            try:
                # Extract minutes from description like "Bus is 12.5 minutes late to next stop"
                parts = desc.split()
                for i, part in enumerate(parts):
                    if 'minutes' in part.lower() and i > 0:
                        delays.append(float(parts[i-1]))
                        break
            except:
                pass
        
        avg_delay = round(sum(delays) / len(delays), 1) if delays else 0.0
        on_time_pct = round(100 * (1 - len(delays) / max(alerts.count(), 1)), 1)
        
        return {
            'bus_id': bus.id,
            'bus_name': bus.name,
            'period_days': days,
            'total_distance_km': total_distance,
            'active_positions': position_count,
            'total_alerts': total_alerts,
            'delay_alerts': delay_alerts,
            'breakdown_alerts': breakdown_alerts,
            'off_route_alerts': off_route_alerts,
            'avg_delay_minutes': avg_delay,
            'on_time_percentage': max(on_time_pct, 0),  # Don't go negative
        }
    except Bus.DoesNotExist:
        return None
    except Exception as e:
        return {'error': str(e)}


def get_daily_summary(days=7):
    """
    Get summary stats across all buses for the last N days.
    Returns: {
        period_days, total_buses, total_distance_km, total_alerts,
        buses_with_alerts, on_time_percentage, alert_breakdown
    }
    """
    try:
        start_date = datetime.now(timezone.utc) - timedelta(days=days)
        
        # Buses
        buses = Bus.objects.all()
        total_buses = buses.count()
        
        # All positions
        all_positions = BusPosition.objects.filter(ts__gte=start_date)
        
        # Calculate total distance
        total_km = 0.0
        for bus in buses:
            positions = list(all_positions.filter(bus=bus).order_by('ts'))
            total_km += calculate_total_distance(positions)
        
        # All alerts
        alerts = BusAlert.objects.filter(created_at__gte=start_date)
        total_alerts = alerts.count()
        
        buses_with_alerts = alerts.values('bus').distinct().count()
        
        alert_breakdown = {
            'delay': alerts.filter(alert_type='delay').count(),
            'breakdown': alerts.filter(alert_type='breakdown').count(),
            'off_route': alerts.filter(alert_type='off_route').count(),
            'other': alerts.filter(alert_type='other').count(),
        }
        
        # On-time percentage
        delay_alerts = alerts.filter(alert_type='delay')
        on_time_pct = round(100 * (1 - delay_alerts.count() / max(total_alerts, 1)), 1)
        
        return {
            'period_days': days,
            'total_buses': total_buses,
            'total_distance_km': round(total_km, 2),
            'total_alerts': total_alerts,
            'buses_with_alerts': buses_with_alerts,
            'on_time_percentage': max(on_time_pct, 0),
            'alert_breakdown': alert_breakdown,
        }
    except Exception as e:
        return {'error': str(e)}


def export_positions_csv(bus_id=None, days=30):
    """
    Export bus positions to CSV.
    If bus_id is None, exports all buses.
    """
    try:
        output = StringIO()
        writer = csv.writer(output)
        
        start_date = datetime.now(timezone.utc) - timedelta(days=days)
        
        # Query positions
        query = BusPosition.objects.filter(ts__gte=start_date).select_related('bus').order_by('ts')
        if bus_id:
            query = query.filter(bus_id=bus_id)
        
        # Write header
        writer.writerow(['Bus ID', 'Bus Name', 'Latitude', 'Longitude', 'Timestamp', 'Date'])
        
        # Write data
        for position in query[:10000]:  # Limit to 10k rows
            writer.writerow([
                position.bus.id,
                position.bus.name,
                position.lat,
                position.lon,
                position.ts.isoformat(),
                position.ts.strftime('%Y-%m-%d'),
            ])
        
        return output.getvalue()
    except Exception as e:
        return f"Error exporting CSV: {str(e)}"


def export_alerts_csv(bus_id=None, days=30):
    """
    Export bus alerts to CSV.
    If bus_id is None, exports all buses.
    """
    try:
        output = StringIO()
        writer = csv.writer(output)
        
        start_date = datetime.now(timezone.utc) - timedelta(days=days)
        
        # Query alerts
        query = BusAlert.objects.filter(created_at__gte=start_date).select_related('bus').order_by('-created_at')
        if bus_id:
            query = query.filter(bus_id=bus_id)
        
        # Write header
        writer.writerow(['Bus ID', 'Bus Name', 'Alert Type', 'Description', 'Created At', 'Resolved', 'Resolved At', 'Duration (hours)'])
        
        # Write data
        for alert in query[:10000]:  # Limit to 10k rows
            duration = None
            if alert.resolved and alert.resolved_at:
                delta = alert.resolved_at - alert.created_at
                duration = round(delta.total_seconds() / 3600, 2)
            
            writer.writerow([
                alert.bus.id,
                alert.bus.name,
                alert.get_alert_type_display(),
                alert.description,
                alert.created_at.isoformat(),
                'Yes' if alert.resolved else 'No',
                alert.resolved_at.isoformat() if alert.resolved_at else '',
                duration if duration else '',
            ])
        
        return output.getvalue()
    except Exception as e:
        return f"Error exporting CSV: {str(e)}"


def generate_pdf_report(bus_id=None, days=7):
    """
    Generate a JSON report with performance analytics.
    If bus_id is None, generates summary report for all buses.
    Returns JSON string that can be converted to PDF by frontend.
    """
    try:
        if bus_id:
            stats = get_bus_performance_stats(bus_id, days)
            if stats is None or 'error' in stats:
                return None
            
            report = {
                'type': 'bus_report',
                'bus_id': bus_id,
                'bus_name': stats.get('bus_name'),
                'generated_at': datetime.now(timezone.utc).isoformat(),
                'period_days': days,
                'metrics': stats,
            }
        else:
            stats = get_daily_summary(days)
            if 'error' in stats:
                return None
            
            report = {
                'type': 'fleet_report',
                'generated_at': datetime.now(timezone.utc).isoformat(),
                'period_days': days,
                'metrics': stats,
            }
        
        return json.dumps(report, indent=2, default=str)
    except Exception as e:
        return None
