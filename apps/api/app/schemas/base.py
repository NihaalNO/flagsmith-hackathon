from pydantic import BaseModel, ConfigDict


class ApiModel(BaseModel):
    """Base of every request and response schema. A response field with a default is always
    sent, so the OpenAPI schema (and the web app's generated types) mark it as required."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)
