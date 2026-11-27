from pydantic import BaseModel, Field
from typing import Literal


class PredictionRequest(BaseModel):
    tenure_months: int = Field(ge=0)
    monthly_charges: float = Field(ge=0)
    contract: Literal[
        "month-to-month", "one-year", "two-year"
    ]
    internet_service: Literal["fiber", "dsl", "none"]
    support_calls: int = Field(ge=0)


class PredictionResponse(BaseModel):
    prediction: Literal[0, 1]
    probability: float = Field(ge=0, le=1)