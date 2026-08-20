import { Moon, Sun, Search, Menu, Settings } from 'lucide-react'
import { useUIStore } from '../../lib/store/uiStore'
import { UserMenu } from '../auth/UserMenu'
import { BrandLogo } from '../brand/BrandLogo'

export function TopBar() {
    const { theme, toggleTheme, toggleSidebar } = useUIStore()

    return (
        <header className="sticky top-0 z-50 h-14 bg-bg-primary border-b border-border-default flex items-center px-4 gap-4">
            {/* Logo & Menu Toggle */}
            <div className="flex items-center gap-3">
                <button
                    onClick={toggleSidebar}
                    className="p-2 rounded hover:bg-bg-tertiary text-text-secondary"
                >
                    <Menu size={20} />
                </button>
                <BrandLogo imageClassName="h-8 w-8" textClassName="text-lg font-bold text-text-primary" />
            </div>

            {/* Navigation */}
            <nav className="hidden md:flex items-center gap-6 ml-6">
                {['Market', 'Screener', 'Company', 'Financials', 'Dividends'].map((item) => (
                    <a
                        key={item}
                        href="#"
                        className={`text-sm font-medium transition-colors hover:text-accent-primary ${item === 'Screener' ? 'text-accent-primary' : 'text-text-secondary'
                            }`}
                    >
                        {item}
                    </a>
                ))}
            </nav>

            {/* Search */}
            <div className="flex-1 max-w-md mx-4">
                <div className="relative">
                    <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-text-tertiary" />
                    <input
                        type="text"
                        placeholder="Tìm mã/tên công ty... (⌘K)"
                        className="w-full h-9 pl-9 pr-4 bg-bg-secondary border border-border-default rounded-md text-sm placeholder:text-text-tertiary focus:outline-none focus:border-accent-primary focus:ring-1 focus:ring-accent-primary"
                    />
                </div>
            </div>

            {/* Right Controls */}
            <div className="flex items-center gap-2">
                <button
                    onClick={toggleTheme}
                    className="p-2 rounded hover:bg-bg-tertiary text-text-secondary"
                    title={theme === 'light' ? 'Dark mode' : 'Light mode'}
                >
                    {theme === 'light' ? <Moon size={18} /> : <Sun size={18} />}
                </button>
                <button className="p-2 rounded hover:bg-bg-tertiary text-text-secondary">
                    <Settings size={18} />
                </button>
                <UserMenu />
            </div>
        </header>
    )
}
