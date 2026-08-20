import { Navigate } from 'react-router-dom'
import { useAuthStore } from '../../lib/store/authStore'

interface Props {
    children: React.ReactNode
}

export default function ProtectedRoute({ children }: Props) {
    const { isAuthenticated, isLoading } = useAuthStore()

    if (isLoading) {
        return (
            <div className="flex items-center justify-center h-app-dvh bg-background">
                <div className="animate-spin h-8 w-8 border-2 border-primary border-t-transparent rounded-full" />
            </div>
        )
    }

    if (!isAuthenticated) {
        return <Navigate to="/login" replace />
    }

    return <>{children}</>
}
