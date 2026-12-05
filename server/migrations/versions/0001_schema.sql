CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE EXTENSION IF NOT EXISTS pg_cron;

CREATE TABLE application (
	id UUID NOT NULL, 
	archive_year INTEGER DEFAULT '0' NOT NULL, 
	number VARCHAR(40) NOT NULL, 
	full_name VARCHAR(255) NOT NULL, 
	birth_date DATE, 
	phone VARCHAR(30) NOT NULL, 
	category VARCHAR(1) NOT NULL, 
	expected_end DATE NOT NULL, 
	email VARCHAR(255), 
	identity_type VARCHAR(255), 
	identity_series VARCHAR(255), 
	identity_number VARCHAR(255), 
	identity_date DATE, 
	medical_number VARCHAR(255), 
	medical_issued DATE, 
	status VARCHAR(20) NOT NULL, 
	rejection_reason TEXT, 
	rejected_at DATE, 
	blocked BOOLEAN NOT NULL, 
	anonymized BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id, archive_year), 
	UNIQUE (number, archive_year), 
	CHECK (category IN ('A', 'B'))
)
 PARTITION BY LIST (archive_year);

CREATE TABLE car (
	id UUID NOT NULL, 
	plate VARCHAR(12) NOT NULL, 
	model VARCHAR(255) NOT NULL, 
	category VARCHAR(1) NOT NULL, 
	active BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (plate), 
	CHECK (category IN ('A', 'B'))
);

CREATE TABLE classroom (
	id UUID NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	capacity INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name), 
	CHECK (capacity > 0)
);

CREATE TABLE curriculum (
	id UUID NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	category VARCHAR(1) NOT NULL, 
	theory_hours INTEGER NOT NULL, 
	driving_hours INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (category IN ('A', 'B') AND theory_hours > 0 AND driving_hours > 0)
);

CREATE TABLE instructor (
	id UUID NOT NULL, 
	full_name VARCHAR(255) NOT NULL, 
	email VARCHAR(255), 
	categories JSON NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (status IN ('working', 'unavailable', 'dismissed'))
);

CREATE TABLE maintenance_task (
	id UUID NOT NULL, 
	due_on DATE NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (due_on)
);

