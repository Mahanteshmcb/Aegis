import { useEffect, useState } from 'react';
import { useRouter } from 'next/router';
import { getBrowserUser } from '../utils/api';

export default function ProtectedRoute({ children, requiredRole = null }) {
  const router = useRouter();
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [isAuthorized, setIsAuthorized] = useState(true);

  useEffect(() => {
    let active = true;
    const fetchUser = async () => {
      try {
        const { user } = await getBrowserUser();
        if (!active) return;
        if (!user) {
          router.push('/login');
          return;
        }
        if (requiredRole && user.role !== requiredRole && user.role !== 'admin') {
          setIsAuthorized(false);
          router.push('/');
          return;
        }
        setIsAuthorized(true);
        setIsAuthenticated(true);
      } catch (err) {
        if (!active) return;
        if (err.status !== 401) {
          console.error('Auth error:', err);
        }
        router.push('/login');
      }
    };
    fetchUser();
    return () => { active = false; };
  }, [router, requiredRole]);

  // Show nothing while checking or if not authenticated
  if (!isAuthenticated || !isAuthorized) {
    return (
      <div className="min-h-screen bg-[#0b1120] flex items-center justify-center">
        <div className="animate-pulse text-aegis-primary font-mono">
          {!isAuthorized ? 'ACCESS DENIED' : 'AUTHENTICATING OPERATOR...'}
        </div>
      </div>
    );
  }

  return children;
}
