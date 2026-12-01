"""counting module of each run, and VRC marks on corrected masks (recap 5.6)

Revision ID: 0005
Revises: 0004
Created: 2026-11-30 19:30:00

runs.module: the module that counted the images of a run (NULL: runs from before 5.6, counted by
recap's own pipeline, the module hsv1-nuclei). masks.vrc: a person's VRC+ / VRC- marks on a
corrected mask, {label: true/false}; unmarked nuclei keep recap's call.
"""

import sqlalchemy as sa
import sqlmodel  # noqa: F401
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("runs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("module", sqlmodel.sql.sqltypes.AutoString(), nullable=True))
    with op.batch_alter_table("masks", schema=None) as batch_op:
        batch_op.add_column(sa.Column("vrc", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("masks", schema=None) as batch_op:
        batch_op.drop_column("vrc")
    with op.batch_alter_table("runs", schema=None) as batch_op:
        batch_op.drop_column("module")
