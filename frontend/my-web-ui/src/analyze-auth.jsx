import { useCallback } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import { QueryProvider } from './providers/QueryProvider'
import { UserProvider, useUser } from './contexts/UserContext'
import { LanguageProvider } from './contexts/LanguageContext'
import { UiLanguageProvider } from './contexts/UiLanguageContext'
import { BillingProvider } from './contexts/BillingContext'
import MagicLinkAuthModal from './modules/auth/components/MagicLinkAuthModal'
import AuthCallbackPage from './modules/auth/components/AuthCallbackPage'
import ProfilePage from './modules/auth/components/ProfilePage'
import OnboardingLanguage from './pages/OnboardingLanguage'
import { completeOnboarding } from './utils/onboardingUtils'

function Account() {
  const { isAuthenticated, isLoading, userId, logout } = useUser()
  const params = new URLSearchParams(location.search)
  const candidate = params.get('return_to') || localStorage.getItem('linktext.analyze.auth.return') || '/analyze-text.html'
  let target = '/analyze-text.html'
  try { const url = new URL(candidate, location.origin); if(url.origin === location.origin && url.pathname === '/analyze-text.html') target = url.pathname + url.search } catch { /* use Home */ }
  const close = useCallback(() => {
    if(window.parent !== window) window.parent.postMessage({type:'linktext-account-close'},location.origin)
    else window.location.replace(target)
  }, [target])
  if(params.has('token')) return <AuthCallbackPage returnTo={target} onboardingTo="/analyze-auth.html?onboarding=1" />
  if(isLoading) return <p className="p-8 text-center">Loading…</p>
  if(params.has('onboarding') && isAuthenticated) return <OnboardingLanguage onContinue={() => { completeOnboarding(userId); location.replace(target) }} />
  if(isAuthenticated) return <ProfilePage onClose={close} onLogout={async()=>{ await logout(); if(parent !== window) parent.postMessage({type:'linktext-account-updated'},location.origin); else location.replace(target) }} />
  return <MagicLinkAuthModal isOpen onClose={close} destination="analyze-text" />
}
createRoot(document.getElementById('root')).render(<QueryProvider><UserProvider><LanguageProvider><UiLanguageProvider><BillingProvider><Account /></BillingProvider></UiLanguageProvider></LanguageProvider></UserProvider></QueryProvider>)
