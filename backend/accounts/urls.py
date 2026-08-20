from django.urls import path
from . import views

urlpatterns = [
    path('register/', views.RegisterView.as_view(), name='auth-register'),
    path('login/', views.LoginView.as_view(), name='auth-login'),
    path('oidc/google/start/', views.OIDCGoogleStartView.as_view(), name='auth-oidc-google-start'),
    path('oidc/google/callback/', views.OIDCGoogleCallbackView.as_view(), name='auth-oidc-google-callback'),
    path('refresh/', views.RefreshView.as_view(), name='auth-refresh'),
    path('logout/', views.LogoutView.as_view(), name='auth-logout'),
    path('me/', views.MeView.as_view(), name='auth-me'),
    path('me/avatar/', views.AvatarUploadView.as_view(), name='auth-avatar'),
    path('otp/send/', views.SendOTPView.as_view(), name='auth-otp-send'),
    path('otp/verify/', views.VerifyOTPView.as_view(), name='auth-otp-verify'),
    path('password/reset/', views.ResetPasswordView.as_view(), name='auth-password-reset'),
]
