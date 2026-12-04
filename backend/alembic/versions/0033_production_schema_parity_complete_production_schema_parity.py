"""complete production schema parity

Revision ID: 0033_production_schema_parity
Revises: 0032_auth_rate_limit_buckets
Create Date: 2026-11-20 06:57:50.066125

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0033_production_schema_parity'
down_revision: Union[str, Sequence[str], None] = '0032_auth_rate_limit_buckets'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create ORM tables omitted by earlier production migrations."""
    if not sa.inspect(op.get_bind()).has_table('access_control_events'):
        op.create_table('access_control_events',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('user_name', sa.String(length=200), nullable=True),
            sa.Column('method', sa.String(length=100), nullable=False),
            sa.Column('status', sa.String(length=50), nullable=False),
            sa.Column('location', sa.String(length=200), nullable=True),
            sa.Column('message', sa.Text(), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('access_control_events') and 'ix_access_control_events_id' not in {index['name'] for index in inspector.get_indexes('access_control_events')}:
        op.create_index(op.f('ix_access_control_events_id'), 'access_control_events', ['id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('alert_delivery_configs'):
        op.create_table('alert_delivery_configs',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('provider', sa.String(length=100), nullable=False),
            sa.Column('enabled', sa.Boolean(), nullable=True),
            sa.Column('config', sa.JSON(), nullable=True),
            sa.Column('retry_policy', sa.JSON(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('alert_delivery_configs') and 'ix_alert_delivery_configs_id' not in {index['name'] for index in inspector.get_indexes('alert_delivery_configs')}:
        op.create_index(op.f('ix_alert_delivery_configs_id'), 'alert_delivery_configs', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('alert_delivery_configs') and 'ix_alert_delivery_configs_tenant_id' not in {index['name'] for index in inspector.get_indexes('alert_delivery_configs')}:
        op.create_index(op.f('ix_alert_delivery_configs_tenant_id'), 'alert_delivery_configs', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('communication_networks'):
        op.create_table('communication_networks',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('name', sa.String(length=255), nullable=False),
            sa.Column('protocol', sa.String(length=100), nullable=False),
            sa.Column('secure', sa.Boolean(), nullable=True),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('signal_strength', sa.Float(), nullable=True),
            sa.Column('latency_ms', sa.Float(), nullable=True),
            sa.Column('bandwidth_mbps', sa.Float(), nullable=True),
            sa.Column('node_count', sa.Integer(), nullable=True),
            sa.Column('is_offline_ready', sa.Boolean(), nullable=True),
            sa.Column('network_metadata', sa.JSON(), nullable=True),
            sa.Column('last_checked', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('communication_networks') and 'ix_communication_networks_id' not in {index['name'] for index in inspector.get_indexes('communication_networks')}:
        op.create_index(op.f('ix_communication_networks_id'), 'communication_networks', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('communication_networks') and 'ix_communication_networks_name' not in {index['name'] for index in inspector.get_indexes('communication_networks')}:
        op.create_index(op.f('ix_communication_networks_name'), 'communication_networks', ['name'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('communication_networks') and 'ix_communication_networks_protocol' not in {index['name'] for index in inspector.get_indexes('communication_networks')}:
        op.create_index(op.f('ix_communication_networks_protocol'), 'communication_networks', ['protocol'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('communication_networks') and 'ix_communication_networks_tenant_id' not in {index['name'] for index in inspector.get_indexes('communication_networks')}:
        op.create_index(op.f('ix_communication_networks_tenant_id'), 'communication_networks', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('communication_orchestration'):
        op.create_table('communication_orchestration',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('orchestration_id', sa.String(length=255), nullable=False),
            sa.Column('orchestration_type', sa.String(length=100), nullable=False),
            sa.Column('source_type', sa.String(length=100), nullable=False),
            sa.Column('target_type', sa.String(length=100), nullable=False),
            sa.Column('source_id', sa.String(length=255), nullable=False),
            sa.Column('target_id', sa.String(length=255), nullable=False),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('routing_priority', sa.Integer(), nullable=True),
            sa.Column('message_count', sa.Integer(), nullable=True),
            sa.Column('last_message_timestamp', sa.DateTime(), nullable=True),
            sa.Column('failure_count', sa.Integer(), nullable=True),
            sa.Column('max_retries', sa.Integer(), nullable=True),
            sa.Column('routing_config', sa.JSON(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('orchestration_id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('communication_orchestration') and 'ix_communication_orchestration_id' not in {index['name'] for index in inspector.get_indexes('communication_orchestration')}:
        op.create_index(op.f('ix_communication_orchestration_id'), 'communication_orchestration', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('communication_orchestration') and 'ix_communication_orchestration_tenant_id' not in {index['name'] for index in inspector.get_indexes('communication_orchestration')}:
        op.create_index(op.f('ix_communication_orchestration_tenant_id'), 'communication_orchestration', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('data_sync_jobs'):
        op.create_table('data_sync_jobs',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('sync_id', sa.String(length=255), nullable=False),
            sa.Column('source_system', sa.String(length=255), nullable=False),
            sa.Column('target_system', sa.String(length=255), nullable=False),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('attempt_count', sa.Integer(), nullable=True),
            sa.Column('payload_hash', sa.String(length=255), nullable=True),
            sa.Column('result_summary', sa.Text(), nullable=True),
            sa.Column('last_attempt', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('data_sync_jobs') and 'ix_data_sync_jobs_id' not in {index['name'] for index in inspector.get_indexes('data_sync_jobs')}:
        op.create_index(op.f('ix_data_sync_jobs_id'), 'data_sync_jobs', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('data_sync_jobs') and 'ix_data_sync_jobs_sync_id' not in {index['name'] for index in inspector.get_indexes('data_sync_jobs')}:
        op.create_index(op.f('ix_data_sync_jobs_sync_id'), 'data_sync_jobs', ['sync_id'], unique=True)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('data_sync_jobs') and 'ix_data_sync_jobs_tenant_id' not in {index['name'] for index in inspector.get_indexes('data_sync_jobs')}:
        op.create_index(op.f('ix_data_sync_jobs_tenant_id'), 'data_sync_jobs', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('device_communication_channels'):
        op.create_table('device_communication_channels',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('channel_name', sa.String(length=255), nullable=False),
            sa.Column('protocol', sa.String(length=100), nullable=True),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('device_ids', sa.JSON(), nullable=True),
            sa.Column('active_devices', sa.Integer(), nullable=True),
            sa.Column('signal_strength', sa.Float(), nullable=True),
            sa.Column('latency_ms', sa.Float(), nullable=True),
            sa.Column('bandwidth_mbps', sa.Float(), nullable=True),
            sa.Column('mesh_topology', sa.String(length=50), nullable=True),
            sa.Column('last_sync', sa.DateTime(), nullable=True),
            sa.Column('channel_metadata', sa.JSON(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('device_communication_channels') and 'ix_device_communication_channels_id' not in {index['name'] for index in inspector.get_indexes('device_communication_channels')}:
        op.create_index(op.f('ix_device_communication_channels_id'), 'device_communication_channels', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('device_communication_channels') and 'ix_device_communication_channels_tenant_id' not in {index['name'] for index in inspector.get_indexes('device_communication_channels')}:
        op.create_index(op.f('ix_device_communication_channels_tenant_id'), 'device_communication_channels', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('emergency_broadcasts'):
        op.create_table('emergency_broadcasts',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('message', sa.Text(), nullable=False),
            sa.Column('priority', sa.String(length=50), nullable=True),
            sa.Column('broadcast_type', sa.String(length=50), nullable=True),
            sa.Column('target_zones', sa.JSON(), nullable=True),
            sa.Column('target_groups', sa.JSON(), nullable=True),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('sent_at', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('emergency_broadcasts') and 'ix_emergency_broadcasts_id' not in {index['name'] for index in inspector.get_indexes('emergency_broadcasts')}:
        op.create_index(op.f('ix_emergency_broadcasts_id'), 'emergency_broadcasts', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('emergency_broadcasts') and 'ix_emergency_broadcasts_tenant_id' not in {index['name'] for index in inspector.get_indexes('emergency_broadcasts')}:
        op.create_index(op.f('ix_emergency_broadcasts_tenant_id'), 'emergency_broadcasts', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('emergency_stop'):
        op.create_table('emergency_stop',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('active', sa.Boolean(), nullable=True),
            sa.Column('reason', sa.String(length=255), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('emergency_stop') and 'ix_emergency_stop_id' not in {index['name'] for index in inspector.get_indexes('emergency_stop')}:
        op.create_index(op.f('ix_emergency_stop_id'), 'emergency_stop', ['id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('offline_message_queue'):
        op.create_table('offline_message_queue',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('destination', sa.String(length=255), nullable=False),
            sa.Column('payload', sa.JSON(), nullable=True),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('priority', sa.String(length=50), nullable=True),
            sa.Column('queued_at', sa.DateTime(), nullable=True),
            sa.Column('delivered_at', sa.DateTime(), nullable=True),
            sa.Column('message_metadata', sa.JSON(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('offline_message_queue') and 'ix_offline_message_queue_id' not in {index['name'] for index in inspector.get_indexes('offline_message_queue')}:
        op.create_index(op.f('ix_offline_message_queue_id'), 'offline_message_queue', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('offline_message_queue') and 'ix_offline_message_queue_tenant_id' not in {index['name'] for index in inspector.get_indexes('offline_message_queue')}:
        op.create_index(op.f('ix_offline_message_queue_tenant_id'), 'offline_message_queue', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('perimeter_lockdown'):
        op.create_table('perimeter_lockdown',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('active', sa.Boolean(), nullable=True),
            sa.Column('reason', sa.String(length=255), nullable=True),
            sa.Column('initiated_by', sa.String(length=120), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('perimeter_lockdown') and 'ix_perimeter_lockdown_id' not in {index['name'] for index in inspector.get_indexes('perimeter_lockdown')}:
        op.create_index(op.f('ix_perimeter_lockdown_id'), 'perimeter_lockdown', ['id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('robot_communication_channels'):
        op.create_table('robot_communication_channels',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('channel_name', sa.String(length=255), nullable=False),
            sa.Column('protocol', sa.String(length=100), nullable=True),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('robot_ids', sa.JSON(), nullable=True),
            sa.Column('active_robots', sa.Integer(), nullable=True),
            sa.Column('signal_strength', sa.Float(), nullable=True),
            sa.Column('latency_ms', sa.Float(), nullable=True),
            sa.Column('bandwidth_mbps', sa.Float(), nullable=True),
            sa.Column('last_heartbeat', sa.DateTime(), nullable=True),
            sa.Column('channel_metadata', sa.JSON(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('robot_communication_channels') and 'ix_robot_communication_channels_id' not in {index['name'] for index in inspector.get_indexes('robot_communication_channels')}:
        op.create_index(op.f('ix_robot_communication_channels_id'), 'robot_communication_channels', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('robot_communication_channels') and 'ix_robot_communication_channels_tenant_id' not in {index['name'] for index in inspector.get_indexes('robot_communication_channels')}:
        op.create_index(op.f('ix_robot_communication_channels_tenant_id'), 'robot_communication_channels', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('robot_health_snapshots'):
        op.create_table('robot_health_snapshots',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('robot_id', sa.String(length=100), nullable=False),
            sa.Column('status', sa.String(length=50), nullable=False),
            sa.Column('battery_level', sa.Float(), nullable=True),
            sa.Column('cpu_usage_percent', sa.Float(), nullable=True),
            sa.Column('memory_usage_percent', sa.Float(), nullable=True),
            sa.Column('temperature_c', sa.Float(), nullable=True),
            sa.Column('uptime_seconds', sa.Integer(), nullable=True),
            sa.Column('error_count', sa.Integer(), nullable=True),
            sa.Column('warning_count', sa.Integer(), nullable=True),
            sa.Column('position', sa.JSON(), nullable=True),
            sa.Column('current_task', sa.String(length=255), nullable=True),
            sa.Column('firmware_version', sa.String(length=100), nullable=True),
            sa.Column('last_seen', sa.DateTime(), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('robot_health_snapshots') and 'ix_robot_health_snapshots_id' not in {index['name'] for index in inspector.get_indexes('robot_health_snapshots')}:
        op.create_index(op.f('ix_robot_health_snapshots_id'), 'robot_health_snapshots', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('robot_health_snapshots') and 'ix_robot_health_snapshots_robot_id' not in {index['name'] for index in inspector.get_indexes('robot_health_snapshots')}:
        op.create_index(op.f('ix_robot_health_snapshots_robot_id'), 'robot_health_snapshots', ['robot_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('robot_health_snapshots') and 'ix_robot_health_snapshots_tenant_id' not in {index['name'] for index in inspector.get_indexes('robot_health_snapshots')}:
        op.create_index(op.f('ix_robot_health_snapshots_tenant_id'), 'robot_health_snapshots', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('scheduled_robotic_tasks'):
        op.create_table('scheduled_robotic_tasks',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('task_id', sa.String(length=255), nullable=False),
            sa.Column('operation_type', sa.String(length=100), nullable=False),
            sa.Column('requested_robot_id', sa.String(length=100), nullable=True),
            sa.Column('assigned_robot_id', sa.String(length=100), nullable=True),
            sa.Column('zone_id', sa.String(length=100), nullable=True),
            sa.Column('priority', sa.Integer(), nullable=False),
            sa.Column('task_detail', sa.JSON(), nullable=True),
            sa.Column('metadata', sa.JSON(), nullable=True),
            sa.Column('timeout_seconds', sa.Integer(), nullable=True),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('operator_confirmed', sa.Boolean(), server_default='0', nullable=False),
            sa.Column('conflict_reason', sa.String(length=255), nullable=True),
            sa.Column('enqueue_time', sa.DateTime(), nullable=False),
            sa.Column('assigned_time', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('scheduled_robotic_tasks') and 'ix_scheduled_robotic_tasks_id' not in {index['name'] for index in inspector.get_indexes('scheduled_robotic_tasks')}:
        op.create_index(op.f('ix_scheduled_robotic_tasks_id'), 'scheduled_robotic_tasks', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('scheduled_robotic_tasks') and 'ix_scheduled_robotic_tasks_task_id' not in {index['name'] for index in inspector.get_indexes('scheduled_robotic_tasks')}:
        op.create_index(op.f('ix_scheduled_robotic_tasks_task_id'), 'scheduled_robotic_tasks', ['task_id'], unique=True)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('scheduled_robotic_tasks') and 'ix_scheduled_robotic_tasks_tenant_id' not in {index['name'] for index in inspector.get_indexes('scheduled_robotic_tasks')}:
        op.create_index(op.f('ix_scheduled_robotic_tasks_tenant_id'), 'scheduled_robotic_tasks', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('server_communication_channels'):
        op.create_table('server_communication_channels',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('server_id', sa.String(length=255), nullable=False),
            sa.Column('server_name', sa.String(length=255), nullable=False),
            sa.Column('protocol', sa.String(length=100), nullable=True),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('peer_servers', sa.JSON(), nullable=True),
            sa.Column('active_connections', sa.Integer(), nullable=True),
            sa.Column('health_score', sa.Float(), nullable=True),
            sa.Column('latency_ms', sa.Float(), nullable=True),
            sa.Column('bandwidth_mbps', sa.Float(), nullable=True),
            sa.Column('last_health_check', sa.DateTime(), nullable=True),
            sa.Column('is_primary', sa.Boolean(), nullable=True),
            sa.Column('channel_metadata', sa.JSON(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('server_communication_channels') and 'ix_server_communication_channels_id' not in {index['name'] for index in inspector.get_indexes('server_communication_channels')}:
        op.create_index(op.f('ix_server_communication_channels_id'), 'server_communication_channels', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('server_communication_channels') and 'ix_server_communication_channels_tenant_id' not in {index['name'] for index in inspector.get_indexes('server_communication_channels')}:
        op.create_index(op.f('ix_server_communication_channels_tenant_id'), 'server_communication_channels', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('storage_facilities'):
        op.create_table('storage_facilities',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('name', sa.String(length=120), nullable=False),
            sa.Column('location', sa.String(length=200), nullable=True),
            sa.Column('type', sa.String(length=50), nullable=True),
            sa.Column('capacity', sa.Float(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('storage_facilities') and 'ix_storage_facilities_id' not in {index['name'] for index in inspector.get_indexes('storage_facilities')}:
        op.create_index(op.f('ix_storage_facilities_id'), 'storage_facilities', ['id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('system_performance_metrics'):
        op.create_table('system_performance_metrics',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('metric_name', sa.String(length=100), nullable=False),
            sa.Column('metric_category', sa.String(length=50), nullable=False),
            sa.Column('value', sa.Float(), nullable=False),
            sa.Column('unit', sa.String(length=50), nullable=True),
            sa.Column('timestamp', sa.DateTime(), nullable=False),
            sa.Column('period_minutes', sa.Integer(), nullable=True),
            sa.Column('context_data', sa.JSON(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('system_performance_metrics') and 'ix_system_performance_metrics_id' not in {index['name'] for index in inspector.get_indexes('system_performance_metrics')}:
        op.create_index(op.f('ix_system_performance_metrics_id'), 'system_performance_metrics', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('system_performance_metrics') and 'ix_system_performance_metrics_metric_name' not in {index['name'] for index in inspector.get_indexes('system_performance_metrics')}:
        op.create_index(op.f('ix_system_performance_metrics_metric_name'), 'system_performance_metrics', ['metric_name'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('system_performance_metrics') and 'ix_system_performance_metrics_tenant_id' not in {index['name'] for index in inspector.get_indexes('system_performance_metrics')}:
        op.create_index(op.f('ix_system_performance_metrics_tenant_id'), 'system_performance_metrics', ['tenant_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('system_performance_metrics') and 'ix_system_performance_metrics_timestamp' not in {index['name'] for index in inspector.get_indexes('system_performance_metrics')}:
        op.create_index(op.f('ix_system_performance_metrics_timestamp'), 'system_performance_metrics', ['timestamp'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('vryndara_communication_channels'):
        op.create_table('vryndara_communication_channels',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('service_endpoint', sa.String(length=512), nullable=False),
            sa.Column('protocol', sa.String(length=100), nullable=True),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('service_version', sa.String(length=50), nullable=True),
            sa.Column('ai_model_version', sa.String(length=50), nullable=True),
            sa.Column('latency_ms', sa.Float(), nullable=True),
            sa.Column('request_timeout_ms', sa.Integer(), nullable=True),
            sa.Column('max_concurrent_requests', sa.Integer(), nullable=True),
            sa.Column('current_requests', sa.Integer(), nullable=True),
            sa.Column('successful_requests', sa.Integer(), nullable=True),
            sa.Column('failed_requests', sa.Integer(), nullable=True),
            sa.Column('last_request', sa.DateTime(), nullable=True),
            sa.Column('ai_health_score', sa.Float(), nullable=True),
            sa.Column('feature_flags', sa.JSON(), nullable=True),
            sa.Column('channel_metadata', sa.JSON(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('vryndara_communication_channels') and 'ix_vryndara_communication_channels_id' not in {index['name'] for index in inspector.get_indexes('vryndara_communication_channels')}:
        op.create_index(op.f('ix_vryndara_communication_channels_id'), 'vryndara_communication_channels', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('vryndara_communication_channels') and 'ix_vryndara_communication_channels_tenant_id' not in {index['name'] for index in inspector.get_indexes('vryndara_communication_channels')}:
        op.create_index(op.f('ix_vryndara_communication_channels_tenant_id'), 'vryndara_communication_channels', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('agricultural_sensors'):
        op.create_table('agricultural_sensors',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('zone_id', sa.Integer(), nullable=True),
            sa.Column('sensor_type', sa.String(length=100), nullable=False),
            sa.Column('model', sa.String(length=255), nullable=True),
            sa.Column('manufacturer', sa.String(length=255), nullable=True),
            sa.Column('location_x', sa.Float(), nullable=True),
            sa.Column('location_y', sa.Float(), nullable=True),
            sa.Column('location_z', sa.Float(), nullable=True),
            sa.Column('measurement_unit', sa.String(length=50), nullable=True),
            sa.Column('min_range', sa.Float(), nullable=True),
            sa.Column('max_range', sa.Float(), nullable=True),
            sa.Column('accuracy', sa.Float(), nullable=True),
            sa.Column('sampling_rate_hz', sa.Float(), nullable=True),
            sa.Column('is_active', sa.Boolean(), nullable=True),
            sa.Column('last_calibration', sa.DateTime(), nullable=True),
            sa.Column('battery_level', sa.Float(), nullable=True),
            sa.Column('signal_strength', sa.Float(), nullable=True),
            sa.Column('notes', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.ForeignKeyConstraint(['zone_id'], ['zones.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('agricultural_sensors') and 'ix_agricultural_sensors_id' not in {index['name'] for index in inspector.get_indexes('agricultural_sensors')}:
        op.create_index(op.f('ix_agricultural_sensors_id'), 'agricultural_sensors', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('agricultural_sensors') and 'ix_agricultural_sensors_sensor_type' not in {index['name'] for index in inspector.get_indexes('agricultural_sensors')}:
        op.create_index(op.f('ix_agricultural_sensors_sensor_type'), 'agricultural_sensors', ['sensor_type'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('agricultural_sensors') and 'ix_agricultural_sensors_tenant_id' not in {index['name'] for index in inspector.get_indexes('agricultural_sensors')}:
        op.create_index(op.f('ix_agricultural_sensors_tenant_id'), 'agricultural_sensors', ['tenant_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('agricultural_sensors') and 'ix_agricultural_sensors_zone_id' not in {index['name'] for index in inspector.get_indexes('agricultural_sensors')}:
        op.create_index(op.f('ix_agricultural_sensors_zone_id'), 'agricultural_sensors', ['zone_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('automation_devices'):
        op.create_table('automation_devices',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('zone_id', sa.Integer(), nullable=True),
            sa.Column('name', sa.String(length=120), nullable=False),
            sa.Column('device_type', sa.String(length=80), nullable=False),
            sa.Column('capabilities', sa.JSON(), nullable=True),
            sa.Column('interlocked', sa.Boolean(), nullable=True),
            sa.Column('required_role', sa.String(length=30), nullable=True),
            sa.Column('status', sa.String(length=30), nullable=True),
            sa.Column('commissioned', sa.Boolean(), server_default='0', nullable=False),
            sa.Column('last_seen', sa.DateTime(), nullable=True),
            sa.Column('last_command_at', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.ForeignKeyConstraint(['zone_id'], ['zones.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('automation_devices') and 'ix_automation_devices_id' not in {index['name'] for index in inspector.get_indexes('automation_devices')}:
        op.create_index(op.f('ix_automation_devices_id'), 'automation_devices', ['id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('crop_rotation_plans'):
        op.create_table('crop_rotation_plans',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('spatial_zone_id', sa.Integer(), nullable=False),
            sa.Column('plan_name', sa.String(length=255), nullable=False),
            sa.Column('description', sa.Text(), nullable=True),
            sa.Column('plan_version', sa.Integer(), nullable=True),
            sa.Column('crop_sequence', sa.JSON(), nullable=False),
            sa.Column('years', sa.Integer(), nullable=False),
            sa.Column('start_date', sa.DateTime(), nullable=False),
            sa.Column('end_date', sa.DateTime(), nullable=True),
            sa.Column('soil_health_projection', sa.Float(), nullable=True),
            sa.Column('predicted_avg_yield', sa.Float(), nullable=True),
            sa.Column('biodiversity_score', sa.Float(), nullable=True),
            sa.Column('estimated_revenue', sa.Float(), nullable=True),
            sa.Column('is_active', sa.Boolean(), nullable=True),
            sa.Column('is_approved', sa.Boolean(), nullable=True),
            sa.Column('approved_by', sa.String(length=255), nullable=True),
            sa.Column('approval_date', sa.DateTime(), nullable=True),
            sa.Column('notes', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['spatial_zone_id'], ['spatial_zones.id'], ),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('crop_rotation_plans') and 'ix_crop_rotation_plans_id' not in {index['name'] for index in inspector.get_indexes('crop_rotation_plans')}:
        op.create_index(op.f('ix_crop_rotation_plans_id'), 'crop_rotation_plans', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('crop_rotation_plans') and 'ix_crop_rotation_plans_spatial_zone_id' not in {index['name'] for index in inspector.get_indexes('crop_rotation_plans')}:
        op.create_index(op.f('ix_crop_rotation_plans_spatial_zone_id'), 'crop_rotation_plans', ['spatial_zone_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('crop_rotation_plans') and 'ix_crop_rotation_plans_tenant_id' not in {index['name'] for index in inspector.get_indexes('crop_rotation_plans')}:
        op.create_index(op.f('ix_crop_rotation_plans_tenant_id'), 'crop_rotation_plans', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('crop_succession_history'):
        op.create_table('crop_succession_history',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('spatial_zone_id', sa.Integer(), nullable=False),
            sa.Column('species_id', sa.Integer(), nullable=False),
            sa.Column('planting_date', sa.DateTime(), nullable=False),
            sa.Column('harvest_date', sa.DateTime(), nullable=True),
            sa.Column('harvest_yield_kg', sa.Float(), nullable=True),
            sa.Column('years_since_planting', sa.Integer(), nullable=True),
            sa.Column('meets_rotation_requirement', sa.Boolean(), nullable=True),
            sa.Column('notes', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['spatial_zone_id'], ['spatial_zones.id'], ),
            sa.ForeignKeyConstraint(['species_id'], ['biological_species.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('crop_succession_history') and 'ix_crop_succession_history_id' not in {index['name'] for index in inspector.get_indexes('crop_succession_history')}:
        op.create_index(op.f('ix_crop_succession_history_id'), 'crop_succession_history', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('crop_succession_history') and 'ix_crop_succession_history_planting_date' not in {index['name'] for index in inspector.get_indexes('crop_succession_history')}:
        op.create_index(op.f('ix_crop_succession_history_planting_date'), 'crop_succession_history', ['planting_date'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('crop_succession_history') and 'ix_crop_succession_history_spatial_zone_id' not in {index['name'] for index in inspector.get_indexes('crop_succession_history')}:
        op.create_index(op.f('ix_crop_succession_history_spatial_zone_id'), 'crop_succession_history', ['spatial_zone_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('crop_succession_history') and 'ix_crop_succession_history_species_id' not in {index['name'] for index in inspector.get_indexes('crop_succession_history')}:
        op.create_index(op.f('ix_crop_succession_history_species_id'), 'crop_succession_history', ['species_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('devices'):
        op.create_table('devices',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('device_type', sa.String(length=50), nullable=False),
            sa.Column('subtype', sa.String(length=50), nullable=True),
            sa.Column('zone_id', sa.Integer(), nullable=True),
            sa.Column('device_id', sa.String(length=100), nullable=False),
            sa.Column('name', sa.String(length=100), nullable=False),
            sa.Column('position_x', sa.Float(), nullable=False),
            sa.Column('position_y', sa.Float(), nullable=False),
            sa.Column('position_z', sa.Float(), nullable=False),
            sa.Column('status', sa.String(), nullable=False),
            sa.Column('asset_ratio', sa.String(), nullable=False),
            sa.Column('last_reading', sa.Float(), nullable=False),
            sa.Column('units', sa.String(), nullable=False),
            sa.Column('battery_level', sa.Float(), nullable=True),
            sa.Column('payload_capacity', sa.String(), nullable=True),
            sa.Column('max_speed_m_s', sa.Float(), nullable=True),
            sa.Column('environment_data', sa.Text(), nullable=True),
            sa.ForeignKeyConstraint(['zone_id'], ['zones.id'], ),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('device_id')
            )
    if not sa.inspect(op.get_bind()).has_table('emergency_events'):
        op.create_table('emergency_events',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('event_id', sa.String(length=100), nullable=False),
            sa.Column('event_type', sa.String(length=100), nullable=False),
            sa.Column('severity', sa.String(length=20), nullable=False),
            sa.Column('description', sa.Text(), nullable=False),
            sa.Column('triggered_by', sa.String(length=255), nullable=True),
            sa.Column('triggered_by_user', sa.Integer(), nullable=True),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('response_timestamp', sa.DateTime(), nullable=True),
            sa.Column('resolution_timestamp', sa.DateTime(), nullable=True),
            sa.Column('affected_systems', sa.JSON(), nullable=True),
            sa.Column('root_cause', sa.Text(), nullable=True),
            sa.Column('metadata', sa.JSON(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.ForeignKeyConstraint(['triggered_by_user'], ['users.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('emergency_events') and 'ix_emergency_events_event_id' not in {index['name'] for index in inspector.get_indexes('emergency_events')}:
        op.create_index(op.f('ix_emergency_events_event_id'), 'emergency_events', ['event_id'], unique=True)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('emergency_events') and 'ix_emergency_events_event_type' not in {index['name'] for index in inspector.get_indexes('emergency_events')}:
        op.create_index(op.f('ix_emergency_events_event_type'), 'emergency_events', ['event_type'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('emergency_events') and 'ix_emergency_events_id' not in {index['name'] for index in inspector.get_indexes('emergency_events')}:
        op.create_index(op.f('ix_emergency_events_id'), 'emergency_events', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('emergency_events') and 'ix_emergency_events_status' not in {index['name'] for index in inspector.get_indexes('emergency_events')}:
        op.create_index(op.f('ix_emergency_events_status'), 'emergency_events', ['status'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('emergency_events') and 'ix_emergency_events_tenant_id' not in {index['name'] for index in inspector.get_indexes('emergency_events')}:
        op.create_index(op.f('ix_emergency_events_tenant_id'), 'emergency_events', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('environmental_zones'):
        op.create_table('environmental_zones',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('zone_id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('current_temperature', sa.Float(), nullable=True),
            sa.Column('setpoint', sa.Float(), nullable=True),
            sa.Column('min_setpoint', sa.Float(), nullable=True),
            sa.Column('max_setpoint', sa.Float(), nullable=True),
            sa.Column('occupancy_count', sa.Integer(), nullable=True),
            sa.Column('occupancy_detection_enabled', sa.Boolean(), nullable=True),
            sa.Column('hvac_mode', sa.String(length=20), nullable=True),
            sa.Column('fan_mode', sa.String(length=20), nullable=True),
            sa.Column('sleep_setpoint', sa.Float(), nullable=True),
            sa.Column('day_setpoint', sa.Float(), nullable=True),
            sa.Column('evening_setpoint', sa.Float(), nullable=True),
            sa.Column('active_scene', sa.String(length=50), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.ForeignKeyConstraint(['zone_id'], ['zones.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('environmental_zones') and 'ix_environmental_zones_id' not in {index['name'] for index in inspector.get_indexes('environmental_zones')}:
        op.create_index(op.f('ix_environmental_zones_id'), 'environmental_zones', ['id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('hvac_schedules'):
        op.create_table('hvac_schedules',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('zone_id', sa.Integer(), nullable=False),
            sa.Column('name', sa.String(length=200), nullable=False),
            sa.Column('setpoint', sa.Float(), nullable=False),
            sa.Column('scheduled_at', sa.DateTime(), nullable=False),
            sa.Column('recurring', sa.Boolean(), nullable=True),
            sa.Column('interval_days', sa.Integer(), nullable=True),
            sa.Column('operator_confirmed', sa.Boolean(), nullable=False),
            sa.Column('enabled', sa.Boolean(), nullable=True),
            sa.Column('cron', sa.String(length=200), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.ForeignKeyConstraint(['zone_id'], ['zones.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('hvac_schedules') and 'ix_hvac_schedules_id' not in {index['name'] for index in inspector.get_indexes('hvac_schedules')}:
        op.create_index(op.f('ix_hvac_schedules_id'), 'hvac_schedules', ['id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('inventory_items'):
        op.create_table('inventory_items',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('facility_id', sa.Integer(), nullable=False),
            sa.Column('name', sa.String(length=120), nullable=False),
            sa.Column('description', sa.String(length=300), nullable=True),
            sa.Column('quantity', sa.Float(), nullable=False),
            sa.Column('unit', sa.String(length=30), nullable=True),
            sa.Column('lot_number', sa.String(length=80), nullable=True),
            sa.Column('expires_at', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['facility_id'], ['storage_facilities.id'], ),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('inventory_items') and 'ix_inventory_items_id' not in {index['name'] for index in inspector.get_indexes('inventory_items')}:
        op.create_index(op.f('ix_inventory_items_id'), 'inventory_items', ['id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('system_alerts'):
        op.create_table('system_alerts',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('alert_type', sa.String(length=100), nullable=False),
            sa.Column('severity', sa.String(length=20), nullable=False),
            sa.Column('title', sa.String(length=255), nullable=False),
            sa.Column('message', sa.Text(), nullable=False),
            sa.Column('source', sa.String(length=255), nullable=False),
            sa.Column('data', sa.JSON(), nullable=True),
            sa.Column('acknowledged', sa.Boolean(), nullable=True),
            sa.Column('acknowledged_by', sa.Integer(), nullable=True),
            sa.Column('acknowledged_at', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['acknowledged_by'], ['users.id'], ),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('system_alerts') and 'ix_system_alerts_alert_type' not in {index['name'] for index in inspector.get_indexes('system_alerts')}:
        op.create_index(op.f('ix_system_alerts_alert_type'), 'system_alerts', ['alert_type'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('system_alerts') and 'ix_system_alerts_id' not in {index['name'] for index in inspector.get_indexes('system_alerts')}:
        op.create_index(op.f('ix_system_alerts_id'), 'system_alerts', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('system_alerts') and 'ix_system_alerts_severity' not in {index['name'] for index in inspector.get_indexes('system_alerts')}:
        op.create_index(op.f('ix_system_alerts_severity'), 'system_alerts', ['severity'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('system_alerts') and 'ix_system_alerts_source' not in {index['name'] for index in inspector.get_indexes('system_alerts')}:
        op.create_index(op.f('ix_system_alerts_source'), 'system_alerts', ['source'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('system_alerts') and 'ix_system_alerts_tenant_id' not in {index['name'] for index in inspector.get_indexes('system_alerts')}:
        op.create_index(op.f('ix_system_alerts_tenant_id'), 'system_alerts', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('weather_forecast_cache'):
        op.create_table('weather_forecast_cache',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=True),
            sa.Column('zone_id', sa.Integer(), nullable=True),
            sa.Column('computed_at', sa.DateTime(), nullable=True),
            sa.Column('horizon_hours', sa.Integer(), nullable=True),
            sa.Column('forecast', sa.JSON(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.ForeignKeyConstraint(['zone_id'], ['zones.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('weather_forecast_cache') and 'ix_weather_forecast_cache_id' not in {index['name'] for index in inspector.get_indexes('weather_forecast_cache')}:
        op.create_index(op.f('ix_weather_forecast_cache_id'), 'weather_forecast_cache', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('weather_forecast_cache') and 'ix_weather_forecast_cache_tenant_id' not in {index['name'] for index in inspector.get_indexes('weather_forecast_cache')}:
        op.create_index(op.f('ix_weather_forecast_cache_tenant_id'), 'weather_forecast_cache', ['tenant_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('weather_forecast_cache') and 'ix_weather_forecast_cache_zone_id' not in {index['name'] for index in inspector.get_indexes('weather_forecast_cache')}:
        op.create_index(op.f('ix_weather_forecast_cache_zone_id'), 'weather_forecast_cache', ['zone_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('zone_communication_channels'):
        op.create_table('zone_communication_channels',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('zone_id', sa.Integer(), nullable=False),
            sa.Column('channel_name', sa.String(length=255), nullable=False),
            sa.Column('protocol', sa.String(length=100), nullable=True),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('connected_zones', sa.JSON(), nullable=True),
            sa.Column('active_connections', sa.Integer(), nullable=True),
            sa.Column('signal_strength', sa.Float(), nullable=True),
            sa.Column('latency_ms', sa.Float(), nullable=True),
            sa.Column('bandwidth_mbps', sa.Float(), nullable=True),
            sa.Column('message_throughput', sa.Integer(), nullable=True),
            sa.Column('last_message', sa.DateTime(), nullable=True),
            sa.Column('channel_metadata', sa.JSON(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.ForeignKeyConstraint(['zone_id'], ['zones.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('zone_communication_channels') and 'ix_zone_communication_channels_id' not in {index['name'] for index in inspector.get_indexes('zone_communication_channels')}:
        op.create_index(op.f('ix_zone_communication_channels_id'), 'zone_communication_channels', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('zone_communication_channels') and 'ix_zone_communication_channels_tenant_id' not in {index['name'] for index in inspector.get_indexes('zone_communication_channels')}:
        op.create_index(op.f('ix_zone_communication_channels_tenant_id'), 'zone_communication_channels', ['tenant_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('zone_communication_channels') and 'ix_zone_communication_channels_zone_id' not in {index['name'] for index in inspector.get_indexes('zone_communication_channels')}:
        op.create_index(op.f('ix_zone_communication_channels_zone_id'), 'zone_communication_channels', ['zone_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('agricultural_sensor_readings'):
        op.create_table('agricultural_sensor_readings',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('sensor_id', sa.Integer(), nullable=False),
            sa.Column('timestamp', sa.DateTime(), nullable=False),
            sa.Column('value', sa.Float(), nullable=False),
            sa.Column('unit', sa.String(length=50), nullable=True),
            sa.Column('confidence', sa.Float(), nullable=True),
            sa.Column('is_anomaly', sa.Boolean(), nullable=True),
            sa.Column('notes', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['sensor_id'], ['agricultural_sensors.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('agricultural_sensor_readings') and 'ix_agricultural_sensor_readings_id' not in {index['name'] for index in inspector.get_indexes('agricultural_sensor_readings')}:
        op.create_index(op.f('ix_agricultural_sensor_readings_id'), 'agricultural_sensor_readings', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('agricultural_sensor_readings') and 'ix_agricultural_sensor_readings_sensor_id' not in {index['name'] for index in inspector.get_indexes('agricultural_sensor_readings')}:
        op.create_index(op.f('ix_agricultural_sensor_readings_sensor_id'), 'agricultural_sensor_readings', ['sensor_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('agricultural_sensor_readings') and 'ix_agricultural_sensor_readings_timestamp' not in {index['name'] for index in inspector.get_indexes('agricultural_sensor_readings')}:
        op.create_index(op.f('ix_agricultural_sensor_readings_timestamp'), 'agricultural_sensor_readings', ['timestamp'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('air_quality_alerts'):
        op.create_table('air_quality_alerts',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('environmental_zone_id', sa.Integer(), nullable=False),
            sa.Column('zone_id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('alert_type', sa.String(length=50), nullable=False),
            sa.Column('severity', sa.String(length=20), nullable=True),
            sa.Column('metric_value', sa.Float(), nullable=False),
            sa.Column('threshold', sa.Float(), nullable=False),
            sa.Column('action_taken', sa.String(length=100), nullable=True),
            sa.Column('resolved', sa.Boolean(), nullable=True),
            sa.Column('triggered_at', sa.DateTime(), nullable=True),
            sa.Column('resolved_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['environmental_zone_id'], ['environmental_zones.id'], ),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.ForeignKeyConstraint(['zone_id'], ['zones.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('air_quality_alerts') and 'ix_air_quality_alerts_id' not in {index['name'] for index in inspector.get_indexes('air_quality_alerts')}:
        op.create_index(op.f('ix_air_quality_alerts_id'), 'air_quality_alerts', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('air_quality_alerts') and 'ix_air_quality_alerts_triggered_at' not in {index['name'] for index in inspector.get_indexes('air_quality_alerts')}:
        op.create_index(op.f('ix_air_quality_alerts_triggered_at'), 'air_quality_alerts', ['triggered_at'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('alert_delivery_statuses'):
        op.create_table('alert_delivery_statuses',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('alert_id', sa.Integer(), nullable=False),
            sa.Column('provider', sa.String(length=100), nullable=False),
            sa.Column('status', sa.String(length=50), nullable=False),
            sa.Column('attempts', sa.Integer(), nullable=True),
            sa.Column('last_error', sa.Text(), nullable=True),
            sa.Column('last_attempt_at', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['alert_id'], ['system_alerts.id'], ),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('alert_delivery_statuses') and 'ix_alert_delivery_statuses_alert_id' not in {index['name'] for index in inspector.get_indexes('alert_delivery_statuses')}:
        op.create_index(op.f('ix_alert_delivery_statuses_alert_id'), 'alert_delivery_statuses', ['alert_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('alert_delivery_statuses') and 'ix_alert_delivery_statuses_id' not in {index['name'] for index in inspector.get_indexes('alert_delivery_statuses')}:
        op.create_index(op.f('ix_alert_delivery_statuses_id'), 'alert_delivery_statuses', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('alert_delivery_statuses') and 'ix_alert_delivery_statuses_tenant_id' not in {index['name'] for index in inspector.get_indexes('alert_delivery_statuses')}:
        op.create_index(op.f('ix_alert_delivery_statuses_tenant_id'), 'alert_delivery_statuses', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('automation_jobs'):
        op.create_table('automation_jobs',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('device_id', sa.Integer(), nullable=True),
            sa.Column('name', sa.String(length=200), nullable=False),
            sa.Column('command', sa.Text(), nullable=False),
            sa.Column('parameters', sa.JSON(), nullable=True),
            sa.Column('scheduled_at', sa.DateTime(), nullable=True),
            sa.Column('cron', sa.String(length=120), nullable=True),
            sa.Column('recurring', sa.Boolean(), nullable=True),
            sa.Column('operator_confirmed', sa.Boolean(), nullable=False),
            sa.Column('status', sa.String(length=30), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['device_id'], ['automation_devices.id'], ),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('automation_jobs') and 'ix_automation_jobs_id' not in {index['name'] for index in inspector.get_indexes('automation_jobs')}:
        op.create_index(op.f('ix_automation_jobs_id'), 'automation_jobs', ['id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('backup_power_states'):
        op.create_table('backup_power_states',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('event_id', sa.Integer(), nullable=True),
            sa.Column('is_active', sa.Boolean(), nullable=True),
            sa.Column('power_mode', sa.String(length=50), nullable=True),
            sa.Column('battery_level_percent', sa.Float(), nullable=True),
            sa.Column('battery_capacity_wh', sa.Float(), nullable=True),
            sa.Column('estimated_runtime_hours', sa.Float(), nullable=True),
            sa.Column('solar_generation_w', sa.Float(), nullable=True),
            sa.Column('solar_max_capacity_w', sa.Float(), nullable=True),
            sa.Column('current_load_w', sa.Float(), nullable=True),
            sa.Column('max_load_w', sa.Float(), nullable=True),
            sa.Column('transition_timestamp', sa.DateTime(), nullable=True),
            sa.Column('transition_reason', sa.String(length=255), nullable=True),
            sa.Column('transition_duration_ms', sa.Integer(), nullable=True),
            sa.Column('recovery_status', sa.String(length=50), nullable=True),
            sa.Column('recovery_eta_seconds', sa.Integer(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['event_id'], ['emergency_events.id'], ),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('backup_power_states') and 'ix_backup_power_states_event_id' not in {index['name'] for index in inspector.get_indexes('backup_power_states')}:
        op.create_index(op.f('ix_backup_power_states_event_id'), 'backup_power_states', ['event_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('backup_power_states') and 'ix_backup_power_states_id' not in {index['name'] for index in inspector.get_indexes('backup_power_states')}:
        op.create_index(op.f('ix_backup_power_states_id'), 'backup_power_states', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('backup_power_states') and 'ix_backup_power_states_is_active' not in {index['name'] for index in inspector.get_indexes('backup_power_states')}:
        op.create_index(op.f('ix_backup_power_states_is_active'), 'backup_power_states', ['is_active'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('backup_power_states') and 'ix_backup_power_states_tenant_id' not in {index['name'] for index in inspector.get_indexes('backup_power_states')}:
        op.create_index(op.f('ix_backup_power_states_tenant_id'), 'backup_power_states', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('biological_metrics'):
        op.create_table('biological_metrics',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('crop_instance_id', sa.Integer(), nullable=False),
            sa.Column('measurement_date', sa.DateTime(), nullable=False),
            sa.Column('health_score', sa.Float(), nullable=True),
            sa.Column('health_status', sa.String(length=50), nullable=True),
            sa.Column('ndvi', sa.Float(), nullable=True),
            sa.Column('chlorophyll_content', sa.Float(), nullable=True),
            sa.Column('canopy_coverage_percent', sa.Float(), nullable=True),
            sa.Column('leaf_area_index', sa.Float(), nullable=True),
            sa.Column('nitrogen_level', sa.Float(), nullable=True),
            sa.Column('phosphorus_level', sa.Float(), nullable=True),
            sa.Column('potassium_level', sa.Float(), nullable=True),
            sa.Column('soil_health_status', sa.String(length=50), nullable=True),
            sa.Column('pest_detected', sa.Boolean(), nullable=True),
            sa.Column('pest_types', sa.JSON(), nullable=True),
            sa.Column('pest_severity', sa.String(length=50), nullable=True),
            sa.Column('disease_detected', sa.Boolean(), nullable=True),
            sa.Column('disease_types', sa.JSON(), nullable=True),
            sa.Column('disease_severity', sa.String(length=50), nullable=True),
            sa.Column('height_cm', sa.Float(), nullable=True),
            sa.Column('stem_diameter_cm', sa.Float(), nullable=True),
            sa.Column('leaf_count', sa.Integer(), nullable=True),
            sa.Column('flower_count', sa.Integer(), nullable=True),
            sa.Column('fruit_count', sa.Integer(), nullable=True),
            sa.Column('temperature_avg_c', sa.Float(), nullable=True),
            sa.Column('humidity_avg_percent', sa.Float(), nullable=True),
            sa.Column('soil_moisture_percent', sa.Float(), nullable=True),
            sa.Column('light_hours', sa.Float(), nullable=True),
            sa.Column('recommendations', sa.JSON(), nullable=True),
            sa.Column('data_sources', sa.JSON(), nullable=True),
            sa.Column('confidence_score', sa.Float(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['crop_instance_id'], ['crop_instances.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('biological_metrics') and 'ix_biological_metrics_crop_instance_id' not in {index['name'] for index in inspector.get_indexes('biological_metrics')}:
        op.create_index(op.f('ix_biological_metrics_crop_instance_id'), 'biological_metrics', ['crop_instance_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('biological_metrics') and 'ix_biological_metrics_id' not in {index['name'] for index in inspector.get_indexes('biological_metrics')}:
        op.create_index(op.f('ix_biological_metrics_id'), 'biological_metrics', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('biological_metrics') and 'ix_biological_metrics_measurement_date' not in {index['name'] for index in inspector.get_indexes('biological_metrics')}:
        op.create_index(op.f('ix_biological_metrics_measurement_date'), 'biological_metrics', ['measurement_date'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('comfort_feedback'):
        op.create_table('comfort_feedback',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('environmental_zone_id', sa.Integer(), nullable=False),
            sa.Column('zone_id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('comfort_rating', sa.Integer(), nullable=False),
            sa.Column('temperature', sa.Float(), nullable=False),
            sa.Column('humidity', sa.Float(), nullable=False),
            sa.Column('co2_ppm', sa.Float(), nullable=True),
            sa.Column('notes', sa.String(length=500), nullable=True),
            sa.Column('recorded_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['environmental_zone_id'], ['environmental_zones.id'], ),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
            sa.ForeignKeyConstraint(['zone_id'], ['zones.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('comfort_feedback') and 'ix_comfort_feedback_id' not in {index['name'] for index in inspector.get_indexes('comfort_feedback')}:
        op.create_index(op.f('ix_comfort_feedback_id'), 'comfort_feedback', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('comfort_feedback') and 'ix_comfort_feedback_recorded_at' not in {index['name'] for index in inspector.get_indexes('comfort_feedback')}:
        op.create_index(op.f('ix_comfort_feedback_recorded_at'), 'comfort_feedback', ['recorded_at'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('companion_plantings'):
        op.create_table('companion_plantings',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('rotation_plan_id', sa.Integer(), nullable=False),
            sa.Column('crop_a_species_id', sa.Integer(), nullable=False),
            sa.Column('crop_b_species_id', sa.Integer(), nullable=False),
            sa.Column('relationship_type', sa.String(length=50), nullable=False),
            sa.Column('compatibility_score', sa.Float(), nullable=True),
            sa.Column('reason', sa.Text(), nullable=True),
            sa.Column('benefits', sa.JSON(), nullable=True),
            sa.Column('risks', sa.JSON(), nullable=True),
            sa.Column('distance_cm', sa.Float(), nullable=True),
            sa.Column('arrangement_pattern', sa.String(length=50), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['crop_a_species_id'], ['biological_species.id'], ),
            sa.ForeignKeyConstraint(['crop_b_species_id'], ['biological_species.id'], ),
            sa.ForeignKeyConstraint(['rotation_plan_id'], ['crop_rotation_plans.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('companion_plantings') and 'ix_companion_plantings_crop_a_species_id' not in {index['name'] for index in inspector.get_indexes('companion_plantings')}:
        op.create_index(op.f('ix_companion_plantings_crop_a_species_id'), 'companion_plantings', ['crop_a_species_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('companion_plantings') and 'ix_companion_plantings_crop_b_species_id' not in {index['name'] for index in inspector.get_indexes('companion_plantings')}:
        op.create_index(op.f('ix_companion_plantings_crop_b_species_id'), 'companion_plantings', ['crop_b_species_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('companion_plantings') and 'ix_companion_plantings_id' not in {index['name'] for index in inspector.get_indexes('companion_plantings')}:
        op.create_index(op.f('ix_companion_plantings_id'), 'companion_plantings', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('companion_plantings') and 'ix_companion_plantings_rotation_plan_id' not in {index['name'] for index in inspector.get_indexes('companion_plantings')}:
        op.create_index(op.f('ix_companion_plantings_rotation_plan_id'), 'companion_plantings', ['rotation_plan_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('crop_lifecycle_events'):
        op.create_table('crop_lifecycle_events',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('crop_instance_id', sa.Integer(), nullable=False),
            sa.Column('event_type', sa.String(length=100), nullable=False),
            sa.Column('event_date', sa.DateTime(), nullable=False),
            sa.Column('description', sa.Text(), nullable=True),
            sa.Column('data', sa.JSON(), nullable=True),
            sa.Column('action_taken', sa.String(length=255), nullable=True),
            sa.Column('action_date', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['crop_instance_id'], ['crop_instances.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('crop_lifecycle_events') and 'ix_crop_lifecycle_events_crop_instance_id' not in {index['name'] for index in inspector.get_indexes('crop_lifecycle_events')}:
        op.create_index(op.f('ix_crop_lifecycle_events_crop_instance_id'), 'crop_lifecycle_events', ['crop_instance_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('crop_lifecycle_events') and 'ix_crop_lifecycle_events_event_date' not in {index['name'] for index in inspector.get_indexes('crop_lifecycle_events')}:
        op.create_index(op.f('ix_crop_lifecycle_events_event_date'), 'crop_lifecycle_events', ['event_date'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('crop_lifecycle_events') and 'ix_crop_lifecycle_events_event_type' not in {index['name'] for index in inspector.get_indexes('crop_lifecycle_events')}:
        op.create_index(op.f('ix_crop_lifecycle_events_event_type'), 'crop_lifecycle_events', ['event_type'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('crop_lifecycle_events') and 'ix_crop_lifecycle_events_id' not in {index['name'] for index in inspector.get_indexes('crop_lifecycle_events')}:
        op.create_index(op.f('ix_crop_lifecycle_events_id'), 'crop_lifecycle_events', ['id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('data_backup_snapshots'):
        op.create_table('data_backup_snapshots',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('event_id', sa.Integer(), nullable=True),
            sa.Column('snapshot_id', sa.String(length=255), nullable=False),
            sa.Column('source', sa.String(length=255), nullable=False),
            sa.Column('record_count', sa.Integer(), nullable=True),
            sa.Column('data_hash', sa.String(length=255), nullable=False),
            sa.Column('storage_uri', sa.String(length=1024), nullable=False),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('integrity_verified', sa.Boolean(), nullable=True),
            sa.Column('verification_hash', sa.String(length=255), nullable=True),
            sa.Column('verification_notes', sa.Text(), nullable=True),
            sa.Column('verified_at', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('completed_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['event_id'], ['emergency_events.id'], ),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('data_backup_snapshots') and 'ix_data_backup_snapshots_event_id' not in {index['name'] for index in inspector.get_indexes('data_backup_snapshots')}:
        op.create_index(op.f('ix_data_backup_snapshots_event_id'), 'data_backup_snapshots', ['event_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('data_backup_snapshots') and 'ix_data_backup_snapshots_id' not in {index['name'] for index in inspector.get_indexes('data_backup_snapshots')}:
        op.create_index(op.f('ix_data_backup_snapshots_id'), 'data_backup_snapshots', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('data_backup_snapshots') and 'ix_data_backup_snapshots_snapshot_id' not in {index['name'] for index in inspector.get_indexes('data_backup_snapshots')}:
        op.create_index(op.f('ix_data_backup_snapshots_snapshot_id'), 'data_backup_snapshots', ['snapshot_id'], unique=True)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('data_backup_snapshots') and 'ix_data_backup_snapshots_tenant_id' not in {index['name'] for index in inspector.get_indexes('data_backup_snapshots')}:
        op.create_index(op.f('ix_data_backup_snapshots_tenant_id'), 'data_backup_snapshots', ['tenant_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('emergency_responses'):
        op.create_table('emergency_responses',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('event_id', sa.Integer(), nullable=False),
            sa.Column('action_type', sa.String(length=100), nullable=False),
            sa.Column('action_name', sa.String(length=255), nullable=False),
            sa.Column('description', sa.Text(), nullable=True),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('priority', sa.Integer(), nullable=True),
            sa.Column('affected_robots', sa.JSON(), nullable=True),
            sa.Column('affected_zones', sa.JSON(), nullable=True),
            sa.Column('affected_tasks', sa.JSON(), nullable=True),
            sa.Column('initiated_at', sa.DateTime(), nullable=True),
            sa.Column('completed_at', sa.DateTime(), nullable=True),
            sa.Column('execution_time_ms', sa.Integer(), nullable=True),
            sa.Column('success', sa.Boolean(), nullable=True),
            sa.Column('error_message', sa.Text(), nullable=True),
            sa.Column('result_data', sa.JSON(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['event_id'], ['emergency_events.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('emergency_responses') and 'ix_emergency_responses_event_id' not in {index['name'] for index in inspector.get_indexes('emergency_responses')}:
        op.create_index(op.f('ix_emergency_responses_event_id'), 'emergency_responses', ['event_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('emergency_responses') and 'ix_emergency_responses_id' not in {index['name'] for index in inspector.get_indexes('emergency_responses')}:
        op.create_index(op.f('ix_emergency_responses_id'), 'emergency_responses', ['id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('environmental_readings'):
        op.create_table('environmental_readings',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('environmental_zone_id', sa.Integer(), nullable=False),
            sa.Column('zone_id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('temperature', sa.Float(), nullable=False),
            sa.Column('humidity', sa.Float(), nullable=False),
            sa.Column('co2_ppm', sa.Float(), nullable=True),
            sa.Column('voc_ppb', sa.Float(), nullable=True),
            sa.Column('pm25', sa.Float(), nullable=True),
            sa.Column('hvac_output', sa.Float(), nullable=True),
            sa.Column('compressor_speed_hz', sa.Float(), nullable=True),
            sa.Column('fan_speed_percent', sa.Float(), nullable=True),
            sa.Column('sensor_status', sa.String(length=20), nullable=True),
            sa.Column('timestamp', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['environmental_zone_id'], ['environmental_zones.id'], ),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.ForeignKeyConstraint(['zone_id'], ['zones.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('environmental_readings') and 'ix_environmental_readings_id' not in {index['name'] for index in inspector.get_indexes('environmental_readings')}:
        op.create_index(op.f('ix_environmental_readings_id'), 'environmental_readings', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('environmental_readings') and 'ix_environmental_readings_timestamp' not in {index['name'] for index in inspector.get_indexes('environmental_readings')}:
        op.create_index(op.f('ix_environmental_readings_timestamp'), 'environmental_readings', ['timestamp'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('hvac_maintenance_logs'):
        op.create_table('hvac_maintenance_logs',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('environmental_zone_id', sa.Integer(), nullable=False),
            sa.Column('zone_id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('maintenance_type', sa.String(length=50), nullable=False),
            sa.Column('component', sa.String(length=100), nullable=False),
            sa.Column('runtime_hours', sa.Float(), nullable=True),
            sa.Column('filter_pressure_drop_pa', sa.Float(), nullable=True),
            sa.Column('filter_life_percent', sa.Float(), nullable=True),
            sa.Column('compressor_amps', sa.Float(), nullable=True),
            sa.Column('performed_date', sa.DateTime(), nullable=True),
            sa.Column('next_scheduled_date', sa.DateTime(), nullable=True),
            sa.Column('logged_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['environmental_zone_id'], ['environmental_zones.id'], ),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.ForeignKeyConstraint(['zone_id'], ['zones.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('hvac_maintenance_logs') and 'ix_hvac_maintenance_logs_id' not in {index['name'] for index in inspector.get_indexes('hvac_maintenance_logs')}:
        op.create_index(op.f('ix_hvac_maintenance_logs_id'), 'hvac_maintenance_logs', ['id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('recovery_procedures'):
        op.create_table('recovery_procedures',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('event_id', sa.Integer(), nullable=False),
            sa.Column('procedure_name', sa.String(length=255), nullable=False),
            sa.Column('procedure_type', sa.String(length=100), nullable=False),
            sa.Column('description', sa.Text(), nullable=True),
            sa.Column('status', sa.String(length=50), nullable=True),
            sa.Column('estimated_duration_minutes', sa.Integer(), nullable=True),
            sa.Column('actual_duration_minutes', sa.Integer(), nullable=True),
            sa.Column('total_steps', sa.Integer(), nullable=True),
            sa.Column('completed_steps', sa.Integer(), nullable=True),
            sa.Column('current_step', sa.String(length=255), nullable=True),
            sa.Column('success', sa.Boolean(), nullable=True),
            sa.Column('validation_passed', sa.Boolean(), nullable=True),
            sa.Column('error_log', sa.Text(), nullable=True),
            sa.Column('rollback_performed', sa.Boolean(), nullable=True),
            sa.Column('started_at', sa.DateTime(), nullable=True),
            sa.Column('completed_at', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['event_id'], ['emergency_events.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('recovery_procedures') and 'ix_recovery_procedures_event_id' not in {index['name'] for index in inspector.get_indexes('recovery_procedures')}:
        op.create_index(op.f('ix_recovery_procedures_event_id'), 'recovery_procedures', ['event_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('recovery_procedures') and 'ix_recovery_procedures_id' not in {index['name'] for index in inspector.get_indexes('recovery_procedures')}:
        op.create_index(op.f('ix_recovery_procedures_id'), 'recovery_procedures', ['id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('seasonal_planting_schedules'):
        op.create_table('seasonal_planting_schedules',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('rotation_plan_id', sa.Integer(), nullable=False),
            sa.Column('year_in_rotation', sa.Integer(), nullable=False),
            sa.Column('species_id', sa.Integer(), nullable=False),
            sa.Column('crop_name', sa.String(length=255), nullable=True),
            sa.Column('preferred_season', sa.String(length=50), nullable=False),
            sa.Column('start_month', sa.Integer(), nullable=True),
            sa.Column('end_month', sa.Integer(), nullable=True),
            sa.Column('expected_duration_days', sa.Integer(), nullable=True),
            sa.Column('density_per_m2', sa.Float(), nullable=True),
            sa.Column('spacing_cm', sa.Float(), nullable=True),
            sa.Column('vertical_layer', sa.String(length=20), nullable=True),
            sa.Column('companion_crops', sa.JSON(), nullable=True),
            sa.Column('incompatible_crops', sa.JSON(), nullable=True),
            sa.Column('expected_yield_kg', sa.Float(), nullable=True),
            sa.Column('water_requirement_liters', sa.Float(), nullable=True),
            sa.Column('nutrient_requirements', sa.JSON(), nullable=True),
            sa.Column('is_planned', sa.Boolean(), nullable=True),
            sa.Column('is_planted', sa.Boolean(), nullable=True),
            sa.Column('is_harvested', sa.Boolean(), nullable=True),
            sa.Column('actual_yield_kg', sa.Float(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['rotation_plan_id'], ['crop_rotation_plans.id'], ),
            sa.ForeignKeyConstraint(['species_id'], ['biological_species.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('seasonal_planting_schedules') and 'ix_seasonal_planting_schedules_id' not in {index['name'] for index in inspector.get_indexes('seasonal_planting_schedules')}:
        op.create_index(op.f('ix_seasonal_planting_schedules_id'), 'seasonal_planting_schedules', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('seasonal_planting_schedules') and 'ix_seasonal_planting_schedules_rotation_plan_id' not in {index['name'] for index in inspector.get_indexes('seasonal_planting_schedules')}:
        op.create_index(op.f('ix_seasonal_planting_schedules_rotation_plan_id'), 'seasonal_planting_schedules', ['rotation_plan_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('seasonal_planting_schedules') and 'ix_seasonal_planting_schedules_species_id' not in {index['name'] for index in inspector.get_indexes('seasonal_planting_schedules')}:
        op.create_index(op.f('ix_seasonal_planting_schedules_species_id'), 'seasonal_planting_schedules', ['species_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('weather_observations'):
        op.create_table('weather_observations',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('tenant_id', sa.Integer(), nullable=True),
            sa.Column('zone_id', sa.Integer(), nullable=True),
            sa.Column('sensor_id', sa.Integer(), nullable=True),
            sa.Column('timestamp', sa.DateTime(), nullable=False),
            sa.Column('temp_c', sa.Float(), nullable=True),
            sa.Column('humidity_percent', sa.Float(), nullable=True),
            sa.Column('wind_m_s', sa.Float(), nullable=True),
            sa.Column('precip_mm', sa.Float(), nullable=True),
            sa.Column('pressure_hpa', sa.Float(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['sensor_id'], ['sensors.id'], ),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.ForeignKeyConstraint(['zone_id'], ['zones.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('weather_observations') and 'ix_weather_observations_id' not in {index['name'] for index in inspector.get_indexes('weather_observations')}:
        op.create_index(op.f('ix_weather_observations_id'), 'weather_observations', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('weather_observations') and 'ix_weather_observations_sensor_id' not in {index['name'] for index in inspector.get_indexes('weather_observations')}:
        op.create_index(op.f('ix_weather_observations_sensor_id'), 'weather_observations', ['sensor_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('weather_observations') and 'ix_weather_observations_tenant_id' not in {index['name'] for index in inspector.get_indexes('weather_observations')}:
        op.create_index(op.f('ix_weather_observations_tenant_id'), 'weather_observations', ['tenant_id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('weather_observations') and 'ix_weather_observations_timestamp' not in {index['name'] for index in inspector.get_indexes('weather_observations')}:
        op.create_index(op.f('ix_weather_observations_timestamp'), 'weather_observations', ['timestamp'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('weather_observations') and 'ix_weather_observations_zone_id' not in {index['name'] for index in inspector.get_indexes('weather_observations')}:
        op.create_index(op.f('ix_weather_observations_zone_id'), 'weather_observations', ['zone_id'], unique=False)
    if not sa.inspect(op.get_bind()).has_table('automation_execution_logs'):
        op.create_table('automation_execution_logs',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('job_id', sa.Integer(), nullable=True),
            sa.Column('device_id', sa.Integer(), nullable=True),
            sa.Column('tenant_id', sa.Integer(), nullable=False),
            sa.Column('status', sa.String(length=30), nullable=False),
            sa.Column('output', sa.Text(), nullable=True),
            sa.Column('started_at', sa.DateTime(), nullable=True),
            sa.Column('finished_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['device_id'], ['automation_devices.id'], ),
            sa.ForeignKeyConstraint(['job_id'], ['automation_jobs.id'], ),
            sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
            sa.PrimaryKeyConstraint('id')
            )
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('automation_execution_logs') and 'ix_automation_execution_logs_id' not in {index['name'] for index in inspector.get_indexes('automation_execution_logs')}:
        op.create_index(op.f('ix_automation_execution_logs_id'), 'automation_execution_logs', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('audit_logs') and 'ix_audit_logs_id' not in {index['name'] for index in inspector.get_indexes('audit_logs')}:
        op.create_index(op.f('ix_audit_logs_id'), 'audit_logs', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('digital_twin_devices') and 'ix_digital_twin_devices_id' not in {index['name'] for index in inspector.get_indexes('digital_twin_devices')}:
        op.create_index(op.f('ix_digital_twin_devices_id'), 'digital_twin_devices', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('energy_policies') and 'ix_energy_policies_id' not in {index['name'] for index in inspector.get_indexes('energy_policies')}:
        op.create_index(op.f('ix_energy_policies_id'), 'energy_policies', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('estate_nodes') and 'ix_estate_nodes_id' not in {index['name'] for index in inspector.get_indexes('estate_nodes')}:
        op.create_index(op.f('ix_estate_nodes_id'), 'estate_nodes', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('estates') and 'ix_estates_id' not in {index['name'] for index in inspector.get_indexes('estates')}:
        op.create_index(op.f('ix_estates_id'), 'estates', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('notification_rules') and 'ix_notification_rules_id' not in {index['name'] for index in inspector.get_indexes('notification_rules')}:
        op.create_index(op.f('ix_notification_rules_id'), 'notification_rules', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('recommendation_feedback') and 'ix_recommendation_feedback_id' not in {index['name'] for index in inspector.get_indexes('recommendation_feedback')}:
        op.create_index(op.f('ix_recommendation_feedback_id'), 'recommendation_feedback', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('safety_events') and 'ix_safety_events_id' not in {index['name'] for index in inspector.get_indexes('safety_events')}:
        op.create_index(op.f('ix_safety_events_id'), 'safety_events', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('safety_rules') and 'ix_safety_rules_id' not in {index['name'] for index in inspector.get_indexes('safety_rules')}:
        op.create_index(op.f('ix_safety_rules_id'), 'safety_rules', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('scene_view_bookmarks') and 'ix_scene_view_bookmarks_id' not in {index['name'] for index in inspector.get_indexes('scene_view_bookmarks')}:
        op.create_index(op.f('ix_scene_view_bookmarks_id'), 'scene_view_bookmarks', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('sensor_data') and 'ix_sensor_data_id' not in {index['name'] for index in inspector.get_indexes('sensor_data')}:
        op.create_index(op.f('ix_sensor_data_id'), 'sensor_data', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('sensors') and 'ix_sensors_id' not in {index['name'] for index in inspector.get_indexes('sensors')}:
        op.create_index(op.f('ix_sensors_id'), 'sensors', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('sessions') and 'ix_sessions_id' not in {index['name'] for index in inspector.get_indexes('sessions')}:
        op.create_index(op.f('ix_sessions_id'), 'sessions', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('telemetry_playback_sessions') and 'ix_telemetry_playback_sessions_id' not in {index['name'] for index in inspector.get_indexes('telemetry_playback_sessions')}:
        op.create_index(op.f('ix_telemetry_playback_sessions_id'), 'telemetry_playback_sessions', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('tenants') and 'ix_tenants_id' not in {index['name'] for index in inspector.get_indexes('tenants')}:
        op.create_index(op.f('ix_tenants_id'), 'tenants', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('users') and 'ix_users_id' not in {index['name'] for index in inspector.get_indexes('users')}:
        op.create_index(op.f('ix_users_id'), 'users', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('vryndara_requests') and 'ix_vryndara_requests_id' not in {index['name'] for index in inspector.get_indexes('vryndara_requests')}:
        op.create_index(op.f('ix_vryndara_requests_id'), 'vryndara_requests', ['id'], unique=False)
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('zones') and 'ix_zones_id' not in {index['name'] for index in inspector.get_indexes('zones')}:
        op.create_index(op.f('ix_zones_id'), 'zones', ['id'], unique=False)


def downgrade() -> None:
    raise RuntimeError(
        "This schema-parity revision is forward-only; restore or roll forward instead."
    )
