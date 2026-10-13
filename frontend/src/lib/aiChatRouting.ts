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

export function routesForRoutingMetadata(metadata?: { selected_routes?: unknown } | null): ChatRoute[] {
    if (!Array.isArray(metadata?.selected_routes)) return []
    const allowed = new Set<ChatRoute>(['R1', 'R2', 'R3', 'R4'])
    return metadata.selected_routes.filter((route): route is ChatRoute => typeof route === 'string' && allowed.has(route as ChatRoute))
        .filter((route, index, routes) => routes.indexOf(route) === index)
}