CREATE TABLE notification_outbox (
	id UUID NOT NULL, 
	recipient VARCHAR(255) NOT NULL, 
	subject VARCHAR(255) NOT NULL, 
	body TEXT NOT NULL, 
	application_id UUID, 
	attempts INTEGER NOT NULL, 
	next_attempt_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	sent_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_notification_outbox_application_id ON notification_outbox (application_id);

CREATE INDEX ix_notification_outbox_next_attempt_at ON notification_outbox (next_attempt_at);

CREATE TABLE number_counter (
	kind VARCHAR(40) NOT NULL, 
	year INTEGER NOT NULL, 
	value INTEGER NOT NULL, 
	PRIMARY KEY (kind, year)
);

CREATE TABLE policy (
	id UUID NOT NULL, 
	medical_valid_months INTEGER NOT NULL, 
	reschedule_hours INTEGER NOT NULL, 
	retake_workdays INTEGER NOT NULL, 
	exam_attempts INTEGER NOT NULL, 
	login_attempts INTEGER NOT NULL, 
	slot_minutes INTEGER NOT NULL, 
	search_days INTEGER NOT NULL, 
	unsigned_days INTEGER NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE privacy_request (
	id UUID NOT NULL, 
	application_id UUID NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	received_on DATE NOT NULL, 
	due_on DATE NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	extended BOOLEAN NOT NULL, 
	resolution TEXT, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_privacy_request_application_id ON privacy_request (application_id);

CREATE TABLE storage_deletion (
	id UUID NOT NULL, 
	key VARCHAR(500) NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE tariff (
	id UUID NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	category VARCHAR(1) NOT NULL, 
	amount NUMERIC(12, 2) NOT NULL, 
	active BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (amount > 0 AND category IN ('A', 'B'))
);

CREATE TABLE account (
	id UUID NOT NULL, 
	login VARCHAR(255) NOT NULL, 
	password_hash VARCHAR(255), 
	role VARCHAR(20) NOT NULL, 
	full_name VARCHAR(255) NOT NULL, 
	email VARCHAR(255), 
	student_id UUID, 
	instructor_id UUID, 
	status VARCHAR(20) NOT NULL, 
	failed_logins INTEGER NOT NULL, 
	must_change_password BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (login), 
	UNIQUE (instructor_id), 
	CHECK (role IN ('admin', 'instructor', 'student', 'director')), 
	CHECK (status IN ('created', 'active', 'blocked', 'deactivated')), 
	UNIQUE (student_id), 
	FOREIGN KEY(instructor_id) REFERENCES instructor (id)
);

CREATE INDEX ix_account_instructor_id ON account (instructor_id);

CREATE TABLE instructor_absence (
	id UUID NOT NULL, 
	instructor_id UUID NOT NULL, 
	starts_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	ends_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (ends_at > starts_at), 
	FOREIGN KEY(instructor_id) REFERENCES instructor (id)
);

CREATE INDEX ix_instructor_absence_instructor_id ON instructor_absence (instructor_id);

CREATE TABLE maintenance (
	id UUID NOT NULL, 
	car_id UUID NOT NULL, 
	service_date DATE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (car_id, service_date), 
	FOREIGN KEY(car_id) REFERENCES car (id)
);

CREATE INDEX ix_maintenance_car_id ON maintenance (car_id);

CREATE TABLE study_group (
	id UUID NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	category VARCHAR(1) NOT NULL, 
	starts_on DATE NOT NULL, 
	ends_on DATE NOT NULL, 
	theory_hours INTEGER NOT NULL, 
	driving_hours INTEGER NOT NULL, 
	instructor_id UUID NOT NULL, 
	closed BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name), 
	CHECK (ends_on >= starts_on AND theory_hours > 0 AND driving_hours > 0), 
	FOREIGN KEY(instructor_id) REFERENCES instructor (id)
);

CREATE INDEX ix_study_group_instructor_id ON study_group (instructor_id);

CREATE TABLE audit_entry (
	id UUID NOT NULL, 
	actor_id UUID, 
	action VARCHAR(80) NOT NULL, 
	entity_type VARCHAR(80) NOT NULL, 
	entity_id UUID, 
	details JSON NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(actor_id) REFERENCES account (id)
);

CREATE INDEX ix_audit_entry_actor_id ON audit_entry (actor_id);

CREATE INDEX ix_audit_entry_created_at ON audit_entry (created_at);

CREATE INDEX ix_audit_entry_entity_id ON audit_entry (entity_id);

CREATE TABLE evidence (
	id UUID NOT NULL, 
	kind VARCHAR(40) NOT NULL, 
	number VARCHAR(255) NOT NULL, 
	issued_on DATE NOT NULL, 
	key VARCHAR(500) NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	content_type VARCHAR(100) NOT NULL, 
	created_by UUID NOT NULL, 
	application_id UUID, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (key), 
	FOREIGN KEY(created_by) REFERENCES account (id)
);

CREATE INDEX ix_evidence_application_id ON evidence (application_id);

CREATE INDEX ix_evidence_created_by ON evidence (created_by);

CREATE TABLE login_session (
	id UUID NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	account_id UUID NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (token_hash), 
	FOREIGN KEY(account_id) REFERENCES account (id)
);

CREATE INDEX ix_login_session_account_id ON login_session (account_id);

CREATE TABLE contract (
	id UUID NOT NULL, 
	archive_year INTEGER DEFAULT '0' NOT NULL, 
	number VARCHAR(40) NOT NULL, 
	application_id UUID NOT NULL, 
	group_id UUID NOT NULL, 
	amount NUMERIC(12, 2) NOT NULL, 
	signed_on DATE, 
	evidence_id UUID, 
	guardian_evidence_id UUID, 
	termination_evidence_id UUID, 
	status VARCHAR(20) NOT NULL, 
	ended_on DATE, 
	refund NUMERIC(12, 2) NOT NULL, 
	refund_reference VARCHAR(255), 
	PRIMARY KEY (id, archive_year), 
	FOREIGN KEY(application_id, archive_year) REFERENCES application (id, archive_year) ON UPDATE CASCADE DEFERRABLE INITIALLY DEFERRED, 
	UNIQUE (application_id, archive_year), 
	UNIQUE (number, archive_year), 
	CHECK (amount > 0 AND refund >= 0), 
	CHECK (status IN ('draft', 'signed', 'terminated', 'fulfilled')), 
	FOREIGN KEY(group_id) REFERENCES study_group (id), 
	FOREIGN KEY(evidence_id) REFERENCES evidence (id), 
	FOREIGN KEY(guardian_evidence_id) REFERENCES evidence (id), 
	FOREIGN KEY(termination_evidence_id) REFERENCES evidence (id)
)
 PARTITION BY LIST (archive_year);

CREATE INDEX ix_contract_application_id ON contract (application_id);

CREATE INDEX ix_contract_evidence_id ON contract (evidence_id);

CREATE INDEX ix_contract_group_id ON contract (group_id);

CREATE INDEX ix_contract_guardian_evidence_id ON contract (guardian_evidence_id);

CREATE INDEX ix_contract_termination_evidence_id ON contract (termination_evidence_id);

CREATE TABLE lesson (
	id UUID NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	starts_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	ends_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	duration INTEGER NOT NULL, 
	instructor_id UUID NOT NULL, 
	group_id UUID, 
	car_id UUID, 
	classroom_id UUID, 
	status VARCHAR(20) NOT NULL, 
	previous_id UUID, 
	evidence_id UUID, 
	reason TEXT, 
	PRIMARY KEY (id), 
	CHECK (ends_at > starts_at AND duration > 0), 
	CHECK (status IN ('planned', 'done', 'rescheduled', 'cancelled')), 
	CHECK ((kind = 'driving' AND car_id IS NOT NULL AND group_id IS NULL AND classroom_id IS NULL) OR (kind = 'theory' AND car_id IS NULL AND group_id IS NOT NULL AND classroom_id IS NOT NULL)), 
	FOREIGN KEY(instructor_id) REFERENCES instructor (id), 
	FOREIGN KEY(group_id) REFERENCES study_group (id), 
	FOREIGN KEY(car_id) REFERENCES car (id), 
	FOREIGN KEY(classroom_id) REFERENCES classroom (id), 
	FOREIGN KEY(previous_id) REFERENCES lesson (id), 
	FOREIGN KEY(evidence_id) REFERENCES evidence (id), 
	CONSTRAINT lesson_instructor_id_overlap EXCLUDE USING gist (instructor_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&) WHERE (status IN ('planned', 'done')), 
	CONSTRAINT lesson_car_id_overlap EXCLUDE USING gist (car_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&) WHERE (status IN ('planned', 'done')), 
	CONSTRAINT lesson_classroom_id_overlap EXCLUDE USING gist (classroom_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&) WHERE (status IN ('planned', 'done')), 
	CONSTRAINT lesson_group_id_overlap EXCLUDE USING gist (group_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&) WHERE (status IN ('planned', 'done'))
);

CREATE INDEX ix_lesson_car_id ON lesson (car_id);

CREATE INDEX ix_lesson_classroom_id ON lesson (classroom_id);

CREATE INDEX ix_lesson_evidence_id ON lesson (evidence_id);

CREATE INDEX ix_lesson_group_id ON lesson (group_id);

CREATE INDEX ix_lesson_instructor_id ON lesson (instructor_id);

CREATE INDEX ix_lesson_previous_id ON lesson (previous_id);

CREATE INDEX ix_lesson_starts_at ON lesson (starts_at);

CREATE TABLE document (
	id UUID NOT NULL, 
	archive_year INTEGER DEFAULT '0' NOT NULL, 
	kind VARCHAR(30) NOT NULL, 
	number VARCHAR(40) NOT NULL, 
	issued_on DATE NOT NULL, 
	contract_id UUID, 
	group_id UUID, 
	docx_key VARCHAR(500) NOT NULL, 
	pdf_key VARCHAR(500) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	evidence_id UUID, 
	void_reason TEXT, 
	PRIMARY KEY (id, archive_year), 
	FOREIGN KEY(contract_id, archive_year) REFERENCES contract (id, archive_year) ON UPDATE CASCADE DEFERRABLE INITIALLY DEFERRED, 
	UNIQUE (kind, number, archive_year), 
	CHECK (status IN ('draft', 'signed', 'void')), 
	FOREIGN KEY(group_id) REFERENCES study_group (id), 
	FOREIGN KEY(evidence_id) REFERENCES evidence (id)
)
 PARTITION BY LIST (archive_year);

CREATE INDEX ix_document_contract_id ON document (contract_id);

CREATE INDEX ix_document_evidence_id ON document (evidence_id);

CREATE INDEX ix_document_group_id ON document (group_id);

CREATE TABLE payment (
	id UUID NOT NULL, 
	archive_year INTEGER DEFAULT '0' NOT NULL, 
	contract_id UUID NOT NULL, 
	amount NUMERIC(12, 2) NOT NULL, 
	paid_on DATE NOT NULL, 
	reference VARCHAR(255) NOT NULL, 
	evidence_id UUID, 
	PRIMARY KEY (id, archive_year), 
	FOREIGN KEY(contract_id, archive_year) REFERENCES contract (id, archive_year) ON UPDATE CASCADE DEFERRABLE INITIALLY DEFERRED, 
	UNIQUE (reference, contract_id, archive_year), 
	CHECK (amount > 0), 
	FOREIGN KEY(evidence_id) REFERENCES evidence (id)
)
 PARTITION BY LIST (archive_year);

CREATE INDEX ix_payment_contract_id ON payment (contract_id);

CREATE INDEX ix_payment_evidence_id ON payment (evidence_id);

CREATE TABLE student (
	id UUID NOT NULL, 
	archive_year INTEGER DEFAULT '0' NOT NULL, 
	application_id UUID NOT NULL, 
	contract_id UUID NOT NULL, 
	group_id UUID NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	completed_on DATE, 
	PRIMARY KEY (id, archive_year), 
	FOREIGN KEY(application_id, archive_year) REFERENCES application (id, archive_year) ON UPDATE CASCADE DEFERRABLE INITIALLY DEFERRED, 
	FOREIGN KEY(contract_id, archive_year) REFERENCES contract (id, archive_year) ON UPDATE CASCADE DEFERRABLE INITIALLY DEFERRED, 
	UNIQUE (application_id, archive_year), 
	UNIQUE (contract_id, archive_year), 
	FOREIGN KEY(group_id) REFERENCES study_group (id)
)
 PARTITION BY LIST (archive_year);

CREATE INDEX ix_student_application_id ON student (application_id);

CREATE INDEX ix_student_contract_id ON student (contract_id);

CREATE INDEX ix_student_group_id ON student (group_id);

CREATE TABLE supplement (
	id UUID NOT NULL, 
	archive_year INTEGER DEFAULT '0' NOT NULL, 
	contract_id UUID NOT NULL, 
	evidence_id UUID, 
	signed_on DATE NOT NULL, 
	extra_attempts INTEGER NOT NULL, 
	PRIMARY KEY (id, archive_year), 
	FOREIGN KEY(contract_id, archive_year) REFERENCES contract (id, archive_year) ON UPDATE CASCADE DEFERRABLE INITIALLY DEFERRED, 
	CHECK (extra_attempts > 0), 
	FOREIGN KEY(evidence_id) REFERENCES evidence (id)
)
 PARTITION BY LIST (archive_year);

CREATE INDEX ix_supplement_contract_id ON supplement (contract_id);

CREATE INDEX ix_supplement_evidence_id ON supplement (evidence_id);

CREATE TABLE attendance (
	id UUID NOT NULL, 
	lesson_id UUID NOT NULL, 
	student_id UUID NOT NULL, 
	archive_year INTEGER NOT NULL, 
	present BOOLEAN, 
	PRIMARY KEY (id), 
	FOREIGN KEY(student_id, archive_year) REFERENCES student (id, archive_year) ON UPDATE CASCADE DEFERRABLE INITIALLY DEFERRED, 
	UNIQUE (lesson_id, student_id), 
	FOREIGN KEY(lesson_id) REFERENCES lesson (id)
);

CREATE INDEX ix_attendance_lesson_id ON attendance (lesson_id);

CREATE INDEX ix_attendance_student_id ON attendance (student_id);

CREATE TABLE exam_attempt (
	id UUID NOT NULL, 
	archive_year INTEGER DEFAULT '0' NOT NULL, 
	student_id UUID NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	attempt_number INTEGER NOT NULL, 
	examined_on DATE NOT NULL, 
	passed BOOLEAN NOT NULL, 
	evidence_id UUID, 
	annulled_reason TEXT, 
	PRIMARY KEY (id, archive_year), 
	FOREIGN KEY(student_id, archive_year) REFERENCES student (id, archive_year) ON UPDATE CASCADE DEFERRABLE INITIALLY DEFERRED, 
	UNIQUE (student_id, kind, attempt_number, archive_year), 
	CHECK (attempt_number > 0 AND kind IN ('theory', 'driving')), 
	FOREIGN KEY(evidence_id) REFERENCES evidence (id)
)
 PARTITION BY LIST (archive_year);

CREATE INDEX ix_exam_attempt_evidence_id ON exam_attempt (evidence_id);

CREATE INDEX ix_exam_attempt_student_id ON exam_attempt (student_id);
