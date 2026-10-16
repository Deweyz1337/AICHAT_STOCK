export type ChatRouteMode = 'auto' | 'r2'
export type ChatRoute = 'R1' | 'R2' | 'R3' | 'R4'

export function capabilityForChatRoute(mode: ChatRouteMode): string | undefined {
    return mode === 'r2' ? 'document_explanation' : undefined
}

export function routeForCapability(capabilityId?: string | null): ChatRoute | null {
    if (capabilityId === 'complex_question_answer') return 'R4'
    if (!capabilityId || capabilityId === 'unknown') return null
    if (capabilityId === 'document_explanation') return 'R2'
    if (capabilityId === 'current_news' || capabilityId === 'directional_outlook') return 'R4'
    return 'R1'
}

type ExecutedObligationRoute = {
    step_id: string
    obligation_id: string
    route_id: ChatRoute
    status: 'full' | 'partial'
    claim_count: number
    evidence_ids: string[]
}

const allowedRoutes = new Set<ChatRoute>(['R1', 'R2', 'R3', 'R4'])

function isRecord(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isExecutedObligationRoute(value: unknown): value is ExecutedObligationRoute {
    if (!isRecord(value)) return false
    if (typeof value.step_id !== 'string' || !value.step_id.trim()) return false
    if (typeof value.obligation_id !== 'string' || !value.obligation_id.trim()) return false
    if (typeof value.route_id !== 'string' || !allowedRoutes.has(value.route_id as ChatRoute)) return false
    if (value.status !== 'full' && value.status !== 'partial') return false
    if (typeof value.claim_count !== 'number' || !Number.isInteger(value.claim_count) || value.claim_count < 1) return false
    if (!Array.isArray(value.evidence_ids) || value.evidence_ids.length < 1) return false
    if (!value.evidence_ids.every((evidenceId) => typeof evidenceId === 'string' && evidenceId.trim().length > 0)) return false
    return true
}

function uniqueRoutes(routes: ChatRoute[]): ChatRoute[] {
    return routes.filter((route, index) => routes.indexOf(route) === index)
}

export function routesForRoutingMetadata(metadata?: {
    selected_routes?: unknown
    execution_contract?: unknown
    obligation_results?: unknown
} | null): ChatRoute[] {
    if (!isRecord(metadata)) return []
    const allowed = new Set<ChatRoute>(['R1', 'R2', 'R3', 'R4'])
    const selectedRoutes = Array.isArray(metadata.selected_routes)
        ? uniqueRoutes(metadata.selected_routes.filter((route): route is ChatRoute => typeof route === 'string' && allowed.has(route as ChatRoute)))
        : []
    if (selectedRoutes.length > 0) return selectedRoutes

    if (metadata.execution_contract !== 'request-execution/v3') return []
    if (!Array.isArray(metadata.obligation_results) || metadata.obligation_results.length === 0) return []
    if (!metadata.obligation_results.every(isExecutedObligationRoute)) return []
    return uniqueRoutes(metadata.obligation_results.map((result) => result.route_id))
}
