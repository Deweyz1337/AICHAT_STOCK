import { useEffect, useState } from 'react'

type ResearchRequest = {
    question: string
    entity_ids: string[]
    as_of: string
    period_start: string
    period_end: string
}

type Props = {
    principalId: string
    csrfToken: string
    request: ResearchRequest
}

type JobStatus = {
    job: { state: string; cancel_requested: boolean }
    sequence: number
    error_code: string | null
}

const labels: Record<string, string> = {
    queued: 'Đang chờ', running: 'Đang nghiên cứu', validating: 'Đang kiểm chứng',
    publishing: 'Đang lưu báo cáo', completed: 'Đã hoàn tất', failed: 'Không hoàn tất',
    cancelled: 'Đã hủy', expired: 'Hết thời hạn',
}
const terminal = new Set(['completed', 'failed', 'cancelled', 'expired'])

// Prepared for the main Chat surface after positive live research acceptance.
// The server remains the authority for owner scope and source permissions.
export function ResearchJobCard(props: Props) {
    return <OwnedResearchJobCard key={props.principalId} {...props} />
}

function OwnedResearchJobCard({ principalId, csrfToken, request }: Props) {
    const storageKey = `r4-research-job:${principalId}`
    const [jobId, setJobId] = useState<string | null>(() => localStorage.getItem(storageKey))
    const [status, setStatus] = useState<JobStatus | null>(null)
    const [report, setReport] = useState('')
    const [available, setAvailable] = useState(false)
    const [message, setMessage] = useState('Đang kiểm tra khả dụng…')
    const [busy, setBusy] = useState(false)

    async function api(path: string, init: RequestInit = {}, signal?: AbortSignal) {
        const response = await fetch(path, { ...init, signal, credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken } })
        const data = await response.json()
        if (!response.ok) throw new Error(data.error_code || 'request_failed')
        return data
    }

    useEffect(() => {
        const controller = new AbortController()
        fetch('/api/v2/ai/research-capabilities', { credentials: 'same-origin', signal: controller.signal })
            .then(response => response.ok ? response.json() : Promise.reject())
            .then(data => {
                setAvailable(data.enabled === true && data.live_enabled === true)
                setMessage(data.unavailable_reason === 'provider_quota_exhausted'
                    ? 'Mô hình tạm hết hạn mức; nghiên cứu trước đó vẫn được lưu.'
                    : data.live_enabled ? 'Nghiên cứu dữ kiện từ nguồn đã được kiểm chứng.' : 'Nghiên cứu chưa sẵn sàng.')
            })
            .catch(() => { if (!controller.signal.aborted) setMessage('Nghiên cứu chưa sẵn sàng.') })
        return () => controller.abort()
    }, [])

    useEffect(() => {
        if (!jobId) return
        const controller = new AbortController()
        let timer: ReturnType<typeof setTimeout> | undefined
        let cursor = 0
        const poll = async () => {
            try {
                const path = `/api/v2/ai/research-jobs/${encodeURIComponent(jobId)}`
                const next = await api(`${path}?after=${cursor}`, {}, controller.signal) as JobStatus
                if (controller.signal.aborted) return
                setStatus(next)
                cursor = next.sequence
                if (next.job.state === 'completed') {
                    const artifact = await api(`${path}/artifact`, {}, controller.signal)
                    if (!controller.signal.aborted) setReport(String(artifact.rendered_text))
                } else if (!terminal.has(next.job.state)) {
                    timer = setTimeout(poll, 2000)
                }
            } catch {
                if (!controller.signal.aborted) {
                    setMessage('Chưa lấy được trạng thái. Hệ thống sẽ thử lại.')
                    timer = setTimeout(poll, 5000)
                }
            }
        }
        void poll()
        return () => { controller.abort(); clearTimeout(timer) }
    }, [jobId, csrfToken])

    async function start() {
        setBusy(true)
        try {
            const id = crypto.randomUUID()
            const data = await api('/api/v2/ai/research-jobs', { method: 'POST', body: JSON.stringify({
                schema_version: 'research-request/v1', request_id: id, idempotency_key: id, ...request,
                answer_kind: 'factual_memo', horizon_months: null, locale: 'vi', timezone: 'Asia/Ho_Chi_Minh',
            }) })
            setStatus(null); setReport(''); setJobId(data.job_id)
            localStorage.setItem(storageKey, data.job_id)
        } catch (error) {
            setMessage(error instanceof Error && error.message === 'provider_quota_exhausted'
                ? 'Mô hình tạm hết hạn mức.' : 'Chưa tạo được nghiên cứu. Kiểm tra quyền truy cập và thử lại.')
        } finally { setBusy(false) }
    }

    async function cancel() {
        if (!jobId) return
        setBusy(true)
        try {
            await api(`/api/v2/ai/research-jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST' })
            setMessage('Đã yêu cầu hủy; đang đối soát các bước đã thực hiện.')
        } catch { setMessage('Chưa gửi được yêu cầu hủy. Trạng thái nghiên cứu vẫn được lưu.') }
        finally { setBusy(false) }
    }

    return <section aria-label="Nghiên cứu" className="rounded-lg border border-white/10 p-3 text-sm">
        <p>{message}</p>
        {status && <p role="status">{status.job.cancel_requested && !terminal.has(status.job.state)
            ? 'Đã yêu cầu hủy; đang đối soát.' : labels[status.job.state] || 'Đang xử lý'}</p>}
        <div className="mt-2 flex gap-2">
            <button type="button" disabled={!available || busy} onClick={() => void start()}>Tạo báo cáo nghiên cứu</button>
            <button type="button" disabled={busy || !status || terminal.has(status.job.state) || status.job.cancel_requested}
                onClick={() => void cancel()}>Yêu cầu hủy</button>
        </div>
        {report && <pre className="mt-3 whitespace-pre-wrap break-words font-sans">{report}</pre>}
    </section>
}
