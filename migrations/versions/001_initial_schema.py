"""Initial schema for VoiceBridge

Revision ID: 001_initial_schema
Revises:
Create Date: 2024-01-15 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '001_initial_schema'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create api_specs table
    op.create_table(
        'api_specs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('format', sa.Enum('openapi_yaml', 'soapui_xml', name='apispecformat'), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('parsed_spec', sa.JSON(), nullable=True),
        sa.Column('base_url', sa.String(length=500), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP'), onupdate=sa.text('CURRENT_TIMESTAMP')),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_api_specs_name_format', 'api_specs', ['name', 'format'], unique=False)

    # Create skill_cards table
    op.create_table(
        'skill_cards',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('api_spec_id', sa.Integer(), nullable=False),
        sa.Column('path', sa.String(length=500), nullable=False),
        sa.Column('method', sa.String(length=10), nullable=False),
        sa.Column('operation_id', sa.String(length=255), nullable=True),
        sa.Column('summary', sa.String(length=500), nullable=True),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('parameters', sa.JSON(), nullable=True),
        sa.Column('request_body', sa.JSON(), nullable=True),
        sa.Column('responses', sa.JSON(), nullable=True),
        sa.Column('tags', sa.JSON(), nullable=True),
        sa.Column('validation_status', sa.Enum('pending', 'success', 'failure', 'warning', name='validationstatus'), nullable=False, server_default='pending'),
        sa.Column('validation_details', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('updated_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP'), onupdate=sa.text('CURRENT_TIMESTAMP')),
        sa.ForeignKeyConstraint(['api_spec_id'], ['api_specs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_skill_cards_path_method', 'skill_cards', ['path', 'method'], unique=False)
    op.create_index('ix_skill_cards_operation_id', 'skill_cards', ['operation_id'], unique=False)
    op.create_index('ix_skill_cards_api_spec_id', 'skill_cards', ['api_spec_id'], unique=False)

    # Create validation_reports table
    op.create_table(
        'validation_reports',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('api_spec_id', sa.Integer(), nullable=False),
        sa.Column('overall_status', sa.Enum('pending', 'success', 'failure', 'warning', name='validationstatus'), nullable=False, server_default='pending'),
        sa.Column('success_points', sa.JSON(), nullable=True),
        sa.Column('failure_points', sa.JSON(), nullable=True),
        sa.Column('warnings', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('validated_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['api_spec_id'], ['api_specs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_validation_reports_api_spec_id', 'validation_reports', ['api_spec_id'], unique=False)

    # Create agent_tools table
    op.create_table(
        'agent_tools',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('skill_card_id', sa.Integer(), nullable=False),
        sa.Column('tool_name', sa.String(length=255), nullable=False),
        sa.Column('tool_description', sa.Text(), nullable=False),
        sa.Column('endpoint_path', sa.String(length=500), nullable=False),
        sa.Column('http_method', sa.String(length=10), nullable=False),
        sa.Column('base_url', sa.String(length=500), nullable=False),
        sa.Column('parameters_schema', sa.JSON(), nullable=True),
        sa.Column('request_schema', sa.JSON(), nullable=True),
        sa.Column('response_schema', sa.JSON(), nullable=True),
        sa.Column('is_active', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.text('CURRENT_TIMESTAMP')),
        sa.Column('last_used_at', sa.DateTime(), nullable=True),
        sa.Column('usage_count', sa.Integer(), nullable=False, server_default='0'),
        sa.ForeignKeyConstraint(['skill_card_id'], ['skill_cards.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tool_name')
    )
    op.create_index('ix_agent_tools_skill_card_id', 'agent_tools', ['skill_card_id'], unique=False)
    op.create_index('ix_agent_tools_tool_name', 'agent_tools', ['tool_name'], unique=True)


def downgrade() -> None:
    op.drop_index('ix_agent_tools_tool_name', table_name='agent_tools')
    op.drop_index('ix_agent_tools_skill_card_id', table_name='agent_tools')
    op.drop_table('agent_tools')

    op.drop_index('ix_validation_reports_api_spec_id', table_name='validation_reports')
    op.drop_table('validation_reports')

    op.drop_index('ix_skill_cards_api_spec_id', table_name='skill_cards')
    op.drop_index('ix_skill_cards_operation_id', table_name='skill_cards')
    op.drop_index('ix_skill_cards_path_method', table_name='skill_cards')
    op.drop_table('skill_cards')

    op.drop_index('ix_api_specs_name_format', table_name='api_specs')
    op.drop_table('api_specs')

    # Drop enums
    op.execute("DROP TYPE IF EXISTS validationstatus")
    op.execute("DROP TYPE IF EXISTS apispecformat")