import { useEffect, useMemo, useState } from 'react'

import {
    Bot,
    Check,
    CheckCircle2,
    ChevronDown,
    ChevronRight,
    Clock3,
    Crown,
    Info,
    Minus,
    RefreshCw,
    ShieldAlert,
    Sparkles,
    XCircle,
} from 'lucide-react'

import type { AiAnalysisEvent, AiModelProfileOption } from '../../lib/api/aiAnalysis'
import { formatTranslation, getLanguageLocale, t, type Language } from '../../lib/store/languageStore'
import {
    useAiAnalyses,
    useAiAnalysisComparison,
    useAiAnalysisEvents,
    useAiAnalysisResult,
    useAiAnalysisRun,
    useAiCapabilities,
    useCreateAiAnalysis,
} from '../../lib/hooks/useAiAnalysis'
import { useAiDisclaimer } from '../../lib/hooks/useAiRisk'
import { useQueryClient } from '@tanstack/react-query'
import { CompanyAiAnalysisComparison } from './CompanyAiAnalysisComparison'

interface CompanyAiAnalysisSectionProps {
    ticker: string
    language: Language
}

const SECTION_ORDER = [
    'market',
    'technical',
    'news',
    'fundamentals',
    'financials',
    'market_rules',
    'brief',
    'research_debate',
    'risk_debate',
    'investment_plan',
    'final',
] as const

function latestProgress(events: Array<{ progress: number }>) {
    return events.length ? events[events.length - 1].progress : 0
}

function eventTitle(event: AiAnalysisEvent, text: (key: string, fallback: string) => string) {
    const key = (event.payload?.title_key as string) || ''
    if (key) {
        const translated = text(key, '')
        if (translated) return translated
    }
    const typeKeyMap: Record<string, string> = {
        'run.queued': 'aiAnalysis.phase.queued',
        queued: 'aiAnalysis.phase.queued',
        'run.running': 'aiAnalysis.phase.running',
        running: 'aiAnalysis.phase.running',
        'phase.prefetch.started': 'aiAnalysis.phase.prefetch',
        'phase.prefetch.completed': 'aiAnalysis.phase.prefetchDone',
        'phase.market.started': 'aiAnalysis.phase.market',
        'phase.market.completed': 'aiAnalysis.phase.marketDone',
        'phase.news.started': 'aiAnalysis.phase.news',
        'phase.news.completed': 'aiAnalysis.phase.newsDone',
        'phase.fundamentals.started': 'aiAnalysis.phase.fundamentals',
        'phase.fundamentals.completed': 'aiAnalysis.phase.fundamentalsDone',
        'phase.briefing.completed': 'aiAnalysis.phase.briefing',
        'phase.debate.bull': 'aiAnalysis.phase.debateBull',
        'phase.debate.bear': 'aiAnalysis.phase.debateBear',
        'phase.manager': 'aiAnalysis.phase.manager',
        'phase.trader': 'aiAnalysis.phase.trader',
        'phase.portfolio': 'aiAnalysis.phase.portfolio',
        'run.completed': 'aiAnalysis.phase.completed',
        completed: 'aiAnalysis.phase.completed',
        'run.failed': 'aiAnalysis.phase.failed',
        failed: 'aiAnalysis.phase.failed',
    }
    const mapped = typeKeyMap[event.event_type]
    if (mapped) {
        const translated = text(mapped, '')
        if (translated) return translated
    }
    return event.message || event.event_type
}

function formatLimit(
    profile: AiModelProfileOption | undefined,
    language: Language,
    text: (key: string, fallback: string) => string,
    fallback: string,
) {
    if (!profile || typeof profile.daily_run_limit !== 'number') return fallback
    const daily = profile.daily_run_limit
    const monthly = typeof profile.monthly_run_limit === 'number' ? profile.monthly_run_limit : null
    if (monthly != null) {
        const formatted = formatTranslation('aiAnalysis.limitsFormat', language, { daily, monthly })
        return formatted || `${daily}/day, ${monthly}/mo`
    }
    const formatted = formatTranslation('aiAnalysis.limitsFormatDailyOnly', language, { daily })
    return formatted || text('aiAnalysis.limits', fallback)
}

