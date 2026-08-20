import { useState, useEffect, useRef } from "react";
import { useNavigate, useLocation } from "react-router-dom";
import { Search, Moon, Sun, X, Globe, Check } from "lucide-react";
import { UserMenu } from "../auth/UserMenu";
import { FlagIcon } from "../ui/FlagIcon";
import { useFilterStore } from "../../lib/store/filterStore";
import { useLanguageStore, LANGUAGES, LANGUAGE_CODES, t, type Language } from "../../lib/store/languageStore";
import { useCurrencyStore, CURRENCIES, type Currency } from "../../lib/store/currencyStore";
import { useRecentStore } from "../../lib/store/recentStore";
import { Link } from "react-router-dom";
import { BrandLogo } from "../brand/BrandLogo";

export function TopNavBar() {
    const navigate = useNavigate();
    const location = useLocation();
    const [isDark, setIsDark] = useState(false);
    const [inputValue, setInputValue] = useState('');
    const [isCurrencyOpen, setIsCurrencyOpen] = useState(false);
    const [isLanguageOpen, setIsLanguageOpen] = useState(false);
    const currencyMenuRef = useRef<HTMLDivElement | null>(null);
    const languageMenuRef = useRef<HTMLDivElement | null>(null);
    const searchTerm = useFilterStore(state => state.searchTerm);
    const setSearchTerm = useFilterStore(state => state.setSearchTerm);
    const resetFilters = useFilterStore(state => state.reset);

    const language = useLanguageStore(state => state.language);
    const setLanguage = useLanguageStore(state => state.setLanguage);

    const currency = useCurrencyStore(state => state.currency);
    const rates = useCurrencyStore(state => state.rates);
    const setCurrency = useCurrencyStore(state => state.setCurrency);
    const loadRates = useCurrencyStore(state => state.loadRates);

    const lastViewedTicker = useRecentStore(state => state.lastViewedTicker);

    // Load exchange rates on mount
    useEffect(() => {
        loadRates();
    }, [loadRates]);

    // Update inputValue when searchTerm changes externally (e.g., from filters or navigation)
    useEffect(() => {
        setInputValue(searchTerm);
    }, [searchTerm]);

    // Mobile Safari is unreliable with hover/focus-only dropdowns.
    // Use explicit click state and close on outside tap/click.
    useEffect(() => {
        const handleOutsideInteraction = (event: MouseEvent | TouchEvent) => {
            const target = event.target as Node | null;
            if (!target) return;

            if (currencyMenuRef.current && !currencyMenuRef.current.contains(target)) {
                setIsCurrencyOpen(false);
            }
            if (languageMenuRef.current && !languageMenuRef.current.contains(target)) {
                setIsLanguageOpen(false);
            }
        };

        const handleEscape = (event: KeyboardEvent) => {
            if (event.key === 'Escape') {
                setIsCurrencyOpen(false);
                setIsLanguageOpen(false);
            }
        };

        document.addEventListener('mousedown', handleOutsideInteraction);
        document.addEventListener('touchstart', handleOutsideInteraction);
        document.addEventListener('keydown', handleEscape);
        return () => {
            document.removeEventListener('mousedown', handleOutsideInteraction);
            document.removeEventListener('touchstart', handleOutsideInteraction);
            document.removeEventListener('keydown', handleEscape);
        };
    }, []);

    const handleLogoClick = () => {
        resetFilters();
        setInputValue('');
        navigate('/');
    };

    // Initialize and manage theme independently
    useEffect(() => {
        const savedTheme = localStorage.getItem("theme");
        const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
        const shouldBeDark = savedTheme === "dark" || (!savedTheme && prefersDark);

        setIsDark(shouldBeDark);
        document.documentElement.classList.toggle("dark", shouldBeDark);
    }, []);

    const toggleTheme = () => {
        const newIsDark = !isDark;

        // Add class to disable ALL transitions instantly
        document.documentElement.classList.add('theme-changing');

        setIsDark(newIsDark);
        document.documentElement.classList.toggle("dark", newIsDark);
        localStorage.setItem("theme", newIsDark ? "dark" : "light");

        // Remove after a short delay to ensure all changes are applied
        setTimeout(() => {
            document.documentElement.classList.remove('theme-changing');
        }, 50);
    };

    const handleSearch = () => {
        const term = inputValue.toUpperCase().trim();
        setSearchTerm(term);
        // If searching from anywhere other than the home page, navigate to home (Screener)
        if (location.pathname !== '/') {
            navigate('/');
        }
    };

    const handleKeyPress = (e: React.KeyboardEvent) => {
        if (e.key === 'Enter') {
            handleSearch();
        }
    };

    const handleClear = () => {
        setInputValue('');
        setSearchTerm('');
    };

    const handleLanguageChange = (lang: Language) => {
        setLanguage(lang);
        setIsLanguageOpen(false);
    };

    const handleCurrencyChange = (curr: Currency) => {
        setCurrency(curr);
        setIsCurrencyOpen(false);
    };

    const currencyOptions = (['VND', 'RMB', 'TWD', 'USD'] as Currency[])
        .filter((curr) => curr === 'VND' || Boolean(rates[curr]));

    return (
        <header className="sticky top-0 z-50 bg-card border-b border-border/50 backdrop-blur-sm">
            <div className="flex items-center h-auto min-h-16 flex-wrap px-8 lg:px-6 py-2 gap-2 justify-between">
                {/* Logo - Clickable, navigates to home and resets filters */}
                <div
                    className="flex items-center gap-2 cursor-pointer hover:opacity-80 transition-opacity shrink-0"
                    onClick={handleLogoClick}
                    role="button"
                    aria-label="Go to home page"
                >
                    <BrandLogo showText={false} imageClassName="h-8 w-8" />
                    <span className="font-semibold text-foreground inline">越股小潘</span>
                </div>

                {/* Global Search */}
                <div className="flex-1 max-w-[120px] sm:max-w-md min-w-[50px]">
                    <div className="relative">
                        <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
                        <input
                            type="text"
                            placeholder={t('screener.ui.searchPlaceholder', language) || "Tìm theo mã cổ phiếu (nhấn Enter)..."}
                            value={inputValue}
                            onChange={(e) => setInputValue(e.target.value.toUpperCase())}
                            onKeyPress={handleKeyPress}
                            className="w-full h-9 pl-10 pr-9 rounded-lg bg-secondary/50 border border-border/50 text-sm placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary transition-all"
                        />
                        {(inputValue || searchTerm) && (
                            <button
                                onClick={handleClear}
                                className="absolute right-2 top-1/2 -translate-y-1/2 w-5 h-5 rounded-md flex items-center justify-center hover:bg-secondary transition-colors"
                                aria-label="Clear search"
                            >
                                <X className="w-3.5 h-3.5 text-muted-foreground" />
                            </button>
                        )}
                    </div>
                </div>

                {/* Navigation Items */}
                <nav className="flex items-center gap-0.5 shrink-0">
                    <Link
                        to="/market"
                        className={`px-1.5 sm:px-3 py-1.5 rounded-md text-xs sm:text-sm font-medium transition-colors whitespace-nowrap ${location.pathname === '/market'
                            ? "bg-accent text-accent-foreground"
                            : "text-muted-foreground hover:text-foreground hover:bg-secondary/50"
                            }`}
                    >
                        {t('nav.market', language) || 'Market'}
                    </Link>
                    <Link
                        to={`/stocks/${lastViewedTicker || 'FPT'}`}
                        className={`px-1.5 sm:px-3 py-1.5 rounded-md text-xs sm:text-sm font-medium transition-colors whitespace-nowrap ${location.pathname.startsWith('/stocks/')
                            ? "bg-accent text-accent-foreground"
                            : "text-muted-foreground hover:text-foreground hover:bg-secondary/50"
                            }`}
                    >
                        {t('nav.company', language) || 'Company'}
                    </Link>
                    <Link
                        to="/screener"
                        className={`px-1.5 sm:px-3 py-1.5 rounded-md text-xs sm:text-sm font-medium transition-colors whitespace-nowrap ${location.pathname === '/screener' || location.pathname === '/'
                            ? "bg-accent text-accent-foreground"
                            : "text-muted-foreground hover:text-foreground hover:bg-secondary/50"
                            }`}
                    >
                        {t('nav.screener', language) || 'Screener'}
                    </Link>
                    <Link
                        to="/statistics"
                        className={`px-1.5 sm:px-3 py-1.5 rounded-md text-xs sm:text-sm font-medium transition-colors whitespace-nowrap ${location.pathname === '/statistics'
                            ? "bg-accent text-accent-foreground"
                            : "text-muted-foreground hover:text-foreground hover:bg-secondary/50"
                            }`}
                    >
                        {t('nav.statistics', language) || 'Statistics'}
                    </Link>
                    <Link
                        to="/macro"
                        className={`px-1.5 sm:px-3 py-1.5 rounded-md text-xs sm:text-sm font-medium transition-colors whitespace-nowrap ${location.pathname === '/macro'
                            ? "bg-accent text-accent-foreground"
                            : "text-muted-foreground hover:text-foreground hover:bg-secondary/50"
                            }`}
                    >
                        {t('nav.macro', language) || 'Macro'}
                    </Link>
                    <Link
                        to="/policy"
                        className={`px-1.5 sm:px-3 py-1.5 rounded-md text-xs sm:text-sm font-medium transition-colors whitespace-nowrap ${location.pathname === '/policy'
                            ? "bg-accent text-accent-foreground"
                            : "text-muted-foreground hover:text-foreground hover:bg-secondary/50"
                            }`}
                    >
                        {t('nav.policy', language) || 'Policy'}
                    </Link>
                    <Link
                        to="/about"
                        className={`px-1.5 sm:px-3 py-1.5 rounded-md text-xs sm:text-sm font-medium transition-colors whitespace-nowrap ${location.pathname === '/about'
                            ? "bg-accent text-accent-foreground"
                            : "text-muted-foreground hover:text-foreground hover:bg-secondary/50"
                            }`}
                    >
                        {t('nav.aboutMe', language) || 'About me'}
                    </Link>
                </nav>
                {/* Currency Selector + Language Selector + Theme Toggle */}
                <div className="flex items-center gap-0.5 sm:gap-2 ml-auto shrink-0">
                    {/* Currency Selector */}
                    <div className="relative" ref={currencyMenuRef}>
                        <button
                            type="button"
                            onClick={() => {
                                setIsCurrencyOpen((prev) => !prev);
                                setIsLanguageOpen(false);
                            }}
                            className="h-8 sm:h-9 px-1 sm:px-3 rounded-lg flex items-center gap-1 focus:bg-secondary/50 hover:bg-secondary/50 transition-colors border border-border/50"
                            aria-label="Select currency"
                            aria-expanded={isCurrencyOpen}
                            aria-haspopup="menu"
                        >
                            <span className="text-[10px] sm:text-sm font-medium text-muted-foreground">{CURRENCIES[currency].symbol}</span>
                            <span className="text-sm font-medium inline">{CURRENCIES[currency].displayCode}</span>
                        </button>

                        {/* Currency Dropdown */}
                        <div
                            className={`absolute left-0 top-full mt-1 transition-all duration-150 z-50 ${isCurrencyOpen ? 'opacity-100 visible' : 'opacity-0 invisible pointer-events-none'}`}
                        >
                            <div className="bg-card border border-border/50 rounded-lg shadow-lg py-1 min-w-[160px]">
                                {currencyOptions.map((curr) => (
                                    <button
                                        type="button"
                                        key={curr}
                                        onClick={() => handleCurrencyChange(curr)}
                                        className={`w-full px-4 py-2 text-sm text-left hover:bg-secondary/50 transition-colors flex items-center gap-2 ${currency === curr ? 'bg-secondary/30' : ''
                                            }`}
                                    >
                                        <span className="text-base font-medium w-12">{CURRENCIES[curr].symbol}</span>
                                        <span className="flex-1">{CURRENCIES[curr].nativeName}</span>
                                        <span className="text-xs text-muted-foreground">{CURRENCIES[curr].displayCode}</span>
                                        {currency === curr && (
                                            <Check className="w-3.5 h-3.5 text-primary" />
                                        )}
                                    </button>
                                ))}
                            </div>
                        </div>
                    </div>

                    {/* Language Selector */}
                    <div className="relative" ref={languageMenuRef}>
                        <button
                            type="button"
                            onClick={() => {
                                setIsLanguageOpen((prev) => !prev);
                                setIsCurrencyOpen(false);
                            }}
                            className="h-8 sm:h-9 px-1 sm:px-3 rounded-lg flex items-center gap-1 focus:bg-secondary/50 hover:bg-secondary/50 transition-colors border border-border/50"
                            aria-label="Select language"
                            aria-expanded={isLanguageOpen}
                            aria-haspopup="menu"
                        >
                            <Globe className="w-3.5 h-3.5 sm:w-4 sm:h-4 text-muted-foreground" />
                            <span className="text-sm font-medium inline">{LANGUAGES[language].nativeName}</span>
                        </button>

                        {/* Language Dropdown */}
                        <div
                            className={`absolute left-0 top-full mt-1 transition-all duration-150 z-50 ${isLanguageOpen ? 'opacity-100 visible' : 'opacity-0 invisible pointer-events-none'}`}
                        >
                            <div className="bg-card border border-border/50 rounded-lg shadow-lg py-1 min-w-[140px]">
                                {LANGUAGE_CODES.map((lang) => (
                                    <button
                                        type="button"
                                        key={lang}
                                        onClick={() => handleLanguageChange(lang)}
                                        className={`w-full px-4 py-2 text-sm text-left hover:bg-secondary/50 transition-colors flex items-center gap-2 ${language === lang ? 'bg-secondary/30' : ''
                                            }`}
                                    >
                                        <FlagIcon code={LANGUAGES[lang].countryCode} size={20} />
                                        <span className="flex-1">{LANGUAGES[lang].nativeName}</span>
                                        {language === lang && (
                                            <Check className="w-3.5 h-3.5 text-primary" />
                                        )}
                                    </button>
                                ))}
                            </div>
                        </div>
                    </div>

                    {/* Theme Toggle */}
                    <button
                        onClick={toggleTheme}
                        className="w-8 h-8 sm:w-9 sm:h-9 rounded-lg flex items-center justify-center hover:bg-secondary/50 transition-colors"
                        aria-label="Toggle theme"
                    >
                        {isDark ? (
                            <Sun className="w-3.5 h-3.5 sm:w-4 sm:h-4 text-muted-foreground" />
                        ) : (
                            <Moon className="w-3.5 h-3.5 sm:w-4 sm:h-4 text-muted-foreground" />
                        )}
                    </button>

                    {/* User Menu */}
                    <UserMenu />
                </div>
            </div>
        </header>
    );
}
