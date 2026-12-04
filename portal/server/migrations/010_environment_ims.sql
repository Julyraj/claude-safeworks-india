-- Stage B: STP/ETP monitoring pilot, the regulatory conditions results are evaluated against,
-- and the standards / clause-to-evidence register that these records feed from the start.
-- Nothing here holds a legal limit: limits are rows a site records from its own approval and a second person confirms.

-- ---------------------------------------------------------------- regulatory instruments and conditions
create table regulatory_instruments (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    series_id uuid not null,                       -- the same for every revision of one approval
    revision integer not null,
    kind text not null check (kind in ('consent_to_establish','consent_to_operate','waste_authorisation',
                                       'water_permission','fire_approval','other')),
    authority text not null,
    jurisdiction text not null,
    reference_no text not null,
    scope text not null default '',
    effective_from date not null,
    expires_on date,
    document jsonb,                                -- the authority's document as recorded (name, mime, sha256, content)
    responsible_user_id uuid references users(id),
    recorded_by uuid not null references users(id),
    recorded_at timestamptz not null default now(),
    confirmed_by uuid references users(id),        -- a second person confirms the transcription before it is used
    confirmed_at timestamptz,
    unique (series_id, revision),
    check (expires_on is null or expires_on >= effective_from)
);
create index regulatory_instruments_site on regulatory_instruments (site_id, series_id, revision desc);

create table instrument_conditions (
    id uuid primary key default gen_random_uuid(),
    instrument_id uuid not null references regulatory_instruments(id),
    condition_no text not null,
    summary text not null,
    parameter text not null default '',
    unit text not null default '',
    limit_min numeric,
    limit_max numeric,
    monitoring_frequency text not null default '',
    evidence_required text not null default '',
    owner_user_id uuid references users(id),
    unique (instrument_id, condition_no),
    check (limit_min is null or limit_max is null or limit_max >= limit_min)
);

-- ---------------------------------------------------------------- standards and the clause-to-evidence register
create table standards (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    code text not null,
    title text not null,
    category text not null check (category in ('standard','guidance','legislation','contract','organisational')),
    publisher text not null default '',
    added_by uuid references users(id),
    added_at timestamptz not null default now(),
    unique (org_id, code)
);

create table standard_editions (
    id uuid primary key default gen_random_uuid(),
    standard_id uuid not null references standards(id),
    edition text not null,
    amendment text not null default '',
    publication_status text not null check (publication_status in ('published','draft','withdrawn')),
    published_on date,
    official_ref text not null default '',         -- link to the publisher's catalogue entry, never the text itself
    verification text not null default 'unverified' check (verification in ('unverified','verified_secondary','verified_official')),
    verification_note text not null default '',
    reviewer_name text not null default '',
    reviewed_on date,
    added_by uuid references users(id),
    added_at timestamptz not null default now(),
    unique (standard_id, edition, amendment)
);

create table site_standard_adoptions (
    id uuid primary key default gen_random_uuid(),
    site_id uuid not null references sites(id),
    edition_id uuid not null references standard_editions(id),
    state text not null check (state in ('adopted','transition_review','retired')),
    basis text not null check (basis in ('legal','contractual','organisational','guidance')),
    reason text not null,
    adopted_on date not null,
    retired_on date,
    decided_by uuid not null references users(id),
    decided_at timestamptz not null default now(),
    retired_by uuid references users(id)
);
create unique index site_standard_adoption_open on site_standard_adoptions (site_id, edition_id) where state <> 'retired';

