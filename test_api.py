import pytest
from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework.authtoken.models import Token
from tracker.models import Bus, BusPosition, BusAlert


User = get_user_model()


@pytest.mark.django_db
class TestAuthentication:
    """Test authentication endpoints"""
    
    def setup_method(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username='testuser', email='test@example.com', password='testpass123')
        self.token = Token.objects.create(user=self.user)
    
    def test_signup_success(self):
        """Test successful user signup"""
        response = self.client.post('/api/signup/', {
            'username': 'newuser',
            'email': 'new@example.com',
            'password': 'newpass123'
        }, format='json')
        assert response.status_code == 201
        assert 'token' in response.data
        assert response.data['username'] == 'newuser'
        assert response.data['email'] == 'new@example.com'
    
    def test_signup_duplicate_username(self):
        """Test signup with duplicate username"""
        response = self.client.post('/api/signup/', {
            'username': 'testuser',
            'email': 'other@example.com',
            'password': 'pass123'
        }, format='json')
        assert response.status_code == 400
        assert 'already taken' in response.data['error']
    
    def test_signup_duplicate_email(self):
        """Test signup with duplicate email"""
        response = self.client.post('/api/signup/', {
            'username': 'otheruser',
            'email': 'test@example.com',
            'password': 'pass123'
        }, format='json')
        assert response.status_code == 400
        assert 'already registered' in response.data['error']
    
    def test_signup_invalid_password(self):
        """Test signup with short password"""
        response = self.client.post('/api/signup/', {
            'username': 'user123',
            'email': 'user@example.com',
            'password': 'abc'
        }, format='json')
        assert response.status_code == 400
        assert 'at least 6' in response.data['error']
    
    def test_token_auth_success(self):
        """Test login with valid credentials"""
        response = self.client.post('/api/token-auth/', {
            'username': 'testuser',
            'password': 'testpass123'
        }, format='json')
        assert response.status_code == 200
        assert 'token' in response.data
    
    def test_token_auth_invalid(self):
        """Test login with invalid credentials"""
        response = self.client.post('/api/token-auth/', {
            'username': 'testuser',
            'password': 'wrongpassword'
        }, format='json')
        assert response.status_code == 400

    def test_custom_login_success(self):
        """Test custom login endpoint existing user"""
        response = self.client.post('/api/login/', {
            'username': 'testuser',
            'password': 'testpass123'
        }, format='json')
        assert response.status_code == 200
        assert 'token' in response.data

    def test_custom_login_invalid(self):
        """Test custom login with invalid credentials"""
        response = self.client.post('/api/login/', {
            'username': 'testuser',
            'password': 'wrongpassword'
        }, format='json')
        assert response.status_code == 401
    
    def test_logout_success(self):
        """Test logout deletes token"""
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        response = self.client.post('/api/logout/')
        assert response.status_code == 200
        # Token should be deleted
        assert not Token.objects.filter(user=self.user).exists()


@pytest.mark.django_db
class TestBusAPIs:
    """Test bus CRUD endpoints"""
    
    def setup_method(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username='testuser', email='test@example.com', password='testpass123')
        self.token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        
        # Create a test bus
        self.bus = Bus.objects.create(
            name='Test Bus 1',
            lat=51.505,
            lon=-0.09,
            route=[[51.505, -0.09], [51.51, -0.1]],
            speed_kmh=20.0
        )
    
    def test_buses_list_authenticated(self):
        """Test buses list requires authentication"""
        self.client.credentials()  # Remove credentials
        response = self.client.get('/api/buses/')
        assert response.status_code == 401  # Unauthorized (no token provided)
    
    def test_buses_list_success(self):
        """Test get list of buses"""
        response = self.client.get('/api/buses/')
        assert response.status_code == 200
        assert isinstance(response.data, list)

    def test_named_stop_route(self):
        """Route entries may include names and be searchable"""
        # create a bus with named stops
        route = [
            {'name': 'Foo', 'lat': 1.0, 'lon': 1.0},
            {'name': 'Bar', 'lat': 2.0, 'lon': 2.0}
        ]
        bus = Bus.objects.create(
            name='NamedBus', lat=1.0, lon=1.0, route=route, speed_kmh=10.0
        )
        resp = self.client.get('/api/buses/')
        assert resp.status_code == 200
        found = False
        for b in resp.data:
            if b['name'] == 'NamedBus':
                found = True
                # verify stops field contains the names we provided
                assert b['stops'][0]['name'] == 'Foo'
                assert b['stops'][1]['name'] == 'Bar'
        assert found

        # searching by area name should return the bus
        resp2 = self.client.get('/api/buses/?stop=Bar')
        assert resp2.status_code == 200
        assert any(b['name'] == 'NamedBus' for b in resp2.data)
    
    def test_bus_detail_success(self):
        """Test get specific bus"""
        response = self.client.get(f'/api/buses/{self.bus.id}/')
        assert response.status_code == 200
        assert response.data['id'] == self.bus.id
        assert response.data['name'] == 'Test Bus 1'
        assert response.data['lat'] == 51.505
    
    def test_bus_detail_not_found(self):
        """Test get non-existent bus"""
        response = self.client.get('/api/buses/9999/')
        assert response.status_code == 404
    
    def test_bus_create_success(self):
        """Test create new bus"""
        response = self.client.post('/api/buses/create/', {
            'name': 'New Bus',
            'lat': 51.520,
            'lon': -0.100,
            'route': [[51.520, -0.100], [51.515, -0.105]],
            'speed_kmh': 25.0
        }, format='json')
        assert response.status_code == 201
        assert response.data['name'] == 'New Bus'
        assert Bus.objects.filter(name='New Bus').exists()
    
    def test_bus_create_missing_name(self):
        """Test create bus without name"""
        response = self.client.post('/api/buses/create/', {
            'lat': 51.520,
            'lon': -0.100
        }, format='json')
        assert response.status_code == 400
        assert 'name is required' in response.data['error']
    
    def test_bus_create_missing_coordinates(self):
        """Test create bus without coordinates"""
        response = self.client.post('/api/buses/create/', {
            'name': 'Bus Without Coords'
        }, format='json')
        assert response.status_code == 400
        assert 'Latitude and longitude' in response.data['error']
    
    def test_bus_update_success(self):
        """Test update bus"""
        response = self.client.put(f'/api/buses/{self.bus.id}/update/', {
            'name': 'Updated Bus',
            'speed_kmh': 30.0,
            'status': 'stopped'
        }, format='json')
        assert response.status_code == 200
        assert response.data['name'] == 'Updated Bus'
        assert response.data['speed_kmh'] == 30.0
        
        # Verify in database
        self.bus.refresh_from_db()
        assert self.bus.name == 'Updated Bus'
        assert self.bus.speed_kmh == 30.0
    
    def test_bus_update_not_found(self):
        """Test update non-existent bus"""
        response = self.client.put('/api/buses/9999/update/', {'name': 'Updated'}, format='json')
        assert response.status_code == 404
    
    def test_bus_delete_success(self):
        """Test delete bus"""
        bus_id = self.bus.id
        response = self.client.delete(f'/api/buses/{bus_id}/delete/')
        assert response.status_code == 200
        assert not Bus.objects.filter(id=bus_id).exists()
    
    def test_bus_delete_not_found(self):
        """Test delete non-existent bus"""
        response = self.client.delete('/api/buses/9999/delete/')
        assert response.status_code == 404


