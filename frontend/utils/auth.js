export const AUTH_TOKEN_KEY = 'aegis_token';
export const REFRESH_TOKEN_KEY = 'aegis_refresh_token';
let inMemoryAuthToken = null;
let inMemoryRefreshToken = null;

export const getAuthToken = () => {
  return inMemoryAuthToken;
};

export const setAuthToken = (token) => {
  inMemoryAuthToken = token || null;
};

export const getRefreshToken = () => {
  return inMemoryRefreshToken;
};

export const setRefreshToken = (token) => {
  inMemoryRefreshToken = token || null;
};

export const clearAuthToken = () => {
  inMemoryAuthToken = null;
  inMemoryRefreshToken = null;
};

export const isAuthenticated = () => {
  return Boolean(getAuthToken());
};
