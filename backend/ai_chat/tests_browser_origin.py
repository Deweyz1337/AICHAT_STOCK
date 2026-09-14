"""Exercise the real CSRF middleware with the local corpus profile's origins."""
from django.conf import settings
from django.http import HttpResponse
from django.middleware.csrf import CsrfViewMiddleware, get_token
from django.test import SimpleTestCase, RequestFactory, override_settings

from config.settings_chat_r2_e2e import CSRF_TRUSTED_ORIGINS


@override_settings(CSRF_TRUSTED_ORIGINS=CSRF_TRUSTED_ORIGINS, ALLOWED_HOSTS=['127.0.0.1'])
class BrowserOriginTests(SimpleTestCase):
    def check_origin(self, origin, *, token=True):
        request = RequestFactory().post('/api/v2/ai/chat/turns',
            HTTP_HOST='127.0.0.1:8008', HTTP_ORIGIN=origin)
        if token:
            request.META['HTTP_X_CSRFTOKEN'] = get_token(request)
            request.COOKIES[settings.CSRF_COOKIE_NAME] = request.META['CSRF_COOKIE']
        middleware = CsrfViewMiddleware(lambda req: HttpResponse())
        middleware.process_request(request)
        return middleware.process_view(request, lambda req: HttpResponse(), (), {})

    def test_browser_proxy_origin_is_accepted_with_csrf_token(self):
        for origin in ('http://127.0.0.1:5177', 'http://localhost:5177'):
            self.assertIsNone(self.check_origin(origin))

    def test_unknown_origin_remains_rejected(self):
        self.assertEqual(self.check_origin('http://untrusted.example').status_code, 403)

    def test_trusted_origin_still_requires_csrf_token(self):
        self.assertEqual(self.check_origin('http://127.0.0.1:5177', token=False).status_code, 403)
