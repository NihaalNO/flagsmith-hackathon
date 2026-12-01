from app.schemas.base import ApiModel



class WorkspaceOut(ApiModel):
    id: str
    name: str
    github_account_login: str
    github_account_type: str
    role: str


class WorkspaceList(ApiModel):
    workspaces: list[WorkspaceOut]
    install_url: str | None
    warnings: list[str] = []
