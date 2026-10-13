import { useCallback, useEffect, useRef, useState } from 'react'
import {
    buildPreparationRequest, getResearchWorkspace, listSourcePreparations, openSourcePreparation,
    preparationIntent, ResearchSourceError, saveSourcePreparation,
    localResearchDate,
    type PreparationRequest, type ResearchWorkspaceContext, type SourceHistory, type SourcePreparation,
} from '../../lib/api/researchSources'
import { useAuthStore } from '../../lib/store/authStore'

const sourceLabels = { ready: 'Đủ bằng chứng', partial: 'Có một phần bằng chứng', empty: 'Chưa có bằng chứng' }
function messageFor(error: unknown): string {
    const code = error instanceof ResearchSourceError ? error.code : ''
    const messages: Record<string, string> = {
        authentication_required: 'Cần đăng nhập lại để xem bộ nguồn.', authorization_changed: 'Quyền truy cập đã thay đổi. Nội dung đã được xóa.',
        source_forbidden: 'Nguồn chưa được cấp quyền hoặc quyền đã thay đổi.', source_changed: 'Nguồn đã thay đổi. Cần chuẩn bị lại.',
        source_expired: 'Bộ nguồn đã hết hạn. Cần chuẩn bị lại.', preparation_quota: 'Đã đạt giới hạn bộ nguồn trong ngày.',
        request_conflict: 'Yêu cầu đang chờ khác với bản đã lưu. Hãy mở lại từ lịch sử.', invalid_response: 'Không thể xác minh bộ nguồn nhận được.',
        invalid_request: 'Chọn từ một đến ba mục tiêu và ngày không trước cuối kỳ.', research_gated: 'Phần chuẩn bị nguồn chưa được bật.',
        integrity_unavailable: 'Trình duyệt chưa hỗ trợ kiểm tra toàn vẹn bộ nguồn.',
        csrf_unavailable: 'Phiên làm việc chưa sẵn sàng. Hãy tải lại trang trước khi chuẩn bị nguồn.',
        request_storage_unavailable: 'Trình duyệt không lưu được mã yêu cầu. Hãy cho phép lưu trữ trước khi chuẩn bị nguồn để có thể thử lại sau khi tải lại trang.',
    }
    return messages[code] || 'Chưa kết nối được nguồn. Có thể thử lại cùng yêu cầu; phần này không gọi mô hình.'
}
function denied(error: unknown): boolean {
    return error instanceof ResearchSourceError && ([401, 403, 404, 410].includes(error.status)
        || ['source_changed', 'source_expired', 'source_forbidden', 'authorization_changed', 'invalid_response'].includes(error.code))
}
function readStored(key: string): string | null {
    try { return localStorage.getItem(key) } catch { return null }
}
function clearStored(key: string) { try { localStorage.removeItem(key) } catch { /* No source bytes are stored. */ } }

export function ResearchSourceWorkspace({ context }: { context: ResearchWorkspaceContext }) {
    const ownerKey = JSON.stringify([context.principal_id, context.scope])
    return <OwnedSourceWorkspace key={ownerKey} context={context} ownerKey={ownerKey} />
}

