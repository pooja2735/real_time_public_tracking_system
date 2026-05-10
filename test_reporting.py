"""
Test cases for the reporting and analytics features.
Run with: python manage.py test tracker.test_reporting
"""

from django.test import TestCase, Client
from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
from datetime import datetime, timezone, timedelta
from .models import Bus, BusPosition, BusAlert
import json


class ReportingEndpointsTestCase(TestCase):
    """Test the reporting API endpoints."""

    def setUp(self):
        """Set up test data."""
        User = get_user_model()
        
        # Create test user and token
        self.user = User.objects.create_user(
            username='testuser',
            email='test@example.com',
            password='testpass123'
        )
        self.token = Token.objects.create(user=self.user)
        self.client = Client()
        self.client.defaults['HTTP_AUTHORIZATION'] = f'Token {self.token.key}'
        
        # Create test buses
        self.bus1 = Bus.objects.create(
            name='Bus #1',
            lat=51.505,
            lon=-0.09,
            route=[[51.505, -0.09], [51.51, -0.1]],
            speed_kmh=20.0,
            status='running'
        )
        
        self.bus2 = Bus.objects.create(
            name='Bus #2',
            lat=51.5,
            lon=-0.095,
            route=[[51.5, -0.095], [51.495, -0.09]],
            speed_kmh=25.0,
            status='running'
        )
        
        # Add position history (simulate last 7 days)
        now = datetime.now(timezone.utc)
        for day in range(7):
            for hour in range(0, 24, 4):  # Every 4 hours
                ts = now - timedelta(days=day, hours=hour)
                
                # Bus 1 positions
                BusPosition.objects.create(
                    bus=self.bus1,
                    lat=51.505 + (day * 0.001),
                    lon=-0.09 + (hour * 0.001),
                    ts=ts
                )
                
                # Bus 2 positions
                BusPosition.objects.create(
                    bus=self.bus2,
                    lat=51.5 + (day * 0.0005),
                    lon=-0.095 - (hour * 0.0005),
                    ts=ts
                )
        
        # Add alerts
        for day in range(7):
            ts = now - timedelta(days=day)
            
            # Bus 1 alerts
            BusAlert.objects.create(
                bus=self.bus1,
                alert_type='delay',
                description='Bus is 5.5 minutes late to next stop',
                created_at=ts,
                resolved=True,
                resolved_at=ts + timedelta(minutes=10)
            )
            
            if day % 2 == 0:
                BusAlert.objects.create(
                    bus=self.bus1,
                    alert_type='breakdown',
                    description='Engine overheating',
                    created_at=ts + timedelta(hours=6),
                    resolved=False,
                    resolved_at=None
                )
            
            # Bus 2 alerts
            if day % 3 == 0:
                BusAlert.objects.create(
                    bus=self.bus2,
                    alert_type='off_route',
                    description='Bus deviated from planned route',
                    created_at=ts + timedelta(hours=12),
                    resolved=True,
                    resolved_at=ts + timedelta(hours=13)
                )

    def test_bus_performance_endpoint(self):
        """Test the bus performance statistics endpoint."""
        response = self.client.get('/api/reports/bus-performance/1/?days=7')
        
        self.assertEqual(response.status_code, 200)
        data = response.json()
        
        # Verify response structure
        self.assertIn('bus_id', data)
        self.assertIn('bus_name', data)
        self.assertIn('total_distance_km', data)
        self.assertIn('total_alerts', data)
        self.assertIn('on_time_percentage', data)
        
        # Verify values
        self.assertEqual(data['bus_id'], 1)
        self.assertEqual(data['bus_name'], 'Bus #1')
        self.assertGreater(data['total_distance_km'], 0)
        self.assertGreater(data['total_alerts'], 0)

    def test_bus_performance_not_found(self):
        """Test bus performance with non-existent bus ID."""
        response = self.client.get('/api/reports/bus-performance/999/?days=7')
        self.assertEqual(response.status_code, 404)

    def test_daily_summary_endpoint(self):
        """Test the daily summary endpoint."""
        response = self.client.get('/api/reports/daily-summary/?days=7')
        
        self.assertEqual(response.status_code, 200)
        data = response.json()
        
        # Verify response structure
        self.assertIn('total_buses', data)
        self.assertIn('total_distance_km', data)
        self.assertIn('total_alerts', data)
        self.assertIn('alert_breakdown', data)
        self.assertIn('on_time_percentage', data)
        
        # Verify values
        self.assertEqual(data['total_buses'], 2)
        self.assertGreater(data['total_alerts'], 0)
        self.assertIsInstance(data['alert_breakdown'], dict)

    def test_export_positions_all(self):
        """Test exporting all positions as CSV."""
        response = self.client.get('/api/reports/positions/export/?days=7')
        
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/csv', response.get('Content-Type', ''))
        
        # Verify CSV content
        content = response.content.decode('utf-8')
        lines = content.strip().split('\n')
        
        # Should have header + data rows
        self.assertGreater(len(lines), 1)
        self.assertIn('Bus ID', lines[0])
        self.assertIn('Latitude', lines[0])

    def test_export_positions_single_bus(self):
        """Test exporting positions for a specific bus."""
        response = self.client.get('/api/reports/positions/export/?bus_id=1&days=7')
        
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')
        lines = content.strip().split('\n')
        
        # Verify only Bus #1 is in export
        for line in lines[1:]:  # Skip header
            if line.strip():
                self.assertIn('1,Bus #1', line)

    def test_export_alerts_all(self):
        """Test exporting all alerts as CSV."""
        response = self.client.get('/api/reports/alerts/export/?days=7')
        
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/csv', response.get('Content-Type', ''))
        
        content = response.content.decode('utf-8')
        lines = content.strip().split('\n')
        
        self.assertGreater(len(lines), 1)
        self.assertIn('Alert Type', lines[0])

    def test_export_alerts_single_bus(self):
        """Test exporting alerts for a specific bus."""
        response = self.client.get('/api/reports/alerts/export/?bus_id=2&days=7')
        
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')
        
        # Bus 2 should have off_route alerts
        self.assertIn('Off Route', content)

    def test_pdf_export_fleet_report(self):
        """Test generating fleet summary PDF."""
        response = self.client.get('/api/reports/pdf/export/?days=7')
        
        self.assertEqual(response.status_code, 200)
        self.assertIn('application/pdf', response.get('Content-Type', ''))
        
        # Verify PDF header
        self.assertTrue(response.content.startswith(b'%PDF'))

    def test_pdf_export_bus_report(self):
        """Test generating individual bus PDF."""
        response = self.client.get('/api/reports/pdf/export/?bus_id=1&days=7')
        
        self.assertEqual(response.status_code, 200)
        self.assertIn('application/pdf', response.get('Content-Type', ''))
        self.assertTrue(response.content.startswith(b'%PDF'))

    def test_pdf_export_invalid_bus(self):
        """Test PDF export with non-existent bus."""
        response = self.client.get('/api/reports/pdf/export/?bus_id=999&days=7')
        self.assertEqual(response.status_code, 404)

    def test_authentication_required(self):
        """Test that authentication is required for all reporting endpoints."""
        client = Client()  # No token
        
        endpoints = [
            '/api/reports/bus-performance/1/',
            '/api/reports/daily-summary/',
            '/api/reports/positions/export/',
            '/api/reports/alerts/export/',
            '/api/reports/pdf/export/',
        ]
        
        for endpoint in endpoints:
            response = client.get(endpoint)
            self.assertEqual(response.status_code, 401, f"Auth required for {endpoint}")

    def test_query_parameters_validation(self):
        """Test endpoint parameter handling."""
        # Invalid bus_id
        response = self.client.get('/api/reports/positions/export/?bus_id=invalid')
        self.assertEqual(response.status_code, 404)
        
        # Negative days (should work, just historical data)
        response = self.client.get('/api/reports/bus-performance/1/?days=0')
        self.assertEqual(response.status_code, 200)


