"""HTTP request schemas for the SafeMigrate FastAPI gateway."""

from typing import Optional

from pydantic import BaseModel

from carrer_agent.models.schemas import ContractExtractionResult


class AgencyCheckRequest(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    channel: str = "api"
    language: str = "en"


class FeeCheckRequest(BaseModel):
    country: str
    job_category: str
    amount_lkr: float
    channel: str = "api"
    language: str = "en"


class FullCheckRequest(BaseModel):
    message_text: str = ""
    agency_name: Optional[str] = None
    agency_phone: Optional[str] = None
    country: Optional[str] = None
    job_title: Optional[str] = None
    employer: Optional[str] = None
    fee_lkr: Optional[float] = None
    contract: Optional[ContractExtractionResult] = None
    channel: str = "web"
    language: str = "en"


class FeedbackRequest(BaseModel):
    check_id: int
    helpful: bool
    comment: Optional[str] = None


class AgentChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    user_id: str = "web-user"
