from pydantic import BaseModel, ConfigDict
from typing import List, Optional
from datetime import datetime

class DatasetMetadataBase(BaseModel):
    id: str
    original_filename: str
    file_size_bytes: int
    mime_type: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class AnalysisSessionResponse(BaseModel):
    session_id: str
    status: str
    datasets: List[DatasetMetadataBase]
    session_token: Optional[str] = None
