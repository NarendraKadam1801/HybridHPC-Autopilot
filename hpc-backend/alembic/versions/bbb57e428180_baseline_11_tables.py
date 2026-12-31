"""Original HPC schema plus job attempt history. Alembic owns its version table."""
from alembic import op

revision = "bbb57e428180"
down_revision = None
TABLES = ('admins', 'anomaly_detections', 'approval_requests', 'audit_logs', 'cluster_nodes', 'hpc_job_attempts', 'incidents', 'job_nodes', 'playbook_executions', 'rca_reports', 'slurm_jobs', 'verification_results')
DDL = r"""
CREATE TABLE public.admins (
    admin_id bigint NOT NULL,
    username character varying(100) NOT NULL,
    email character varying(255) NOT NULL,
    password_hash text NOT NULL,
    role character varying(30) DEFAULT 'ADMIN'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE public.admins ALTER COLUMN admin_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.admins_admin_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

CREATE TABLE public.anomaly_detections (
    detection_id bigint NOT NULL,
    incident_id bigint,
    node_id bigint NOT NULL,
    algorithm character varying(100) NOT NULL,
    model_version character varying(50),
    anomaly_score double precision,
    is_anomaly boolean NOT NULL,
    features_json jsonb,
    detected_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE public.anomaly_detections ALTER COLUMN detection_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.anomaly_detections_detection_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

CREATE TABLE public.approval_requests (
    approval_id bigint NOT NULL,
    incident_id bigint NOT NULL,
    admin_id bigint,
    requested_action text NOT NULL,
    approval_status character varying(30) DEFAULT 'PENDING'::character varying NOT NULL,
    requested_at timestamp with time zone DEFAULT now() NOT NULL,
    decided_at timestamp with time zone,
    expires_at timestamp with time zone,
    comment text,
    CONSTRAINT approval_requests_approval_status_check CHECK (((approval_status)::text = ANY ((ARRAY['PENDING'::character varying, 'APPROVED'::character varying, 'REJECTED'::character varying, 'EXPIRED'::character varying])::text[])))
);

ALTER TABLE public.approval_requests ALTER COLUMN approval_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.approval_requests_approval_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

CREATE TABLE public.audit_logs (
    audit_id bigint NOT NULL,
    admin_id bigint,
    incident_id bigint,
    actor_type character varying(30) DEFAULT 'ADMIN'::character varying NOT NULL,
    action character varying(150) NOT NULL,
    details jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT audit_logs_actor_type_check CHECK (((actor_type)::text = ANY ((ARRAY['ADMIN'::character varying, 'SYSTEM'::character varying, 'SERVICE'::character varying])::text[])))
);

ALTER TABLE public.audit_logs ALTER COLUMN audit_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.audit_logs_audit_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

CREATE TABLE public.cluster_nodes (
    node_id bigint NOT NULL,
    node_name character varying(150) NOT NULL,
    node_type character varying(30) NOT NULL,
    environment character varying(30) DEFAULT 'LOCAL'::character varying NOT NULL,
    cpu_model character varying(150),
    cpu_cores integer,
    total_ram_gb numeric(10,2),
    ip_address inet,
    health_status character varying(30) DEFAULT 'UNKNOWN'::character varying NOT NULL,
    location character varying(150),
    last_seen_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cluster_nodes_environment_check CHECK (((environment)::text = ANY ((ARRAY['LOCAL'::character varying, 'AWS'::character varying, 'GCP'::character varying, 'OTHER'::character varying])::text[]))),
    CONSTRAINT cluster_nodes_node_type_check CHECK (((node_type)::text = ANY ((ARRAY['HEAD'::character varying, 'COMPUTE'::character varying, 'CLOUD'::character varying])::text[])))
);

ALTER TABLE public.cluster_nodes ALTER COLUMN node_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.cluster_nodes_node_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

CREATE TABLE public.hpc_job_attempts (
    event_hash text NOT NULL,
    job_id bigint NOT NULL,
    job_name text,
    user_name text,
    partition_name text,
    job_state text,
    submit_time timestamp with time zone,
    start_time timestamp with time zone,
    end_time timestamp with time zone,
    node_list text,
    allocated_tres text,
    exit_status text
);

CREATE TABLE public.incidents (
    incident_id bigint NOT NULL,
    node_id bigint,
    incident_type character varying(100) NOT NULL,
    severity character varying(20) NOT NULL,
    status character varying(30) DEFAULT 'OPEN'::character varying NOT NULL,
    source character varying(50),
    description text,
    detected_at timestamp with time zone DEFAULT now() NOT NULL,
    resolved_at timestamp with time zone,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT incidents_severity_check CHECK (((severity)::text = ANY ((ARRAY['LOW'::character varying, 'MEDIUM'::character varying, 'HIGH'::character varying, 'CRITICAL'::character varying])::text[]))),
    CONSTRAINT incidents_status_check CHECK (((status)::text = ANY ((ARRAY['OPEN'::character varying, 'INVESTIGATING'::character varying, 'REMEDIATING'::character varying, 'RESOLVED'::character varying, 'FAILED'::character varying])::text[])))
);

ALTER TABLE public.incidents ALTER COLUMN incident_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.incidents_incident_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

CREATE TABLE public.job_nodes (
    job_id bigint NOT NULL,
    node_id bigint NOT NULL,
    allocated_cpus integer,
    allocated_memory_mb bigint,
    allocated_at timestamp with time zone DEFAULT now()
);

CREATE TABLE public.playbook_executions (
    execution_id bigint NOT NULL,
    incident_id bigint NOT NULL,
    approval_id bigint,
    target_node_id bigint,
    playbook_name character varying(200) NOT NULL,
    execution_status character varying(30) DEFAULT 'PENDING'::character varying NOT NULL,
    started_at timestamp with time zone,
    completed_at timestamp with time zone,
    output text,
    error_message text,
    CONSTRAINT playbook_executions_execution_status_check CHECK (((execution_status)::text = ANY ((ARRAY['PENDING'::character varying, 'RUNNING'::character varying, 'SUCCESS'::character varying, 'FAILED'::character varying, 'CANCELLED'::character varying])::text[])))
);

ALTER TABLE public.playbook_executions ALTER COLUMN execution_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.playbook_executions_execution_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

CREATE TABLE public.rca_reports (
    rca_id bigint NOT NULL,
    incident_id bigint NOT NULL,
    ai_model character varying(100),
    root_cause text NOT NULL,
    recommended_action text,
    confidence_score numeric(5,4),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT rca_reports_confidence_score_check CHECK (((confidence_score IS NULL) OR ((confidence_score >= (0)::numeric) AND (confidence_score <= (1)::numeric))))
);

ALTER TABLE public.rca_reports ALTER COLUMN rca_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.rca_reports_rca_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

CREATE TABLE public.slurm_jobs (
    job_id bigint NOT NULL,
    job_name character varying(200),
    user_name character varying(100),
    partition_name character varying(100),
    job_state character varying(40),
    submit_time timestamp with time zone,
    start_time timestamp with time zone,
    end_time timestamp with time zone,
    requested_cpus integer,
    requested_memory_mb bigint,
    exit_code integer,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.verification_results (
    verification_id bigint NOT NULL,
    execution_id bigint NOT NULL,
    verification_status character varying(30) NOT NULL,
    details_json jsonb,
    checked_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT verification_results_verification_status_check CHECK (((verification_status)::text = ANY ((ARRAY['PENDING'::character varying, 'SUCCESS'::character varying, 'FAILED'::character varying])::text[])))
);

ALTER TABLE public.verification_results ALTER COLUMN verification_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.verification_results_verification_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);

ALTER TABLE ONLY public.admins
    ADD CONSTRAINT admins_email_key UNIQUE (email);

ALTER TABLE ONLY public.admins
    ADD CONSTRAINT admins_pkey PRIMARY KEY (admin_id);

ALTER TABLE ONLY public.admins
    ADD CONSTRAINT admins_username_key UNIQUE (username);

ALTER TABLE ONLY public.anomaly_detections
    ADD CONSTRAINT anomaly_detections_pkey PRIMARY KEY (detection_id);

ALTER TABLE ONLY public.approval_requests
    ADD CONSTRAINT approval_requests_pkey PRIMARY KEY (approval_id);

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_pkey PRIMARY KEY (audit_id);

ALTER TABLE ONLY public.cluster_nodes
    ADD CONSTRAINT cluster_nodes_node_name_key UNIQUE (node_name);

ALTER TABLE ONLY public.cluster_nodes
    ADD CONSTRAINT cluster_nodes_pkey PRIMARY KEY (node_id);

ALTER TABLE ONLY public.hpc_job_attempts
    ADD CONSTRAINT hpc_job_attempts_pkey PRIMARY KEY (event_hash);

ALTER TABLE ONLY public.incidents
    ADD CONSTRAINT incidents_pkey PRIMARY KEY (incident_id);

ALTER TABLE ONLY public.job_nodes
    ADD CONSTRAINT job_nodes_pkey PRIMARY KEY (job_id, node_id);

ALTER TABLE ONLY public.playbook_executions
    ADD CONSTRAINT playbook_executions_pkey PRIMARY KEY (execution_id);

ALTER TABLE ONLY public.rca_reports
    ADD CONSTRAINT rca_reports_pkey PRIMARY KEY (rca_id);

ALTER TABLE ONLY public.slurm_jobs
    ADD CONSTRAINT slurm_jobs_pkey PRIMARY KEY (job_id);

ALTER TABLE ONLY public.verification_results
    ADD CONSTRAINT verification_results_pkey PRIMARY KEY (verification_id);

CREATE INDEX idx_anomaly_features ON public.anomaly_detections USING gin (features_json);

CREATE INDEX idx_anomaly_node_time ON public.anomaly_detections USING btree (node_id, detected_at DESC);

CREATE INDEX idx_approval_status ON public.approval_requests USING btree (approval_status);

CREATE INDEX idx_audit_created ON public.audit_logs USING btree (created_at DESC);

CREATE INDEX idx_audit_incident ON public.audit_logs USING btree (incident_id);

CREATE INDEX idx_execution_incident ON public.playbook_executions USING btree (incident_id);

CREATE INDEX idx_incidents_detected ON public.incidents USING btree (detected_at DESC);

CREATE INDEX idx_incidents_node ON public.incidents USING btree (node_id);

CREATE INDEX idx_incidents_status ON public.incidents USING btree (status);

CREATE INDEX idx_rca_incident ON public.rca_reports USING btree (incident_id);

CREATE INDEX idx_verification_execution ON public.verification_results USING btree (execution_id);

ALTER TABLE ONLY public.anomaly_detections
    ADD CONSTRAINT anomaly_detections_incident_id_fkey FOREIGN KEY (incident_id) REFERENCES public.incidents(incident_id) ON DELETE SET NULL;

ALTER TABLE ONLY public.anomaly_detections
    ADD CONSTRAINT anomaly_detections_node_id_fkey FOREIGN KEY (node_id) REFERENCES public.cluster_nodes(node_id) ON DELETE RESTRICT;

ALTER TABLE ONLY public.approval_requests
    ADD CONSTRAINT approval_requests_admin_id_fkey FOREIGN KEY (admin_id) REFERENCES public.admins(admin_id) ON DELETE RESTRICT;

ALTER TABLE ONLY public.approval_requests
    ADD CONSTRAINT approval_requests_incident_id_fkey FOREIGN KEY (incident_id) REFERENCES public.incidents(incident_id) ON DELETE RESTRICT;

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_admin_id_fkey FOREIGN KEY (admin_id) REFERENCES public.admins(admin_id) ON DELETE SET NULL;

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_incident_id_fkey FOREIGN KEY (incident_id) REFERENCES public.incidents(incident_id) ON DELETE SET NULL;

ALTER TABLE ONLY public.incidents
    ADD CONSTRAINT incidents_node_id_fkey FOREIGN KEY (node_id) REFERENCES public.cluster_nodes(node_id) ON DELETE RESTRICT;

ALTER TABLE ONLY public.job_nodes
    ADD CONSTRAINT job_nodes_job_id_fkey FOREIGN KEY (job_id) REFERENCES public.slurm_jobs(job_id) ON DELETE CASCADE;

ALTER TABLE ONLY public.job_nodes
    ADD CONSTRAINT job_nodes_node_id_fkey FOREIGN KEY (node_id) REFERENCES public.cluster_nodes(node_id) ON DELETE RESTRICT;

ALTER TABLE ONLY public.playbook_executions
    ADD CONSTRAINT playbook_executions_approval_id_fkey FOREIGN KEY (approval_id) REFERENCES public.approval_requests(approval_id) ON DELETE RESTRICT;

ALTER TABLE ONLY public.playbook_executions
    ADD CONSTRAINT playbook_executions_incident_id_fkey FOREIGN KEY (incident_id) REFERENCES public.incidents(incident_id) ON DELETE RESTRICT;

ALTER TABLE ONLY public.playbook_executions
    ADD CONSTRAINT playbook_executions_target_node_id_fkey FOREIGN KEY (target_node_id) REFERENCES public.cluster_nodes(node_id) ON DELETE RESTRICT;

ALTER TABLE ONLY public.rca_reports
    ADD CONSTRAINT rca_reports_incident_id_fkey FOREIGN KEY (incident_id) REFERENCES public.incidents(incident_id) ON DELETE RESTRICT;

ALTER TABLE ONLY public.verification_results
    ADD CONSTRAINT verification_results_execution_id_fkey FOREIGN KEY (execution_id) REFERENCES public.playbook_executions(execution_id) ON DELETE RESTRICT;
"""

def upgrade():
    # A conflicting object fails the transactional migration instead of being adopted.
    op.get_bind().exec_driver_sql(DDL, execution_options={"no_parameters": True})


def downgrade():
    conn = op.get_bind()
    names = ", ".join("public." + table for table in TABLES)
    conn.exec_driver_sql("SET LOCAL lock_timeout = '3s'")
    conn.exec_driver_sql("LOCK TABLE " + names + " IN ACCESS EXCLUSIVE MODE")
    for table in TABLES:
        if conn.exec_driver_sql("SELECT EXISTS (SELECT FROM public." + table + ")").scalar_one():
            raise RuntimeError("Refusing to remove populated table " + table)
    # Drop together so internal FK dependencies resolve. External dependencies block removal.
    conn.exec_driver_sql("DROP TABLE " + names + " RESTRICT")
