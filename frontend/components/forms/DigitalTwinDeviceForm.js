import { useEffect, useMemo, useState } from 'react';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8001';
const EMPTY_DEFAULTS = {};

const DEVICE_MODELS = {
  sensor: [
    'procedural',
    'polyhaven-security-camera-01',
    'polyhaven-security-camera-02',
    'polyhaven-retro-multimeter',
  ],
  robot: ['procedural', 'service-truck', 'utility-vehicle', 'polyhaven-covered-car'],
  actuator: [
    'procedural',
    'polyhaven-exterior-aircon-unit',
    'polyhaven-portable-generator',
    'polyhaven-ceiling-fan',
    'polyhaven-modular-industrial-pipes',
    'equipment-crate',
  ],
};

const inputClass = 'w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white';

function vectorText(value, keys) {
  return JSON.stringify(
    Object.fromEntries(keys.map((key) => [key, Number(value?.[key]) || 0])),
    null,
    2,
  );
}

function defaultForm(device, defaultKind, defaults) {
  const record = device || defaults;
  const { interlocked, interlock_reason, ...deviceState } = record?.state || {};
  return {
    device_id: record?.device_id || '',
    name: record?.name || '',
    kind: record?.kind || defaultKind || 'sensor',
    device_type: record?.device_type || '',
    zone_id: record?.zone_id ?? '',
    status: record?.status || 'unknown',
    adapter_type: record?.adapter_type || 'simulation',
    control_mode: record?.control_mode || 'manual',
    scene_model: record?.scene_model || 'procedural',
    position_configured: Boolean(record?.position_configured),
    position: vectorText(record?.position, ['x', 'y', 'z']),
    orientation: vectorText(record?.orientation, ['x', 'y', 'z']),
    spatial_status: record?.spatial_status || 'inferred',
    coordinate_system: record?.coordinate_system || '',
    length_unit: record?.length_unit || 'm',
    state: JSON.stringify(deviceState, null, 2),
    automation_policy: JSON.stringify(record?.automation_policy || {}, null, 2),
  };
}

function parseJsonObject(value, label) {
  let parsed;
  try {
    parsed = JSON.parse(value);
  } catch {
    throw new Error(`${label} must be valid JSON.`);
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error(`${label} must be a JSON object.`);
  }
  return parsed;
}

