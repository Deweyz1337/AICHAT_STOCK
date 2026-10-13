import React from 'react'
import { createRoot, type Root } from 'react-dom/client'

import { AiChatPanel } from '../../../frontend/src/pages/company/AiChatPanel'
import { useAuthStore } from '../../../frontend/src/lib/store/authStore'

type Harness = {
    setOwner(id: number): void
    ownerId(): number | null
}

declare global {
    interface Window {
        __chatHarness: Harness
    }
}

function testUser(id: number) {
    return {
        id,
        email: `user-${id}@offline.invalid`,
        username: `offline-${id}`,
        first_name: 'Offline',
        last_name: `User ${id}`,
        phone_number: '',
        avatar_url: null,
        admin_url: null,
        preferred_language: 'en',
        preferred_currency: 'USD',
        is_2fa_enabled: false,
        is_sms_enabled: false,
        is_staff: false,
        is_superuser: false,
        email_verified_at: null,
        ai_model_access: {},
        date_joined: '2026-01-01T00:00:00Z',
    }
}

function authenticate(id: number) {
    useAuthStore.setState({
        user: testUser(id),
        accessToken: `offline-token-${id}`,
        isAuthenticated: true,
        isLoading: false,
    })
}

const initialOwner = Number(new URLSearchParams(location.search).get('owner') || '1')
authenticate(initialOwner)

const root: Root = createRoot(document.getElementById('root')!)
root.render(<AiChatPanel language="en" ticker="SSI" />)

window.__chatHarness = {
    setOwner: authenticate,
    ownerId: () => useAuthStore.getState().user?.id ?? null,
}
