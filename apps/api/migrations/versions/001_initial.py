"""Initial dispatch migration (pre-launch; recreate existing local databases)

Revision ID: 001
Revises:
Create Date: 2024-01-01 00:00:00.000000

"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS postgis')
    op.execute('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"')

    op.create_table(
        'users',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('phone', sa.String(20), unique=True, nullable=False, index=True),
        sa.Column('email', sa.String(255), unique=True, nullable=True, index=True),
        sa.Column('full_name', sa.String(100), nullable=False),
        sa.Column('role', sa.Enum('customer', 'courier', 'admin', name='userrole'), nullable=False, default='customer'),
        sa.Column('is_active', sa.Boolean(), nullable=False, default=True),
        sa.Column('is_verified', sa.Boolean(), nullable=False, default=False),
        sa.Column('password_hash', sa.String(255), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )
    op.create_index('ix_users_phone_active', 'users', ['phone', 'is_active'])

    op.create_table(
        'otp_codes',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('phone', sa.String(20), nullable=False, index=True),
        sa.Column('code_hash', sa.String(255), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False, default=0),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )
    op.create_index('ix_otp_phone_expires', 'otp_codes', ['phone', 'expires_at'])

    op.create_table(
        'courier_profiles',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), unique=True, nullable=False),
        sa.Column('status', sa.Enum('pending', 'approved', 'rejected', 'suspended', name='courierstatus'), nullable=False, default='pending'),
        sa.Column('license_number', sa.String(50), nullable=False, unique=True),
        sa.Column('license_expiry', sa.Date(), nullable=False),
        sa.Column('license_class', sa.String(10), nullable=False),
        sa.Column('rating', sa.Numeric(3, 2), nullable=False, default=5.0),
        sa.Column('total_deliveries', sa.Integer(), nullable=False, default=0),
        sa.Column('acceptance_rate', sa.Numeric(5, 2), nullable=False, default=100.0),
        sa.Column('cancellation_rate', sa.Numeric(5, 2), nullable=False, default=0.0),
        sa.Column('is_online', sa.Boolean(), nullable=False, default=False),
        sa.Column('current_lat', sa.Numeric(10, 8), nullable=True),
        sa.Column('current_lng', sa.Numeric(11, 8), nullable=True),
        sa.Column('last_location_update', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )
    op.create_index('ix_courier_profiles_status_online', 'courier_profiles', ['status', 'is_online'])

    op.create_table(
        'courier_vehicles',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('courier_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('courier_profiles.id', ondelete='CASCADE'), nullable=False),
        sa.Column('plate_number', sa.String(20), unique=True, nullable=False, index=True),
        sa.Column('make', sa.String(50), nullable=False),
        sa.Column('model', sa.String(50), nullable=False),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('color', sa.String(30), nullable=False),
        sa.Column('vehicle_type', sa.String(20), nullable=False, default='bike'),
        sa.Column('is_active', sa.Boolean(), nullable=False, default=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )

    op.create_table(
        'courier_documents',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('courier_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('courier_profiles.id', ondelete='CASCADE'), nullable=False),
        sa.Column('document_type', sa.Enum('operating_permit', 'courier_id', 'riding_license', 'vehicle_insurance', 'vehicle_inspection', 'profile_photo', 'vehicle_photo', 'other', name='documenttype'), nullable=False),
        sa.Column('status', sa.Enum('pending', 'approved', 'rejected', 'expired', name='documentstatus'), nullable=False, default='pending'),
        sa.Column('file_path', sa.String(500), nullable=False),
        sa.Column('expiry_date', sa.Date(), nullable=True),
        sa.Column('rejection_reason', sa.Text(), nullable=True),
        sa.Column('reviewed_by', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )
    op.create_index('ix_courier_documents_courier_type', 'courier_documents', ['courier_id', 'document_type'])
    op.create_index('ix_courier_documents_expiry', 'courier_documents', ['expiry_date'])

    op.create_table(
        'price_rules',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('vehicle_type', sa.Enum('bike', 'car', 'van', name='vehicletype'), nullable=False, unique=True),
        sa.Column('base_kobo', sa.Integer(), nullable=False),
        sa.Column('per_km_kobo', sa.Integer(), nullable=False),
        sa.Column('per_min_kobo', sa.Integer(), nullable=False),
        sa.Column('service_fee_kobo', sa.Integer(), nullable=False),
        sa.Column('minimum_kobo', sa.Integer(), nullable=False),
        sa.Column('rounding_increment_kobo', sa.Integer(), nullable=False, default=50),
        sa.Column('is_active', sa.Boolean(), nullable=False, default=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )

    op.create_table(
        'service_area',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('name', sa.String(100), nullable=False, default='FCT'),
        sa.Column('boundary', sa.Text(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, default=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )

    op.create_table(
        'landmarks',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('category', sa.String(50), nullable=False),
        sa.Column('lat', sa.Numeric(10, 8), nullable=False),
        sa.Column('lng', sa.Numeric(11, 8), nullable=False),
        sa.Column('area_name', sa.String(100), nullable=False),
        sa.Column('aliases', sa.JSON(), nullable=False, default=sa.text("'[]'::json")),
        sa.Column('is_active', sa.Boolean(), nullable=False, default=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )
    op.create_index('ix_landmarks_area', 'landmarks', ['area_name'])
    op.create_index('ix_landmarks_location', 'landmarks', ['lat', 'lng'])

    op.create_table(
        'deliveries',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('customer_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('courier_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('status', sa.Enum('requested', 'assigned', 'picked_up', 'in_transit', 'delivered', 'cancelled', 'expired', 'failed', name='deliverystatus'), nullable=False, default='requested'),
        sa.Column('vehicle_type', sa.Enum('bike', 'car', 'van', name='vehicletype'), nullable=False, default='bike'),
        sa.Column('speed', sa.Enum('standard', 'express', 'scheduled', name='deliveryspeed'), nullable=False, default='standard'),
        sa.Column('scheduled_for', sa.DateTime(timezone=True), nullable=True),
        sa.Column('package_type', sa.Enum('document', 'small_parcel', 'pharmacy', 'box', 'other', name='packagetype'), nullable=False, default='small_parcel'),
        sa.Column('quantity', sa.Integer(), nullable=False, default=1),
        sa.Column('fragile', sa.Boolean(), nullable=False, default=False),
        sa.Column('receiver_name', sa.String(100), nullable=False),
        sa.Column('receiver_phone', sa.String(20), nullable=False),
        sa.Column('gate_instruction', sa.String(500), nullable=True),
        sa.Column('pickup_photo_url', sa.String(500), nullable=True),
        sa.Column('proof_photo_url', sa.String(500), nullable=True),
        sa.Column('who_pays', sa.Enum('sender', 'receiver', name='whopays'), nullable=False, default='sender'),
        sa.Column('payment_method', sa.Enum('cash', 'card', 'transfer', 'cash_on_delivery', name='paymentmethod'), nullable=False, default='cash_on_delivery'),
        sa.Column('pickup_lat', sa.Numeric(10, 8), nullable=False),
        sa.Column('pickup_lng', sa.Numeric(11, 8), nullable=False),
        sa.Column('pickup_address', sa.String(500), nullable=False),
        sa.Column('dropoff_lat', sa.Numeric(10, 8), nullable=False),
        sa.Column('dropoff_lng', sa.Numeric(11, 8), nullable=False),
        sa.Column('dropoff_address', sa.String(500), nullable=False),
        sa.Column('distance_km', sa.Numeric(8, 3), nullable=True),
        sa.Column('duration_min', sa.Integer(), nullable=True),
        sa.Column('price_estimate_kobo', sa.Integer(), nullable=False),
        sa.Column('price_final_kobo', sa.Integer(), nullable=True),
        sa.Column('commission_kobo', sa.Integer(), nullable=True),
        sa.Column('service_fee_kobo', sa.Integer(), nullable=False),
        sa.Column('cod_amount_kobo', sa.Integer(), nullable=False, default=0),
        sa.Column('pickup_code', sa.String(4), nullable=True),
        sa.Column('receiver_code', sa.String(4), nullable=True),
        sa.Column('pickup_code_verified_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('receiver_code_verified_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('requested_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('assigned_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('arrived_pickup_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('picked_up_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('in_transit_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('delivered_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('failed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('cancellation_reason', sa.Text(), nullable=True),
        sa.Column('failure_reason', sa.Text(), nullable=True),
        sa.Column('cancelled_by_role', sa.String(20), nullable=True),
        sa.Column('route_geometry', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )
    op.create_index('ix_deliveries_customer_status', 'deliveries', ['customer_id', 'status'])
    op.create_index('ix_deliveries_courier_status', 'deliveries', ['courier_id', 'status'])
    op.create_index('ix_deliveries_status_created', 'deliveries', ['status', 'created_at'])
    op.create_index('ix_deliveries_expires', 'deliveries', ['expires_at'])

    op.create_table(
        'delivery_events',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('delivery_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('deliveries.id', ondelete='CASCADE'), nullable=False),
        sa.Column('event_type', sa.Enum('created', 'assigned', 'released', 'arrived_pickup', 'picked_up', 'in_transit', 'delivered', 'cancelled', 'expired', 'failed', 'pickup_code_verified', 'receiver_code_verified', 'photo_uploaded', name='deliveryeventtype'), nullable=False),
        sa.Column('actor_role', sa.String(20), nullable=False),
        sa.Column('actor_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('event_metadata', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )
    op.create_index('ix_delivery_events_delivery_created', 'delivery_events', ['delivery_id', 'created_at'])


    op.create_table(
        'payments',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('delivery_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('deliveries.id', ondelete='CASCADE'), nullable=True),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=True),
        sa.Column('purpose', sa.Enum('delivery', 'remittance', name='paymentpurpose'), nullable=False, default='delivery'),
        sa.Column('provider', sa.Enum('paystack', 'cash', 'manual', name='paymentprovider'), nullable=False),
        sa.Column('status', sa.Enum('pending', 'processing', 'success', 'failed', 'abandoned', 'refund_pending', 'refunded', name='paymentstatus'), nullable=False, default='pending'),
        sa.Column('method', sa.String(30), nullable=True),
        sa.Column('email', sa.String(255), nullable=True),
        sa.Column('amount_kobo', sa.Integer(), nullable=False),
        sa.Column('commission_kobo', sa.Integer(), nullable=False, default=0),
        sa.Column('net_to_courier_kobo', sa.Integer(), nullable=False, default=0),
        sa.Column('reference', sa.String(100), unique=True, nullable=False),
        sa.Column('provider_reference', sa.String(100), nullable=True),
        sa.Column('authorization_url', sa.String(500), nullable=True),
        sa.Column('access_code', sa.String(100), nullable=True),
        sa.Column('refund_reference', sa.String(100), nullable=True),
        sa.Column('payment_metadata', sa.JSON(), nullable=True),
        sa.Column('failure_reason', sa.Text(), nullable=True),
        sa.Column('paid_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('refunded_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )
    op.create_index('ix_payments_reference', 'payments', ['reference'])
    op.create_index('ix_payments_delivery_status', 'payments', ['delivery_id', 'status'])
    op.create_index('ix_payments_user_created', 'payments', ['user_id', 'created_at'])

    op.create_table(
        'ledger_entries',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('delivery_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('deliveries.id', ondelete='SET NULL'), nullable=True),
        sa.Column('entry_type', sa.String(40), nullable=False),
        sa.Column('amount_kobo', sa.Integer(), nullable=False),
        sa.Column('balance_after_kobo', sa.Integer(), nullable=False),
        sa.Column('reference', sa.String(120), unique=True, nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('entry_metadata', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )
    op.create_index('ix_ledger_user_created', 'ledger_entries', ['user_id', 'created_at'])
    op.create_index('ix_ledger_delivery', 'ledger_entries', ['delivery_id'])

    op.create_table(
        'payouts',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('courier_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('amount_kobo', sa.Integer(), nullable=False),
        sa.Column('bank_name', sa.String(100), nullable=False),
        sa.Column('account_number', sa.String(10), nullable=False),
        sa.Column('account_name', sa.String(100), nullable=False),
        sa.Column('status', sa.Enum('pending', 'paid', 'rejected', name='payoutstatus'), nullable=False, default='pending'),
        sa.Column('reference', sa.String(120), unique=True, nullable=False),
        sa.Column('admin_note', sa.Text(), nullable=True),
        sa.Column('reviewed_by', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )
    op.create_index('ix_payouts_courier_created', 'payouts', ['courier_id', 'created_at'])
    op.create_index('ix_payouts_status_created', 'payouts', ['status', 'created_at'])

    op.create_table(
        'ratings',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('delivery_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('deliveries.id', ondelete='CASCADE'), unique=True, nullable=False),
        sa.Column('rater_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('ratee_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('rater_role', sa.String(20), nullable=False),
        sa.Column('ratee_role', sa.String(20), nullable=False),
        sa.Column('score', sa.Numeric(1, 0), nullable=False),
        sa.Column('comment', sa.Text(), nullable=True),
        sa.Column('tags', sa.JSON(), nullable=False, default=sa.text("'[]'::json")),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )
    op.create_index('ix_ratings_ratee_role', 'ratings', ['ratee_id', 'ratee_role'])
    op.create_index('ix_ratings_delivery', 'ratings', ['delivery_id'])

    op.create_table(
        'incident_alerts',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('delivery_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('deliveries.id', ondelete='SET NULL'), nullable=True),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('user_role', sa.String(20), nullable=False),
        sa.Column('status', sa.Enum('active', 'responding', 'resolved', 'false_alarm', name='incidentstatus'), nullable=False, default='active'),
        sa.Column('lat', sa.Numeric(10, 8), nullable=False),
        sa.Column('lng', sa.Numeric(11, 8), nullable=False),
        sa.Column('address', sa.String(500), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('responded_by', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )
    op.create_index('ix_incident_status_created', 'incident_alerts', ['status', 'created_at'])
    op.create_index('ix_incident_user', 'incident_alerts', ['user_id'])

    op.create_table(
        'courier_locations',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('courier_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False, unique=True),
        sa.Column('lat', sa.Numeric(10, 8), nullable=False),
        sa.Column('lng', sa.Numeric(11, 8), nullable=False),
        sa.Column('heading', sa.Numeric(5, 2), nullable=True),
        sa.Column('speed_kmh', sa.Numeric(6, 2), nullable=True),
        sa.Column('accuracy_m', sa.Numeric(6, 2), nullable=True),
        sa.Column('is_online', sa.Boolean(), nullable=False, default=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )
    op.create_index('ix_courier_locations_online', 'courier_locations', ['is_online'])

    op.create_table(
        'audit_logs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('uuid_generate_v4()')),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('action', sa.String(100), nullable=False),
        sa.Column('resource_type', sa.String(50), nullable=False),
        sa.Column('resource_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('changes', sa.JSON(), nullable=True),
        sa.Column('ip_address', sa.String(45), nullable=True),
        sa.Column('user_agent', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, default=sa.text('now()')),
    )
    op.create_index('ix_audit_user_created', 'audit_logs', ['user_id', 'created_at'])
    op.create_index('ix_audit_resource', 'audit_logs', ['resource_type', 'resource_id'])


def downgrade() -> None:
    op.drop_table('audit_logs')
    op.drop_table('courier_locations')
    op.drop_table('incident_alerts')
    op.drop_table('ratings')
    op.drop_table('payouts')
    op.drop_table('ledger_entries')
    op.drop_table('payments')
    op.drop_table('delivery_events')
    op.drop_table('deliveries')
    op.drop_table('landmarks')
    op.drop_table('service_area')
    op.drop_table('price_rules')
    op.drop_table('courier_documents')
    op.drop_table('courier_vehicles')
    op.drop_table('courier_profiles')
    op.drop_table('otp_codes')
    op.drop_table('users')

    op.execute('DROP TYPE IF EXISTS userrole')
    op.execute('DROP TYPE IF EXISTS courierstatus')
    op.execute('DROP TYPE IF EXISTS documenttype')
    op.execute('DROP TYPE IF EXISTS documentstatus')
    op.execute('DROP TYPE IF EXISTS vehicletype')
    op.execute('DROP TYPE IF EXISTS deliverystatus')
    op.execute('DROP TYPE IF EXISTS deliveryeventtype')
    op.execute('DROP TYPE IF EXISTS paymentmethod')
    op.execute('DROP TYPE IF EXISTS whopays')
    op.execute('DROP TYPE IF EXISTS packagetype')
    op.execute('DROP TYPE IF EXISTS deliveryspeed')
    op.execute('DROP TYPE IF EXISTS paymentprovider')
    op.execute('DROP TYPE IF EXISTS paymentstatus')
    op.execute('DROP TYPE IF EXISTS paymentpurpose')
    op.execute('DROP TYPE IF EXISTS payoutstatus')
    op.execute('DROP TYPE IF EXISTS incidentstatus')