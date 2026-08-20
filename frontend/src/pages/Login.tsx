import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuthStore } from '../lib/store/authStore'
import { useWatchlistStore } from '../lib/store/watchlistStore'
import { useLanguageStore, LANGUAGES, LANGUAGE_CODES } from '../lib/store/languageStore'
import { t } from '../lib/i18n/translations'
import { Eye, EyeOff, LogIn, Globe } from 'lucide-react'
import { OTPModal } from '../components/auth/OTPModal'
import { FlagIcon } from '../components/ui/FlagIcon'
import { buildApiUrl } from '../lib/api/base'
import { BrandLogo } from '../components/brand/BrandLogo'

export default function Login() {
    const navigate = useNavigate()
    const { login, setAuth } = useAuthStore()
    const { language, setLanguage } = useLanguageStore()
    const [form, setForm] = useState({ login: '', password: '', rememberMe: false })
    const [showPassword, setShowPassword] = useState(false)
    const [error, setError] = useState('')
    const [loading, setLoading] = useState(false)

    // 2FA state
    const [show2FA, setShow2FA] = useState(false)
    const [tempToken, setTempToken] = useState('')
    const [tfaEmail, setTfaEmail] = useState('')

    const handleGoogleLogin = () => {
        window.location.href = buildApiUrl('/auth/oidc/google/start/')
    }

    const handleSubmit = async (e: FormEvent) => {
        e.preventDefault()
        setError('')
        setLoading(true)

        try {
            await login(form.login, form.password, form.rememberMe)
            useWatchlistStore.getState().fetchWatchlist()
            navigate('/')
        } catch (err: unknown) {
            const typedErr = err as Error & { requires_2fa?: boolean; temp_token?: string; email?: string; response?: { data?: { error?: { details?: { detail?: string } } } } };
            if (typedErr.requires_2fa) {
                setTempToken(typedErr.temp_token || '')
                setTfaEmail(typedErr.email || '')
                setShow2FA(true)
            } else {
                setError(typedErr.response?.data?.error?.details?.detail || t('auth.loginFailed', language))
            }
        } finally {
            setLoading(false)
        }
    }

    const handle2FASuccess = (data: Record<string, unknown>) => {
        setShow2FA(false)
        if (data.access && data.user) {
            setAuth(data.access as string, data.user as Parameters<typeof setAuth>[1])
            useWatchlistStore.getState().fetchWatchlist()
            navigate('/')
        }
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
                    <p className="text-muted-foreground mt-2 text-sm">
                        {t('auth.loginSubtitle', language)}
                    </p>
                </div>

                {/* Form Card */}
                <div className="bg-card border border-border rounded-xl p-6 shadow-sm">
                    <form onSubmit={handleSubmit} className="space-y-4">
                        {error && (
                            <div className="bg-destructive/10 text-destructive text-sm p-3 rounded-lg border border-destructive/20">
                                {error}
                            </div>
                        )}

                        {/* Login field */}
                        <div>
                            <label htmlFor="login" className="block text-sm font-medium mb-1.5">
                                {t('auth.emailOrUsername', language)}
                            </label>
                            <input
                                id="login"
                                type="text"
                                value={form.login}
                                onChange={(e) => setForm({ ...form, login: e.target.value })}
                                className="w-full h-10 px-3 bg-secondary border border-border rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary/50 focus:border-primary transition-colors"
                                placeholder="your@email.com"
                                required
                                autoFocus
                            />
                        </div>

                        {/* Password field */}
                        <div>
                            <label htmlFor="password" className="block text-sm font-medium mb-1.5">
                                {t('auth.password', language)}
                            </label>
                            <div className="relative">
                                <input
                                    id="password"
                                    type={showPassword ? 'text' : 'password'}
                                    value={form.password}
                                    onChange={(e) => setForm({ ...form, password: e.target.value })}
                                    className="w-full h-10 px-3 pr-10 bg-secondary border border-border rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary/50 focus:border-primary transition-colors"
                                    placeholder="••••••••"
                                    required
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
                        </div>

                        {/* Remember me + Forgot password */}
                        <div className="flex items-center justify-between">
                            <div className="flex items-center gap-2">
                                <input
                                    id="rememberMe"
                                    type="checkbox"
                                    checked={form.rememberMe}
                                    onChange={(e) => setForm({ ...form, rememberMe: e.target.checked })}
                                    className="h-4 w-4 rounded border-border text-primary focus:ring-primary"
                                />
                                <label htmlFor="rememberMe" className="text-sm text-muted-foreground cursor-pointer">
                                    <span className="text-sm">{t('auth.rememberMe', language)}</span>
                                </label>
                            </div>
                            <Link
                                to="/forgot-password"
                                className="text-sm font-medium text-primary hover:text-primary/80 transition-colors"
                            >
                                {t('auth.forgotPassword', language)}
                            </Link>
                        </div>

                        {/* Submit */}
                        <button
                            type="submit"
                            disabled={loading}
                            className="w-full h-10 bg-primary text-primary-foreground rounded-lg text-sm font-medium flex items-center justify-center gap-2 hover:opacity-90 transition-opacity disabled:opacity-50 cursor-pointer disabled:cursor-not-allowed"
                        >
                            {loading ? (
                                <div className="animate-spin h-4 w-4 border-2 border-primary-foreground border-t-transparent rounded-full" />
                            ) : (
                                <>
                                    <LogIn size={16} />
                                    {t('auth.login', language)}
                                </>
                            )}
                        </button>

                        <button
                            type="button"
                            onClick={handleGoogleLogin}
                            className="w-full h-10 bg-secondary text-foreground rounded-lg text-sm font-medium border border-border flex items-center justify-center gap-2 hover:bg-secondary/80 transition-colors cursor-pointer"
                        >
                            Login with Google
                        </button>
                    </form>

                    {/* Divider */}
                    <p className="mt-6 text-center text-sm text-muted-foreground">
                        {t('auth.noAccount', language)}{' '}
                        <Link to="/register" className="font-medium text-primary hover:text-primary/80 transition-colors">
                            {t('auth.register', language)}
                        </Link>
                    </p>
                </div>
            </div>

            {/* 2FA OTP Modal */}
            {show2FA && (
                <OTPModal
                    purpose="login_verify"
                    tempToken={tempToken}
                    email={tfaEmail}
                    onSuccess={handle2FASuccess}
                    onClose={() => setShow2FA(false)}
                />
            )}
        </div>
    )
}
