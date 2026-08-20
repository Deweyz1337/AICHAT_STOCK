import { X } from 'lucide-react'
import { useFilterStore } from '../../lib/store/filterStore'
import { useLanguageStore, t } from '../../lib/store/languageStore'

export function FilterToolbar() {
    const filters = useFilterStore()
    const hasFilters = filters.hasActiveFilters()
    const filterCount = filters.getActiveFilterCount()
    const language = useLanguageStore(state => state.language)

    return (
        <div className="flex items-center justify-between p-4 bg-bg-secondary/50 border border-border-subtle rounded-lg mb-4">
            <div className="flex items-center gap-3">
                <span className="text-sm text-text-secondary">
                    {hasFilters
                        ? `${filterCount} ${t('filter.activeFilters', language) || 'Bộ lọc đang dùng'}`
                        : t('filter.none', language) || 'Chưa có bộ lọc nào'}
                </span>
            </div>

            <button
                onClick={() => filters.reset()}
                disabled={!hasFilters}
                className="btn-secondary"
            >
                <X size={14} className="mr-1" />
                {t('filter.clearAll', language) || 'Xóa tất cả'}
            </button>
        </div>
    )
}
