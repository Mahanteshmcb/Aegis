import { useEffect, useState } from 'react';
import { getAuthToken } from '../utils/auth';
import { getBrowserUser } from '../utils/api';

export default function useCurrentUser() {
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(() => getAuthToken());
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const loadUser = async () => {
      try {
        const session = await getBrowserUser();
        if (!active) return;
        setUser(session.user);
        setToken(session.token);
      } catch {
        if (!active) return;
        setToken(null);
        setUser(null);
      } finally {
        if (active) setLoading(false);
      }
    };

    loadUser();
    return () => { active = false; };
  }, []);

  return { user, loading, token };
}
