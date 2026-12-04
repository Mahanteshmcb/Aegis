import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { AlertCircle, Droplet, Plus, RefreshCw, TrendingUp } from 'lucide-react';
import useCurrentUser from '../hooks/useCurrentUser';
import {
  createIrrigationSystem,
  createWaterPurificationUnit,
  createWaterRecyclingLoop,
  createWaterCollectionSystem,
  deleteIrrigationSystem,
  deleteWaterCollectionSystem,
  deleteWaterPurificationUnit,
  deleteWaterRecyclingLoop,
  getIrrigationSystems,
  getWaterCollectionSystems,
  getWaterPurificationUnits,
  getWaterQualityReadings,
  getWaterRecyclingLoops,
  updateIrrigationSystem,
  updateWaterCollectionSystem,
  updateWaterPurificationUnit,
  updateWaterRecyclingLoop,
  advanceWaterSimulation,
} from '../utils/api';

const WATER_RESOURCE_CONFIG = {
  collection: {
    title: 'Water collection system',
    fields: [
      { key: 'system_name', label: 'Name', type: 'text', required: true },
      { key: 'collection_type', label: 'Collection type', type: 'select', options: ['rainfall', 'condensation', 'greywater', 'surface_runoff'] },
      { key: 'capacity_liters', label: 'Capacity (L)', type: 'number', required: true },
      { key: 'current_volume_liters', label: 'Current volume (L)', type: 'number' },
      { key: 'active', label: 'Active', type: 'checkbox' },
      { key: 'location', label: 'Location', type: 'text' },
    ],
    defaults: { system_name: '', collection_type: 'rainfall', capacity_liters: '', current_volume_liters: 0, active: true, location: '' },
    create: createWaterCollectionSystem,
    update: updateWaterCollectionSystem,
    remove: deleteWaterCollectionSystem,
    list: 'collections',
  },
  purification: {
    title: 'Purification unit',
    fields: [
      { key: 'unit_name', label: 'Name', type: 'text', required: true },
      { key: 'purification_type', label: 'Treatment type', type: 'select', options: ['reverse_osmosis', 'uv', 'carbon_filter', 'multi_stage'] },
      { key: 'status', label: 'Status', type: 'select', options: ['ready', 'active', 'maintenance', 'offline'] },
      { key: 'flow_rate_lpm', label: 'Flow rate (L/min)', type: 'number' },
      { key: 'efficiency_percent', label: 'Efficiency (%)', type: 'number' },
      { key: 'input_volume_liters', label: 'Input (L)', type: 'number' },
      { key: 'output_volume_liters', label: 'Output (L)', type: 'number' },
      { key: 'maintenance_interval_days', label: 'Maintenance interval (days)', type: 'number' },
    ],
    defaults: { unit_name: '', purification_type: 'reverse_osmosis', status: 'ready', flow_rate_lpm: '', efficiency_percent: 95, input_volume_liters: 0, output_volume_liters: 0, maintenance_interval_days: 30 },
    create: createWaterPurificationUnit,
    update: updateWaterPurificationUnit,
    remove: deleteWaterPurificationUnit,
    list: 'purificationUnits',
  },
  irrigation: {
    title: 'Irrigation system',
    fields: [
      { key: 'system_name', label: 'Name', type: 'text', required: true },
      { key: 'irrigation_type', label: 'Irrigation type', type: 'select', options: ['drip', 'sprinkler', 'hydroponic', 'micro'] },
      { key: 'status', label: 'Status', type: 'select', options: ['idle', 'watering', 'scheduled'] },
      { key: 'zone_id', label: 'Zone ID', type: 'number' },
      { key: 'scheduled_frequency_minutes', label: 'Frequency (minutes)', type: 'number' },
      { key: 'water_per_cycle_liters', label: 'Water per cycle (L)', type: 'number' },
      { key: 'soil_moisture_target_percent', label: 'Soil moisture target (%)', type: 'number' },
      { key: 'optimization_enabled', label: 'Optimization enabled', type: 'checkbox' },
    ],
    defaults: { system_name: '', irrigation_type: 'drip', status: 'idle', zone_id: '', scheduled_frequency_minutes: '', water_per_cycle_liters: '', soil_moisture_target_percent: 60, optimization_enabled: true },
    create: createIrrigationSystem,
    update: updateIrrigationSystem,
    remove: deleteIrrigationSystem,
    list: 'irrigationSystems',
  },
  recycling: {
    title: 'Water recycling loop',
    fields: [
      { key: 'loop_name', label: 'Name', type: 'text', required: true },
      { key: 'loop_type', label: 'Loop type', type: 'select', options: ['greywater_reuse', 'condensate_recovery', 'runoff_capture'] },
      { key: 'source_system', label: 'Source system', type: 'text' },
      { key: 'destination_system', label: 'Destination system', type: 'text' },
      { key: 'active', label: 'Active', type: 'checkbox' },
      { key: 'daily_recycled_liters', label: 'Daily recycled (L)', type: 'number' },
      { key: 'total_recycled_liters', label: 'Total recycled (L)', type: 'number' },
      { key: 'efficiency_percent', label: 'Efficiency (%)', type: 'number' },
    ],
    defaults: { loop_name: '', loop_type: 'greywater_reuse', source_system: '', destination_system: '', active: true, daily_recycled_liters: 0, total_recycled_liters: 0, efficiency_percent: 85 },
    create: createWaterRecyclingLoop,
    update: updateWaterRecyclingLoop,
    remove: deleteWaterRecyclingLoop,
    list: 'recyclingLoops',
  },
};

