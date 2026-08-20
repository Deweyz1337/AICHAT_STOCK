from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.conf import settings
from rest_framework import serializers

from .translations import custom_gettext_lazy as _

User = get_user_model()


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, validators=[validate_password])
    password_confirm = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = ['email', 'username', 'password', 'password_confirm']

    def validate(self, attrs):
        if attrs['password'] != attrs['password_confirm']:
            raise serializers.ValidationError({'password_confirm': _('Mật khẩu xác nhận không khớp.')})
            
        # Check unique email
        if User.objects.filter(email__iexact=attrs.get('email')).exists():
            raise serializers.ValidationError({'email': _('Email này đã được sử dụng.')})
            
        # Check unique username
        if User.objects.filter(username__iexact=attrs.get('username')).exists():
            raise serializers.ValidationError({'username': _('Tên đăng nhập này đã tồn tại.')})
            
        return attrs

    def create(self, validated_data):
        validated_data.pop('password_confirm')
        return User.objects.create_user(**validated_data)


class LoginSerializer(serializers.Serializer):
    login = serializers.CharField(help_text=_('Email or username'))
    password = serializers.CharField(write_only=True)
    remember_me = serializers.BooleanField(default=False, required=False)


class UserSerializer(serializers.ModelSerializer):
    avatar_url = serializers.SerializerMethodField()
    admin_url = serializers.SerializerMethodField()
    ai_model_access = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'id', 'email', 'username', 'first_name', 'last_name',
            'phone_number', 'avatar_url', 'admin_url',
            'preferred_language', 'preferred_currency',
            'email_verified_at',
            'is_2fa_enabled', 'is_sms_enabled',
            'is_staff', 'is_superuser',
            'ai_model_access',
            'date_joined',
        ]
        read_only_fields = [
            'id', 'email', 'date_joined', 'avatar_url', 'admin_url',
            'email_verified_at', 'is_staff', 'is_superuser', 'ai_model_access',
        ]

    def get_avatar_url(self, obj):
        if obj.avatar:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.avatar.url)
            return obj.avatar.url
        return None

    def get_admin_url(self, obj):
        if not obj.is_staff:
            return None
        return f'/{settings.ADMIN_PATH}'

    def get_ai_model_access(self, obj):
        try:
            from aiagents.entitlements import serialize_access_for_user

            return serialize_access_for_user(obj)
        except Exception:
            return {
                "tier": "low",
                "profile_key": "low",
                "profile_name": "Low tier",
                "can_use_premium": False,
                "entitlement_expires_at": None,
                "available_profiles": [{"key": "low", "name": "Low tier", "tier": "low"}],
            }


class ProfileUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            'first_name', 'last_name', 'phone_number',
            'preferred_language', 'preferred_currency',
            'is_2fa_enabled', 'is_sms_enabled',
        ]
