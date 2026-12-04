-- Occupational-health surveillance and personal exposure records, with restricted access.
-- What a supervisor needs for work (fit, restrictions in work terms, next due date) is stored in the clear.
-- Clinical findings, the medical report and each exposure measurement are stored encrypted (FIELD_ENCRYPTION_KEY)
-- and are read only by a health custodian named for the site, and by the person they are about.
-- A custodian is named by a site head or HSE manager. An administrator role gives no access to these tables' content.

create table health_custodians (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    user_id uuid not null references users(id),
    reason text not null,
    appointed_by uuid not null references users(id),
    appointed_at timestamptz not null default now(),
    ended_at timestamptz,
    ended_by uuid references users(id),
    end_reason text not null default '',
    check (appointed_by <> user_id)
);
create unique index health_custodians_active on health_custodians (site_id, user_id) where ended_at is null;

create table health_programmes (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    code text not null check (code ~ '^[A-Z0-9-]{2,16}$'),
    name text not null,
    hazard text not null,                        -- the work or exposure the programme is for
    interval_months integer not null check (interval_months between 1 and 120),   -- the site's decision; no legal value is built in
    basis text not null default '',              -- the site procedure or reference it rests on; a label, unverified
    status text not null default 'proposed' check (status in ('proposed','approved','retired')),
    author_id uuid not null references users(id),
    approved_by uuid references users(id),
    approved_at timestamptz,
    created_at timestamptz not null default now(),
    unique (site_id, code)
);

create table health_enrolments (
    id uuid primary key default gen_random_uuid(),
    programme_id uuid not null references health_programmes(id),
    user_id uuid not null references users(id),
    reason text not null default '',             -- the job or exposure that puts the person in the programme
    enrolled_by uuid not null references users(id),
    enrolled_on date not null default current_date,
    ended_on date,
    ended_by uuid references users(id),
    end_reason text not null default ''
);
create unique index health_enrolments_active on health_enrolments (programme_id, user_id) where ended_on is null;

create table health_exams (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    programme_id uuid not null references health_programmes(id),
    user_id uuid not null references users(id),
    exam_on date not null,
    examiner text not null,
    examiner_reg text not null default '',
    outcome text not null check (outcome in ('fit','fit_with_restrictions','temporarily_unfit','unfit_for_task')),
    restrictions text not null default '',       -- in work terms only ("no work at height"); never a diagnosis
    next_due date not null,
    clinical_enc text not null default '',       -- encrypted: findings and advice
    document_enc text not null default '',       -- encrypted: the medical report
    document_name text not null default '',
    corrects_id uuid references health_exams(id),
    correction_reason text not null default '',
    superseded_by uuid references health_exams(id),
    recorded_by uuid not null references users(id),
    recorded_at timestamptz not null default now(),
    check (next_due > exam_on),
    check ((outcome = 'fit') = (restrictions = ''))
);
create index health_exams_person on health_exams (site_id, user_id, programme_id, exam_on);

create table exposure_records (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    user_id uuid not null references users(id),
    agent text not null,                         -- noise, respirable dust, a named chemical
    chemical_id uuid references chemicals(id),
    measured_on date not null,
    payload_enc text not null,                   -- encrypted: value, unit, duration, method, sampler, the site's reference value, note
    document_enc text not null default '',
    document_name text not null default '',
    recorded_by uuid not null references users(id),
    recorded_at timestamptz not null default now(),
    voided_at timestamptz,
    voided_by uuid references users(id),
    void_reason text not null default ''
);
create index exposure_records_person on exposure_records (site_id, user_id, measured_on);
