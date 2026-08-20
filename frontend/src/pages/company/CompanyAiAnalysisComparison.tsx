import type { AiAnalysisComparisonItem } from '../../lib/api/aiAnalysis'

export function CompanyAiAnalysisComparison({ results }: { results: AiAnalysisComparisonItem[] }) {
    if (results.length < 2) return null

    return (
        <div className="grid gap-3 lg:grid-cols-2">
            {results.slice(0, 2).map((result) => (
                <section key={result.analysis_run_id} className="border border-[#2a2a2a] bg-[#151515] p-3">
                    <div className="text-xs text-muted-foreground">{result.analysis_date}</div>
                    <div className="mt-1 text-sm font-bold text-[#ffb800]">{result.decision_label}</div>
                    <pre className="mt-3 whitespace-pre-wrap break-words text-xs text-[#e2e2e2]">
                        {result.summary_markdown}
                    </pre>
                </section>
            ))}
        </div>
    )
}
