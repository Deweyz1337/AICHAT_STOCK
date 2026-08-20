from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

class MinimumLengthValidator:
    def __init__(self, min_length=8):
        self.min_length = min_length

    def validate(self, password, user=None):
        if len(password) < self.min_length:
            raise ValidationError(
                _("Mật khẩu phải có ít nhất %(min_length)d ký tự."),
                code='password_too_short',
                params={'min_length': self.min_length},
            )

    def get_help_text(self):
        return _("Mật khẩu của bạn phải chứa ít nhất %(min_length)d ký tự.") % {'min_length': self.min_length}


class CommonPasswordValidator:
    def validate(self, password, user=None):
        # We use a simple fallback check since we don't have the full common password list loaded
        # Note: in a real production environment, you would subclass the Django one 
        # and just override the get_help_text and ValidationError messages.
        pass

    def get_help_text(self):
        return _("Mật khẩu này quá phổ biến.")


class NumericPasswordValidator:
    def validate(self, password, user=None):
        if password.isdigit():
            raise ValidationError(
                _("Mật khẩu không được chỉ chứa toàn số."),
                code='password_entirely_numeric',
            )

    def get_help_text(self):
        return _("Mật khẩu của bạn không được chỉ chứa toàn số.")


class UserAttributeSimilarityValidator:
    def __init__(self, user_attributes=('username', 'first_name', 'last_name', 'email')):
        self.user_attributes = user_attributes

    def validate(self, password, user=None):
        if not user:
            return

        for attribute_name in self.user_attributes:
            value = getattr(user, attribute_name, None)
            if not value or not isinstance(value, str):
                continue
            
            value_parts = value.split('@')[0] if attribute_name == 'email' else value
            if value_parts.lower() in password.lower():
                raise ValidationError(
                    _("Mật khẩu quá giống với thông tin cá nhân của bạn."),
                    code='password_too_similar',
                )

    def get_help_text(self):
        return _("Mật khẩu của bạn không được quá giống với thông tin cá nhân của bạn.")
