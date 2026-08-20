import { useState, useRef, useEffect } from 'react'
import { Link, useNavigate, useLocation } from 'react-router-dom'
import { User, LogOut, LogIn, Shield, Crown } from 'lucide-react'
import { useAuthStore } from '../../lib/store/authStore'
import { useLanguageStore, t } from '../../lib/store/languageStore'

export function UserMenu() {
    const { user, isAuthenticated, logout } = useAuthStore()
    const { language } = useLanguageStore()
    const [open, setOpen] = useState(false)
    const menuRef = useRef<HTMLDivElement>(null)
    const navigate = useNavigate()
    const location = useLocation()

    // Close on outside click
    useEffect(() => {
        const handleClick = (e: MouseEvent) => {
            if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
                setOpen(false)
            }
        }
        document.addEventListener('mousedown', handleClick)
        return () => document.removeEventListener('mousedown', handleClick)
    }, [])

    if (!isAuthenticated) {
        const isAuthPage = location.pathname === '/login' || location.pathname === '/register'
        if (isAuthPage) return null
        return (
            <Link
                to="/login"
                className="flex items-center gap-1.5 px-2 sm:px-3 py-1.5 text-sm font-medium text-primary-foreground bg-primary rounded-lg hover:opacity-90 transition-opacity"
                title={t('auth.signIn', language)}
            >
                <LogIn size={16} />
                <span className="inline">{t('auth.signIn', language)}</span>
            </Link>
        )
    }

    const initials = user?.username?.slice(0, 2).toUpperCase() || '??'
    const modelAccess = user?.ai_model_access
    const tierLabel = modelAccess?.tier === 'premium'
        ? t('userMenu.member.premium', language)
        : t('userMenu.member.free', language)

    const handleLogout = async () => {
        setOpen(false)
        await logout()
        navigate('/')
    }

    return (
        <div ref={menuRef} className="relative">
            <button
                onClick={() => setOpen(!open)}
                className="h-8 w-8 rounded-full bg-primary text-primary-foreground text-xs font-bold flex items-center justify-center hover:opacity-90 transition-opacity cursor-pointer overflow-hidden"
                title={user?.email}
            >
                {user?.avatar_url ? (
                    <img src={user.avatar_url} alt="Avatar" className="w-full h-full object-cover" />
                ) : (
                    initials
                )}
            </button>

            {open && (
                <div className="absolute right-0 top-full mt-2 w-56 bg-card border border-border rounded-xl shadow-lg py-2 z-50">
                    {/* User info */}
                    <div className="px-4 py-2 border-b border-border">
                        <p className="text-sm font-medium truncate">{user?.username}</p>
                        <p className="text-xs text-muted-foreground truncate">{user?.email}</p>
                        {modelAccess && (
                            <div className="mt-2 inline-flex max-w-full items-center gap-1 rounded-md border border-border px-2 py-1 text-[11px] font-semibold text-muted-foreground">
                                {modelAccess.tier === 'premium' && <Crown size={12} className="text-[#ffb800]" />}
                                <span className="truncate">{tierLabel}</span>
                            </div>
                        )}
                    </div>

                    {/* Menu items */}
                    <Link
                        to="/profile"
                        onClick={() => setOpen(false)}
                        className="flex items-center gap-2 px-4 py-2 text-sm hover:bg-secondary transition-colors"
                    >
                        <User size={14} />
                        {t('nav.profile', language)}
                    </Link>

                    {user?.is_staff && user?.admin_url && (
                        <a
                            href={user.admin_url}
                            onClick={() => setOpen(false)}
                            className="flex items-center gap-2 px-4 py-2 text-sm hover:bg-secondary transition-colors"
                        >
                            <Shield size={14} />
                            {t('nav.adminPanel', language) || 'Admin Panel'}
                        </a>
                    )}

                    <button
                        onClick={handleLogout}
                        className="w-full flex items-center gap-2 px-4 py-2 text-sm text-destructive hover:bg-secondary transition-colors cursor-pointer"
                    >
                        <LogOut size={14} />
                        {t('auth.signOut', language)}
                    </button>
                </div>
            )}
        </div>
    )
}
