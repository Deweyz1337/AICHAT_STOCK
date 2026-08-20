import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Mail, ArrowLeft, KeyRound, Eye, EyeOff, Globe } from 'lucide-react';
import { apiClient } from '../lib/api/client';
import { OTPModal } from '../components/auth/OTPModal';
import { PasswordResetSuccess } from '../components/StatusPage';
import { FlagIcon } from '../components/ui/FlagIcon';
import { useLanguageStore, LANGUAGES, LANGUAGE_CODES } from '../lib/store/languageStore';
import { t } from '../lib/i18n/translations';
import { BrandLogo } from '../components/brand/BrandLogo';

export default function ForgotPassword() {
    const { language, setLanguage } = useLanguageStore();
    const [step, setStep] = useState<'email' | 'otp' | 'newPassword' | 'done'>('email');
    const [login, setLogin] = useState('');
    const [resetToken, setResetToken] = useState('');
    const [newPassword, setNewPassword] = useState('');
    const [confirmPassword, setConfirmPassword] = useState('');
    const [showPassword, setShowPassword] = useState(false);
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(false);

    const handleSendOTP = async (e: React.FormEvent) => {
        e.preventDefault();
        setError('');
        setLoading(true);
        try {
            await apiClient.post('/auth/otp/send/', { purpose: 'password_reset', login });
            setStep('otp');
        } catch (err: unknown) {
            setError((err as { response?: { data?: { error?: { details?: { detail?: string } } } } })?.response?.data?.error?.details?.detail || t('auth.sendOTPFailed', language));
        } finally {
            setLoading(false);
        }
    };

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
            setError((err as { response?: { data?: { error?: { details?: { detail?: string } } } } })?.response?.data?.error?.details?.detail || t('auth.resetFailed', language));
        } finally {
            setLoading(false);
        }
    };

    // Step 4: Done — full page StatusPage
    if (step === 'done') {
        return <PasswordResetSuccess />;
    }

    return (
        <div className="min-h-screen flex items-center justify-center bg-background p-4 relative">
            {/* Language Selector - Top Right */}
            <div className="absolute top-4 right-4 z-10">
                <div className="relative group">
                    <button
                        className="h-9 px-3 rounded-lg flex items-center gap-1.5 bg-card border border-border/50 hover:bg-secondary/50 transition-colors shadow-sm"
                        aria-label="Select language"
                    >
                        <Globe size={16} className="text-muted-foreground" />
                        <span className="text-sm font-medium">{LANGUAGES[language].nativeName}</span>
                    </button>

                    <div className="absolute right-0 top-full mt-1 opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all duration-200 z-50">
                        <div className="bg-card border border-border/50 rounded-lg shadow-lg py-1 min-w-[140px]">
                            {LANGUAGE_CODES.map((lang) => (
                                <button
                                    key={lang}
                                    onClick={() => setLanguage(lang)}
                                    className={`w-full px-4 py-2 text-sm text-left hover:bg-secondary/50 transition-colors flex items-center gap-2 ${language === lang ? 'bg-secondary/30' : ''}`}
                                >
                                    <FlagIcon code={LANGUAGES[lang].countryCode} size={20} />
                                    <span className="flex-1">{LANGUAGES[lang].nativeName}</span>
                                </button>
                            ))}
                        </div>
                    </div>
                </div>
            </div>

            <div className="w-full max-w-md">
                {/* Logo */}
                <div className="text-center mb-8">
                    <BrandLogo
                        className="justify-center"
                        imageClassName="h-16 w-16"
                        textClassName="text-2xl font-bold text-foreground"
                    />
                </div>

                <div className="bg-card border border-border rounded-xl p-6 shadow-sm">
                    {/* Step 1: Enter email */}
                    {step === 'email' && (
                        <form onSubmit={handleSendOTP} className="space-y-4">
                            <div className="text-center mb-2">
                                <div className="w-12 h-12 rounded-full bg-primary/20 flex items-center justify-center mx-auto mb-3">
                                    <Mail className="w-6 h-6 text-primary" />
                                </div>
                                <h2 className="text-lg font-bold text-foreground">{t('auth.forgotTitle', language)}</h2>
                                <p className="text-sm text-muted-foreground mt-1">
                                    {t('auth.forgotDesc', language)}
                                </p>
                            </div>

                            {error && (
                                <div className="bg-destructive/10 text-destructive text-sm p-3 rounded-lg border border-destructive/20">
                                    {error}
                                </div>
                            )}

                            <div>
                                <input
                                    type="text"
                                    value={login}
                                    onChange={e => setLogin(e.target.value)}
                                    className="w-full h-10 px-3 bg-secondary border border-border rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary/50 focus:border-primary transition-colors"
                                    placeholder={t('auth.forgotPlaceholder', language)}
                                    required
                                    autoFocus
                                />
                            </div>

                            <button
                                type="submit"
                                disabled={loading}
                                className="w-full h-10 bg-primary text-primary-foreground rounded-lg text-sm font-medium flex items-center justify-center gap-2 hover:opacity-90 transition-opacity disabled:opacity-50 cursor-pointer"
                            >
                                {loading ? (
                                    <div className="animate-spin h-4 w-4 border-2 border-primary-foreground border-t-transparent rounded-full" />
                                ) : (
                                    t('auth.sendCode', language)
                                )}
                            </button>

                            <Link to="/login" className="flex items-center justify-center gap-1.5 text-sm text-muted-foreground hover:text-foreground transition-colors">
                                <ArrowLeft className="w-4 h-4" />
                                {t('auth.backToLogin', language)}
                            </Link>
                        </form>
                    )}

                    {/* Step 3: New password */}
                    {step === 'newPassword' && (
                        <form onSubmit={handleResetPassword} className="space-y-4">
                            <div className="text-center mb-2">
                                <div className="w-12 h-12 rounded-full bg-primary/20 flex items-center justify-center mx-auto mb-3">
                                    <KeyRound className="w-6 h-6 text-primary" />
                                </div>
                                <h2 className="text-lg font-bold text-foreground">{t('auth.newPasswordTitle', language)}</h2>
                                <p className="text-sm text-muted-foreground mt-1">
                                    {t('auth.newPasswordDesc', language)}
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
                                    t('auth.resetPassword', language)
                                )}
                            </button>
                        </form>
                    )}
                </div>
            </div>

            {/* OTP Modal (Step 2) */}
            {step === 'otp' && (
                <OTPModal
                    purpose="password_reset"
                    email={login}
                    onSuccess={handleOTPSuccess}
                    onClose={() => setStep('email')}
                />
            )}
        </div>
    );
}
