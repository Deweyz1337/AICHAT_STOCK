import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { acceptAiDisclaimer, fetchAiDisclaimer } from '../api/aiRisk'

export function useAiDisclaimer() {
    const queryClient = useQueryClient()
    const state = useQuery({
        queryKey: ['ai-disclaimer'],
        queryFn: fetchAiDisclaimer,
    })
    const accept = useMutation({
        mutationFn: acceptAiDisclaimer,
        onSuccess: (data) => {
            queryClient.setQueryData(['ai-disclaimer'], data)
        },
    })
    return {
        data: state.data,
        error: state.error,
        isError: state.isError,
        isFetching: state.isFetching,
        isLoading: state.isLoading,
        refetch: state.refetch,
        accept,
    }
}

