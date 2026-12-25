# Aegis Telemetry Contract v1

## Status

This contract is for tenant-scoped digital-twin telemetry. It does not
commission physical hardware or imply that a reading was physically verified.

## Canonical envelope

The canonical payload is `aegis.telemetry.v1`:

```json
{
  "schema": "aegis.telemetry.v1",
  "schema_version": 1,
  "device_id": "soil-probe-01",
  "tenant_id": 1,
  "zone_id": 12,
  "sensor_type": "soil_moisture",
  "value": 24.5,
  "unit": "%",
  "observed_at": "2026-12-07T12:21:40Z",
  "timestamp_source": "device_reported",
  "quality": "measured",
  "source": "mqtt",
  "correlation_id": "optional-correlation-id",
  "trace_id": "optional-trace-id"
}
```

## Required fields

- `schema`: exactly `aegis.telemetry.v1`
- `schema_version`: integer `1`
- `device_id`: stable registered device identity
- `tenant_id`: tenant that owns the registered device
- `zone_id`: registered zone, or `null` when the device is intentionally unassigned
- `sensor_type`: registered sensor type
- `value`: finite numeric reading
- `unit`: non-empty unit string
- `observed_at`: ISO-8601 UTC-compatible timestamp

## Source and quality labels

- `source`: `simulation`, `mqtt`, `rest`, `serial`, or `grpc`
- `quality`: `measured`, `physically_verified`, `stale`, `invalid`, or `unavailable`
- `timestamp_source`: `device_reported` or `gateway_received`

These labels describe provenance and must not be conflated. A reading may be
measured and stale. A successful command acknowledgement is never telemetry
or recovery evidence.

## Validation rules

The ingestion service must:

1. Verify the tenant, device identity, sensor kind, and zone association.
2. Reject non-finite values, empty units, invalid timestamps, and unknown
   schema versions.
3. Reject readings outside the adapter or configured sensor bounds.
4. Reject stale, duplicate, mis-scoped, and replayed messages where freshness
   and idempotency policies are available.
5. Record rejected readings and quarantine diagnostics as audit evidence.

## Compatibility

Providers may send transport-native payloads only through a registered adapter.
The adapter converts them to this canonical envelope before persistence. The
canonical envelope is replayable and is the only form used for history and
downstream UI provenance.
