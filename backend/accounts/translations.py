from django.utils.translation import get_language

# A simple fallback dictionary to map Vietnamese strings to other languages
# This allows basic i18n without requiring GNU gettext tools to be installed
_TRANSLATIONS = {
    'Mật khẩu xác nhận không khớp.': {
        'en': 'Passwords do not match.',
        'zh-hans': '确认密码不匹配。',
        'zh-hant': '確認密碼不匹配。',
    },
    'Email này đã được sử dụng.': {
        'en': 'This email is already in use.',
        'zh-hans': '此电子邮件已被使用。',
        'zh-hant': '此電子郵件已被使用。',
    },
    'Tên đăng nhập này đã tồn tại.': {
        'en': 'This username already exists.',
        'zh-hans': '此用户名已存在。',
        'zh-hant': '此用戶名已存在。',
    },
    'Email or username': {
        'en': 'Email or username',
        'zh-hans': '邮箱或用户名',
        'zh-hant': '電子郵件或用戶名',
    },
    'Đăng ký thành công.': {
        'en': 'Registration successful.',
        'zh-hans': '注册成功。',
        'zh-hant': '註冊成功。',
    },
    'Email hoặc mật khẩu không chính xác.': {
        'en': 'Invalid email or password.',
        'zh-hans': '无效的电子邮件或密码。',
        'zh-hant': '無效的電子郵件或密碼。',
    },
    'Không tìm thấy token làm mới.': {
        'en': 'Refresh token not found.',
        'zh-hans': '未找到刷新令牌。',
        'zh-hant': '未找到刷新令牌。',
    },
    'Token không hợp lệ hoặc đã hết hạn.': {
        'en': 'Token is invalid or expired.',
        'zh-hans': '令牌无效或已过期。',
        'zh-hant': '令牌無效或已過期。',
    },
    'Đăng xuất thành công.': {
        'en': 'Logged out successfully.',
        'zh-hans': '登出成功。',
        'zh-hant': '登出成功。',
    },
    'Chưa chọn file.': {
        'en': 'No file provided.',
        'zh-hans': '未提供文件。',
        'zh-hant': '未提供文件。',
    },
    'Định dạng file không hợp lệ. Vui lòng dùng JPEG, PNG, WebP, hoặc GIF.': {
        'en': 'Invalid file type. Use JPEG, PNG, WebP, or GIF.',
        'zh-hans': '文件类型无效。请使用JPEG、PNG、WebP或GIF。',
        'zh-hant': '文件類型無效。請使用JPEG、PNG、WebP或GIF。',
    },
    'File quá lớn. Tối đa 5MB.': {
        'en': 'File too large. Maximum 5MB.',
        'zh-hans': '文件过大。最大5MB。',
        'zh-hant': '文件過大。最大5MB。',
    },
    'Đã xóa ảnh đại diện.': {
        'en': 'Avatar removed.',
        'zh-hans': '头像已移除。',
        'zh-hant': '頭像已移除。',
    },
    'Mục đích không hợp lệ.': {
        'en': 'Invalid purpose.',
        'zh-hans': '无效的目的。',
        'zh-hant': '無效的目的。',
    },
    'Yêu cầu đăng nhập.': {
        'en': 'Authentication required.',
        'zh-hans': '需要身份验证。',
        'zh-hant': '需要身份驗證。',
    },
    'Phiên làm việc không hợp lệ.': {
        'en': 'Invalid session.',
        'zh-hans': '无效会话。',
        'zh-hant': '無效會話。',
    },
    'Vui lòng nhập Email hoặc tên đăng nhập.': {
        'en': 'Email or username is required.',
        'zh-hans': '需要电子邮件或用户名。',
        'zh-hant': '需要電子郵件或用戶名。',
    },
    'Không tìm thấy tài khoản với email hoặc tên đăng nhập này.': {
        'en': 'No account found with this email or username.',
        'zh-hans': '未找到使用此电子邮件或用户名的账户。',
        'zh-hant': '未找到使用此電子郵件或用戶名的帳戶。',
    },
    'Không tìm thấy người dùng.': {
        'en': 'User not found.',
        'zh-hans': '未找到用户。',
        'zh-hant': '未找到用戶。',
    },
    'Vui lòng đợi 60 giây trước khi yêu cầu mã OTP mới.': {
        'en': 'Please wait 60 seconds before requesting a new OTP.',
        'zh-hans': '请等待60秒后再次请求新的OTP。',
        'zh-hant': '請等待60秒後再次請求新的OTP。',
    },
    'Gửi email thất bại.': {
        'en': 'Failed to send email.',
        'zh-hans': '发送电子邮件失败。',
        'zh-hant': '發送電子郵件失敗。',
    },
    'Mã OTP đã được gửi thành công.': {
        'en': 'OTP sent successfully.',
        'zh-hans': 'OTP发送成功。',
        'zh-hant': 'OTP發送成功。',
    },
    'Vui lòng cung cấp mã OTP và mục đích.': {
        'en': 'Code and purpose are required.',
        'zh-hans': '需要代码和目的。',
        'zh-hant': '需要代碼和目的。',
    },
    'Phiên làm việc không hợp lệ hoặc đã hết hạn.': {
        'en': 'Invalid or expired session.',
        'zh-hans': '无效或过期的会话。',
        'zh-hant': '無效或過期的會話。',
    },
    'Đã bật xác thực 2 bước (2FA) thành công.': {
        'en': '2FA enabled successfully.',
        'zh-hans': '成功启用双重身份验证（2FA）。',
        'zh-hant': '成功啟用雙重身份驗證（2FA）。',
    },
    'Đã tắt xác thực 2 bước (2FA) thành công.': {
        'en': '2FA disabled successfully.',
        'zh-hans': '成功禁用双重身份验证（2FA）。',
        'zh-hant': '成功禁用雙重身份驗證（2FA）。',
    },
    'Xác minh OTP thành công.': {
        'en': 'OTP verified.',
        'zh-hans': 'OTP已验证。',
        'zh-hant': 'OTP已驗證。',
    },
    'Xác thực email thành công.': {
        'en': 'Email verified successfully.',
        'zh-hans': '电子邮件验证成功。',
        'zh-hant': '電子郵件驗證成功。',
    },
    'Yêu cầu token đặt lại mật khẩu và mật khẩu mới.': {
        'en': 'Reset token and new password required.',
        'zh-hans': '需要重置令牌和新密码。',
        'zh-hant': '需要重置令牌和新密碼。',
    },
    'Mật khẩu phải có ít nhất 8 ký tự.': {
        'en': 'Password must be at least 8 characters.',
        'zh-hans': '密码必须至少包含8个字符。',
        'zh-hant': '密碼必須至少包含8個字符。',
    },
    'Token đặt lại mật khẩu không hợp lệ hoặc đã hết hạn.': {
        'en': 'Invalid or expired reset token.',
        'zh-hans': '无效或过期的重置令牌。',
        'zh-hant': '無效或過期的重置令牌。',
    },
    'Đặt lại mật khẩu thành công.': {
        'en': 'Password reset successfully.',
        'zh-hans': '密码重置成功。',
        'zh-hant': '密碼重置成功。',
    },
    'Không tìm thấy mã OTP. Vui lòng yêu cầu mã mới.': {
        'en': 'No OTP found. Please request a new one.',
        'zh-hans': '未找到OTP。请重新获取。',
        'zh-hant': '未找到OTP。請重新獲取。',
    },
    'Mã OTP đã hết hạn. Vui lòng yêu cầu mã mới.': {
        'en': 'OTP expired. Please request a new one.',
        'zh-hans': 'OTP已过期。请重新获取。',
        'zh-hant': 'OTP已過期。請重新獲取。',
    },
    'Đã nhập sai quá nhiều lần. Vui lòng yêu cầu mã mới.': {
        'en': 'Too many attempts. Please request a new one.',
        'zh-hans': '尝试次数过多。请重新获取。',
        'zh-hant': '嘗試次數過多。請重新獲取。',
    },
    'Mã OTP không đúng. Còn %(remaining)d lần thử.': {
        'en': 'Invalid OTP. %(remaining)d attempts remaining.',
        'zh-hans': 'OTP无效。还剩%(remaining)d次尝试。',
        'zh-hant': 'OTP無效。還剩%(remaining)d次嘗試。',
    },
}

def custom_gettext(text):
    """
    Translates the text using the custom fallback dictionary.
    Returns the Vietnamese text (the key) by default if language is 'vi' or not found.
    """
    lang = get_language()
    if lang == 'vi':
        return text
        
    translations = _TRANSLATIONS.get(text)
    if not translations:
        return text
        
    # Standardize language codes
    if lang == 'zh-hans':
        return translations.get('zh-hans', text)
    elif lang == 'zh-hant':
        return translations.get('zh-hant', text)
    elif lang == 'en':
        return translations.get('en', text)
        
    return text

def custom_gettext_lazy(text):
    """
    Lazy evaluator for custom_gettext.
    Useful for class attributes where language isn't set yet.
    """
    from django.utils.functional import lazy
    return lazy(custom_gettext, str)(text)
