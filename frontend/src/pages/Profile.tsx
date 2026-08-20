import { useState, useRef, useEffect } from 'react';
import { Link, useNavigate } from 'react-router-dom';

import { ChevronRight, Camera, User, Mail, Phone, Calendar, Globe, DollarSign, Shield, Smartphone, KeyRound, Pencil, Check, X, Loader2, CheckCircle, AtSign } from 'lucide-react';
import { useAuthStore } from '../lib/store/authStore';
import { useLanguageStore, getLanguageLocale, t, type Language } from '../lib/store/languageStore';
import { CURRENCIES, useCurrencyStore, type Currency } from '../lib/store/currencyStore';
import { apiClient } from '../lib/api/client';
import { OTPModal } from '../components/auth/OTPModal';

export default function Profile() {
    const navigate = useNavigate();
    const user = useAuthStore(state => state.user);
    const fetchMe = useAuthStore(state => state.fetchMe);
    const isAuthenticated = useAuthStore(state => state.isAuthenticated);
    const language = useLanguageStore(state => state.language);
    const setLanguage = useLanguageStore(state => state.setLanguage);
    const currency = useCurrencyStore(state => state.currency);
    const rates = useCurrencyStore(state => state.rates);
    const setCurrency = useCurrencyStore(state => state.setCurrency);

    const [editing, setEditing] = useState(false);
    const [saving, setSaving] = useState(false);
    const [uploadingAvatar, setUploadingAvatar] = useState(false);
    const [toast, setToast] = useState<string | null>(null);
    const [avatarToast, setAvatarToast] = useState(false);
    const [otpPurpose, setOtpPurpose] = useState<string | null>(null);
    const [form, setForm] = useState({
        first_name: '',
        last_name: '',
        phone_number: '',
    });
    const fileInputRef = useRef<HTMLInputElement>(null);

    const showToast = (msg: string) => {
        setToast(msg);
        setTimeout(() => setToast(null), 2500);
    };

    useEffect(() => {
        if (!isAuthenticated) {
            navigate('/login');
        }
    }, [isAuthenticated, navigate]);

    useEffect(() => {
        if (user) {
            setForm({
                first_name: user.first_name || '',
                last_name: user.last_name || '',
                phone_number: user.phone_number || '',
            });
        }
    }, [user]);

    if (!user) return null;

    const initials = (user.first_name?.[0] || user.username?.[0] || user.email[0]).toUpperCase();
    const fullName = [user.last_name, user.first_name].filter(Boolean).join(' ');
    const displayName = fullName || user.username;
    const joinDate = new Date(user.date_joined).toLocaleDateString(getLanguageLocale(language), {
        year: 'numeric', month: 'long', day: 'numeric',
    });

    const handleSave = async () => {
        setSaving(true);
        try {
            await apiClient.patch('/auth/me/', form);
            await fetchMe();
            setEditing(false);
            showToast(t('profile.saveSuccess', language) || 'Cập nhật thành công!');
        } catch (e) {
            console.error('Failed to update profile:', e);
        } finally {
            setSaving(false);
        }
    };

    const handleAvatarUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        if (!file) return;
        setUploadingAvatar(true);
        try {
            const formData = new FormData();
            formData.append('avatar', file);
            await apiClient.post('/auth/me/avatar/', formData, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });
            await fetchMe();
            setAvatarToast(true);
            setTimeout(() => setAvatarToast(false), 2000);
        } catch (err) {
            console.error('Avatar upload failed:', err);
        } finally {
            setUploadingAvatar(false);
            if (fileInputRef.current) fileInputRef.current.value = '';
        }
    };

    const handleToggle2FA = async () => {
        const purpose = user.is_2fa_enabled ? '2fa_disable' : '2fa_enable';
        try {
            await apiClient.post('/auth/otp/send/', { purpose });
            setOtpPurpose(purpose);
        } catch (e: unknown) {
            const msg = (e as { response?: { data?: { error?: { details?: { detail?: string } } } } })?.response?.data?.error?.details?.detail || 'Failed to send OTP';
            console.error(msg);
        }
    };

    const handleOTPSuccess = async () => {
        setOtpPurpose(null);
        await fetchMe();
        showToast(t('profile.settingUpdated', language) || 'Đã cập nhật cài đặt!');
    };

    const handleToggleSMS = async () => {
        try {
            await apiClient.patch('/auth/me/', { is_sms_enabled: !user.is_sms_enabled });
            await fetchMe();
            showToast(t('profile.settingUpdated', language) || 'Đã cập nhật cài đặt!');
        } catch (e) {
            console.error('Toggle failed:', e);
        }
    };

    const handleLanguageChange = async (lang: string) => {
        setLanguage(lang as Language);
        try {
            await apiClient.patch('/auth/me/', { preferred_language: lang });
        } catch { /* local state already updated */ }
    };

    const handleCurrencyChange = async (cur: string) => {
        const normalizedCurrency = (cur === 'CNY' ? 'RMB' : cur) as Currency;
        if (normalizedCurrency !== 'VND' && !rates[normalizedCurrency]) return;
        setCurrency(normalizedCurrency);
        try {
            await apiClient.patch('/auth/me/', { preferred_currency: normalizedCurrency });
        } catch { /* local state already updated */ }
    };

    const currencyOptions = (['VND', 'RMB', 'USD', 'TWD'] as Currency[])
        .filter((curr) => curr === 'VND' || Boolean(rates[curr]));

    return (
        <div data-page-scroll="true" className="min-h-0 flex-1 overflow-y-auto bg-background">

            <div className="max-w-5xl mx-auto px-4 py-6">
                {/* Breadcrumb */}
                <nav className="flex items-center gap-1.5 text-sm text-muted-foreground mb-6">
                    <Link to="/market" className="hover:text-foreground transition-colors">
                        {t('nav.market', language) || 'Market'}
                    </Link>
                    <ChevronRight className="w-3.5 h-3.5" />
                    <span className="text-foreground font-medium">
                        {t('profile.title', language) || 'Hồ sơ cá nhân'}
                    </span>
                </nav>

                {/* Header Card */}
                <div className="relative bg-gradient-to-r from-primary/20 via-primary/10 to-transparent rounded-2xl border border-border/30 p-6 mb-6 overflow-hidden">
                    <div className="absolute inset-0 bg-gradient-to-br from-primary/5 to-transparent" />

                    <div className="relative flex items-center gap-5">
                        {/* Avatar */}
                        <div className="relative group">
                            <div className="w-20 h-20 rounded-xl bg-gradient-to-br from-primary/30 to-primary/10 border-2 border-primary/20 flex items-center justify-center overflow-hidden shadow-lg">
                                {user.avatar_url ? (
                                    <img src={user.avatar_url} alt="Avatar" className="w-full h-full object-cover" />
                                ) : (
                                    <span className="text-2xl font-bold text-primary">{initials}</span>
                                )}
                            </div>
                            <button
                                onClick={() => fileInputRef.current?.click()}
                                disabled={uploadingAvatar}
                                className="absolute -bottom-1 -right-1 w-7 h-7 bg-primary text-primary-foreground rounded-lg flex items-center justify-center shadow-md hover:bg-primary/90 transition-colors cursor-pointer disabled:opacity-50"
                            >
                                {uploadingAvatar ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Camera className="w-3.5 h-3.5" />}
                            </button>
                            <input ref={fileInputRef} type="file" accept="image/*" className="hidden" onChange={handleAvatarUpload} />
                        </div>

                        {/* Name & Info */}
                        <div className="flex-1">
                            <h1 className="text-xl font-bold text-foreground">{user.username}</h1>
                            {fullName && (
                                <p className="text-sm text-foreground/80 mt-0.5">{fullName}</p>
                            )}
                            <p className="text-xs text-muted-foreground/70 mt-1">
                                {user.email} · {t('profile.memberSince', language) || 'Thành viên từ'} {joinDate}
                            </p>
                        </div>

                        {/* Edit button */}
                        {!editing ? (
                            <button
                                onClick={() => setEditing(true)}
                                className="flex items-center gap-2 px-4 py-2 rounded-lg border border-border/50 text-sm font-medium text-foreground hover:bg-muted/50 transition-colors cursor-pointer"
                            >
                                <Pencil className="w-4 h-4" />
                                {t('profile.edit', language) || 'Chỉnh sửa'}
                            </button>
                        ) : (
                            <div className="flex items-center gap-2">
                                <button
                                    onClick={handleSave}
                                    disabled={saving}
                                    className="flex items-center gap-2 px-4 py-2 rounded-lg bg-primary text-primary-foreground text-sm font-medium hover:bg-primary/90 transition-colors cursor-pointer disabled:opacity-50"
                                >
                                    {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Check className="w-4 h-4" />}
                                    {t('action.save', language) || 'Lưu'}
                                </button>
                                <button
                                    onClick={() => {
                                        setEditing(false);
                                        setForm({
                                            first_name: user.first_name || '',
                                            last_name: user.last_name || '',
                                            phone_number: user.phone_number || '',
                                        });
                                    }}
                                    className="flex items-center gap-2 px-4 py-2 rounded-lg border border-border/50 text-sm font-medium text-muted-foreground hover:bg-muted/50 transition-colors cursor-pointer"
                                >
                                    <X className="w-4 h-4" />
                                    {t('action.cancel', language) || 'Hủy'}
                                </button>
                            </div>
                        )}
                    </div>
                </div>

                {/* Two Column Layout */}
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                    {/* Left: Personal Info */}
                    <div className="bg-card rounded-xl border border-border/30 overflow-hidden">
                        <div className="flex items-center gap-2.5 px-5 py-4 border-b border-border/30">
                            <User className="w-4.5 h-4.5 text-primary" />
                            <h2 className="text-sm font-semibold text-foreground">
                                {t('profile.personalInfo', language) || 'Thông tin cá nhân'}
                            </h2>
                        </div>

                        <div className="divide-y divide-border/20">
                            {/* Username (read-only) */}
                            <div className="px-5 py-4">
                                <div className="flex items-center gap-2 text-xs text-muted-foreground mb-1.5">
                                    <AtSign className="w-3.5 h-3.5" />
                                    {t('profile.username', language) || 'Tên đăng nhập'}
                                </div>
                                <p className="text-sm text-foreground font-medium">{user.username}</p>
                            </div>

                            {/* Full Name */}
                            <div className="px-5 py-4">
                                <div className="flex items-center gap-2 text-xs text-muted-foreground mb-1.5">
                                    <User className="w-3.5 h-3.5" />
                                    {t('profile.fullName', language) || 'Họ và tên'}
                                </div>
                                {editing ? (
                                    <div className="flex gap-2">
                                        <input
                                            value={form.last_name}
                                            onChange={e => setForm(f => ({ ...f, last_name: e.target.value }))}
                                            placeholder={t('profile.lastName', language) || 'Họ'}
                                            className="flex-1 px-3 py-1.5 rounded-lg bg-muted/50 border border-border/30 text-sm text-foreground focus:outline-none focus:ring-1 focus:ring-primary/50"
                                        />
                                        <input
                                            value={form.first_name}
                                            onChange={e => setForm(f => ({ ...f, first_name: e.target.value }))}
                                            placeholder={t('profile.firstName', language) || 'Tên'}
                                            className="flex-1 px-3 py-1.5 rounded-lg bg-muted/50 border border-border/30 text-sm text-foreground focus:outline-none focus:ring-1 focus:ring-primary/50"
                                        />
                                    </div>
                                ) : (
                                    <p className="text-sm text-foreground font-medium">
                                        {displayName || <span className="text-muted-foreground italic">{t('profile.notSet', language) || 'Chưa cập nhật'}</span>}
                                    </p>
                                )}
                            </div>

                            {/* Email */}
                            <div className="px-5 py-4">
                                <div className="flex items-center gap-2 text-xs text-muted-foreground mb-1.5">
                                    <Mail className="w-3.5 h-3.5" />
                                    Email
                                </div>
                                <p className="text-sm text-foreground font-medium">{user.email}</p>
                            </div>

                            {/* Phone */}
                            <div className="px-5 py-4">
                                <div className="flex items-center gap-2 text-xs text-muted-foreground mb-1.5">
                                    <Phone className="w-3.5 h-3.5" />
                                    {t('profile.phone', language) || 'Số điện thoại'}
                                </div>
                                {editing ? (
                                    <input
                                        value={form.phone_number}
                                        onChange={e => setForm(f => ({ ...f, phone_number: e.target.value }))}
                                        placeholder="+84 901 234 567"
                                        className="w-full px-3 py-1.5 rounded-lg bg-muted/50 border border-border/30 text-sm text-foreground focus:outline-none focus:ring-1 focus:ring-primary/50"
                                    />
                                ) : (
                                    <p className="text-sm text-foreground font-medium">
                                        {user.phone_number || <span className="text-muted-foreground italic">{t('profile.notSet', language) || 'Chưa cập nhật'}</span>}
                                    </p>
                                )}
                            </div>

                            {/* Join Date */}
                            <div className="px-5 py-4">
                                <div className="flex items-center gap-2 text-xs text-muted-foreground mb-1.5">
                                    <Calendar className="w-3.5 h-3.5" />
                                    {t('profile.joinDate', language) || 'Ngày tham gia'}
                                </div>
                                <p className="text-sm text-foreground font-medium">{joinDate}</p>
                            </div>
                        </div>
                    </div>

                    {/* Right: Settings */}
                    <div className="space-y-6">
                        {/* Account Settings */}
                        <div className="bg-card rounded-xl border border-border/30 overflow-hidden">
                            <div className="flex items-center gap-2.5 px-5 py-4 border-b border-border/30">
                                <Shield className="w-4.5 h-4.5 text-primary" />
                                <h2 className="text-sm font-semibold text-foreground">
                                    {t('profile.accountSettings', language) || 'Cài đặt tài khoản'}
                                </h2>
                            </div>

                            <div className="divide-y divide-border/20">
                                {/* 2FA Toggle */}
                                <div className="flex items-center justify-between px-5 py-4">
                                    <div>
                                        <div className="flex items-center gap-2 text-sm font-medium text-foreground">
                                            <Shield className="w-4 h-4 text-muted-foreground" />
                                            {t('profile.twoFactor', language) || 'Bảo mật hai lớp'}
                                        </div>
                                        <p className="text-xs text-muted-foreground mt-0.5 ml-6">
                                            {t('profile.twoFactorDesc', language) || 'Xác thực đăng nhập'}
                                        </p>
                                    </div>
                                    <button
                                        onClick={handleToggle2FA}
                                        className={`relative w-11 h-6 rounded-full transition-colors cursor-pointer ${user.is_2fa_enabled ? 'bg-primary' : 'bg-muted-foreground/30'}`}
                                    >
                                        <div className={`absolute top-0.5 w-5 h-5 bg-white rounded-full shadow-sm transition-transform ${user.is_2fa_enabled ? 'translate-x-5.5' : 'translate-x-0.5'}`} />
                                    </button>
                                </div>

                                {/* SMS Toggle */}
                                <div className="flex items-center justify-between px-5 py-4">
                                    <div>
                                        <div className="flex items-center gap-2 text-sm font-medium text-foreground">
                                            <Smartphone className="w-4 h-4 text-muted-foreground" />
                                            {t('profile.smsAuth', language) || 'Xác thực qua SMS'}
                                        </div>
                                        <p className="text-xs text-muted-foreground mt-0.5 ml-6">
                                            {t('profile.smsAuthDesc', language) || 'Nhận mã qua tin nhắn'}
                                        </p>
                                    </div>
                                    <button
                                        onClick={handleToggleSMS}
                                        className={`relative w-11 h-6 rounded-full transition-colors cursor-pointer ${user.is_sms_enabled ? 'bg-primary' : 'bg-muted-foreground/30'}`}
                                    >
                                        <div className={`absolute top-0.5 w-5 h-5 bg-white rounded-full shadow-sm transition-transform ${user.is_sms_enabled ? 'translate-x-5.5' : 'translate-x-0.5'}`} />
                                    </button>
                                </div>

                                {/* Language */}
                                <div className="flex items-center justify-between px-5 py-4">
                                    <div className="flex items-center gap-2 text-sm font-medium text-foreground">
                                        <Globe className="w-4 h-4 text-muted-foreground" />
                                        {t('profile.language', language) || 'Ngôn ngữ'}
                                    </div>
                                    <select
                                        value={language}
                                        onChange={e => handleLanguageChange(e.target.value)}
                                        className="px-3 py-1.5 rounded-lg bg-muted/50 border border-border/30 text-sm text-foreground cursor-pointer focus:outline-none focus:ring-1 focus:ring-primary/50"
                                    >
                                        <option value="en">🇺🇸 English</option>
                                        <option value="vi">🇻🇳 Tiếng Việt</option>
                                        <option value="cn">🇨🇳 简体中文</option>
                                        <option value="tw">🇹🇼 繁體中文</option>
                                    </select>
                                </div>

                                {/* Currency */}
                                <div className="flex items-center justify-between px-5 py-4">
                                    <div className="flex items-center gap-2 text-sm font-medium text-foreground">
                                        <DollarSign className="w-4 h-4 text-muted-foreground" />
                                        {t('profile.currency', language) || 'Đơn vị tiền tệ'}
                                    </div>
                                    <select
                                        value={currency}
                                        onChange={e => handleCurrencyChange(e.target.value)}
                                        className="px-3 py-1.5 rounded-lg bg-muted/50 border border-border/30 text-sm text-foreground cursor-pointer focus:outline-none focus:ring-1 focus:ring-primary/50"
                                    >
                                        {currencyOptions.map((curr) => (
                                            <option key={curr} value={curr}>
                                                {CURRENCIES[curr].symbol} {CURRENCIES[curr].displayCode}
                                            </option>
                                        ))}
                                    </select>
                                </div>

                                {/* Change Password Link */}
                                <button onClick={() => navigate('/change-password')} className="w-full flex items-center justify-between px-5 py-4 text-sm font-medium text-foreground hover:bg-muted/30 transition-colors cursor-pointer">
                                    <div className="flex items-center gap-2">
                                        <KeyRound className="w-4 h-4 text-muted-foreground" />
                                        {t('profile.changePassword', language) || 'Đổi mật khẩu'}
                                    </div>
                                    <ChevronRight className="w-4 h-4 text-muted-foreground" />
                                </button>
                            </div>
                        </div>
                    </div>
                </div>
            </div>

            {/* Toast */}
            {toast && (
                <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-50">
                    <div className="flex items-center gap-2.5 px-5 py-3 bg-emerald-500/15 border border-emerald-500/30 rounded-xl shadow-lg backdrop-blur-sm">
                        <CheckCircle className="w-5 h-5 text-emerald-500" />
                        <span className="text-sm font-medium text-emerald-400">{toast}</span>
                    </div>
                </div>
            )}

            {/* Avatar Success Modal */}
            {avatarToast && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm">
                    <div className="flex flex-col items-center gap-4 px-10 py-8 bg-card border border-emerald-500/30 rounded-2xl shadow-2xl">
                        <div className="w-16 h-16 rounded-full bg-emerald-500/20 flex items-center justify-center">
                            <CheckCircle className="w-9 h-9 text-emerald-500" />
                        </div>
                        <p className="text-lg font-semibold text-foreground">
                            {t('profile.avatarSuccess', language) || 'Đã cập nhật ảnh đại diện!'}
                        </p>
                    </div>
                </div>
            )}
            {/* OTP Modal */}
            {otpPurpose && (
                <OTPModal
                    purpose={otpPurpose}
                    onSuccess={handleOTPSuccess}
                    onClose={() => setOtpPurpose(null)}
                />
            )}
        </div>
    );
}
