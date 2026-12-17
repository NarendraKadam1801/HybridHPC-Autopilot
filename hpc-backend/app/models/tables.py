from sqlalchemy import BigInteger, Boolean, Column, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import INET, JSONB
from app.database import Base

class Admin(Base):
    __tablename__ = "admins"
    admin_id = Column(BigInteger, primary_key=True)
    username = Column(String(100), nullable=False, unique=True)
    email = Column(String(255), nullable=False, unique=True)
    password_hash = Column(Text, nullable=False)
    role = Column(String(30), nullable=False, default="ADMIN")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

class ClusterNode(Base):
    __tablename__ = "cluster_nodes"
    node_id = Column(BigInteger, primary_key=True)
    node_name = Column(String(150), nullable=False, unique=True)
    node_type = Column(String(30), nullable=False)
    environment = Column(String(30), nullable=False, default="LOCAL")
    cpu_model = Column(String(150))
    cpu_cores = Column(Integer)
    total_ram_gb = Column(Numeric(10, 2))
    ip_address = Column(INET)
    health_status = Column(String(30), nullable=False, default="UNKNOWN")
    location = Column(String(150))
    last_seen_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

class SlurmJob(Base):
    __tablename__ = "slurm_jobs"
    job_id = Column(BigInteger, primary_key=True)
    job_name = Column(String(200))
    user_name = Column(String(100))
    partition_name = Column(String(100))
    job_state = Column(String(40))
    submit_time = Column(DateTime(timezone=True))
    start_time = Column(DateTime(timezone=True))
    end_time = Column(DateTime(timezone=True))
    requested_cpus = Column(Integer)
    requested_memory_mb = Column(BigInteger)
    exit_code = Column(Integer)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

class JobNode(Base):
    __tablename__ = "job_nodes"
    job_id = Column(BigInteger, ForeignKey("slurm_jobs.job_id", ondelete="CASCADE"), primary_key=True)
    node_id = Column(BigInteger, ForeignKey("cluster_nodes.node_id", ondelete="RESTRICT"), primary_key=True)
    allocated_cpus = Column(Integer)
    allocated_memory_mb = Column(BigInteger)
    allocated_at = Column(DateTime(timezone=True), server_default=func.now())

class Incident(Base):
    __tablename__ = "incidents"
    incident_id = Column(BigInteger, primary_key=True)
    node_id = Column(BigInteger, ForeignKey("cluster_nodes.node_id", ondelete="RESTRICT"), nullable=True)
    incident_type = Column(String(100), nullable=False)
    severity = Column(String(20), nullable=False)
    status = Column(String(30), nullable=False, default="OPEN")
    source = Column(String(50))
    description = Column(Text)
    detected_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    resolved_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

class AnomalyDetection(Base):
    __tablename__ = "anomaly_detections"
    detection_id = Column(BigInteger, primary_key=True)
    incident_id = Column(BigInteger, ForeignKey("incidents.incident_id", ondelete="SET NULL"))
    node_id = Column(BigInteger, ForeignKey("cluster_nodes.node_id", ondelete="RESTRICT"), nullable=False)
    algorithm = Column(String(100), nullable=False)
    model_version = Column(String(50))
    anomaly_score = Column(Float)
    is_anomaly = Column(Boolean, nullable=False)
    features_json = Column(JSONB)
    detected_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

class RcaReport(Base):
    __tablename__ = "rca_reports"
    rca_id = Column(BigInteger, primary_key=True)
    incident_id = Column(BigInteger, ForeignKey("incidents.incident_id", ondelete="RESTRICT"), nullable=False)
    ai_model = Column(String(100))
    root_cause = Column(Text, nullable=False)
    recommended_action = Column(Text)
    confidence_score = Column(Numeric(5, 4))
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

class ApprovalRequest(Base):
    __tablename__ = "approval_requests"
    approval_id = Column(BigInteger, primary_key=True)
    incident_id = Column(BigInteger, ForeignKey("incidents.incident_id", ondelete="RESTRICT"), nullable=False)
    admin_id = Column(BigInteger, ForeignKey("admins.admin_id", ondelete="RESTRICT"))
    requested_action = Column(Text, nullable=False)
    approval_status = Column(String(30), nullable=False, default="PENDING")
    requested_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    decided_at = Column(DateTime(timezone=True))
    expires_at = Column(DateTime(timezone=True))
    comment = Column(Text)

class PlaybookExecution(Base):
    __tablename__ = "playbook_executions"
    execution_id = Column(BigInteger, primary_key=True)
    incident_id = Column(BigInteger, ForeignKey("incidents.incident_id", ondelete="RESTRICT"), nullable=False)
    approval_id = Column(BigInteger, ForeignKey("approval_requests.approval_id", ondelete="RESTRICT"))
    target_node_id = Column(BigInteger, ForeignKey("cluster_nodes.node_id", ondelete="RESTRICT"))
    playbook_name = Column(String(200), nullable=False)
    execution_status = Column(String(30), nullable=False, default="PENDING")
    started_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))
    output = Column(Text)
    error_message = Column(Text)

class VerificationResult(Base):
    __tablename__ = "verification_results"
    verification_id = Column(BigInteger, primary_key=True)
    execution_id = Column(BigInteger, ForeignKey("playbook_executions.execution_id", ondelete="RESTRICT"), nullable=False)
    verification_status = Column(String(30), nullable=False)
    details_json = Column(JSONB)
    checked_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

class AuditLog(Base):
    __tablename__ = "audit_logs"
    audit_id = Column(BigInteger, primary_key=True)
    admin_id = Column(BigInteger, ForeignKey("admins.admin_id", ondelete="SET NULL"))
    incident_id = Column(BigInteger, ForeignKey("incidents.incident_id", ondelete="SET NULL"))
    actor_type = Column(String(30), nullable=False, default="ADMIN")
    action = Column(String(150), nullable=False)
    details = Column(JSONB)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