function OwnedSourceWorkspace({ context, ownerKey }: { context: ResearchWorkspaceContext; ownerKey: string }) {
    const prefix = `r4-source-workspace:v1:${encodeURIComponent(ownerKey)}:`
    const [objectives, setObjectives] = useState<string[]>([])
    const [asOf, setAsOf] = useState(localResearchDate)
    const [source, setSource] = useState<SourcePreparation | null>(null)
    const [history, setHistory] = useState<SourceHistory>({ items: [], next_cursor: null })
    const [busy, setBusy] = useState(false)
    const [message, setMessage] = useState('')
    const [pending, setPending] = useState<PreparationRequest | null>(null)
    const generation = useRef(0)
    const controllers = useRef(new Set<AbortController>())
    const busyRef = useRef(false)
    const sourceGeneration = useRef(0)
    const historyGeneration = useRef(0)

    const controller = useCallback(() => {
        const result = new AbortController(); controllers.current.add(result); return result
    }, [])
    const clearSource = useCallback(() => {
        sourceGeneration.current += 1; historyGeneration.current += 1; setSource(null); clearStored(`${prefix}active`)
    }, [prefix])
    const loadHistory = useCallback(async (signal: AbortSignal, cursor?: string) => {
        const captured = ++historyGeneration.current
        let result: SourceHistory
        try { result = await listSourcePreparations(signal, cursor) } catch (error) {
            if (signal.aborted || captured !== historyGeneration.current) return
            throw error
        }
        if (signal.aborted || captured !== historyGeneration.current) return
        setHistory(previous => ({ items: cursor
            ? [...previous.items, ...result.items].filter((item, index, items) => items.findIndex(other => other.preparation_id === item.preparation_id) === index)
            : result.items, next_cursor: result.next_cursor }))
    }, [])
    const open = useCallback(async (id: string, signal: AbortSignal) => {
        const captured = ++sourceGeneration.current
        // Never display a prior package while a different read is being authorized.
        setSource(null)
        let result: SourcePreparation
        try { result = await openSourcePreparation(context, id, signal) } catch (error) {
            if (signal.aborted || captured !== sourceGeneration.current) return
            throw error
        }
        if (signal.aborted || captured !== sourceGeneration.current) return
        setSource(result)
        try { localStorage.setItem(`${prefix}active`, result.id) } catch { /* Reload restoration is optional. */ }
    }, [context, prefix])

    useEffect(() => {
        const requestController = controller()
        const captured = ++generation.current
        let storedPending: PreparationRequest | null = null
        try {
            const raw = readStored(`${prefix}pending`)
            if (raw && raw.length <= 32_768) {
                const parsed = JSON.parse(raw) as PreparationRequest
                const reconstructed = buildPreparationRequest(context, parsed.objective_ids, parsed.as_of, parsed.idempotency_key)
                if (JSON.stringify(parsed) === JSON.stringify(reconstructed)) storedPending = reconstructed
            }
        } catch { clearStored(`${prefix}pending`) }
        if (storedPending) {
            setPending(storedPending); setObjectives(storedPending.objective_ids); setAsOf(storedPending.as_of)
            setMessage('Có yêu cầu chưa xác nhận. Thử lại để nhận bản đã lưu bằng cùng mã yêu cầu.')
        }
        const restoreId = readStored(`${prefix}active`)
        void (async () => {
            try {
                if (restoreId) await open(restoreId, requestController.signal)
                await loadHistory(requestController.signal)
            } catch (error) {
                if (requestController.signal.aborted || generation.current !== captured) return
                if (denied(error)) { clearSource(); setHistory({ items: [], next_cursor: null }) }
                setMessage(messageFor(error))
            } finally { controllers.current.delete(requestController) }
        })()
        const ownedControllers = controllers.current
        return () => { generation.current += 1; for (const item of ownedControllers) item.abort(); ownedControllers.clear() }
    }, [clearSource, context, controller, loadHistory, open, prefix])

    useEffect(() => {
        if (!source) return
        const id = source.id
        const expiry = setTimeout(clearSource, Math.max(0, Date.parse(source.expiresAt) - Date.now()))
        const refresh = () => {
            if (busyRef.current || document.visibilityState === 'hidden') return
            const item = controller()
            void open(id, item.signal).catch(error => {
                if (item.signal.aborted) return
                clearSource(); setMessage(messageFor(error))
            }).finally(() => controllers.current.delete(item))
        }
        const interval = setInterval(refresh, 60_000)
        window.addEventListener('focus', refresh)
        document.addEventListener('visibilitychange', refresh)
        return () => { clearTimeout(expiry); clearInterval(interval); window.removeEventListener('focus', refresh); document.removeEventListener('visibilitychange', refresh) }
    }, [clearSource, controller, open, source])

    const perform = async (work: (signal: AbortSignal) => Promise<void>) => {
        if (busyRef.current) return
        busyRef.current = true; setBusy(true)
        const item = controller(), captured = generation.current
        try { await work(item.signal) } catch (error) {
            if (item.signal.aborted || captured !== generation.current) return
            if (denied(error)) { clearSource(); setHistory({ items: [], next_cursor: null }) }
            setMessage(messageFor(error))
        } finally {
            controllers.current.delete(item)
            if (!item.signal.aborted && captured === generation.current) { busyRef.current = false; setBusy(false) }
        }
    }
    const prepare = () => void perform(async signal => {
        const captured = ++sourceGeneration.current
        const candidate = buildPreparationRequest(context, objectives, asOf, pending?.idempotency_key || crypto.randomUUID())
        if (pending && preparationIntent(candidate) !== preparationIntent(pending)) throw new ResearchSourceError('request_conflict')
        const payload = pending || candidate
        // Store only request metadata before I/O; never cache evidence or report text.
        try { localStorage.setItem(`${prefix}pending`, JSON.stringify(payload)) } catch {
            throw new ResearchSourceError('request_storage_unavailable')
        }
        setPending(payload)
        const result = await saveSourcePreparation(context, payload, signal)
        if (signal.aborted || captured !== sourceGeneration.current) return
        clearStored(`${prefix}pending`); setPending(null)
        setSource(result)
        try { localStorage.setItem(`${prefix}active`, result.id) } catch { /* Saved package remains in server history. */ }
        setMessage(result.duplicate ? 'Đã mở lại bộ nguồn của cùng yêu cầu.' : 'Đã lưu bộ nguồn. Chưa tạo báo cáo bằng mô hình.')
        await loadHistory(signal)
    })

    if (!context.enabled || !context.scope) return null
    const visibleSource = source && Date.now() < Date.parse(source.expiresAt) ? source : null
    return <section aria-label="Chuẩn bị nguồn R4" className="border-t border-[#2a2a2a] bg-[#111] p-4 text-sm">
        <h3 className="font-semibold text-[#ffb800]">R4 · Chuẩn bị nguồn nghiên cứu</h3>
        <p className="mt-2 text-xs text-muted-foreground">Kiểm tra và lưu bằng chứng; không gọi mô hình. Báo cáo AI cần cấu hình API riêng.</p>
        <p className="mt-2 text-xs text-muted-foreground">{context.scope.entity_ids.join(', ')} · {context.scope.period_start} – {context.scope.period_end}. Quyền và dữ liệu nguồn được kiểm tra khi mở hoặc chuẩn bị.</p>
        <fieldset disabled={busy || !!pending} className="my-3 space-y-2">
            <legend className="mb-2">Chọn từ một đến ba mục tiêu</legend>
            {context.objectives.map(item => <label key={item.objective_id} className="flex items-center gap-2">
                <input type="checkbox" checked={objectives.includes(item.objective_id)}
                    disabled={!objectives.includes(item.objective_id) && objectives.length >= 3}
                    onChange={event => setObjectives(previous => event.target.checked ? [...previous, item.objective_id] : previous.filter(id => id !== item.objective_id))} />
                {item.label} <span className="text-xs text-muted-foreground">({item.period_label})</span>
            </label>)}
            <label className="flex items-center gap-2">Ngày giới hạn dữ liệu <input aria-label="Ngày giới hạn dữ liệu" type="date" min={context.scope.period_end} value={asOf}
                onChange={event => setAsOf(event.target.value)} className="border border-[#333] bg-[#151515] px-2 py-1" /></label>
        </fieldset>
        <button type="button" onClick={prepare} disabled={busy || !objectives.length || asOf < context.scope.period_end}
            className="border border-emerald-500/40 px-3 py-2 text-emerald-200 disabled:opacity-50">{busy ? 'Đang kiểm tra…' : pending ? 'Thử lại cùng yêu cầu' : 'Chuẩn bị nguồn'}</button>
        {message ? <p role="status" className="my-3 text-xs text-amber-100">{message}</p> : null}
        {visibleSource ? <div className="mt-4">
            <p className="font-semibold">{sourceLabels[visibleSource.sourceState]}</p>
            <p className="text-xs text-muted-foreground">Có hiệu lực đến {new Date(visibleSource.expiresAt).toLocaleString('vi-VN')}. Đây là bộ nguồn, chưa phải kết luận nghiên cứu.</p>
            <ul className="my-2 text-xs">{visibleSource.coverage.map(item => <li key={`${item.entity}:${item.objective}`}>{item.entity} · {context.objectives.find(objective => objective.objective_id === item.objective)?.label || item.objective}: {sourceLabels[item.state]}
                {item.missing.length ? ` · Thiếu ${item.missing.map(kind => kind === 'metric' ? 'giá trị số liệu' : 'trích đoạn nguồn').join(' và ')}` : ''}
            </li>)}</ul>
            <pre className="max-h-96 overflow-y-auto whitespace-pre-wrap break-words border border-[#333] p-3 font-sans text-xs">{visibleSource.renderedText}</pre>
        </div> : null}
        <div className="mt-4">
            <h4 className="font-semibold">Bộ nguồn đã lưu</h4>
            <p className="text-xs text-muted-foreground">Lịch sử chỉ là thông tin lưu trữ. Mở lại sẽ kiểm tra quyền và nguồn hiện tại.</p>
            <ul className="mt-2 space-y-2">{history.items.map(item => <li key={item.preparation_id}>
                <button type="button" disabled={busy || item.expired} className="text-left text-xs text-sky-200 disabled:text-muted-foreground"
                    onClick={() => void perform(signal => open(item.preparation_id, signal))}>{item.question} · {item.as_of} {item.expired ? '· Đã hết hạn' : ''}</button>
            </li>)}</ul>
            <button type="button" disabled={busy} className="mt-2 text-xs text-sky-200" onClick={() => void perform(signal => loadHistory(signal))}>Làm mới lịch sử</button>
            {history.next_cursor ? <button type="button" disabled={busy} className="ml-3 text-xs text-sky-200" onClick={() => void perform(signal => loadHistory(signal, history.next_cursor!))}>Xem bộ nguồn trước đó</button> : null}
        </div>
    </section>
}

