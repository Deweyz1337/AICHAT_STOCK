from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status
from companies.models import Company

User = get_user_model()


class AuthenticatedTestCase(TestCase):
    """Base class that handles login for userdata tests."""

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(email='test@example.com', username='testuser', password='StrongPass123!')
        login_res = self.client.post('/api/v1/auth/login/', {'login': 'test@example.com', 'password': 'StrongPass123!'}, format='json')
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_res.data['access']}")
        self.company = Company.objects.create(ticker='VNM', name='Vinamilk', exchange='HOSE')


class WatchlistTests(AuthenticatedTestCase):
    def test_add_watchlist(self):
        res = self.client.post('/api/v1/user/watchlist/', {'ticker': 'VNM'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['ticker'], 'VNM')

    def test_add_duplicate(self):
        self.client.post('/api/v1/user/watchlist/', {'ticker': 'VNM'}, format='json')
        res = self.client.post('/api/v1/user/watchlist/', {'ticker': 'VNM'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_watchlist(self):
        self.client.post('/api/v1/user/watchlist/', {'ticker': 'VNM'}, format='json')
        res = self.client.get('/api/v1/user/watchlist/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)

    def test_delete_watchlist(self):
        self.client.post('/api/v1/user/watchlist/', {'ticker': 'VNM'}, format='json')
        res = self.client.delete('/api/v1/user/watchlist/VNM/')
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)

    def test_no_auth(self):
        client = APIClient()
        res = client.get('/api/v1/user/watchlist/')
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)


class ViewHistoryTests(AuthenticatedTestCase):
    def test_record_history(self):
        res = self.client.post('/api/v1/user/history/', {'ticker': 'VNM'}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['view_count'], 1)

    def test_increment_view_count(self):
        self.client.post('/api/v1/user/history/', {'ticker': 'VNM'}, format='json')
        res = self.client.post('/api/v1/user/history/', {'ticker': 'VNM'}, format='json')
        self.assertEqual(res.data['view_count'], 2)

    def test_list_history(self):
        self.client.post('/api/v1/user/history/', {'ticker': 'VNM'}, format='json')
        res = self.client.get('/api/v1/user/history/')
        self.assertEqual(len(res.data), 1)

    def test_clear_history(self):
        self.client.post('/api/v1/user/history/', {'ticker': 'VNM'}, format='json')
        res = self.client.delete('/api/v1/user/history/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        res = self.client.get('/api/v1/user/history/')
        self.assertEqual(len(res.data), 0)


class SavedFilterTests(AuthenticatedTestCase):
    def test_create_filter(self):
        data = {'name': 'PE thấp', 'filter_params': {'pe_ratio_max': 10}}
        res = self.client.post('/api/v1/user/saved-filters/', data, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

    def test_list_filters(self):
        self.client.post('/api/v1/user/saved-filters/', {'name': 'Test', 'filter_params': {}}, format='json')
        res = self.client.get('/api/v1/user/saved-filters/')
        self.assertEqual(len(res.data), 1)

    def test_update_filter(self):
        create_res = self.client.post('/api/v1/user/saved-filters/', {'name': 'Old', 'filter_params': {}}, format='json')
        pk = create_res.data['id']
        res = self.client.put(f'/api/v1/user/saved-filters/{pk}/', {'name': 'New', 'filter_params': {'exchange': 'HOSE'}}, format='json')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data['name'], 'New')

    def test_delete_filter(self):
        create_res = self.client.post('/api/v1/user/saved-filters/', {'name': 'Del', 'filter_params': {}}, format='json')
        pk = create_res.data['id']
        res = self.client.delete(f'/api/v1/user/saved-filters/{pk}/')
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)

    def test_isolation(self):
        """User A cannot see User B's filters."""
        self.client.post('/api/v1/user/saved-filters/', {'name': 'A filter', 'filter_params': {}}, format='json')

        user_b = User.objects.create_user(email='b@example.com', username='userb', password='StrongPass123!')
        client_b = APIClient()
        login_b = client_b.post('/api/v1/auth/login/', {'login': 'b@example.com', 'password': 'StrongPass123!'}, format='json')
        client_b.credentials(HTTP_AUTHORIZATION=f"Bearer {login_b.data['access']}")

        res = client_b.get('/api/v1/user/saved-filters/')
        self.assertEqual(len(res.data), 0)