@pytest.mark.django_db
class TestAlertsAPI:
    """Test alerts endpoints"""
    
    def setup_method(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username='testuser', email='test@example.com', password='testpass123')
        self.token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        
        self.bus = Bus.objects.create(
            name='Test Bus',
            lat=51.505,
            lon=-0.09,
            route=[[51.505, -0.09], [51.51, -0.1]],
        )
    
    def test_alerts_list_empty(self):
        """Test alerts endpoint with no alerts"""
        response = self.client.get('/api/alerts/')
        assert response.status_code == 200
        assert response.data == []
    
    def test_alerts_list_with_alerts(self):
        """Test alerts endpoint with active alerts"""
        alert = BusAlert.objects.create(
            bus=self.bus,
            alert_type='delay',
            description='Bus is 5 minutes late',
            resolved=False
        )
        response = self.client.get('/api/alerts/')
        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]['bus_name'] == 'Test Bus'
        assert response.data[0]['alert_type'] == 'delay'
    
    def test_alerts_exclude_resolved(self):
        """Test alerts endpoint excludes resolved alerts"""
        # Create unresolved alert
        alert1 = BusAlert.objects.create(
            bus=self.bus,
            alert_type='delay',
            description='Active delay',
            resolved=False
        )
        # Create resolved alert
        alert2 = BusAlert.objects.create(
            bus=self.bus,
            alert_type='delay',
            description='Resolved delay',
            resolved=True
        )
        response = self.client.get('/api/alerts/')
        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]['id'] == alert1.id


@pytest.mark.django_db
class TestHistoryAPI:
    """Test position history endpoints"""
    
    def setup_method(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username='testuser', email='test@example.com', password='testpass123')
        self.token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        
        self.bus = Bus.objects.create(
            name='History Test Bus',
            lat=51.505,
            lon=-0.09,
            route=[[51.505, -0.09], [51.51, -0.1]],
        )
    
    def test_history_empty(self):
        """Test history for bus with no positions"""
        response = self.client.get(f'/api/history/{self.bus.id}/')
        assert response.status_code == 200
        assert response.data == []
    
    def test_history_with_positions(self):
        """Test history with stored positions"""
        BusPosition.objects.create(bus=self.bus, lat=51.505, lon=-0.09)
        BusPosition.objects.create(bus=self.bus, lat=51.506, lon=-0.091)
        
        response = self.client.get(f'/api/history/{self.bus.id}/')
        assert response.status_code == 200
        assert len(response.data) == 2
        assert response.data[0]['lat'] == 51.505
        assert response.data[1]['lat'] == 51.506
    
    def test_history_protected(self):
        """Test history requires authentication"""
        self.client.credentials()  # Remove credentials
        response = self.client.get(f'/api/history/{self.bus.id}/')
        assert response.status_code == 401  # Unauthorized (no token provided)


@pytest.mark.django_db
class TestRealTimeAPI(TestCase):
    """Test real-time API endpoints"""
    
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username='testuser', email='test@example.com', password='testpass123')
        self.token = Token.objects.create(user=self.user)
    
    def test_bus_stream_authenticated(self):
        """Test SSE endpoint with valid token"""
        response = self.client.get(f'/api/buses/stream/?token={self.token.key}')
        assert response.status_code == 200
        assert response['Content-Type'] == 'text/event-stream'
        assert response['Cache-Control'] == 'no-cache'
    
    def test_bus_stream_unauthenticated(self):
        """Test SSE endpoint without token"""
        response = self.client.get('/api/buses/stream/')
        assert response.status_code == 401
    
    def test_bus_stream_invalid_token(self):
        """Test SSE endpoint with invalid token"""
        response = self.client.get('/api/buses/stream/?token=invalid')
        assert response.status_code == 401