export function ResearchSourceEntry() {
    const identity = useAuthStore(state => state.user?.id ?? null)
    const authenticated = useAuthStore(state => state.isAuthenticated)
    const [context, setContext] = useState<ResearchWorkspaceContext | null>(null)
    const [expanded, setExpanded] = useState(false)
    useEffect(() => {
        if (!authenticated || identity === null) return
        let active = new AbortController()
        const refresh = () => {
            active.abort(); active = new AbortController(); const owned = active
            setContext(null)
            void getResearchWorkspace(owned.signal).then(value => {
                if (owned.signal.aborted) return
                // The API derives identity; the store can only narrow it.
                if (value.principal_id !== String(identity)) return
                setContext(value.enabled ? value : null)
            }).catch(() => { /* Unconfigured or unauthenticated R4 stays hidden. */ })
        }
        refresh(); window.addEventListener('focus', refresh)
        return () => { active.abort(); window.removeEventListener('focus', refresh) }
    }, [authenticated, identity])
    if (!authenticated || identity === null || !context || context.principal_id !== String(identity)) return null
    return <div>
        <button type="button" aria-expanded={expanded} onClick={() => setExpanded(value => !value)} className="m-3 border border-[#ffb800]/40 px-3 py-1 text-xs text-[#ffb800]">R4 · Nguồn nghiên cứu</button>
        {expanded ? <ResearchSourceWorkspace context={context} /> : null}
    </div>
}
