import { useEffect, useState } from 'react';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8001';

export default function DeviceConnectionNotice({ token }) {
  const [capabilities, setCapabilities] = useState(null);

  useEffect(() => {
    let active = true;
    if (!token) {
      setCapabilities(null);
      return () => { active = false; };
    }

    fetch(`${API_URL}/api/v1/digital-twin/adapters`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(async (response) => {
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(result.detail || 'Unable to verify device transport configuration.');
        return result;
      })
      .then((result) => {
        if (active) setCapabilities(result);
      })
      .catch((error) => {
        if (active) setCapabilities({ error: error.message });
      });

    return () => { active = false; };
  }, [token]);

  const message = capabilities?.error
    ? `Connection status unavailable: ${capabilities.error}`
    : !capabilities
      ? 'Checking which device adapters are registered…'
    : capabilities?.execution_mode === 'hardware_enabled'
      ? `Physical adapter(s) registered: ${(capabilities.available_adapters || []).filter((adapter) => adapter !== 'simulation').join(', ')}. This does not verify that each listed device is reachable.`
      : 'Simulation only — no physical device adapters are registered in this backend. Displayed readings and commands are not proof of live hardware.';

  if (!token) return null;

  return (
    <p role="status" className={`rounded-lg border p-3 text-xs ${capabilities?.execution_mode === 'hardware_enabled' ? 'border-amber-700 bg-amber-950/30 text-amber-200' : 'border-slate-700 bg-slate-950 text-slate-300'}`}>
      {message}
    </p>
  );
}
