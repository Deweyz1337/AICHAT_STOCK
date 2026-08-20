import { apiClient } from './client'
import type { PolicyEntry, PolicyCategoryConfig } from '../policyTimeline/types'

/**
 * Fetch all policies from the API.
 * Returns data matching the PolicyEntry interface.
 */
export async function fetchPolicies(): Promise<PolicyEntry[]> {
    const response = await apiClient.get('/policies/')
    return response.data
}

/**
 * Fetch all policy categories from the API.
 * Returns data matching the PolicyCategoryConfig interface (without 'all').
 */
export async function fetchPolicyCategories(): Promise<PolicyCategoryConfig[]> {
    const response = await apiClient.get('/policies/categories/')
    // Map snake_case API response to camelCase frontend expects
    return response.data.map((c: { code: string; label: Record<string, string>; color: string; text_color: string; sort_order: number }) => ({
        code: c.code,
        label: c.label,
        color: c.color,
        textColor: c.text_color,
    }))
}
