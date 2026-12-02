"""autor raportu

Revision ID: 0e6ddb1a04b1
Revises: bc67aa89afaa
Create Date: 2026-12-02 18:13:47.970473

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0e6ddb1a04b1'
down_revision = 'bc67aa89afaa'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('raport', schema=None) as batch_op:
        batch_op.add_column(sa.Column('autor_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            'fk_raport_autor_id_uzytkownik', 'uzytkownik', ['autor_id'], ['id']
        )

def downgrade():
    with op.batch_alter_table('raport', schema=None) as batch_op:
        batch_op.drop_constraint('fk_raport_autor_id_uzytkownik', type_='foreignkey')
        batch_op.drop_column('autor_id')
