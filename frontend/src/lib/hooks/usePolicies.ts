import { useQuery } from '@tanstack/react-query'
import { fetchPolicies, fetchPolicyCategories } from '../api/policies'
import type { PolicyEntry, PolicyCategoryConfig } from '../policyTimeline/types'
import { L } from '../policyTimeline/helpers'

/**
 * Fetch all policies from backend API.
 * staleTime: 1 hour — data rarely changes.
 */
export function usePolicies() {
    return useQuery<PolicyEntry[]>({
        queryKey: ['policies'],
        queryFn: fetchPolicies,
        staleTime: 1000 * 60 * 60,      // 1h
        gcTime: 1000 * 60 * 60 * 2,     // 2h garbage collection
    })
}

/**
 * Fetch policy categories from backend API.
 * Prepends the 'all' pseudo-category for UI filtering.
 * staleTime: 6 hours — categories almost never change.
 */
export function usePolicyCategories() {
    return useQuery<PolicyCategoryConfig[]>({
        queryKey: ['policy-categories'],
        queryFn: async () => {
            const categories = await fetchPolicyCategories()
            // Prepend the 'all' pseudo-category (UI-only, not in DB)
            const allCategory: PolicyCategoryConfig = {
                code: 'all' as PolicyCategoryConfig['code'],
                label: L('Tất cả', 'All', '全部', '全部'),
                color: '#333535',
                textColor: '#d5c4ab',
            }
            return [allCategory, ...categories]
        },
        staleTime: 1000 * 60 * 60 * 6,  // 6h
        gcTime: 1000 * 60 * 60 * 12,    // 12h garbage collection
    })
}