export default function WaterDashboard() {
  const { loading: authLoading, token } = useCurrentUser();
  const [collections, setCollections] = useState([]);
  const [purificationUnits, setPurificationUnits] = useState([]);
  const [irrigationSystems, setIrrigationSystems] = useState([]);
  const [recyclingLoops, setRecyclingLoops] = useState([]);
  const [qualityReadings, setQualityReadings] = useState([]);
  const [loadingData, setLoadingData] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [simulating, setSimulating] = useState(false);
  const [resourceEditor, setResourceEditor] = useState(null);
  const [resourceDraft, setResourceDraft] = useState({});
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const fetchWaterData = useCallback(async () => {
    if (!token) return;
    setLoadingData(true);
    try {
      const [collectionData, purificationData, irrigationData, recyclingData, qualityData] = await Promise.all([
        getWaterCollectionSystems(token),
        getWaterPurificationUnits(token),
        getIrrigationSystems(token),
        getWaterRecyclingLoops(token),
        Promise.all(['collection', 'purified', 'irrigation_input', 'irrigation_output']
          .map((location) => getWaterQualityReadings(token, location).catch(() => []))),
      ]);
      setCollections(Array.isArray(collectionData) ? collectionData : []);
      setPurificationUnits(Array.isArray(purificationData) ? purificationData : []);
      setIrrigationSystems(Array.isArray(irrigationData) ? irrigationData : []);
      setRecyclingLoops(Array.isArray(recyclingData) ? recyclingData : []);
      setQualityReadings(qualityData.flat().sort((left, right) => new Date(right.created_at) - new Date(left.created_at)));
      setError('');
    } catch (fetchError) {
      setError(fetchError.message || 'Unable to load water operations.');
    } finally {
      setLoadingData(false);
    }
  }, [token]);

  useEffect(() => {
    if (!authLoading && token) fetchWaterData();
  }, [authLoading, token, fetchWaterData]);

  const metrics = useMemo(() => {
    const storedVolume = collections.reduce((sum, system) => sum + Number(system.current_volume_liters || 0), 0);
    const totalCapacity = collections.reduce((sum, system) => sum + Number(system.capacity_liters || 0), 0);
    const dailyRecycled = recyclingLoops.reduce((sum, loop) => sum + Number(loop.daily_recycled_liters || 0), 0);
    const activeLoops = recyclingLoops.filter((loop) => loop.active).length;
    const quality = qualityReadings[0]?.overall_quality_status || 'No readings';
    return { storedVolume, totalCapacity, dailyRecycled, activeLoops, quality };
  }, [collections, qualityReadings, recyclingLoops]);

  const openResourceEditor = (type, record = null) => {
    setResourceEditor({ type, id: record?.id || null });
    setResourceDraft({ ...WATER_RESOURCE_CONFIG[type].defaults, ...(record || {}) });
    setError('');
  };

  const saveResource = async (event) => {
    event.preventDefault();
    const config = WATER_RESOURCE_CONFIG[resourceEditor.type];
    const payload = {};
    for (const field of config.fields) {
      const value = resourceDraft[field.key];
      if (field.type === 'checkbox') {
        payload[field.key] = Boolean(value);
      } else if (field.type === 'number') {
        if (value === '' || value === null || value === undefined) {
          if (field.required) {
            setError(`${field.label} is required.`);
            return;
          }
          payload[field.key] = null;
        } else {
          const number = Number(value);
          if (!Number.isFinite(number)) {
            setError(`${field.label} must be a valid number.`);
            return;
          }
          payload[field.key] = number;
        }
      } else {
        const text = String(value || '').trim();
        if (field.required && !text) {
          setError(`${field.label} is required.`);
          return;
        }
        payload[field.key] = text || (field.required ? '' : null);
      }
    }
    setSubmitting(true);
    setError('');
    try {
      if (resourceEditor.id) {
        await config.update(token, resourceEditor.id, payload);
      } else {
        await config.create(token, payload);
      }
      setResourceEditor(null);
      setSuccess(`${config.title} ${resourceEditor.id ? 'updated' : 'created'}.`);
      await fetchWaterData();
    } catch (createError) {
      setError(createError.message || `Unable to save ${config.title.toLowerCase()}.`);
    } finally {
      setSubmitting(false);
    }
  };

  const removeResource = async (type, record) => {
    const config = WATER_RESOURCE_CONFIG[type];
    if (!window.confirm(`Delete "${record.system_name || record.unit_name || record.loop_name}"?`)) return;
    setSubmitting(true);
    setError('');
    try {
      await config.remove(token, record.id);
      setSuccess(`${config.title} deleted.`);
      await fetchWaterData();
    } catch (deleteError) {
      setError(deleteError.message || `Unable to delete ${config.title.toLowerCase()}.`);
    } finally {
      setSubmitting(false);
    }
  };

  const renderResourcePanel = (type, records, titleField) => {
    const config = WATER_RESOURCE_CONFIG[type];
    return (
      <section key={type} className="rounded-lg border border-slate-700 bg-slate-800/50 p-5">
        <div className="mb-4 flex items-center justify-between gap-2">
          <h2 className="text-lg font-bold text-white">{config.title}s</h2>
          <button type="button" onClick={() => openResourceEditor(type)} className="inline-flex min-h-10 items-center gap-2 rounded bg-cyan-700 px-3 py-2 text-sm text-white">
            <Plus size={16} /> Add
          </button>
        </div>
        {records.length === 0 ? <p className="text-sm text-slate-400">No {config.title.toLowerCase()} records.</p> : <div className="space-y-3">
          {records.map((record) => <article key={record.id} className="rounded border border-slate-700 bg-slate-900/60 p-3">
            <div className="flex items-start justify-between gap-2">
              <div><h3 className="font-semibold text-white">{record[titleField]}</h3><p className="text-xs capitalize text-slate-400">{record.purification_type || record.irrigation_type || record.loop_type || record.status}</p></div>
              <div className="flex gap-2">
                <button type="button" onClick={() => openResourceEditor(type, record)} className="min-h-10 rounded border border-cyan-800 px-3 py-2 text-xs text-cyan-100">Edit</button>
                <button type="button" onClick={() => removeResource(type, record)} disabled={submitting} className="min-h-10 rounded border border-red-900 px-3 py-2 text-xs text-red-200 disabled:opacity-50">Delete</button>
              </div>
            </div>
            <dl className="mt-3 grid grid-cols-2 gap-2 text-xs">
              {config.fields.filter((field) => field.key !== titleField).map((field) => <div key={field.key}>
                <dt className="text-slate-500">{field.label}</dt>
                <dd className="wrap-break-words text-slate-200">{field.type === 'checkbox' ? (record[field.key] ? 'Yes' : 'No') : (record[field.key] ?? '—')}</dd>
              </div>)}
            </dl>
          </article>)}
        </div>}
      </section>
    );
  };

  const handleAdvanceSimulation = async () => {
    setSimulating(true);
    setError('');
    try {
      const result = await advanceWaterSimulation(token);
      setSuccess(`Advanced one demo day. Rainfall ${result.rainfall_added_liters} L; recycled ${result.recycled_liters} L; irrigation used ${result.irrigation_used_liters} L. Synthetic quality readings are not generated.`);
      await fetchWaterData();
    } catch (simulationError) {
      setError(simulationError.message || 'Unable to advance water simulation.');
    } finally {
      setSimulating(false);
    }
  };

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
        <h1 className="text-4xl font-bold text-white mb-2">Water Management</h1>
        <p className="text-slate-400">Monitor and simulate water collection, purification, recycling, and irrigation. Demo values are generic, not measured.</p>
        </div>
        <div className="flex gap-2">
          <button onClick={handleAdvanceSimulation} disabled={loadingData || simulating || !token} className="rounded bg-cyan-700 px-3 py-2 text-sm text-white disabled:opacity-50">
            {simulating ? 'Simulating...' : 'Advance 1 demo day'}
          </button>
          <button onClick={fetchWaterData} disabled={loadingData} className="inline-flex items-center gap-2 rounded border border-cyan-600/50 px-3 py-2 text-sm text-cyan-200 disabled:opacity-50">
            <RefreshCw size={16} /> {loadingData ? 'Refreshing...' : 'Refresh'}
          </button>
        </div>
      </div>

      {error && <div role="alert" className="rounded border border-red-700 bg-red-900/20 p-3 text-sm text-red-200">{error}</div>}
      {success && <div role="status" className="rounded border border-emerald-700 bg-emerald-900/20 p-3 text-sm text-emerald-200">{success}</div>}

      {/* Key Metrics */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div className="br-linear-to-br from-blue-600/20 to-blue-700/10 border border-blue-600/50 rounded-lg p-4">
          <div className="flex items-start justify-between mb-2">
            <Droplet className="text-slate-300" size={20} />
          </div>
          <p className="text-slate-400 text-sm font-semibold">Stored Volume</p>
          <p className="text-2xl font-bold text-white mt-1">{loadingData ? '—' : `${metrics.storedVolume.toLocaleString()} L`}</p>
          <p className="mt-1 text-xs text-slate-500">of {metrics.totalCapacity.toLocaleString()} L capacity</p>
        </div>
        <div className="br-linear-to-br from-green-600/20 to-green-700/10 border border-green-600/50 rounded-lg p-4">
          <div className="flex items-start justify-between mb-2">
            <TrendingUp className="text-slate-300" size={20} />
          </div>
          <p className="text-slate-400 text-sm font-semibold">Daily Recycled</p>
          <p className="text-2xl font-bold text-white mt-1">{loadingData ? '—' : `${metrics.dailyRecycled.toLocaleString()} L`}</p>
        </div>
        <div className="br-linear-to-br from-cyan-600/20 to-cyan-700/10 border border-cyan-600/50 rounded-lg p-4">
          <div className="flex items-start justify-between mb-2">
            <Droplet className="text-slate-300" size={20} />
          </div>
          <p className="text-slate-400 text-sm font-semibold">Active Recycling Loops</p>
          <p className="text-2xl font-bold text-white mt-1">{loadingData ? '—' : `${metrics.activeLoops}/${recyclingLoops.length}`}</p>
        </div>
        <div className="br-linear-to-br from-emerald-600/20 to-emerald-700/10 border border-emerald-600/50 rounded-lg p-4">
          <div className="flex items-start justify-between mb-2">
            <AlertCircle className="text-slate-300" size={20} />
          </div>
          <p className="text-slate-400 text-sm font-semibold">Quality</p>
          <p className="text-2xl font-bold text-white mt-1 capitalize">{loadingData ? '—' : metrics.quality}</p>
        </div>
      </div>

      {/* Water Collection Systems */}
      <div className="bg-slate-800/50 border border-slate-700 rounded-lg p-6">
        <div className="flex items-center justify-between mb-6">
          <h2 className="text-2xl font-bold text-white">Water Collection Systems</h2>
          <button
            onClick={() => openResourceEditor('collection')}
            className="flex items-center gap-2 bg-cyan-600 hover:bg-cyan-700 text-white px-4 py-2 rounded-lg transition-colors"
          >
            <Plus size={20} /> Add System
          </button>
        </div>

        {loadingData ? <p className="py-8 text-center text-slate-400">Loading water systems...</p> : collections.length === 0 ? <p className="py-8 text-center text-slate-400">No collection systems registered.</p> : <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {collections.map((collection) => (
            <div key={collection.id} className="bg-slate-700/50 border border-slate-600 rounded-lg p-4">
              <div className="flex justify-between items-start mb-3">
                <div>
                  <h3 className="text-lg font-semibold text-white">{collection.system_name}</h3>
                  <p className="text-sm text-slate-400 capitalize">{collection.collection_type}</p>
                </div>
                <Droplet className="text-blue-400" size={24} />
              </div>

              <div className="space-y-3">
                <div>
                  <div className="flex justify-between mb-1">
                    <span className="text-xs text-slate-300">Fill Level</span>
                    <span className="text-xs font-semibold text-white">{collection.capacity_liters > 0 ? Math.round((collection.current_volume_liters / collection.capacity_liters) * 100) : 0}%</span>
                  </div>
                  <div className="w-full bg-slate-600 rounded-full h-2">
                    <div 
                      className="h-2 rounded-full bg-blue-500"
                      style={{ width: `${collection.capacity_liters > 0 ? Math.min(100, (collection.current_volume_liters / collection.capacity_liters) * 100) : 0}%` }}
                    />
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3 text-sm">
                  <div>
                    <span className="text-slate-400">Current</span>
                    <p className="text-white font-semibold">{Number(collection.current_volume_liters || 0).toLocaleString()} L</p>
                  </div>
                  <div>
                    <span className="text-slate-400">Capacity</span>
                    <p className="text-white font-semibold">{Number(collection.capacity_liters || 0).toLocaleString()} L</p>
                  </div>
                  <div className="col-span-2">
                    <span className="text-slate-400">Location</span>
                    <p className="text-white font-semibold text-sm">{collection.location || 'Not specified'}</p>
                  </div>
                </div>
                <div className="mt-4 flex gap-2 border-t border-slate-600 pt-3">
                  <button type="button" onClick={() => openResourceEditor('collection', collection)} className="min-h-10 rounded border border-cyan-800 px-3 py-2 text-xs text-cyan-100">Edit full record</button>
                  <button type="button" onClick={() => removeResource('collection', collection)} disabled={submitting} className="min-h-10 rounded border border-red-900 px-3 py-2 text-xs text-red-200 disabled:opacity-50">Delete</button>
                </div>
              </div>
            </div>
          ))}
        </div>}
      </div>

      <div className="grid gap-5 xl:grid-cols-3">
        {renderResourcePanel('purification', purificationUnits, 'unit_name')}
        {renderResourcePanel('irrigation', irrigationSystems, 'system_name')}
        {renderResourcePanel('recycling', recyclingLoops, 'loop_name')}
      </div>

      {/* System Health */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="bg-slate-800/50 border border-slate-700 rounded-lg p-6">
          <h3 className="text-xl font-bold text-white mb-4">Recycling System</h3>
          <div className="space-y-3">
            <div className="flex items-center justify-between p-2 bg-slate-700/30 rounded">
              <p className="text-slate-300 text-sm">Recycling Rate</p>
              <p className="font-semibold text-green-400">{metrics.activeLoops}/{recyclingLoops.length} active</p>
            </div>
            <div className="flex items-center justify-between p-2 bg-slate-700/30 rounded">
              <p className="text-slate-300 text-sm">Filtered Volume</p>
              <p className="font-semibold text-green-400">{metrics.dailyRecycled.toLocaleString()} L/day</p>
            </div>
            <div className="flex items-center justify-between p-2 bg-slate-700/30 rounded">
              <p className="text-slate-300 text-sm">System Health</p>
              <p className="font-semibold text-green-400">{purificationUnits.filter((unit) => unit.status === 'ready' || unit.status === 'active').length}/{purificationUnits.length || '—'}</p>
            </div>
            <div className="flex items-center justify-between p-2 bg-slate-700/30 rounded">
              <p className="text-slate-300 text-sm">Next Maintenance</p>
              <p className="font-semibold text-blue-400">{purificationUnits.filter((unit) => unit.status === 'maintenance').length} requiring maintenance</p>
            </div>
          </div>
        </div>

        <div className="bg-slate-800/50 border border-slate-700 rounded-lg p-6">
          <h3 className="text-xl font-bold text-white mb-4">Irrigation Usage</h3>
          <div className="space-y-3">
            <div className="flex items-center justify-between p-2 bg-slate-700/30 rounded">
              <p className="text-slate-300 text-sm">Daily Usage</p>
              <p className="font-semibold text-blue-400">{irrigationSystems.reduce((sum, system) => sum + Number(system.water_per_cycle_liters || 0), 0).toLocaleString()} L/cycle</p>
            </div>
            <div className="flex items-center justify-between p-2 bg-slate-700/30 rounded">
              <p className="text-slate-300 text-sm">Plant Health Score</p>
              <p className="font-semibold text-green-400">{irrigationSystems.filter((system) => system.status === 'watering').length}/{irrigationSystems.length || '—'} watering</p>
            </div>
            <div className="flex items-center justify-between p-2 bg-slate-700/30 rounded">
              <p className="text-slate-300 text-sm">Soil Moisture</p>
              <p className="font-semibold text-blue-400">{irrigationSystems.filter((system) => system.optimization_enabled).length}/{irrigationSystems.length || '—'} optimized</p>
            </div>
            <div className="flex items-center justify-between p-2 bg-slate-700/30 rounded">
              <p className="text-slate-300 text-sm">Last Watering</p>
              <p className="font-semibold text-blue-400">{irrigationSystems.filter((system) => system.last_watering).length} with watering history</p>
            </div>
          </div>
        </div>
      </div>
      {resourceEditor && <div className="fixed inset-0 z-100 flex items-center justify-center bg-black/70 p-4" role="presentation">
        <form onSubmit={saveResource} role="dialog" aria-modal="true" aria-label={`${resourceEditor.id ? 'Edit' : 'Add'} ${WATER_RESOURCE_CONFIG[resourceEditor.type].title.toLowerCase()}`} className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-xl border border-slate-700 bg-slate-900 p-6 shadow-2xl">
          <div className="mb-5 flex items-start justify-between gap-3">
            <div>
              <h2 className="text-xl font-bold text-white">{resourceEditor.id ? 'Edit' : 'Add'} {WATER_RESOURCE_CONFIG[resourceEditor.type].title}</h2>
              <p className="mt-1 text-xs text-slate-400">Values are manually configured or simulated; they do not prove a live hardware connection.</p>
            </div>
            <button type="button" onClick={() => setResourceEditor(null)} className="min-h-10 rounded border border-slate-700 px-3 text-sm text-slate-300">Close</button>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            {WATER_RESOURCE_CONFIG[resourceEditor.type].fields.map((field) => <label key={field.key} className="text-sm text-slate-300">
              {field.label}
              {field.type === 'checkbox'
                ? <input type="checkbox" checked={Boolean(resourceDraft[field.key])} onChange={(event) => setResourceDraft((previous) => ({ ...previous, [field.key]: event.target.checked }))} className="ml-3 h-4 w-4 accent-cyan-600" />
                : field.type === 'select'
                  ? <select required={field.required} value={resourceDraft[field.key] ?? ''} onChange={(event) => setResourceDraft((previous) => ({ ...previous, [field.key]: event.target.value }))} className="mt-1 block min-h-11 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-white">
                    {field.options.map((option) => <option key={option} value={option}>{option.replaceAll('_', ' ')}</option>)}
                  </select>
                  : <input required={field.required} type={field.type} min={field.type === 'number' ? 0 : undefined} step={field.type === 'number' ? 'any' : undefined} value={resourceDraft[field.key] ?? ''} onChange={(event) => setResourceDraft((previous) => ({ ...previous, [field.key]: event.target.value }))} className="mt-1 block min-h-11 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-white" />}
            </label>)}
          </div>
          <div className="mt-6 flex justify-end gap-3">
            <button type="button" onClick={() => setResourceEditor(null)} disabled={submitting} className="min-h-11 rounded border border-slate-700 px-4 py-2 text-sm text-slate-200">Cancel</button>
            <button type="submit" disabled={submitting} className="min-h-11 rounded bg-cyan-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{submitting ? 'Saving…' : 'Save changes'}</button>
          </div>
        </form>
      </div>}
    </div>
  );
}
