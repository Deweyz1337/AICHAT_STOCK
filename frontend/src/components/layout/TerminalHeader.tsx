import { useState, useEffect, useRef } from "react";
import { useNavigate, useLocation, Link } from "react-router-dom";
import { Search, X, Globe, Check, ChevronDown } from "lucide-react";
import { UserMenu } from "../auth/UserMenu";
import { FlagIcon } from "../ui/FlagIcon";
import { MobileSearchOverlay } from "./MobileSearchOverlay";
import { useFilterStore } from "../../lib/store/filterStore";
import { useLanguageStore, LANGUAGES, LANGUAGE_CODES, t, type Language } from "../../lib/store/languageStore";
import { useCurrencyStore, CURRENCIES, type Currency } from "../../lib/store/currencyStore";
import { useRecentStore } from "../../lib/store/recentStore";
import { BrandLogo } from "../brand/BrandLogo";

type NavLinkItem = { to: string; label: string; isActive: boolean };

export function TerminalHeader() {
    const navigate = useNavigate();
    const location = useLocation();
    const [inputValue, setInputValue] = useState('');
    const [isMobileSearchOpen, setIsMobileSearchOpen] = useState(false);
    const [isCurrencyOpen, setIsCurrencyOpen] = useState(false);
    const [isLanguageOpen, setIsLanguageOpen] = useState(false);
    const [isNavMoreOpen, setIsNavMoreOpen] = useState(false);
    const currencyMenuRef = useRef<HTMLDivElement | null>(null);
    const languageMenuRef = useRef<HTMLDivElement | null>(null);
    const navMoreRef = useRef<HTMLDivElement | null>(null);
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

    // Update inputValue when searchTerm changes externally
    useEffect(() => {
        setInputValue(searchTerm);
    }, [searchTerm]);

    // Close dropdowns on outside click/touch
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
            if (navMoreRef.current && !navMoreRef.current.contains(target)) {
                setIsNavMoreOpen(false);
            }
        };

        const handleEscape = (event: KeyboardEvent) => {
            if (event.key === 'Escape') {
                setIsCurrencyOpen(false);
                setIsLanguageOpen(false);
                setIsNavMoreOpen(false);
            }
        };

        document.addEventListener('mousedown', handleOutsideInteraction);
        document.addEventListener('touchstart', handleOutsideInteraction, { passive: true });
        document.addEventListener('keydown', handleEscape);
        return () => {
            document.removeEventListener('mousedown', handleOutsideInteraction);
            document.removeEventListener('touchstart', handleOutsideInteraction);
            document.removeEventListener('keydown', handleEscape);
        };
    }, []);

    // Force dark mode on mount (terminal is dark-only)
    useEffect(() => {
        document.documentElement.classList.add("dark");
        localStorage.setItem("theme", "dark");
    }, []);

    const handleLogoClick = () => {
        resetFilters();
        setInputValue('');
        navigate('/market');
    };

    const handleSearch = () => {
        const term = inputValue.toUpperCase().trim();
        if (!term) return;
        setSearchTerm(term);
        navigate(`/stocks/${term}`);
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
    const mobileLanguageLabel = language === 'vi' ? 'VI' : language === 'en' ? 'EN' : language === 'cn' ? '中文' : '繁';

    const primaryNav: NavLinkItem[] = [
        { to: '/market', label: t('nav.market', language) || 'Market', isActive: location.pathname === '/market' || location.pathname === '/' },
        { to: `/stocks/${lastViewedTicker || 'FPT'}`, label: t('nav.company', language) || 'Company', isActive: location.pathname.startsWith('/stocks/') },
        {
            to: '/ai',
            label: t('nav.aiTools', language) || 'AI TOOLS',
            isActive: location.pathname === '/ai' || location.pathname.startsWith('/ai/'),
        },
        { to: '/chart', label: t('nav.chartView', language) || 'Chart', isActive: location.pathname === '/chart' || location.pathname.startsWith('/chart/') },
        { to: '/screener', label: t('nav.screener', language) || 'Screener', isActive: location.pathname === '/screener' },
        { to: '/statistics', label: t('nav.statistics', language) || 'Statistics', isActive: location.pathname === '/statistics' },
    ];
    const secondaryNav: NavLinkItem[] = [
        { to: '/macro', label: t('nav.macro', language) || 'Macro', isActive: location.pathname === '/macro' },
        { to: '/snapshot', label: t('nav.bigSnapshot', language) || 'Big Snapshot', isActive: location.pathname === '/snapshot' },
        { to: '/policy', label: t('nav.policy', language) || 'Policy', isActive: location.pathname === '/policy' },
        { to: '/about', label: t('nav.aboutMe', language) || 'About me', isActive: location.pathname === '/about' },
    ];
    const secondaryActive = secondaryNav.some((link) => link.isActive);

    const navLinkClass = (isActive: boolean) =>
        `flex h-[40px] shrink-0 items-center px-2 text-xs font-medium whitespace-nowrap transition-colors lg:px-3 lg:text-sm ${
            isActive
                ? "border-b-2 border-[#ffb800] text-[#ffdca1]"
                : "text-[#d5c4ab] hover:text-[#e2e2e2]"
        }`;

    return (
        <header className="sticky top-0 z-50 h-[40px] bg-[#121414] border-b border-[#514532] flex items-center px-2 md:px-4 shrink-0">
            {/* Logo */}
            <div
                className="flex items-center gap-1.5 cursor-pointer hover:opacity-80 transition-opacity shrink-0 mr-3"
                onClick={handleLogoClick}
                role="button"
                aria-label={t("aria.home", language)}
            >
                <BrandLogo showText={false} imageClassName="h-7 w-7" />
            </div>

            {/* Navigation — primary always; secondary inline from lg, More dropdown md–lg.
                overflow-x-auto keeps mid-width usable; scrollbar stays visible. */}
            <nav
                className="mr-2 hidden min-w-0 flex-1 items-center gap-0 overflow-x-auto md:flex"
                aria-label={t("nav.main", language) || "Main"}
            >
                {primaryNav.map((link) => (
                    <Link key={link.to} to={link.to} className={navLinkClass(link.isActive)}>
                        {link.label}
                    </Link>
                ))}
                {secondaryNav.map((link) => (
                    <Link
                        key={link.to}
                        to={link.to}
                        className={`${navLinkClass(link.isActive)} hidden xl:flex`}
                    >
                        {link.label}
                    </Link>
                ))}
                <div className="relative shrink-0 xl:hidden" ref={navMoreRef}>
                    <button
                        type="button"
                        className={navLinkClass(secondaryActive || isNavMoreOpen)}
                        aria-expanded={isNavMoreOpen}
                        aria-haspopup="menu"
                        onClick={() => {
                            setIsNavMoreOpen((prev) => !prev);
                            setIsCurrencyOpen(false);
                            setIsLanguageOpen(false);
                        }}
                    >
                        <span>{t("nav.more", language) || "More"}</span>
                        <ChevronDown className={`ml-0.5 h-3.5 w-3.5 transition-transform ${isNavMoreOpen ? "rotate-180" : ""}`} />
                    </button>
                    {isNavMoreOpen && (
                        <div className="absolute left-0 top-full z-50 mt-0.5 min-w-[180px] border border-[#2a2a2a] bg-[#1a1c1c] py-1 shadow-lg">
                            {secondaryNav.map((link) => (
                                <Link
                                    key={link.to}
                                    to={link.to}
                                    onClick={() => setIsNavMoreOpen(false)}
                                    className={`flex w-full items-center px-3 py-2 text-xs transition-colors hover:bg-[#333535] ${
                                        link.isActive ? "bg-[#333535]/50 text-[#ffdca1]" : "text-[#e2e2e2]"
                                    }`}
                                >
                                    {link.label}
                                </Link>
                            ))}
                        </div>
                    )}
                </div>
            </nav>

            {/* Right tools — ml-auto pins VND / lang / search / login flush to the right on mobile. */}
            <div className="ml-auto flex shrink-0 items-center gap-1">
            {/* Search Input — shrink-0 so mid-width scroll happens on nav, not tools */}
            <div className="mr-1 hidden w-[100px] shrink-0 transition-all duration-300 ease-in-out focus-within:w-[180px] md:block lg:w-[120px] lg:focus-within:w-[200px]">
                <div className="relative">
                    <Search className="absolute left-2 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-[#d5c4ab]" />
                    <input
                        type="text"
                        placeholder={t('search.placeholder', language) || "Search..."}
                        value={inputValue}
                        onChange={(e) => setInputValue(e.target.value.toUpperCase())}
                        onKeyPress={handleKeyPress}
                        className="w-full h-7 pl-7 pr-7 bg-[#0a0a0a] border border-[#2a2a2a] text-xs text-[#e2e2e2] placeholder:text-[#d5c4ab]/50 focus:outline-none focus:border-[#ffb800] transition-colors"
                    />
                    {(inputValue || searchTerm) && (
                        <button
                            onClick={handleClear}
                            className="absolute right-1.5 top-1/2 -translate-y-1/2 w-4 h-4 flex items-center justify-center hover:bg-[#333535] transition-colors"
                            aria-label={t("aria.clearSearch", language)}
                        >
                            <X className="w-3 h-3 text-[#d5c4ab]" />
                        </button>
                    )}
                </div>
            </div>

            {/* Currency Selector */}
            <div className="relative" ref={currencyMenuRef}>
                <button
                    type="button"
                    onClick={() => {
                        setIsCurrencyOpen((prev) => !prev);
                        setIsLanguageOpen(false);
                    }}
                    className="flex h-8 items-center gap-1 border border-[#2a2a2a] px-2 transition-colors hover:bg-[#333535] md:h-7 md:px-1.5 lg:px-2"
                    aria-label={t("aria.selectCurrency", language)}
                    aria-expanded={isCurrencyOpen}
                    aria-haspopup="menu"
                >
                    <span className="hidden text-[10px] font-medium text-[#d5c4ab] md:inline lg:text-xs">{CURRENCIES[currency].symbol}</span>
                    <span className="text-[11px] font-semibold text-[#e2e2e2] md:text-xs">{CURRENCIES[currency].displayCode}</span>
                </button>

                {/* Currency Dropdown */}
                <div
                    className={`absolute right-0 top-full mt-0.5 transition-all duration-150 z-50 ${isCurrencyOpen ? 'opacity-100 visible' : 'opacity-0 invisible pointer-events-none'}`}
                >
                    <div className="bg-[#1a1c1c] border border-[#2a2a2a] shadow-lg py-1 min-w-[160px]">
                        {currencyOptions.map((curr) => (
                            <button
                                type="button"
                                key={curr}
                                onClick={() => handleCurrencyChange(curr)}
                                className={`w-full px-3 py-1.5 text-xs text-left hover:bg-[#333535] transition-colors flex items-center gap-2 ${currency === curr ? 'bg-[#333535]/50' : ''
                                    }`}
                            >
                                <span className="text-sm font-medium w-8">{CURRENCIES[curr].symbol}</span>
                                <span className="flex-1 text-[#e2e2e2]">{CURRENCIES[curr].nativeName}</span>
                                <span className="text-[10px] text-[#d5c4ab]">{CURRENCIES[curr].displayCode}</span>
                                {currency === curr && (
                                    <Check className="w-3 h-3 text-[#ffb800]" />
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
                    className="flex h-8 items-center gap-1 border border-[#2a2a2a] px-2 transition-colors hover:bg-[#333535] md:h-7 md:px-1.5 lg:px-2"
                    aria-label={t("aria.selectLanguage", language)}
                    aria-expanded={isLanguageOpen}
                    aria-haspopup="menu"
                >
                    <Globe className="w-3.5 h-3.5 text-[#d5c4ab]" />
                    <span className="text-[11px] font-semibold text-[#e2e2e2] md:hidden">{mobileLanguageLabel}</span>
                    <span className="hidden text-xs font-medium text-[#e2e2e2] md:inline">{LANGUAGES[language].nativeName}</span>
                </button>

                {/* Language Dropdown */}
                <div
                    className={`absolute right-0 top-full mt-0.5 transition-all duration-150 z-50 ${isLanguageOpen ? 'opacity-100 visible' : 'opacity-0 invisible pointer-events-none'}`}
                >
                    <div className="bg-[#1a1c1c] border border-[#2a2a2a] shadow-lg py-1 min-w-[140px]">
                        {LANGUAGE_CODES.map((lang) => (
                            <button
                                type="button"
                                key={lang}
                                onClick={() => handleLanguageChange(lang)}
                                className={`w-full px-3 py-1.5 text-xs text-left hover:bg-[#333535] transition-colors flex items-center gap-2 ${language === lang ? 'bg-[#333535]/50' : ''
                                    }`}
                            >
                                <FlagIcon code={LANGUAGES[lang].countryCode} size={16} />
                                <span className="flex-1 text-[#e2e2e2]">{LANGUAGES[lang].nativeName}</span>
                                {language === lang && (
                                    <Check className="w-3 h-3 text-[#ffb800]" />
                                )}
                            </button>
                        ))}
                    </div>
                </div>
            </div>

            {/* User Menu */}
            <button
                type="button"
                className="mobile-touch-target flex items-center justify-center text-[#d5c4ab] md:hidden"
                aria-label={t("aria.openSearch", language)}
                onClick={() => setIsMobileSearchOpen(true)}
            >
                <Search className="h-5 w-5" />
            </button>

            <div className="shrink-0">
                <UserMenu />
            </div>
            </div>
            <MobileSearchOverlay open={isMobileSearchOpen} onOpenChange={setIsMobileSearchOpen} />
        </header>
    );
}
