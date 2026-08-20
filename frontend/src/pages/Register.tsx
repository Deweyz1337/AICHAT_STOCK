import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useAuthStore } from '../lib/store/authStore'
import { useLanguageStore, LANGUAGES, LANGUAGE_CODES } from '../lib/store/languageStore'
import { t } from '../lib/i18n/translations'
import { Eye, EyeOff, UserPlus, Globe } from 'lucide-react'
import { OTPModal } from '../components/auth/OTPModal'
import { StatusPage } from '../components/StatusPage'
import { FlagIcon } from '../components/ui/FlagIcon'
import { BrandLogo } from '../components/brand/BrandLogo'

export default function Register() {
    const { register } = useAuthStore()
    const { language, setLanguage } = useLanguageStore()
    const [form, setForm] = useState({ email: '', username: '', password: '', passwordConfirm: '' })
    const [showPassword, setShowPassword] = useState(false)
    const [errors, setErrors] = useState<Record<string, string[]>>({})
    const [loading, setLoading] = useState(false)
    const [step, setStep] = useState<'form' | 'otp' | 'done'>('form')

    const handleSubmit = async (e: FormEvent) => {
        e.preventDefault()
        setErrors({})
        setLoading(true)

        try {
            await register(form.email, form.username, form.password, form.passwordConfirm)
            setStep('otp') // Show OTP modal for email verification
        } catch (err: unknown) {
            const errBody = (err as { response?: { data?: { error?: { details?: Record<string, string | string[]> } } } })?.response?.data?.error
            if (errBody?.details && typeof errBody.details === 'object') {
                const fieldErrors: Record<string, string[]> = {}
                for (const [key, val] of Object.entries(errBody.details)) {
                    const target = key === 'detail' ? 'general' : key
                    fieldErrors[target] = Array.isArray(val) ? val.map(String) : [String(val)]
                }
                setErrors(fieldErrors)
            } else {
                setErrors({ general: [t('auth.registerFailed', language)] })
            }
        } finally {
            setLoading(false)
        }
    }

    const fieldError = (field: string) => {
        const msgs = errors[field]
        if (!msgs?.length) return null
        return <p className="text-destructive text-xs mt-1">{msgs[0]}</p>
    }

    // Step 3: Done — full page StatusPage
    if (step === 'done') {
        return (
            <StatusPage
                type="success"
                title={t('auth.registerSuccess.title', language)}
                description={t('auth.registerSuccess.desc', language)}
                actionLabel={t('auth.login', language)}
                actionHref="/login"
                breadcrumb={{
                    items: [
                        { label: "Market", href: "/" },
                        { label: t('auth.register', language) },
                    ],
                }}
            />
        )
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
                        {t('auth.registerSubtitle', language)}
                    </p>
                </div>

                {/* Form Card */}
                <div className="bg-card border border-border rounded-xl p-6 shadow-sm">
                    <form onSubmit={handleSubmit} className="space-y-4">
                        {errors.general && (
                            <div className="bg-destructive/10 text-destructive text-sm p-3 rounded-lg border border-destructive/20">
                                {errors.general[0]}
                            </div>
                        )}

                        <div>
                            <label htmlFor="email" className="block text-sm font-medium mb-1.5">Email</label>
                            <input
                                id="email"
                                type="email"
                                value={form.email}
                                onChange={(e) => setForm({ ...form, email: e.target.value })}
                                className="w-full h-10 px-3 bg-secondary border border-border rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary/50 focus:border-primary transition-colors"
                                placeholder="your@email.com"
                                required
                                autoFocus
                            />
                            {fieldError('email')}
                        </div>

                        <div>
                            <label htmlFor="username" className="block text-sm font-medium mb-1.5">{t('auth.username', language)}</label>
                            <input
                                id="username"
                                type="text"
                                value={form.username}
                                onChange={(e) => setForm({ ...form, username: e.target.value })}
                                className="w-full h-10 px-3 bg-secondary border border-border rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary/50 focus:border-primary transition-colors"
                                placeholder="johndoe"
                                required
                            />
                            {fieldError('username')}
                        </div>

                        <div>
                            <label htmlFor="password" className="block text-sm font-medium mb-1.5">{t('auth.password', language)}</label>
                            <div className="relative">
                                <input
                                    id="password"
                                    type={showPassword ? 'text' : 'password'}
                                    value={form.password}
                                    onChange={(e) => setForm({ ...form, password: e.target.value })}
                                    className="w-full h-10 px-3 pr-10 bg-secondary border border-border rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary/50 focus:border-primary transition-colors"
                                    placeholder={t('auth.minChars', language)}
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
                            {fieldError('password')}
                        </div>

                        <div>
                            <label htmlFor="passwordConfirm" className="block text-sm font-medium mb-1.5">{t('auth.confirmPassword', language)}</label>
                            <input
                                id="passwordConfirm"
                                type="password"
                                value={form.passwordConfirm}
                                onChange={(e) => setForm({ ...form, passwordConfirm: e.target.value })}
                                className="w-full h-10 px-3 bg-secondary border border-border rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary/50 focus:border-primary transition-colors"
                                placeholder={t('auth.repeatPassword', language)}
                                required
                            />
                            {fieldError('password_confirm')}
                        </div>

                        <button
                            type="submit"
                            disabled={loading}
                            className="w-full h-10 bg-primary text-primary-foreground rounded-lg text-sm font-medium flex items-center justify-center gap-2 hover:opacity-90 transition-opacity disabled:opacity-50 cursor-pointer disabled:cursor-not-allowed"
                        >
                            {loading ? (
                                <div className="animate-spin h-4 w-4 border-2 border-primary-foreground border-t-transparent rounded-full" />
                            ) : (
                                <>
                                    <UserPlus size={16} />
                                    {t('auth.register', language)}
                                </>
                            )}
                        </button>
                    </form>

                    <p className="text-center text-sm text-muted-foreground mt-6">
                        {t('auth.hasAccount', language)}{' '}
                        <Link to="/login" className="font-medium text-primary hover:text-primary/80 transition-colors">
                            {t('auth.login', language)}
                        </Link>
                    </p>
                </div>
            </div>

            {/* OTP Modal for email verification */}
            {step === 'otp' && (
                <OTPModal
                    purpose="email_verify"
                    email={form.email}
                    onSuccess={() => setStep('done')}
                    onClose={() => setStep('done')}
                />
            )}
        </div>
    )
}
