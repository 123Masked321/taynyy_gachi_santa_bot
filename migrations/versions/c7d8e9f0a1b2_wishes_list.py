"""wishes list

Revision ID: c7d8e9f0a1b2
Revises: b3f1c2d4e5a6
Create Date: 2026-12-08 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c7d8e9f0a1b2'
down_revision: Union[str, Sequence[str], None] = 'b3f1c2d4e5a6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema: players.wish -> таблица wishes (старое пожелание становится первым пунктом)."""
    op.create_table(
        'wishes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('player_id', sa.Integer(), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(['player_id'], ['players.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_wishes_player_id'), 'wishes', ['player_id'], unique=False)
    op.execute(
        "INSERT INTO wishes (player_id, text) "
        "SELECT id, wish FROM players WHERE wish IS NOT NULL AND btrim(wish) <> '' ORDER BY id"
    )
    op.drop_column('players', 'wish')


def downgrade() -> None:
    """Downgrade schema: пункты склеиваются обратно в players.wish через перевод строки."""
    op.add_column('players', sa.Column('wish', sa.Text(), nullable=True))
    op.execute(
        "UPDATE players SET wish = ("
        "SELECT string_agg(w.text, E'\n' ORDER BY w.id) FROM wishes w WHERE w.player_id = players.id)"
    )
    op.drop_index(op.f('ix_wishes_player_id'), table_name='wishes')
    op.drop_table('wishes')
