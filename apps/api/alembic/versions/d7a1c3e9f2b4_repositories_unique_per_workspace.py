"""repositories are unique per workspace, not across all workspaces

Two workspaces (an organization and a member's personal account, say) may both connect
the same GitHub repository. The initial schema made full_name and github_repo_id unique
globally, so the second workspace's import failed with an integrity error.

Revision ID: d7a1c3e9f2b4
Revises: b3f5e9a1c2d4
Create Date: 2026-12-01

"""
from typing import Sequence, Union

from alembic import op

revision: str = 'd7a1c3e9f2b4'
down_revision: Union[str, Sequence[str], None] = 'b3f5e9a1c2d4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Postgres' names for the initial schema's unnamed UNIQUE constraints.
    op.drop_constraint('repositories_full_name_key', 'repositories', type_='unique')
    op.drop_constraint('repositories_github_repo_id_key', 'repositories', type_='unique')
    op.create_unique_constraint('uq_repositories_workspace_full_name', 'repositories', ['workspace_id', 'full_name'])
    op.create_unique_constraint('uq_repositories_workspace_github_id', 'repositories', ['workspace_id', 'github_repo_id'])


def downgrade() -> None:
    op.drop_constraint('uq_repositories_workspace_github_id', 'repositories', type_='unique')
    op.drop_constraint('uq_repositories_workspace_full_name', 'repositories', type_='unique')
    op.create_unique_constraint('repositories_github_repo_id_key', 'repositories', ['github_repo_id'])
    op.create_unique_constraint('repositories_full_name_key', 'repositories', ['full_name'])
