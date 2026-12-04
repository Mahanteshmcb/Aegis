import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import DigitalTwinDeviceForm from '../components/forms/DigitalTwinDeviceForm';

describe('DigitalTwinDeviceForm', () => {
  beforeEach(() => {
    global.fetch = jest.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        execution_mode: 'simulation_only',
        available_adapters: ['simulation'],
      }),
    });
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it('submits the complete editable device configuration and identifies simulation-only mode', async () => {
    const onSubmit = jest.fn();
    render(
      <DigitalTwinDeviceForm
        defaultKind="sensor"
        zones={[{ id: 8, name: 'Greenhouse' }]}
        token="test-token"
        onSubmit={onSubmit}
        onCancel={jest.fn()}
      />,
    );

    fireEvent.change(screen.getByLabelText('Device ID'), { target: { value: 'soil-probe-1' } });
    fireEvent.change(screen.getByLabelText('Display name'), { target: { value: 'Soil probe' } });
    fireEvent.change(screen.getByLabelText('Device type'), { target: { value: 'soil_moisture' } });
    fireEvent.change(screen.getByLabelText('Assigned zone'), { target: { value: '8' } });
    fireEvent.click(screen.getByLabelText('Position has been explicitly configured'));
    fireEvent.change(screen.getByLabelText('Position JSON (x, y, z)'), {
      target: { value: '{"x": 2, "y": 1, "z": 4}' },
    });
    fireEvent.change(screen.getByLabelText('Device data / simulation state (JSON object)'), {
      target: { value: '{"value": 41.5, "unit": "%"}' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Register device' }));

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({
      device_id: 'soil-probe-1',
      name: 'Soil probe',
      kind: 'sensor',
      device_type: 'soil_moisture',
      zone_id: 8,
      position: { x: 2, y: 1, z: 4 },
      state: { value: 41.5, unit: '%' },
      adapter_type: 'simulation',
    }));
    expect(screen.getByText(/Simulation only: no physical device connection is active/)).toBeInTheDocument();
  });

  it('rejects invalid structured state instead of saving it', async () => {
    const onSubmit = jest.fn();
    render(<DigitalTwinDeviceForm defaultKind="actuator" onSubmit={onSubmit} onCancel={jest.fn()} />);
    fireEvent.change(screen.getByLabelText('Device ID'), { target: { value: 'pump-1' } });
    fireEvent.change(screen.getByLabelText('Display name'), { target: { value: 'Irrigation pump' } });
    fireEvent.change(screen.getByLabelText('Device data / simulation state (JSON object)'), {
      target: { value: 'not-json' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Register device' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Device state must be valid JSON.');
    expect(onSubmit).not.toHaveBeenCalled();
  });
});
