from sqlalchemy import Column, String, Integer, Float, ForeignKey, DateTime
from sqlalchemy.orm import relationship
import uuid
from datetime import datetime, timezone
from app.database.database import Base

class AnalysisSession(Base):
    __tablename__ = "analysis_sessions"

    id = Column(String, primary_key=True, index=True, default=lambda: str(uuid.uuid4()))
    owner_token = Column(String, nullable=True, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    status = Column(String, default="created")
    combined_dataset_path = Column(String, nullable=True)
    
    # Agent 1 state
    agent1_state_json = Column(String, nullable=True) # Stores sequence of joins, excluded datasets, error states
    
    # Agent 2 state
    agent2_attempts = Column(Integer, default=0)
    agent2_quality_score = Column(Float, nullable=True)
    agent2_state_json = Column(String, nullable=True) # stores issues, history, recommendations
    
    # Agent 4 state
    agent4_state_json = Column(String, nullable=True) # stores stats and tests
    
    # Agent 6 state (ML Preparation)
    agent6_state_json = Column(String, nullable=True) # stores ml config, learning type, features, target
    
    # Agent 7 state (AutoML / Model Training)
    agent7_state_json = Column(String, nullable=True) # stores selected models, metrics, paths to .pkl artifacts
    
    # Agent 8 state (AI Insights & Final Report)
    agent8_state_json = Column(String, nullable=True) # stores ai insights, recommendations, final dashboard state
    
    datasets = relationship("DatasetMetadata", back_populates="session")
    versions = relationship("DatasetVersion", back_populates="session", order_by="DatasetVersion.version_number")
    audit_logs = relationship("AuditLog", back_populates="session", order_by="AuditLog.created_at")


class DatasetMetadata(Base):
    __tablename__ = "dataset_metadata"

    id = Column(String, primary_key=True, index=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(String, ForeignKey("analysis_sessions.id"), index=True)
    original_filename = Column(String, index=True)
    internal_path = Column(String)
    file_size_bytes = Column(Integer)
    mime_type = Column(String)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    
    session = relationship("AnalysisSession", back_populates="datasets")


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"

    id = Column(String, primary_key=True, index=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(String, ForeignKey("analysis_sessions.id"), index=True)
    version_number = Column(Integer, nullable=False)
    file_path = Column(String, nullable=False)
    file_hash = Column(String, nullable=True)
    operation = Column(String, nullable=False)
    quality_score = Column(Float, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    session = relationship("AnalysisSession", back_populates="versions")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(String, primary_key=True, index=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(String, ForeignKey("analysis_sessions.id"), index=True)
    agent_name = Column(String, nullable=False, index=True)
    action = Column(String, nullable=False)
    status = Column(String, nullable=False)
    result_hash = Column(String, nullable=True)
    details_json = Column(String, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    session = relationship("AnalysisSession", back_populates="audit_logs")


class DatabaseConnection(Base):
    __tablename__ = "database_connections"

    id = Column(String, primary_key=True, index=True, default=lambda: str(uuid.uuid4()))
    owner_token = Column(String, nullable=False, index=True)
    db_type = Column(String, nullable=False)  # mysql, postgresql, mongodb
    display_label = Column(String, nullable=False)  # safe label without password
    encrypted_config = Column(String, nullable=False)
    selected_database = Column(String, nullable=True)
    status = Column(String, default="connected")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class ExperimentRun(Base):
    __tablename__ = "experiment_runs"

    id = Column(String, primary_key=True, index=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(String, ForeignKey("analysis_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    dataset_version_id = Column(String, nullable=True)
    dataset_hash = Column(String, nullable=True)
    model_name = Column(String, nullable=False, index=True)
    problem_type = Column(String, nullable=False)
    feature_columns_json = Column(String, nullable=True)
    target_column = Column(String, nullable=True)
    hyperparameters_json = Column(String, nullable=True)
    preprocessing_config_json = Column(String, nullable=True)
    cv_metrics_json = Column(String, nullable=True)
    holdout_metrics_json = Column(String, nullable=True)
    training_duration_sec = Column(Float, nullable=True)
    artifact_path = Column(String, nullable=True)
    artifact_hash = Column(String, nullable=True)
    status = Column(String, default="completed")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