class ReportingUtilsTestCase(TestCase):
    """Test the reporting utility functions."""

    def test_haversine_distance(self):
        """Test haversine distance calculation."""
        from .reporting import haversine_km
        
        # London to Paris (approximately 340 km)
        london = (51.5074, -0.1278)
        paris = (48.8566, 2.3522)
        
        distance = haversine_km(london, paris)
        
        # Should be close to 340 km (within 10 km margin)
        self.assertGreater(distance, 330)
        self.assertLess(distance, 350)

    def test_calculate_total_distance(self):
        """Test total distance calculation."""
        from .reporting import calculate_total_distance
        
        # Create mock positions
        User = get_user_model()
        user = User.objects.create_user(username='test', password='test')
        token = Token.objects.create(user=user)
        
        bus = Bus.objects.create(
            name='Test Bus',
            lat=51.5,
            lon=-0.1,
            route=[],
            speed_kmh=20
        )
        
        positions = [
            BusPosition.objects.create(
                bus=bus, lat=51.5, lon=-0.1,
                ts=datetime.now(timezone.utc)
            ),
            BusPosition.objects.create(
                bus=bus, lat=51.51, lon=-0.1,
                ts=datetime.now(timezone.utc) + timedelta(minutes=1)
            ),
        ]
        
        distance = calculate_total_distance(positions)
        
        # Should be > 0
        self.assertGreater(distance, 0)