create table ims_controls (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    edition_id uuid not null references standard_editions(id),
    clause_ref text not null,
    summary text not null,                         -- the site's own short wording, never the standard's text
    process text not null,
    control text not null,
    expected_evidence text not null,
    owner_user_id uuid not null references users(id),
    reviewer_user_id uuid references users(id),
    active boolean not null default true,
    version integer not null default 1,
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index ims_controls_site on ims_controls (site_id, edition_id, clause_ref);

create table ims_control_reviews (
    id uuid primary key default gen_random_uuid(),
    control_id uuid not null references ims_controls(id),
    conclusion text not null check (conclusion in ('current','gap')),
    note text not null,
    reviewed_on date not null,
    next_review date not null,
    reviewed_by uuid not null references users(id),
    recorded_at timestamptz not null default now(),
    check (next_review > reviewed_on)
);
create index ims_control_reviews_latest on ims_control_reviews (control_id, reviewed_on desc, recorded_at desc);

create table evidence_links (
    id uuid primary key default gen_random_uuid(),
    control_id uuid not null references ims_controls(id),
    site_id uuid not null references sites(id),
    record_type text not null check (record_type in ('observation','action','incident','inspection_run','examination',
                                                     'permit','site_form','env_result','env_exception','plant_report')),
    record_id uuid not null,
    label text not null,
    record_date date not null,
    origin text not null check (origin in ('automatic','manual')),
    note text not null default '',
    linked_by uuid references users(id),
    linked_at timestamptz not null default now(),
    unique (control_id, record_type, record_id)
);
create index evidence_links_record on evidence_links (record_type, record_id);

-- ---------------------------------------------------------------- treatment plants
create table treatment_plants (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    kind text not null check (kind in ('stp','etp')),
    code text not null check (code ~ '^[A-Z0-9-]{2,12}$'),
    name text not null,
    design_capacity_kld numeric not null check (design_capacity_kld > 0),
    area_id uuid references areas(id),
    owner_user_id uuid not null references users(id),   -- the named person every exception at this plant is routed to
    active boolean not null default true,
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    unique (site_id, code)
);

create table plant_operators (
    plant_id uuid not null references treatment_plants(id),
    user_id uuid not null references users(id),
    assigned_by uuid not null references users(id),
    assigned_at timestamptz not null default now(),
    primary key (plant_id, user_id)
);

create table sampling_points (
    id uuid primary key default gen_random_uuid(),
    plant_id uuid not null references treatment_plants(id),
    code text not null check (code ~ '^[A-Z0-9-]{1,12}$'),
    name text not null,
    stage text not null check (stage in ('inlet','treatment','outlet','reuse','sludge','other')),
    unique (plant_id, code)
);

-- The approved monitoring plan: which parameter is taken where, how often, against which condition, under which control.
create table monitoring_plans (
    id uuid primary key default gen_random_uuid(),
    plant_id uuid not null references treatment_plants(id),
    revision integer not null,
    procedure_ref text not null,
    items jsonb not null,
    author_id uuid not null references users(id),
    created_at timestamptz not null default now(),
    approved_by uuid references users(id),
    approved_at timestamptz,
    unique (plant_id, revision)
);

create table plant_shift_logs (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    plant_id uuid not null references treatment_plants(id),
    log_date date not null,
    shift text not null,
    operator_id uuid not null references users(id),
    operating_hours numeric not null check (operating_hours between 0 and 24),
    downtime_minutes integer not null default 0 check (downtime_minutes between 0 and 1440),
    downtime_reason text not null default '',
    maintenance text not null default '',
    sludge_generated_kg numeric check (sludge_generated_kg >= 0),
    sludge_disposed_kg numeric check (sludge_disposed_kg >= 0),
    sludge_disposal_ref text not null default '',
    handover_notes text not null default '',
    unresolved_issues text not null default '',
    recorded_at timestamptz not null default now(),
    accepted_by uuid references users(id),
    accepted_at timestamptz,
    unique (plant_id, log_date, shift)
);

-- Daily volumes. Every change is a new row; the earlier row stays. "Missing" is a recorded state, never a zero.
create table plant_flows (
    id uuid primary key default gen_random_uuid(),
    plant_id uuid not null references treatment_plants(id),
    flow_date date not null,
    stream text not null check (stream in ('inlet','outlet','reuse','discharge')),
    revision integer not null,
    volume_kl numeric check (volume_kl >= 0),
    qualifier text not null check (qualifier in ('measured','estimated','missing')),
    note text not null default '',
    late boolean not null default false,
    entered_by uuid not null references users(id),
    entered_at timestamptz not null default now(),
    superseded_at timestamptz,
    unique (plant_id, flow_date, stream, revision),
    check ((qualifier = 'missing') = (volume_kl is null))
);
create unique index plant_flows_current on plant_flows (plant_id, flow_date, stream) where superseded_at is null;

create table env_results (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    plant_id uuid not null references treatment_plants(id),
    plan_id uuid not null references monitoring_plans(id),
    item_key text not null,
    point_code text not null,
    parameter text not null,
    unit text not null,
    source text not null check (source in ('operator','instrument','laboratory')),
    sampled_at timestamptz not null,
    value numeric,
    qualifier text not null check (qualifier in ('measured','estimated','below_detection','missing')),
    detection_limit numeric,
    sample_id text not null default '',
    collector text not null default '',
    custody text not null default '',
    method text not null default '',
    laboratory text not null default '',
    report jsonb,
    instrument_ref text not null default '',
    calibration_ref text not null default '',
    note text not null default '',
    resample_of uuid references env_results(id),
    status text not null default 'recorded' check (status in ('recorded','validated','rejected')),
    validated_by uuid references users(id),
    validated_at timestamptz,
    validation_note text not null default '',
    evaluation text not null default 'pending' check (evaluation in ('pending','within','exceeded','not_evaluated')),
    limit_snapshot jsonb,
    recorded_by uuid not null references users(id),
    recorded_at timestamptz not null default now(),
    check ((qualifier in ('measured','estimated')) = (value is not null)),
    check ((qualifier = 'below_detection') = (detection_limit is not null))
);
create index env_results_plant on env_results (plant_id, sampled_at desc);
create index env_results_queue on env_results (site_id, status, sampled_at);

create table env_exceptions (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    plant_id uuid not null references treatment_plants(id),
    case_no text not null unique,
    kind text not null check (kind in ('exceedance','missed_sample','bypass','abnormal_discharge','equipment_failure')),
    result_id uuid references env_results(id),
    missed_key text,
    detected_at timestamptz not null,
    summary text not null,
    owner_user_id uuid not null references users(id),
    status text not null default 'open' check (status in ('open','investigated','closed')),
    revision integer not null default 1,
    cause text not null default '',
    containment text not null default '',
    investigated_by uuid references users(id),
    investigated_at timestamptz,
    resample_id uuid references env_results(id),
    closed_by uuid references users(id),
    closed_at timestamptz,
    closure_note text not null default '',
    reopen_count integer not null default 0,
    created_by uuid references users(id),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create unique index env_exceptions_result on env_exceptions (result_id) where result_id is not null;
create unique index env_exceptions_missed on env_exceptions (plant_id, missed_key) where missed_key is not null;
create index env_exceptions_site on env_exceptions (site_id, status, detected_at desc);

create table env_exception_events (
    id uuid primary key default gen_random_uuid(),
    exception_id uuid not null references env_exceptions(id),
    kind text not null,
    actor_id uuid references users(id),
    at timestamptz not null default now(),
    body text not null default ''
);
create index env_exception_events_case on env_exception_events (exception_id, at);

-- A submitted monthly report is a frozen copy. A later submission is a new revision; earlier ones stay.
create table plant_reports (
    id uuid primary key default gen_random_uuid(),
    plant_id uuid not null references treatment_plants(id),
    period text not null check (period ~ '^\d{4}-(0[1-9]|1[0-2])$'),
    revision integer not null,
    snapshot jsonb not null,
    submitted_by uuid not null references users(id),
    submitted_at timestamptz not null default now(),
    unique (plant_id, period, revision)
);

-- Environmental exceptions use the one corrective-action register.
alter table actions drop constraint actions_source_type_check;
alter table actions add constraint actions_source_type_check check (source_type in
 ('observation','inspection_answer','incident','root_cause','examination','committee_recommendation','permit_audit','manual','environmental_exception'));
