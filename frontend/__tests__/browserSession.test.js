import { getBrowserUser } from '../utils/api';
import { clearAuthToken, getAuthToken, getRefreshToken, setAuthToken } from '../utils/auth';

const originalFetch = global.fetch;
const profile = { id: 1, role: 'admin', tenant_id: 7 };

beforeEach(() => {
  clearAuthToken();
  document.cookie = 'aegis_csrf=drill-token; path=/';
  global.fetch = jest.fn();
});

afterEach(() => {
  document.cookie = 'aegis_csrf=; Max-Age=0; path=/';
  clearAuthToken();
  global.fetch = originalFetch;
});

test('restores a cookie session once before concurrent consumers load the scene', async () => {
  global.fetch
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({ access_token: 'restored-access', refresh_token: 'rotated-refresh' }),
    })
    .mockResolvedValueOnce({ ok: true, json: async () => profile });

  const sessions = await Promise.all([getBrowserUser(), getBrowserUser()]);
  expect(sessions).toEqual([
    { user: profile, token: 'restored-access' },
    { user: profile, token: 'restored-access' },
  ]);
  expect(global.fetch).toHaveBeenCalledTimes(2);
  expect(global.fetch).toHaveBeenNthCalledWith(
    1,
    expect.stringMatching(/auth\/refresh$/),
    expect.objectContaining({
      credentials: 'include',
      headers: expect.objectContaining({ 'X-CSRF-Token': 'drill-token' }),
    }),
  );
  expect(getAuthToken()).toBe('restored-access');
  expect(getRefreshToken()).toBe('rotated-refresh');
});

test('does not request the current user when no browser session exists', async () => {
  document.cookie = 'aegis_csrf=; Max-Age=0; path=/';

  await expect(getBrowserUser()).resolves.toEqual({ user: null, token: null });
  expect(global.fetch).not.toHaveBeenCalled();
});

test('clears an unauthorized in-memory token when no refresh cookie is available', async () => {
  setAuthToken('expired-access');
  document.cookie = 'aegis_csrf=; Max-Age=0; path=/';
  global.fetch.mockResolvedValueOnce({
    ok: false,
    status: 401,
    json: async () => ({ detail: 'Could not validate credentials' }),
  });

  await expect(getBrowserUser()).rejects.toMatchObject({ status: 401 });
  expect(getAuthToken()).toBeNull();
});
