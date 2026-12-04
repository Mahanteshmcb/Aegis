import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import Header from '../components/Header';
import { getSystemHealthStatus } from '../utils/api';

jest.mock('next/router', () => ({
  useRouter: () => ({ pathname: '/', replace: jest.fn() }),
}));

jest.mock('next/link', () => {
  const ReactModule = require('react');
  return ({ children, ...props }) => ReactModule.createElement('a', props, children);
});

jest.mock('../hooks/useCurrentUser', () => ({
  __esModule: true,
  default: () => ({ user: null }),
}));

jest.mock('../utils/auth', () => ({
  getAuthToken: () => 'header-test-token',
  clearAuthToken: jest.fn(),
}));

jest.mock('../utils/api', () => ({
  getSystemHealthStatus: jest.fn(),
}));

describe('Header execution mode', () => {
  beforeEach(() => {
    getSystemHealthStatus.mockReset();
  });

  it('defaults to simulation-only until health status loads', () => {
    getSystemHealthStatus.mockReturnValue(new Promise(() => {}));

    render(<Header />);

    expect(
      screen.getByRole('status', { name: 'Execution mode: simulation only' }),
    ).toBeInTheDocument();
  });

  it('shows hardware-enabled mode reported by the backend', async () => {
    getSystemHealthStatus.mockResolvedValue({
      status: 'healthy',
      execution_mode: 'hardware_enabled',
    });

    render(<Header />);

    await waitFor(() => {
      expect(
        screen.getByRole('status', { name: 'Execution mode: hardware enabled' }),
      ).toBeInTheDocument();
    });
  });
});
