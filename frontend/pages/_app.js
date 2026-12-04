import '../styles/globals.css'
import 'maplibre-gl/dist/maplibre-gl.css'
import { useRouter } from 'next/router';
import Header from '../components/Header';
import Sidebar from '../components/Sidebar';
import Main from '../components/Main';
import ProtectedRoute from '../components/ProtectedRoute';
import { ToastProvider } from '../components/ToastContext';
import ErrorBoundary from '../components/ErrorBoundary';
import { useEffect } from 'react';
import { clearAuthToken } from '../utils/auth';

const publicPaths = ['/login', '/signup', '/reset-password'];

function MyApp({ Component, pageProps }) {
  const router = useRouter();
  const isPublicRoute = publicPaths.includes(router.pathname);

  useEffect(() => {
    if (typeof window !== 'undefined' && window.__aegisFetchWrapped !== true) {
      const nativeFetch = window.fetch.bind(window);
      window.fetch = (input, init = {}) => {
        const nextInit = { ...init, credentials: 'include' };
        if (['POST', 'PUT', 'PATCH', 'DELETE'].includes((nextInit.method || 'GET').toUpperCase())) {
          const match = document.cookie
            .split('; ')
            .find((entry) => entry.startsWith('aegis_csrf='));
          if (match) {
            const headers = new Headers(nextInit.headers || {});
            headers.set('X-CSRF-Token', decodeURIComponent(match.split('=')[1]));
            nextInit.headers = headers;
          }
        }
        return nativeFetch(input, nextInit);
      };
      window.__aegisFetchWrapped = true;
    }
    const handler = (e) => {
      // When backend signals unauthorized, clear token and redirect to login once
      clearAuthToken();
      if (router.pathname !== '/login') {
        router.replace('/login');
      }
    };

    window.addEventListener('aegis:unauthorized', handler);
    return () => window.removeEventListener('aegis:unauthorized', handler);
  }, [router]);

  if (isPublicRoute) {
    return (
      <ErrorBoundary>
        <Component {...pageProps} />
      </ErrorBoundary>
    );
  }

  return (
    <ErrorBoundary>
      <ToastProvider>
        <div className="aegis-app-shell min-h-screen flex bg-[#050816]">
          <Sidebar />
          <div className="flex-1 flex flex-col overflow-hidden">
            <Header />
            <Main>
              <ProtectedRoute>
                <Component {...pageProps} />
              </ProtectedRoute>
            </Main>
          </div>
        </div>
      </ToastProvider>
    </ErrorBoundary>
  );
}

export default MyApp
