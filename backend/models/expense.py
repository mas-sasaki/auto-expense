from typing import Any, Literal

from pydantic import BaseModel


class FieldOption(BaseModel):
    value: str
    label: str


class MissingField(BaseModel):
    field_key: str
    label: str
    type: Literal["text", "select", "date", "number"]
    options: list[FieldOption] | None = None
    reason: str


class AnalyzeReceiptResponse(BaseModel):
    job_id: str
    status: Literal["processing", "incomplete", "ready", "failed"]
    extracted_data: dict[str, Any] | None = None
    missing_required_fields: list[MissingField] = []


class SubmitExpenseRequest(BaseModel):
    job_id: str
    user_data: dict[str, Any] = {}


class SubmitExpenseResponse(BaseModel):
    success: bool
    freee_expense_id: str | None = None
    freee_url: str | None = None
    freee_details: dict[str, Any] | None = None
    message: str


class TransportationRequest(BaseModel):
    date: str
    from_station: str
    to_station: str
    purpose: str
    department: str


class TransportationResponse(BaseModel):
    job_id: str
    status: Literal["processing", "incomplete", "ready", "failed"]


class PurchaseRequestData(BaseModel):
    request_type: Literal[
        "domestic_trip",
        "domestic_trip_advance",
        "overseas_trip",
        "overseas_trip_advance",
        "order",
    ]
    fields: dict[str, Any]


class PurchaseRequestResponse(BaseModel):
    job_id: str
    status: Literal["processing", "incomplete", "ready", "failed"]
