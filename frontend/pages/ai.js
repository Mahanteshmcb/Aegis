import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import useCurrentUser from '../hooks/useCurrentUser';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8001';

export default function AiPage() {
  const { user, token, loading } = useCurrentUser();
  const [recommendations, setRecommendations] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');
  const [feedbackError, setFeedbackError] = useState('');
  const [feedback, setFeedback] = useState({});
  const [feedbackConsent, setFeedbackConsent] = useState(false);
  const [savingFeedback, setSavingFeedback] = useState({});
  const [lastUpdated, setLastUpdated] = useState(null);

  const fetchRecommendations = useCallback(async () => {
    if (!token) return;
    setIsLoading(true);
    setError('');
    try {
      const response = await fetch(`${API_URL}/api/v1/digital-twin/health`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Unable to load digital-twin recommendations.');
      setRecommendations(result);
      const feedbackResponse = await fetch(`${API_URL}/api/v1/digital-twin/recommendations/feedback`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const feedbackResult = await feedbackResponse.json().catch(() => ({}));
      if (feedbackResponse.ok) {
        setFeedback(feedbackResult.feedback || {});
        setFeedbackError('');
      } else {
        setFeedbackError(feedbackResult.detail || 'Unable to load your recommendation responses.');
      }
      setLastUpdated(new Date());
    } catch (loadError) {
      setError(loadError.message || 'Unable to load digital-twin recommendations.');
    } finally {
      setIsLoading(false);
    }
  }, [token]);

  const submitFeedback = async (item, action) => {
    const recommendationId = item.recommendation_id;
    setSavingFeedback((current) => ({ ...current, [recommendationId]: true }));
    setFeedbackError('');
    try {
      const existing = feedback[recommendationId];
      const response = await fetch(
        `${API_URL}/api/v1/digital-twin/recommendations/${recommendationId}/feedback`,
        {
          method: 'POST',
          headers: {
            Authorization: `Bearer ${token}`,
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            action,
            consent_to_evaluation: feedbackConsent,
            correction_of_id: existing?.id,
          }),
        },
      );
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Unable to save recommendation response.');
      setFeedback((current) => ({ ...current, [recommendationId]: result }));
    } catch (feedbackLoadError) {
      setFeedbackError(feedbackLoadError.message || 'Unable to save recommendation response.');
    } finally {
      setSavingFeedback((current) => ({ ...current, [recommendationId]: false }));
    }
  };

  const deleteFeedback = async (recommendationId) => {
    const existing = feedback[recommendationId];
    if (!existing) return;
    setSavingFeedback((current) => ({ ...current, [recommendationId]: true }));
    setFeedbackError('');
    try {
      const response = await fetch(
        `${API_URL}/api/v1/digital-twin/recommendations/feedback/${existing.id}`,
        { method: 'DELETE', headers: { Authorization: `Bearer ${token}` } },
      );
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Unable to remove recommendation response.');
      setFeedback((current) => {
        const next = { ...current };
        delete next[recommendationId];
        return next;
      });
    } catch (feedbackLoadError) {
      setFeedbackError(feedbackLoadError.message || 'Unable to remove recommendation response.');
    } finally {
      setSavingFeedback((current) => ({ ...current, [recommendationId]: false }));
    }
  };

  useEffect(() => {
    if (!loading && user) fetchRecommendations();
  }, [loading, user, fetchRecommendations]);

  if (loading) {
    return <div className="min-h-[calc(100vh-4rem)] flex items-center justify-center text-aegis-muted">Loading AI workspace...</div>;
  }

  return (
    <div className="min-h-[calc(100vh-4rem)] space-y-8">
      <div>
        <h1 className="text-4xl font-bold text-aegis-primary tracking-[0.2em] mb-2">Operational Recommendations</h1>
        <p className="text-aegis-muted max-w-2xl">Evidence-backed guidance derived from the tenant digital-twin device state.</p>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4">
        <p className="text-sm text-slate-400">
          {recommendations ? `${recommendations.devices} devices · ${recommendations.online} online · ${recommendations.alerts} active alerts` : 'Waiting for digital-twin data'}
          {lastUpdated ? ` · Updated ${lastUpdated.toLocaleTimeString()}` : ''}
        </p>
        <button onClick={fetchRecommendations} disabled={isLoading || loading} className="rounded border border-cyan-700 px-4 py-2 text-sm text-cyan-200 hover:bg-cyan-950 disabled:opacity-50">
          {isLoading ? 'Refreshing...' : 'Refresh recommendations'}
        </button>
      </div>

      {error && <div role="alert" className="rounded border border-red-700 bg-red-900/20 p-4 text-sm text-red-200">{error}</div>}
      {isLoading && !recommendations && <p className="py-8 text-center text-slate-400">Loading current recommendations...</p>}

      {recommendations && (
        <>
          <div className="rounded border border-amber-700/70 bg-amber-950/20 p-4 text-sm text-amber-100">
            These are deterministic Aegis heuristics based on current twin state, not verified Vryndara model outputs.
            Confidence is not calibrated; recommendations are advisory and do not dispatch commands.
            <label className="mt-3 flex items-start gap-2 text-xs">
              <input
                type="checkbox"
                checked={feedbackConsent}
                onChange={(event) => setFeedbackConsent(event.target.checked)}
              />
              <span>Consent to retain this feedback and its evidence snapshot for tenant-scoped offline evaluation for up to 180 days. Leave unchecked to save only my response and evidence references.</span>
            </label>
          </div>
          {feedbackError && <div role="alert" className="rounded border border-red-700 bg-red-900/20 p-4 text-sm text-red-200">{feedbackError}</div>}
          {recommendations.workflow?.summary && <p className="max-w-4xl text-slate-300">{recommendations.workflow.summary}</p>}
          <div className="space-y-8">
            {[
              ['Maintenance heuristics', recommendations.recommendations],
              ['Optimization heuristics', recommendations.optimization],
              ['Adaptation heuristics', recommendations.adaptation],
            ].map(([title, items]) => (
              <section key={title} className="space-y-3">
                <div className="flex items-baseline justify-between border-b border-slate-800 pb-2">
                  <h2 className="text-lg font-semibold text-white">{title}</h2>
                  <span className="text-xs text-slate-500">{Array.isArray(items) ? items.length : 0} recommendations</span>
                </div>
                {Array.isArray(items) && items.length ? items.map((item, index) => (
                  <article key={`${item.focus || title}-${index}`} className="grid gap-2 border-b border-slate-800/70 py-3 sm:grid-cols-[10rem_minmax(0,1fr)_8rem]">
                    <div>
                      <p className="font-medium text-cyan-200">{item.focus || 'Estate'}</p>
                      <p className="text-xs text-slate-500">{item.domain || item.type || 'System'}</p>
                    </div>
                    <p className="text-sm text-slate-300">{item.message || 'No details provided.'}</p>
                    <div className="text-xs text-slate-400 sm:text-right">
                      <p className="uppercase">{item.severity || 'Unrated'}</p>
                      {item.confidence_status === 'not_calibrated'
                        ? <p>Confidence not calibrated</p>
                        : item.confidence != null && Number.isFinite(Number(item.confidence)) && <p>{item.confidence}% confidence</p>}
                      {item.days_until_action != null && <p>{item.days_until_action} days</p>}
                    </div>
                    <div className="text-xs text-slate-500 sm:col-span-3">
                      {item.expected_effect && <p>Expected effect: {item.expected_effect}</p>}
                      <p>Uncertainty: heuristic; confidence is not calibrated.</p>
                      <p>
                        Source: {item.source_device_id || 'system heuristic'}
                        {item.evidence?.[0]?.value != null
                          ? ` · ${item.evidence[0].metric} ${item.evidence[0].value}${item.evidence[0].unit ? ` ${item.evidence[0].unit}` : ''}`
                          : ''}
                        {item.evidence?.[0]?.sampled_at ? ` · sampled ${item.evidence[0].sampled_at}` : ''}
                        {item.engine?.version ? ` · heuristic v${item.engine.version}` : ''}
                      </p>
                      {Array.isArray(item.warnings) && item.warnings.map((warning) => (
                        <p key={warning} className="text-amber-300">{warning}</p>
                      ))}
                      {item.evidence?.[0]?.input_reference && (
                        <p className="break-all">Evidence reference: {item.evidence[0].input_reference}</p>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-2 sm:col-span-3">
                      <span className="mr-2 text-xs text-slate-400">
                        {feedback[item.recommendation_id]
                          ? `Your response: ${feedback[item.recommendation_id].action}`
                          : 'Record your response (no command will be sent).'}
                      </span>
                      {['accept', 'reject', 'defer'].map((action) => (
                        <button
                          key={action}
                          type="button"
                          disabled={isLoading || savingFeedback[item.recommendation_id]}
                          onClick={() => submitFeedback(item, action)}
                          className="rounded border border-slate-600 px-3 py-1 text-xs capitalize text-slate-200 hover:border-cyan-600 disabled:opacity-50"
                        >
                          {action}
                        </button>
                      ))}
                      {feedback[item.recommendation_id] && (
                        <button
                          type="button"
                          disabled={savingFeedback[item.recommendation_id]}
                          onClick={() => deleteFeedback(item.recommendation_id)}
                          className="rounded border border-red-900 px-3 py-1 text-xs text-red-300 hover:border-red-600 disabled:opacity-50"
                        >
                          Remove my response
                        </button>
                      )}
                    </div>
                  </article>
                )) : <p className="py-2 text-sm text-slate-500">No recommendations for this category.</p>}
              </section>
            ))}
          </div>
        </>
      )}

      <div className="rounded-3xl border border-slate-700 bg-slate-900/80 p-6 text-sm text-aegis-muted">
        <Link href="/estate-dashboard" className="text-aegis-primary hover:text-sky-300">← Back to Estate Dashboard</Link>
      </div>
    </div>
  );
}