export default function DigitalTwinDeviceForm({
  device = null,
  defaultKind = 'sensor',
  defaults = EMPTY_DEFAULTS,
  zones = [],
  token,
  submitting = false,
  lockKind = false,
  onSubmit,
  onCancel,
}) {
  const [form, setForm] = useState(() => defaultForm(device, defaultKind, defaults));
  const [connection, setConnection] = useState(null);
  const [formError, setFormError] = useState('');

  useEffect(() => {
    setForm(defaultForm(device, defaultKind, defaults));
  }, [device, defaultKind, defaults]);

  useEffect(() => {
    let active = true;
    fetch(`${API_URL}/api/v1/digital-twin/adapters`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
      .then(async (response) => {
        const body = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(body.detail || 'Unable to verify device connections.');
        return body;
      })
      .then((result) => {
        if (active) setConnection(result);
      })
      .catch((error) => {
        if (active) setConnection({ error: error.message });
      });
    return () => {
      active = false;
    };
  }, [token]);

  const adapterOptions = useMemo(() => {
    const available = connection?.available_adapters || ['simulation'];
    const currentUnavailable = device?.adapter_type && !available.includes(device.adapter_type)
      ? [device.adapter_type]
      : [];
    return [...new Set([...available, ...currentUnavailable])];
  }, [connection, device?.adapter_type]);

  function setField(field, value) {
    setForm((current) => ({ ...current, [field]: value }));
  }

  async function submit(event) {
    event.preventDefault();
    setFormError('');
    try {
      if (!form.name.trim()) throw new Error('Device name is required.');
      if (!device && !form.device_id.trim()) throw new Error('Device ID is required.');
      const payload = {
        name: form.name.trim(),
        kind: form.kind,
        device_type: form.device_type.trim() || form.kind,
        zone_id: form.zone_id === '' ? null : Number(form.zone_id),
        status: form.status,
        adapter_type: form.adapter_type,
        control_mode: form.control_mode,
        scene_model: form.scene_model,
        position_configured: form.position_configured,
        orientation: parseJsonObject(form.orientation, 'Orientation'),
        spatial_status: form.spatial_status,
        coordinate_system: form.coordinate_system.trim() || null,
        length_unit: form.length_unit.trim(),
        state: parseJsonObject(form.state, 'Device state'),
        automation_policy: parseJsonObject(form.automation_policy, 'Automation policy'),
      };
      if (form.position_configured) {
        payload.position = parseJsonObject(form.position, 'Position');
      }
      if (!device) payload.device_id = form.device_id.trim();
      await onSubmit(payload);
    } catch (error) {
      setFormError(error.message || 'Check the device details and try again.');
    }
  }

  const availableAdapters = connection?.available_adapters || ['simulation'];
  const connectionMessage = connection?.error
    ? `Connection capability check failed: ${connection.error}`
    : connection?.execution_mode === 'hardware_enabled'
      ? 'A physical adapter is configured in this backend. This does not verify that this individual device is reachable.'
      : 'Simulation only: no physical device connection is active. Selecting device details does not connect hardware.';

  return (
    <form onSubmit={submit} className="space-y-5 rounded-xl border border-slate-700 bg-slate-900/80 p-5">
      <div>
        <h2 className="text-lg font-semibold text-white">{device ? `Edit ${device.kind || 'device'}` : `Register ${form.kind}`}</h2>
        <p className="mt-1 text-xs text-slate-400">
          Configure the estate record. Live readings and command acknowledgements must come from a connected, commissioned adapter.
        </p>
      </div>

      {formError && <p role="alert" className="rounded border border-red-700 bg-red-950/50 p-3 text-sm text-red-200">{formError}</p>}
      <p role="status" className={`rounded border p-3 text-xs ${connection?.execution_mode === 'hardware_enabled' ? 'border-amber-700 bg-amber-950/30 text-amber-200' : 'border-slate-700 bg-slate-950 text-slate-300'}`}>
        {connectionMessage}
      </p>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <label className="text-xs text-slate-300">
          Device ID {device && <span className="text-slate-500">(immutable)</span>}
          <input className={`${inputClass} mt-1`} value={form.device_id} onChange={(event) => setField('device_id', event.target.value)} disabled={Boolean(device)} required={!device} />
        </label>
        <label className="text-xs text-slate-300">
          Display name
          <input className={`${inputClass} mt-1`} value={form.name} onChange={(event) => setField('name', event.target.value)} required maxLength={255} />
        </label>
        {lockKind ? (
          <label className="text-xs text-slate-300">
            Category
            <input className={`${inputClass} mt-1`} value={form.kind} readOnly />
          </label>
        ) : (
          <label className="text-xs text-slate-300">
            Category
            <select
              className={`${inputClass} mt-1`}
              value={form.kind}
              onChange={(event) => {
                const nextKind = event.target.value;
                setForm((current) => ({
                  ...current,
                  kind: nextKind,
                  scene_model: DEVICE_MODELS[nextKind].includes(current.scene_model)
                    ? current.scene_model
                    : 'procedural',
                }));
              }}
            >
              <option value="sensor">Sensor</option>
              <option value="robot">Robot</option>
              <option value="actuator">Actuator</option>
            </select>
          </label>
        )}
        <label className="text-xs text-slate-300">
          Device type
          <input className={`${inputClass} mt-1`} value={form.device_type} onChange={(event) => setField('device_type', event.target.value)} placeholder="e.g. soil_moisture, HVAC, pump" maxLength={100} />
        </label>
        <label className="text-xs text-slate-300">
          Assigned zone
          <select className={`${inputClass} mt-1`} value={form.zone_id} onChange={(event) => setField('zone_id', event.target.value)}>
            <option value="">Unassigned</option>
            {zones.map((zone) => <option key={zone.id} value={zone.id}>{zone.name}</option>)}
          </select>
        </label>
        <label className="text-xs text-slate-300">
          Reported status
          <select className={`${inputClass} mt-1`} value={form.status} onChange={(event) => setField('status', event.target.value)}>
            {['unknown', 'online', 'warning', 'offline', 'error', 'maintenance', 'active', 'idle'].map((status) => <option key={status} value={status}>{status}</option>)}
          </select>
        </label>
        <label className="text-xs text-slate-300">
          Transport
          <select className={`${inputClass} mt-1`} value={form.adapter_type} onChange={(event) => setField('adapter_type', event.target.value)}>
            {adapterOptions.map((adapter) => (
              <option key={adapter} value={adapter}>
                {adapter}{!availableAdapters.includes(adapter) ? ' (not configured)' : ''}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-slate-300">
          Control mode
          <select className={`${inputClass} mt-1`} value={form.control_mode} onChange={(event) => setField('control_mode', event.target.value)}>
            <option value="manual">Manual</option>
            <option value="automation">Automation</option>
            <option value="ai">AI-assisted</option>
          </select>
        </label>
        <label className="text-xs text-slate-300">
          3D scene model
          <select className={`${inputClass} mt-1`} value={form.scene_model} onChange={(event) => setField('scene_model', event.target.value)}>
            {(DEVICE_MODELS[form.kind] || DEVICE_MODELS.sensor).map((model) => <option key={model} value={model}>{model}</option>)}
          </select>
        </label>
      </div>

      <fieldset className="rounded-lg border border-slate-700 p-4">
        <legend className="px-2 text-sm font-semibold text-cyan-200">Spatial placement</legend>
        <label className="flex items-center gap-2 text-sm text-slate-300">
          <input type="checkbox" checked={form.position_configured} onChange={(event) => setField('position_configured', event.target.checked)} />
          Position has been explicitly configured
        </label>
        <div className="mt-3 grid gap-4 md:grid-cols-2">
          <label className="text-xs text-slate-300">
            Position JSON (x, y, z)
            <textarea className={`${inputClass} mt-1 font-mono`} rows={4} value={form.position} onChange={(event) => setField('position', event.target.value)} disabled={!form.position_configured} />
          </label>
          <label className="text-xs text-slate-300">
            Orientation JSON (degrees)
            <textarea className={`${inputClass} mt-1 font-mono`} rows={4} value={form.orientation} onChange={(event) => setField('orientation', event.target.value)} />
          </label>
        </div>
        <div className="mt-3 grid gap-4 md:grid-cols-3">
          <label className="text-xs text-slate-300">
            Spatial provenance
            <select className={`${inputClass} mt-1`} value={form.spatial_status} onChange={(event) => setField('spatial_status', event.target.value)}>
              <option value="inferred">Inferred</option>
              <option value="surveyed">Surveyed</option>
            </select>
          </label>
          <label className="text-xs text-slate-300">
            Coordinate system
            <input className={`${inputClass} mt-1`} value={form.coordinate_system} onChange={(event) => setField('coordinate_system', event.target.value)} placeholder="e.g. estate-local-y-up" />
          </label>
          <label className="text-xs text-slate-300">
            Length unit
            <input className={`${inputClass} mt-1`} value={form.length_unit} onChange={(event) => setField('length_unit', event.target.value)} required />
          </label>
        </div>
      </fieldset>

      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <label className="text-xs text-slate-300">
            Device data / simulation state (JSON object)
            <textarea className={`${inputClass} mt-1 font-mono`} rows={8} value={form.state} onChange={(event) => setField('state', event.target.value)} />
          </label>
          <span className="mt-1 block text-xs text-slate-500">Manual state edits affect stored demo/configuration data. Live telemetry should be written by a device adapter.</span>
        </div>
        <label className="text-xs text-slate-300">
          Automation policy (JSON object)
          <textarea className={`${inputClass} mt-1 font-mono`} rows={8} value={form.automation_policy} onChange={(event) => setField('automation_policy', event.target.value)} />
        </label>
      </div>

      <div className="flex flex-wrap gap-3">
        <button type="submit" disabled={submitting} className="rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
          {submitting ? 'Saving…' : device ? 'Save device configuration' : 'Register device'}
        </button>
        <button type="button" onClick={onCancel} disabled={submitting} className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300">
          Cancel
        </button>
      </div>
    </form>
  );
}
