export type ChatRouteMode = 'auto' | 'r2'

export function capabilityForChatRoute(mode: ChatRouteMode): string | undefined {
    return mode === 'r2' ? 'document_explanation' : undefined
}

export function routeForCapability(capabilityId?: string | null): 'R1' | 'R2' | 'R4' | null {
    if (!capabilityId || capabilityId === 'unknown') return null
    if (capabilityId === 'document_explanation') return 'R2'
    if (capabilityId === 'current_news' || capabilityId === 'directional_outlook') return 'R4'
    return 'R1'
}