function statusLabel(status: string | undefined, text: (key: string, fallback: string) => string) {
    if (!status) return ''
    const key = `aiAnalysis.status.${status.toLowerCase()}`
    return text(key, status.toUpperCase())
}

function tierLabel(tier: string | undefined, text: (key: string, fallback: string) => string) {
    if (!tier) return ''
    const normalized = tier.toLowerCase()
    if (normalized === 'low') return text('aiAnalysis.tier.low', 'Free')
    if (normalized === 'premium') return text('aiAnalysis.tier.premium', 'Premium')
    return tier.toUpperCase()
}

function decisionLabel(label: string | undefined | null, text: (key: string, fallback: string) => string) {
    if (!label) return ''
    const normalized = label.trim().toUpperCase().replace(/\s+/g, '_')
    const key = `aiAnalysis.decision.${normalized}`
    return text(key, label)
}

function errorDisplayMessage(
    errorCode: string | undefined,
    errorMessage: string | undefined,
    text: (key: string, fallback: string) => string,
) {
    if (errorCode) {
        const translated = text(`aiAnalysis.error.${errorCode}`, '')
        if (translated) return translated
    }
    return errorMessage || text('aiAnalysis.failed', 'Analysis failed.')
}

function FreePremiumCompareTable({
    freeProfile,
    premiumProfile,
    language,
    text,
}: {
    freeProfile?: AiModelProfileOption
    premiumProfile?: AiModelProfileOption
    language: Language
    text: (key: string, fallback: string) => string
}) {
    const freeDebate = freeProfile?.max_debate_rounds ?? 1
    const freeRisk = freeProfile?.max_risk_discuss_rounds ?? 1
    const premiumDebate = premiumProfile?.max_debate_rounds
    const premiumRisk = premiumProfile?.max_risk_discuss_rounds

    const rows: Array<{ feature: string; free: string; premium: string; freeYes?: boolean; premiumYes?: boolean }> = [
        {
            feature: text('aiAnalysis.feature.clawData', 'CLAW market data (VN)'),
            free: text('aiAnalysis.tierCompare.included', 'Yes'),
            premium: text('aiAnalysis.tierCompare.included', 'Yes'),
            freeYes: true,
            premiumYes: true,
        },
        {
            feature: text('aiAnalysis.feature.marketNewsFunda', 'Market, news, and fundamentals'),
            free: text('aiAnalysis.tierCompare.included', 'Yes'),
            premium: text('aiAnalysis.tierCompare.included', 'Yes'),
            freeYes: true,
            premiumYes: true,
        },
        {
            feature: text('aiAnalysis.feature.vnMacroPack', 'VN macro context pack'),
            free: text('aiAnalysis.tierCompare.included', 'Yes'),
            premium: text('aiAnalysis.tierCompare.included', 'Yes'),
            freeYes: true,
            premiumYes: true,
        },
        {
            feature: text('aiAnalysis.feature.stepTimeline', 'Step-by-step timeline'),
            free: text('aiAnalysis.tierCompare.included', 'Yes'),
            premium: text('aiAnalysis.tierCompare.included', 'Yes'),
            freeYes: true,
            premiumYes: true,
        },
        {
            feature: text('aiAnalysis.tierCompare.graphPath', 'Analysis path'),
            free: text('aiAnalysis.tierCompare.graphFree', 'Brief debate (lighter)'),
            premium: text('aiAnalysis.tierCompare.graphPremium', 'Full multi-agent'),
        },
        {
            feature: text('aiAnalysis.feature.multiAgentDebate', 'Multi-agent debate'),
            free: text('aiAnalysis.tierCompare.limited', 'Basic'),
            premium: text('aiAnalysis.tierCompare.deeper', 'Deeper'),
        },
        {
            feature: text('aiAnalysis.debateRounds', 'Debate rounds'),
            free: String(freeDebate),
            premium: premiumDebate != null ? String(premiumDebate) : text('aiAnalysis.tierCompare.deeper', 'Deeper'),
        },
        {
            feature: text('aiAnalysis.tierCompare.riskRounds', 'Risk discussion rounds'),
            free: String(freeRisk),
            premium: premiumRisk != null ? String(premiumRisk) : text('aiAnalysis.tierCompare.deeper', 'Deeper'),
        },
        {
            feature: text('aiAnalysis.tierCompare.models', 'LLM models'),
            free: text(
                'aiAnalysis.feature.standardModels',
                'DeepSeek V4 Flash, HY3 Standard, MiMo V2.5',
            ),
            premium: text(
                'aiAnalysis.feature.premiumModels',
                'ChatGPT 5.5, Grok 4.5',
            ),
        },
        {
            feature: text('aiAnalysis.tierCompare.newsDepth', 'News search depth (AnySearch)'),
            free: text('aiAnalysis.tierCompare.newsFree', '1 query'),
            premium: text('aiAnalysis.tierCompare.newsPremium', 'Up to 3 queries'),
        },
        {
            feature: text('aiAnalysis.limits', 'Limits'),
            free: formatLimit(freeProfile, language, text, '—'),
            premium: text(
                'aiAnalysis.tierCompare.limitsPremium',
                '10 runs/day, 300 runs/month',
            ),
        },
    ]

    return (
        <div className="overflow-x-auto border-t border-[#2a2a2a]">
            <table className="w-full min-w-[480px] text-left text-xs sm:text-sm">
                <thead>
                    <tr className="border-b border-[#2a2a2a] bg-[#111111]">
                        <th className="px-3 py-2.5 font-semibold text-muted-foreground">
                            {text('aiAnalysis.tierCompare.feature', 'Feature')}
                        </th>
                        <th className="px-3 py-2.5 font-semibold text-foreground">
                            {text('aiAnalysis.tierCompare.standard', 'Free')}
                            {freeProfile?.name ? (
                                <span className="ml-1 font-normal text-muted-foreground">· {freeProfile.name}</span>
                            ) : null}
                        </th>
                        <th className="px-3 py-2.5 font-semibold text-[#ffb800]">
                            <span className="inline-flex items-center gap-1">
                                <Crown className="h-3.5 w-3.5" />
                                {text('aiAnalysis.tierCompare.premium', 'Premium')}
                            </span>
                            {premiumProfile?.name ? (
                                <span className="ml-1 font-normal text-muted-foreground">· {premiumProfile.name}</span>
                            ) : null}
                        </th>
                    </tr>
                </thead>
                <tbody>
                    {rows.map((row) => (
                        <tr key={row.feature} className="border-b border-[#2a2a2a]/80 last:border-0">
                            <td className="px-3 py-2 text-muted-foreground">{row.feature}</td>
                            <td className="px-3 py-2 text-foreground">
                                <span className="inline-flex items-start gap-1.5">
                                    {row.freeYes ? (
                                        <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                                    ) : (
                                        <Minus className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#666]" />
                                    )}
                                    <span>{row.free}</span>
                                </span>
                            </td>
                            <td className="px-3 py-2 text-foreground">
                                <span className="inline-flex items-start gap-1.5">
                                    {row.premiumYes !== false ? (
                                        <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#ffb800]" />
                                    ) : (
                                        <Minus className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#666]" />
                                    )}
                                    <span>{row.premium}</span>
                                </span>
                            </td>
                        </tr>
                    ))}
                </tbody>
            </table>
            {!premiumProfile && (
                <p className="border-t border-[#2a2a2a] px-3 py-2 text-xs text-muted-foreground">
                    {text('aiAnalysis.tierCompare.locked', 'Requires entitlement / email verification')}
                </p>
            )}
        </div>
    )
}

