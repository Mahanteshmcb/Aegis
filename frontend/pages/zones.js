import { useState, useEffect, useCallback } from 'react';
import { useRouter } from 'next/router';
import useCurrentUser from '../hooks/useCurrentUser';
import ConfirmModal from '../components/ConfirmModal';
import { useToast } from '../components/ToastContext';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8001';

const EMPTY_ZONE_FORM = {
  name: '',
  description: '',
  location: '',
  spatial_position: '',
  dimensions: '',
  orientation: '',
  spatial_status: 'inferred',
  coordinate_system: '',
  length_unit: 'm',
};

function zoneFormFromRecord(zone) {
  return {
    name: zone.name || '',
    description: zone.description || '',
    location: zone.location || '',
    spatial_position: zone.spatial_position ? JSON.stringify(zone.spatial_position, null, 2) : '',
    dimensions: zone.dimensions ? JSON.stringify(zone.dimensions, null, 2) : '',
    orientation: zone.orientation ? JSON.stringify(zone.orientation, null, 2) : '',
    spatial_status: zone.spatial_status || 'inferred',
    coordinate_system: zone.coordinate_system || '',
    length_unit: zone.length_unit || 'm',
  };
}

function parseOptionalJsonObject(value, label) {
  if (!value.trim()) return null;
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

function serializeZoneForm(form) {
  return {
    name: form.name.trim(),
    description: form.description,
    location: form.location.trim(),
    spatial_position: parseOptionalJsonObject(form.spatial_position, 'Zone position'),
    dimensions: parseOptionalJsonObject(form.dimensions, 'Zone dimensions'),
    orientation: parseOptionalJsonObject(form.orientation, 'Zone orientation'),
    spatial_status: form.spatial_status,
    coordinate_system: form.coordinate_system.trim() || null,
    length_unit: form.length_unit.trim(),
  };
}

function ZoneGeometryFields({ formData, setFormData }) {
  const setField = (field, value) => setFormData((current) => ({ ...current, [field]: value }));
  const inputClass = 'w-full rounded-2xl border border-slate-700 bg-[#0f172a] px-4 py-2 text-white';
  return (
    <>
      <label className="block text-sm font-semibold text-aegis-muted">
        Location label
        <input value={formData.location} onChange={(event) => setField('location', event.target.value)} className={`${inputClass} mt-2`} placeholder="Building, field, or estate location" maxLength={255} />
      </label>
      <div className="grid gap-3 md:grid-cols-3">
        {[
          ['spatial_position', 'Spatial position JSON (x, y, z)'],
          ['dimensions', 'Dimensions JSON (width, height, depth)'],
          ['orientation', 'Orientation JSON (degrees)'],
        ].map(([field, label]) => (
          <label key={field} className="block text-sm font-semibold text-aegis-muted">
            {label}
            <textarea value={formData[field]} onChange={(event) => setField(field, event.target.value)} rows={4} className={`${inputClass} mt-2 font-mono text-xs`} placeholder={field === 'dimensions' ? '{"width": 10, "height": 3, "depth": 10}' : '{"x": 0, "y": 0, "z": 0}'} />
          </label>
        ))}
      </div>
      <div className="grid gap-3 md:grid-cols-3">
        <label className="block text-sm font-semibold text-aegis-muted">
          Geometry source
          <select value={formData.spatial_status} onChange={(event) => setField('spatial_status', event.target.value)} className={`${inputClass} mt-2`}>
            <option value="inferred">Inferred / approximate</option>
            <option value="surveyed">Surveyed / measured</option>
          </select>
        </label>
        <label className="block text-sm font-semibold text-aegis-muted">
          Coordinate system
          <input value={formData.coordinate_system} onChange={(event) => setField('coordinate_system', event.target.value)} className={`${inputClass} mt-2`} placeholder="e.g. estate-local-y-up" />
        </label>
        <label className="block text-sm font-semibold text-aegis-muted">
          Length unit
          <input value={formData.length_unit} onChange={(event) => setField('length_unit', event.target.value)} className={`${inputClass} mt-2`} required />
        </label>
      </div>
      <p className="text-xs text-slate-500">Surveyed geometry requires a position, positive dimensions, and a coordinate-system name. Values are configuration, not live sensor measurements.</p>
    </>
  );
}

export default function ZonesPage() {
  const router = useRouter();
  const { user, loading, token } = useCurrentUser();
  const [zones, setZones] = useState([]);
  const [devices, setDevices] = useState([]);
  const [resourcesAvailable, setResourcesAvailable] = useState(true);
  const [loadingZones, setLoadingZones] = useState(true);
  const [error, setError] = useState(null);
  const { addToast } = useToast();
  const [formError, setFormError] = useState(null);
  const [success, setSuccess] = useState(null);
  const [showForm, setShowForm] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [formData, setFormData] = useState(EMPTY_ZONE_FORM);
  const [editingZoneId, setEditingZoneId] = useState(null);
  const [editFormData, setEditFormData] = useState(EMPTY_ZONE_FORM);
  const [confirmDeleteZoneId, setConfirmDeleteZoneId] = useState(null);
  const [confirmDeleteZoneName, setConfirmDeleteZoneName] = useState('');
  const canManageZones = user?.permissions?.includes('zones.manage')
    || ['admin', 'superadmin', 'operator'].includes(String(user?.role || '').toLowerCase());

  const fetchZones = useCallback(async () => {
    if (!token) {
      router.push('/login');
      return;
    }

    try {
      setLoadingZones(true);
      const headers = { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' };
      const [resp, devicesResp] = await Promise.all([
        fetch(`${API_URL}/api/v1/zones`, { headers }),
        fetch(`${API_URL}/api/v1/digital-twin/devices`, { headers }).catch(() => null),
      ]);

      if (resp.status === 401) {
        router.push('/login');
        return;
      }

      if (!resp.ok) {
        throw new Error('Failed to load zones');
      }

      const data = await resp.json();
      setZones(Array.isArray(data) ? data : []);
      setResourcesAvailable(Boolean(devicesResp?.ok));
      setDevices(devicesResp?.ok ? await devicesResp.json().then((items) => Array.isArray(items) ? items : []).catch(() => []) : []);
      setError(null);
    } catch (err) {
      setError(err.message);
      console.error('Fetch zones error:', err);
    } finally {
      setLoadingZones(false);
    }
  }, [router, token]);

  useEffect(() => {
    if (!loading && token) {
      fetchZones();
    }
  }, [loading, token, fetchZones]);

  async function handleCreateZone(e) {
    e.preventDefault();
    setFormError(null);

    if (!formData.name.trim()) {
      setFormError('Zone name is required');
      return;
    }

    if (formData.name.trim().length < 2) {
      setFormError('Zone name must be at least 2 characters');
      return;
    }

    try {
      setIsSubmitting(true);
      // Use the consistent token from useCurrentUser hook instead of localStorage
      if (!token) {
        router.push('/login');
        return;
      }
      const resp = await fetch(`${API_URL}/api/v1/zones`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...serializeZoneForm(formData), tenant_id: user?.tenant_id }),
      });

      if (!resp.ok) {
        const errorData = await resp.json();
        throw new Error(errorData.detail || 'Failed to create zone');
      }

      const createdZone = await resp.json();
      setFormData(EMPTY_ZONE_FORM);
      setShowForm(false);
      addToast(`Zone "${createdZone.name || formData.name}" created successfully!`, 'success');
      setSuccess(`Zone "${createdZone.name || formData.name}" created successfully!`);
      setTimeout(() => setSuccess(null), 4000);
      fetchZones();
    } catch (err) {
      setFormError(err.message);
      addToast(err.message, 'error');
    } finally {
      setIsSubmitting(false);
    }
  }

  function handleEditClick(zone) {
    setEditingZoneId(zone.id);
    setEditFormData(zoneFormFromRecord(zone));
  }

  async function handleUpdateZone(zoneId) {
    try {
      setIsSubmitting(true);
      setFormError(null);
      const currentZone = zones.find((zone) => String(zone.id) === String(zoneId));
      const payload = serializeZoneForm(editFormData);
      const resp = await fetch(`${API_URL}/api/v1/zones/${zoneId}`, {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...payload,
          ...(currentZone?.updated_at ? { expected_updated_at: currentZone.updated_at } : {}),
        }),
      });

      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || 'Failed to update zone');
      }

      setSuccess('Zone updated');
      addToast('Zone updated', 'success');
      setTimeout(() => setSuccess(null), 3000);
      setEditingZoneId(null);
      fetchZones();
    } catch (err) {
      setFormError(err.message);
      addToast(err.message, 'error');
    } finally {
      setIsSubmitting(false);
    }
  }

  function openDeleteZoneConfirm(zone) {
    setConfirmDeleteZoneId(zone.id);
    setConfirmDeleteZoneName(zone.name || 'this zone');
  }

  function closeDeleteZoneConfirm() {
    setConfirmDeleteZoneId(null);
    setConfirmDeleteZoneName('');
  }

  async function handleConfirmDeleteZone() {
    if (!confirmDeleteZoneId) return;
    setIsSubmitting(true);
    try {
      const resp = await fetch(`${API_URL}/api/v1/zones/${confirmDeleteZoneId}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || 'Failed to delete zone');
      }
      addToast('Zone deleted', 'success');
      setSuccess('Zone deleted');
      setTimeout(() => setSuccess(null), 3000);
      setConfirmDeleteZoneId(null);
      setConfirmDeleteZoneName('');
      fetchZones();
    } catch (err) {
      setError(err.message);
      addToast(err.message, 'error');
    } finally {
      setIsSubmitting(false);
    }
  }

  const populatedZoneCount = zones.filter((zone) => devices.some((device) => String(device.zone_id) === String(zone.id))).length;
  const unassignedDeviceCount = devices.filter((device) => device.zone_id == null).length;

  return (
    <div className="min-h-[calc(100vh-4rem)] space-y-8">
      <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
        <div>
          <h1 className="text-4xl font-bold text-aegis-primary tracking-[0.2em] mb-2">Security Zones</h1>
          <p className="text-aegis-muted">Define and manage monitored areas.</p>
        </div>
        {canManageZones && (
          <button onClick={() => setShowForm(!showForm)} className="px-6 py-2 bg-aegis-primary hover:bg-aegis-primary/80 text-white rounded-xl font-semibold transition-all">
            {showForm ? 'Cancel' : '+ New Zone'}
          </button>
        )}
      </div>

      {success && (
        <div className="rounded-2xl border border-green-600/50 bg-green-900/20 p-4 text-green-300">✓ {success}</div>
      )}

      {error && (
        <div className="rounded-2xl border border-red-600/50 bg-red-900/20 p-4 text-red-300">✗ {error}</div>
      )}

      {showForm && (
        <div className="rounded-3xl border border-slate-700 bg-slate-900/80 p-6">
          <h2 className="text-xl font-semibold text-aegis-primary mb-4">Create New Zone</h2>

          {formError && <div className="mb-4 rounded-xl bg-red-900/20 border border-red-700 p-3 text-red-300">{formError}</div>}

          <form onSubmit={handleCreateZone} className="space-y-4">
            <div>
              <label className="block text-sm text-aegis-muted font-semibold mb-2">Zone Name *</label>
                <input type="text" required maxLength={100} value={formData.name} onChange={(e) => setFormData({ ...formData, name: e.target.value })} placeholder="e.g., Warehouse A" className="w-full rounded-2xl border border-slate-700 bg-[#0f172a] px-4 py-3 text-white focus:border-aegis-primary outline-none" />
            </div>
            <div>
              <label className="block text-sm text-aegis-muted font-semibold mb-2">Description</label>
              <textarea value={formData.description} onChange={(e) => setFormData({ ...formData, description: e.target.value })} placeholder="Describe the zone's purpose and location..." rows="4" className="w-full rounded-2xl border border-slate-700 bg-[#0f172a] px-4 py-3 text-white focus:border-aegis-primary outline-none" />
            </div>
            <ZoneGeometryFields formData={formData} setFormData={setFormData} />
            <div className="flex flex-wrap gap-3">
              <button type="submit" disabled={isSubmitting} className="rounded-2xl bg-aegis-primary px-6 py-3 text-white font-semibold hover:bg-sky-400 transition-all">
                {isSubmitting ? 'Creating...' : 'Create Zone'}
              </button>
              <button type="button" onClick={() => { setShowForm(false); setFormError(null); }} className="rounded-2xl border border-slate-700 px-6 py-3 text-aegis-muted hover:border-aegis-primary hover:text-aegis-primary transition-all">
                Cancel
              </button>
            </div>
          </form>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        {loadingZones ? (
          <div className="col-span-full rounded-3xl border border-slate-700 bg-slate-900/80 p-8 text-center text-aegis-muted">Loading zones...</div>
        ) : zones.length === 0 ? (
          <div className="col-span-full rounded-3xl border border-slate-700 bg-slate-900/80 p-8 text-center text-aegis-muted">
            <p>No zones found.</p>
            <p className="text-sm mt-2">Create your first zone to begin active monitoring.</p>
          </div>
        ) : (
          zones.map((zone) => (
            <div key={zone.id} className="rounded-3xl border border-slate-700 bg-slate-900/80 p-6 transition hover:border-aegis-primary">
              <div className="flex items-start justify-between gap-4 mb-4">
                <div>
                  <h2 className="text-xl font-semibold text-white">{zone.name}</h2>
                  <p className="text-sm text-aegis-muted mt-2">{zone.description || 'No description provided.'}</p>
                </div>
                <div className="flex items-center gap-2">
                  {canManageZones && <>
                    <button onClick={() => handleEditClick(zone)} className="rounded-xl border border-slate-700 px-3 py-1 text-xs text-aegis-muted hover:border-aegis-primary hover:text-aegis-primary">Edit</button>
                    <button onClick={() => openDeleteZoneConfirm(zone)} className="rounded-xl border border-rose-700 px-3 py-1 text-xs text-rose-400 hover:bg-rose-900/20">Delete</button>
                  </>}
                </div>
              </div>

              {editingZoneId === zone.id ? (
                <form onSubmit={(event) => { event.preventDefault(); handleUpdateZone(zone.id); }} className="mb-4 space-y-3">
                  <label className="block text-sm text-aegis-muted">Zone name<input required maxLength={100} value={editFormData.name} onChange={(event) => setEditFormData({ ...editFormData, name: event.target.value })} className="mt-1 w-full rounded-2xl border border-slate-700 bg-[#0f172a] px-4 py-2 text-white" /></label>
                  <label className="block text-sm text-aegis-muted">Description<textarea value={editFormData.description} onChange={(event) => setEditFormData({ ...editFormData, description: event.target.value })} rows={3} className="mt-1 w-full rounded-2xl border border-slate-700 bg-[#0f172a] px-4 py-2 text-white" /></label>
                  <ZoneGeometryFields formData={editFormData} setFormData={setEditFormData} />
                  {formError && <p role="alert" className="text-sm text-red-300">{formError}</p>}
                  <div className="flex gap-3">
                    <button type="submit" disabled={isSubmitting} className="rounded-2xl bg-aegis-primary px-4 py-2 text-white">Save full zone configuration</button>
                    <button type="button" onClick={() => { setEditingZoneId(null); setFormError(null); }} className="rounded-2xl border border-slate-700 px-4 py-2 text-aegis-muted">Cancel</button>
                  </div>
                </form>
              ) : (
                <div className="grid gap-2 text-xs text-slate-500">
                  <p>Location: <span className="text-slate-300">{zone.location || 'Not specified'}</span></p>
                  <p>Created: {zone.created_at ? new Date(zone.created_at).toLocaleDateString() : 'Unknown'}</p>
                  <div className="border-t border-slate-800 pt-2">
                    <p className="mb-1 uppercase tracking-wider">Assigned resources</p>
                    {!resourcesAvailable ? (
                      <p className="text-amber-300">Resource inventory unavailable</p>
                    ) : (
                      <p className="text-slate-300">
                        {devices.filter((device) => String(device.zone_id) === String(zone.id)).length} devices
                        {' · '}{devices.filter((device) => String(device.zone_id) === String(zone.id) && device.kind === 'sensor').length} sensors
                        {' · '}{devices.filter((device) => String(device.zone_id) === String(zone.id) && device.kind === 'robot').length} robots
                        {' · '}{devices.filter((device) => String(device.zone_id) === String(zone.id) && device.kind === 'actuator').length} actuators
                      </p>
                    )}
                  </div>
                </div>
              )}
            </div>
          ))
        )}
      </div>

      {zones.length > 0 && (
        <div className="rounded-3xl border border-slate-700 bg-slate-900/80 p-6 text-sm text-aegis-muted">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <p className="uppercase tracking-[0.2em] text-slate-500 text-xs">Total Zones</p>
              <p className="mt-2 text-3xl font-semibold text-white">{zones.length}</p>
            </div>
            <div>
              <p className="uppercase tracking-[0.2em] text-slate-500 text-xs">Zones with resources</p>
              <p className="mt-2 text-3xl font-semibold text-green-400">{resourcesAvailable ? populatedZoneCount : '—'}</p>
            </div>
            <div>
              <p className="uppercase tracking-[0.2em] text-slate-500 text-xs">Unassigned devices</p>
              <p className="mt-2 text-3xl font-semibold text-amber-300">{resourcesAvailable ? unassignedDeviceCount : '—'}</p>
            </div>
          </div>
        </div>
      )}
      <ConfirmModal
        open={canManageZones && Boolean(confirmDeleteZoneId)}
        title="Confirm delete"
        message={`Delete ${confirmDeleteZoneName} and its environmental configuration? This action cannot be undone.`}
        confirmLabel="Delete Zone"
        loading={isSubmitting}
        onConfirm={handleConfirmDeleteZone}
        onCancel={closeDeleteZoneConfirm}
      />
    </div>
  );
}

