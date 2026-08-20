import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { KeyRound, Eye, EyeOff } from 'lucide-react';
import { apiClient } from '../lib/api/client';
import { useAuthStore } from '../lib/store/authStore';
import { useLanguageStore } from '../lib/store/languageStore';
import { t } from '../lib/i18n/translations';
import { OTPModal } from '../components/auth/OTPModal';
import { PasswordChangeSuccess } from '../components/StatusPage';
import { BrandLogo } from '../components/brand/BrandLogo';

export default function ChangePassword() {
    const navigate = useNavigate();
    const { user } = useAuthStore();
    const { language } = useLanguageStore();
    const [step, setStep] = useState<'otp' | 'newPassword' | 'done'>('otp');
    const [resetToken, setResetToken] = useState('');
    const [newPassword, setNewPassword] = useState('');
    const [confirmPassword, setConfirmPassword] = useState('');
    const [showPassword, setShowPassword] = useState(false);
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(false);

    // If not logged in, redirect to login
    useEffect(() => {
        if (!user) navigate('/login');
    }, [user, navigate]);

    // Auto-send OTP on mount
    useEffect(() => {
        if (user) {
            apiClient.post('/auth/otp/send/', { purpose: 'password_change' }).catch(() => { });
        }
    }, [user]);

    const handleOTPSuccess = (data: { reset_token?: string;[key: string]: unknown }) => {
        setResetToken(data.reset_token || '');
        setStep('newPassword');
    };

    const handleResetPassword = async (e: React.FormEvent) => {
        e.preventDefault();
        setError('');

        if (newPassword.length < 8) {
            setError(t('auth.passwordMinError', language));
            return;
        }

        if (newPassword !== confirmPassword) {
            setError(t('auth.passwordMismatchError', language));
            return;
        }

        setLoading(true);
        try {
            await apiClient.post('/auth/password/reset/', {
                reset_token: resetToken,
                new_password: newPassword,
            });
            setStep('done');
        } catch (err: unknown) {
            setError((err as { response?: { data?: { error?: { details?: { detail?: string } } } } })?.response?.data?.error?.details?.detail || t('auth.changeFailed', language));
        } finally {
            setLoading(false);
        }
    };

    if (step === 'done') {
        return <PasswordChangeSuccess />;
    }

    return (
        <div className="min-h-screen flex items-center justify-center bg-background p-4">
            <div className="w-full max-w-md">
                <div className="text-center mb-8">
                    <BrandLogo
                        className="justify-center"
                        imageClassName="h-16 w-16"
                        textClassName="text-2xl font-bold text-foreground"
                    />
                </div>

                {step === 'newPassword' && (
                    <div className="bg-card border border-border rounded-xl p-6 shadow-sm">
                        <form onSubmit={handleResetPassword} className="space-y-4">
                            <div className="text-center mb-2">
                                <div className="w-12 h-12 rounded-full bg-primary/20 flex items-center justify-center mx-auto mb-3">
                                    <KeyRound className="w-6 h-6 text-primary" />
                                </div>
                                <h2 className="text-lg font-bold text-foreground">{t('auth.newPasswordTitle', language)}</h2>
                                <p className="text-sm text-muted-foreground mt-1">
                                    {t('auth.newPasswordDescChange', language)}
                                </p>
                            </div>

                            {error && (
                                <div className="bg-destructive/10 text-destructive text-sm p-3 rounded-lg border border-destructive/20">
                                    {error}
                                </div>
                            )}

                            <div className="relative">
                                <input
                                    type={showPassword ? 'text' : 'password'}
                                    value={newPassword}
                                    onChange={e => setNewPassword(e.target.value)}
                                    className="w-full h-10 px-3 pr-10 bg-secondary border border-border rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary/50 focus:border-primary transition-colors"
                                    placeholder={t('auth.newPasswordPlaceholder', language)}
                                    required
                                    autoFocus
                                />
                                <button
                                    type="button"
                                    onClick={() => setShowPassword(!showPassword)}
                                    className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                                    tabIndex={-1}
                                >
                                    {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                                </button>
                            </div>

                            <input
                                type={showPassword ? 'text' : 'password'}
                                value={confirmPassword}
                                onChange={e => setConfirmPassword(e.target.value)}
                                className="w-full h-10 px-3 bg-secondary border border-border rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary/50 focus:border-primary transition-colors"
                                placeholder={t('auth.confirmNewPasswordPlaceholder', language)}
                                required
                            />

                            <button
                                type="submit"
                                disabled={loading}
                                className="w-full h-10 bg-primary text-primary-foreground rounded-lg text-sm font-medium flex items-center justify-center gap-2 hover:opacity-90 transition-opacity disabled:opacity-50 cursor-pointer"
                            >
                                {loading ? (
                                    <div className="animate-spin h-4 w-4 border-2 border-primary-foreground border-t-transparent rounded-full" />
                                ) : (
                                    t('auth.changePassword', language)
                                )}
                            </button>
                        </form>
                    </div>
                )}
            </div>

            {/* OTP Modal — auto-shown on mount */}
            {step === 'otp' && (
                <OTPModal
                    purpose="password_change"
                    onSuccess={handleOTPSuccess}
                    onClose={() => navigate('/profile')}
                />
            )}
        </div>
    );
}