export function CompanyAiAnalysisSection({ ticker, language }: CompanyAiAnalysisSectionProps) {
    const queryClient = useQueryClient()
    const capabilities = useAiCapabilities()
    const disclaimer = useAiDisclaimer()
    const analyses = useAiAnalyses(ticker)
    const createRun = useCreateAiAnalysis()
    const [selectedProfileKey, setSelectedProfileKey] = useState<string | null>(null)
    // Collapse explainers by default so live progress + partial results stay above the fold.
    const [howOpen, setHowOpen] = useState(false)
    const [tierOpen, setTierOpen] = useState(false)
    const [timelineOpen, setTimelineOpen] = useState(true)
    const [openSections, setOpenSections] = useState<Record<string, boolean>>({})
    const [showFullReport, setShowFullReport] = useState(false)

    const currentRunId = createRun.data?.id || analyses.data?.[0]?.id
    const run = useAiAnalysisRun(currentRunId)
    const events = useAiAnalysisEvents(currentRunId)
    const runStatus = run.data?.status
    // Poll result as soon as we have a run id (do not wait for status hydrate).
    const resultEnabled = Boolean(currentRunId)
    const result = useAiAnalysisResult(currentRunId, resultEnabled, {
        pollWhileActive: !runStatus || runStatus === 'queued' || runStatus === 'running',
    })
    const comparison = useAiAnalysisComparison(ticker)
    const text = (key: string, fallback: string) => t(key, language) || fallback
    const progress = latestProgress(events.data || [])
    const isActive = run.data?.status === 'queued' || run.data?.status === 'running'
    const canStart = Boolean(disclaimer.data?.accepted) && !createRun.isPending && !isActive
    const modelAccess = capabilities.data?.model_access
    const availableProfiles = useMemo(() => modelAccess?.available_profiles || [], [modelAccess?.available_profiles])
    const selectedProfile = availableProfiles.find((profile) => profile.key === selectedProfileKey)
        || availableProfiles.find((profile) => profile.key === modelAccess?.profile_key)
        || availableProfiles[0]

    const standardProfile = availableProfiles.find((p) => p.tier === 'low') || availableProfiles[0]
    const premiumProfile = availableProfiles.find((p) => p.tier === 'premium')

    useEffect(() => {
        if (!availableProfiles.length) return
        if (!selectedProfileKey || !availableProfiles.some((profile) => profile.key === selectedProfileKey)) {
            setSelectedProfileKey(modelAccess?.profile_key || availableProfiles[0].key)
        }
    }, [availableProfiles, modelAccess?.profile_key, selectedProfileKey])

    // When timeline advances (phase completed), refresh partial result immediately.
    useEffect(() => {
        if (!currentRunId || !events.data?.length) return
        const hasSectionProgress = events.data.some(
            (e) =>
                e.event_type.includes('.completed')
                || e.event_type.includes('debate')
                || e.event_type.includes('briefing')
                || e.event_type.includes('portfolio')
                || Boolean(e.payload?.section_key)
                || Boolean(e.payload?.partial),
        )
        if (hasSectionProgress) {
            void queryClient.invalidateQueries({ queryKey: ['ai-analysis-result', currentRunId] })
        }
    }, [events.data, currentRunId, queryClient])

    // Auto-open newly arrived report sections so users see content without clicking.
    useEffect(() => {
        const sectionsMap = result.data?.report_sections
        if (!sectionsMap) return
        setOpenSections((prev) => {
            const next = { ...prev }
            let changed = false
            for (const key of SECTION_ORDER) {
                if (sectionsMap[key] && prev[key] === undefined) {
                    next[key] = true
                    changed = true
                }
            }
            return changed ? next : prev
        })
    }, [result.data?.report_sections])

    const handleAccept = () => disclaimer.accept.mutate()
    const handleStart = () => createRun.mutate({
        ticker,
        market: 'VN',
        analysts: ['market', 'news', 'fundamentals'],
        model_profile_key: selectedProfile?.key,
    })
    const createError = createRun.error as { response?: { data?: { error?: { code?: string; message?: string } } } } | null
    const createErrorMessage = createError?.response?.data?.error?.message
    const downgradeReason = modelAccess?.downgrade_reason
    const downgradeText = downgradeReason === 'EMAIL_NOT_VERIFIED'
        ? text('aiAnalysis.emailVerificationRequired', 'Verify your email to use premium models.')
        : downgradeReason === 'GUEST'
            ? text('aiAnalysis.guestModel', 'Guest access uses the standard model.')
            : null

    const sections = result.data?.report_sections || {}
    const hasSections = SECTION_ORDER.some((key) => Boolean(sections[key]))

    const toggleSection = (key: string) => {
        setOpenSections((prev) => ({ ...prev, [key]: !prev[key] }))
    }

    return (
        <section className="min-h-[420px] bg-[#111111] text-foreground">
            {/*
              Results-first: page scroll carries long reports; chrome stays compact.
              Attribution sits under the analysis title (not the page AI Tools header).
            */}
            <div className="flex flex-col gap-3">
                {/* Compact header: title + attribution + run controls */}
                <div className="flex flex-col gap-3 border-b border-[#2a2a2a] pb-3 sm:flex-row sm:items-start sm:justify-between">
                    <div className="min-w-0">
                        <div className="flex items-center gap-2 text-sm font-semibold text-[#ffb800]">
                            <Bot className="h-4 w-4" />
                            <span>{text('aiAnalysis.title', 'AI analysis for VN equities')}</span>
                        </div>
                        <h2 className="mt-1.5 text-xl font-bold tracking-wide text-foreground">{ticker}</h2>
                        <p className="mt-1 max-w-3xl text-sm text-muted-foreground">
                            {text('aiAnalysis.subtitle', 'Results use CLAW data and language models. This is not personalized investment advice.')}
                        </p>
                        <p className="mt-1.5 max-w-3xl text-xs leading-relaxed text-[#888]">
                            {text(
                                'aiTools.attribution',
                                'Trading Agents builds on ideas from the open-source TradingAgents project by the Tauric Research team.',
                            )}
                        </p>
                    </div>
                    <div className="flex shrink-0 flex-col items-stretch gap-2 sm:items-end">
                        {availableProfiles.length > 1 ? (
                            <div className="inline-flex flex-wrap gap-0.5 border border-[#2a2a2a] bg-[#151515] p-0.5">
                                {availableProfiles.map((profile) => (
                                    <button
                                        key={profile.key}
                                        type="button"
                                        onClick={() => setSelectedProfileKey(profile.key)}
                                        className={`inline-flex items-center justify-center gap-1 px-3 py-1.5 text-xs font-semibold transition-colors ${selectedProfile?.key === profile.key
                                            ? profile.tier === 'premium'
                                                ? 'border border-[#ffb800]/40 bg-[#ffb800]/20 text-[#ffb800]'
                                                : 'bg-[#e2e2e2] text-black'
                                            : 'text-muted-foreground hover:text-foreground'
                                            }`}
                                    >
                                        {profile.tier === 'premium' && <Crown className="h-3.5 w-3.5" />}
                                        <span>{profile.name}</span>
                                    </button>
                                ))}
                            </div>
                        ) : selectedProfile ? (
                            <div className="inline-flex h-9 items-center justify-center gap-2 border border-[#2a2a2a] bg-[#151515] px-3 text-xs font-semibold text-muted-foreground">
                                {selectedProfile.tier === 'premium' && <Crown className="h-3.5 w-3.5 text-[#ffb800]" />}
                                <span>{selectedProfile.name}</span>
                            </div>
                        ) : null}
                        <button
                            type="button"
                            onClick={handleStart}
                            disabled={!canStart || !selectedProfile}
                            className="inline-flex h-10 items-center justify-center gap-2 border border-[#ffb800]/50 bg-[#ffb800] px-4 text-sm font-bold text-black transition-colors hover:bg-[#ffd45a] disabled:cursor-not-allowed disabled:border-[#3a3a3a] disabled:bg-[#2a2a2a] disabled:text-[#777]"
                        >
                            <Sparkles className="h-4 w-4" />
                            {createRun.isPending ? text('aiAnalysis.starting', 'Starting') : text('aiAnalysis.run', 'Run analysis')}
                        </button>
                    </div>
                </div>

                {/* Secondary chrome: compact collapsible helpers (not competing with results) */}
                <div className="flex flex-wrap items-center gap-2">
                    <button
                        type="button"
                        className="inline-flex items-center gap-1.5 border border-[#2a2a2a] bg-[#151515] px-2.5 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
                        onClick={() => setHowOpen((v) => !v)}
                    >
                        <Info className="h-3.5 w-3.5" />
                        {text('aiAnalysis.howItWorks', 'How AI analysis works')}
                        {howOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                    </button>
                    <button
                        type="button"
                        className="inline-flex items-center gap-1.5 border border-[#2a2a2a] bg-[#151515] px-2.5 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
                        onClick={() => setTierOpen((v) => !v)}
                    >
                        <Crown className="h-3.5 w-3.5" />
                        {text('aiAnalysis.tierCompare', 'Free vs Premium')}
                        {tierOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                    </button>
                </div>
                {howOpen && (
                    <ol className="space-y-1.5 border border-[#2a2a2a] bg-[#151515] px-3 py-2.5 text-xs text-muted-foreground sm:text-sm">
                        <li>1. {text('aiAnalysis.howItWorks.step1', 'Prefetch CLAW data')}</li>
                        <li>2. {text('aiAnalysis.howItWorks.step2', 'Market → News → Fundamentals')}</li>
                        <li>3. {text('aiAnalysis.howItWorks.step3', 'Multi-agent debate')}</li>
                        <li>4. {text('aiAnalysis.howItWorks.step4', 'Manager → Trader → Final')}</li>
                        <li className="pt-0.5 text-[11px] text-[#888]">
                            {text('aiAnalysis.howItWorks.note', 'Depth depends on tier.')}
                        </li>
                    </ol>
                )}
                {tierOpen && (
                    <div className="border border-[#2a2a2a] bg-[#151515]">
                        <FreePremiumCompareTable
                            freeProfile={standardProfile}
                            premiumProfile={premiumProfile}
                            language={language}
                            text={text}
                        />
                    </div>
                )}

                {downgradeText && (
                    <div className="border border-[#2a2a2a] bg-[#151515] px-3 py-2 text-sm text-muted-foreground">
                        {downgradeText}
                    </div>
                )}

                {!disclaimer.data?.accepted && (
                    <div className="border border-amber-500/30 bg-amber-500/10 p-4">
                        <div className="flex items-start gap-3">
                            <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
                            <div className="min-w-0 flex-1">
                                <div className="font-semibold text-amber-200">
                                    {text('aiAnalysis.disclaimerTitle', 'Accept risk notice before using AI')}
                                </div>
                                <p className="mt-1 text-sm text-amber-100/80">
                                    {text('aiAnalysis.disclaimerBody', 'AI analysis can be wrong, incomplete, or stale. You remain responsible for your own investment decisions.')}
                                </p>
                                <button
                                    type="button"
                                    className="mt-3 border border-[#2a2a2a] bg-[#e2e2e2] px-3 py-2 text-sm font-bold text-black disabled:opacity-60"
                                    onClick={handleAccept}
                                    disabled={disclaimer.accept.isPending}
                                >
                                    {text('aiAnalysis.accept', 'I understand and agree')}
                                </button>
                            </div>
                        </div>
                    </div>
                )}

                {createRun.isError && (
                    <div className="border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-200">
                        {createErrorMessage || text('aiAnalysis.createFailed', 'Could not start AI analysis.')}
                    </div>
                )}

                {!run.data && disclaimer.data?.accepted && (
                    <div className="border border-dashed border-[#2a2a2a] px-4 py-10 text-center text-sm text-muted-foreground">
                        {text('aiAnalysis.empty', 'No analysis yet. Accept risk and run analysis.')}
                    </div>
                )}

                {run.data && (
                    <div className="space-y-3">
                        {/* Slim status bar — not competing with report body */}
                        <div className="border border-[#2a2a2a] bg-[#151515] px-3 py-2.5">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                                <div className="flex items-center gap-2 text-sm font-semibold">
                                    {run.data.status === 'completed' && <CheckCircle2 className="h-4 w-4 text-emerald-400" />}
                                    {run.data.status === 'failed' && <XCircle className="h-4 w-4 text-red-400" />}
                                    {isActive && <Clock3 className="h-4 w-4 text-[#ffb800]" />}
                                    <span>{statusLabel(run.data.status, text)}</span>
                                    {isActive && (
                                        <span className="inline-flex items-center gap-1.5 text-xs font-normal text-muted-foreground">
                                            <RefreshCw className="h-3 w-3 animate-spin" />
                                            {text('aiAnalysis.processing', 'Processing')}
                                            {hasSections ? (
                                                <span className="text-amber-300/90">
                                                    · {text('aiAnalysis.partialResults', 'partial — still running')}
                                                </span>
                                            ) : null}
                                        </span>
                                    )}
                                </div>
                                <div className="text-xs text-muted-foreground">
                                    {tierLabel(run.data.model_tier, text)} · {text('aiAnalysis.estimatedCost', 'Estimated cost')}: {run.data.estimated_cost_usd || '0.000000'} USD
                                </div>
                            </div>
                            <div className="mt-2 h-1.5 overflow-hidden bg-[#2a2a2a]">
                                <div className="h-full bg-[#ffb800] transition-all" style={{ width: `${Math.max(0, Math.min(progress, 100))}%` }} />
                            </div>
                        </div>

                        {/* Results primary (wide) + timeline secondary (narrow) */}
                        <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,2.4fr)] lg:items-start">
                            {/* Timeline — secondary, collapsible on small screens */}
                            <aside className="min-w-0 order-2 lg:order-1">
                                <div className="border border-[#2a2a2a] bg-[#151515]">
                                    <button
                                        type="button"
                                        className="flex w-full items-center justify-between px-3 py-2 text-left text-xs font-semibold uppercase tracking-wide text-muted-foreground hover:text-foreground lg:cursor-default"
                                        onClick={() => setTimelineOpen((v) => !v)}
                                    >
                                        <span>{text('aiAnalysis.timeline', 'Analysis timeline')}</span>
                                        <span className="lg:hidden">
                                            {timelineOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                                        </span>
                                    </button>
                                    <div className={`border-t border-[#2a2a2a] px-3 py-2 ${timelineOpen ? 'block' : 'hidden'} lg:block`}>
                                        {(events.data?.length ?? 0) > 0 ? (
                                            <ol className="max-h-[min(40vh,22rem)] space-y-2 overflow-y-auto overscroll-contain pr-1 lg:max-h-[min(70vh,40rem)]">
                                                {(events.data || []).map((event) => (
                                                    <li key={event.id} className="flex gap-2 text-xs">
                                                        <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[#ffb800]/70" />
                                                        <div className="min-w-0 flex-1">
                                                            <div className="font-medium leading-snug text-foreground/90">
                                                                {eventTitle(event, text)}
                                                            </div>
                                                            {event.payload?.summary ? (
                                                                <div className="mt-0.5 line-clamp-3 whitespace-pre-wrap text-[11px] text-muted-foreground">
                                                                    {String(event.payload.summary)}
                                                                </div>
                                                            ) : null}
                                                            <div className="mt-0.5 text-[10px] text-[#666]">
                                                                {new Date(event.created_at).toLocaleString(getLanguageLocale(language))} · {event.progress}%
                                                            </div>
                                                        </div>
                                                    </li>
                                                ))}
                                            </ol>
                                        ) : (
                                            <p className="py-2 text-xs text-muted-foreground">
                                                {text('aiAnalysis.processing', 'Processing')}
                                            </p>
                                        )}
                                    </div>
                                </div>
                            </aside>

                            {/* Results — primary reading surface */}
                            <div className="min-w-0 order-1 lg:order-2">
                                <div className="border border-[#ffb800]/25 bg-[#0d0d0d] shadow-[inset_0_1px_0_0_rgba(255,184,0,0.08)]">
                                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#ffb800]/15 bg-[#151515]/80 px-4 py-3">
                                        <div className="text-sm font-bold tracking-wide text-[#ffb800]">
                                            {text('aiAnalysis.results', 'Results')}
                                            {result.data?.decision_label ? (
                                                <span className="ml-2 font-semibold text-foreground">
                                                    · {decisionLabel(result.data.decision_label, text)}
                                                </span>
                                            ) : null}
                                            {(result.data?.is_partial || (isActive && hasSections)) ? (
                                                <span className="ml-2 text-xs font-normal normal-case tracking-normal text-amber-300">
                                                    ({text('aiAnalysis.partialResults', 'partial — still running')})
                                                </span>
                                            ) : null}
                                        </div>
                                        {result.data?.full_report_markdown ? (
                                            <button
                                                type="button"
                                                className="text-xs text-muted-foreground underline-offset-2 hover:underline"
                                                onClick={() => setShowFullReport((v) => !v)}
                                            >
                                                {text('aiAnalysis.fullReport', 'Full report')}
                                            </button>
                                        ) : null}
                                    </div>

                                    <div className="px-3 py-3 sm:px-4 sm:py-4">
                                        {hasSections ? (
                                            <div className="space-y-3">
                                                {SECTION_ORDER.map((key) => {
                                                    const body = sections[key]
                                                    if (!body) return null
                                                    const open = openSections[key] ?? true
                                                    return (
                                                        <article
                                                            key={key}
                                                            className="border border-[#2a2a2a] bg-[#111111]"
                                                        >
                                                            <button
                                                                type="button"
                                                                className="flex w-full items-center justify-between px-3 py-2.5 text-left text-sm font-semibold sm:px-4"
                                                                onClick={() => toggleSection(key)}
                                                            >
                                                                <span>{text(`aiAnalysis.section.${key}`, key)}</span>
                                                                {open ? <ChevronDown className="h-4 w-4 shrink-0" /> : <ChevronRight className="h-4 w-4 shrink-0" />}
                                                            </button>
                                                            {open && (
                                                                <pre className="whitespace-pre-wrap break-words border-t border-[#2a2a2a] px-3 py-4 font-sans text-[15px] leading-7 text-[#e8e8e8] sm:px-4 sm:text-base sm:leading-7">
                                                                    {body}
                                                                </pre>
                                                            )}
                                                        </article>
                                                    )
                                                })}
                                                {showFullReport && result.data?.full_report_markdown ? (
                                                    <pre className="whitespace-pre-wrap break-words border border-[#2a2a2a] bg-[#111111] p-4 font-sans text-[15px] leading-7 text-[#e8e8e8] sm:text-base">
                                                        {result.data.full_report_markdown}
                                                    </pre>
                                                ) : null}
                                            </div>
                                        ) : (
                                            <div className="border border-dashed border-[#2a2a2a] px-4 py-12 text-center text-sm text-muted-foreground">
                                                {isActive
                                                    ? text(
                                                        'aiAnalysis.waitingFirstSection',
                                                        'Waiting for the first analyst section (Market / News / …). Content appears here as each step finishes.',
                                                    )
                                                    : text('aiAnalysis.empty', 'No analysis yet.')}
                                            </div>
                                        )}
                                    </div>
                                </div>
                            </div>
                        </div>

                        {run.data.status === 'failed' && (
                            <div className="space-y-1 border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-300">
                                <p>
                                    {errorDisplayMessage(run.data.error_code, run.data.error_message, text)}
                                </p>
                                {!result.data && (
                                    <p className="text-xs text-red-200/70">
                                        {text(
                                            'aiAnalysis.failedNoResult',
                                            'No saved report for this run. Fix the error and run again to see step results.',
                                        )}
                                    </p>
                                )}
                            </div>
                        )}
                    </div>
                )}

                <CompanyAiAnalysisComparison results={comparison.data || []} />
            </div>
        </section>
    )
}
