-- Emergency plans with approved revisions, the site's approved emergency contacts, and drills with attendance,
-- headcount, findings, corrective actions and an independent closure.
-- The short emergency instructions shown on report forms (migration 007) stay as they are.

create table emergency_plans (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    code text not null check (code ~ '^[A-Z0-9-]{2,16}$'),
    title text not null,
    scenario text not null check (scenario in ('fire','evacuation','chemical_release','medical','electrical','structural','gas_release','flood','other')),
    status text not null default 'active' check (status in ('active','retired')),
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    unique (site_id, code)
);

create table emergency_plan_revisions (
    id uuid primary key default gen_random_uuid(),
    plan_id uuid not null references emergency_plans(id),
    revision integer not null,
    summary text not null,                       -- the steps, in the site's own approved words
    roles text not null default '',              -- who does what
    assembly_point text not null default '',
    procedure_ref text not null default '',
    review_due date,
    document jsonb,
    author_id uuid not null references users(id),
    recorded_at timestamptz not null default now(),
    approved_by uuid references users(id),
    approved_at timestamptz,
    unique (plan_id, revision)
);

create table emergency_contact_lists (
    id uuid primary key default gen_random_uuid(),
    site_id uuid not null references sites(id),
    revision integer not null,
    contacts jsonb not null,                     -- [{role, name, phone, kind: internal|external}]
    author_id uuid not null references users(id),
    recorded_at timestamptz not null default now(),
    approved_by uuid references users(id),
    approved_at timestamptz,
    unique (site_id, revision)
);

create table drills (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    case_no text not null unique,
    plan_id uuid not null references emergency_plans(id),
    plan_revision integer not null,              -- the approved revision the drill exercises
    kind text not null check (kind in ('evacuation','tabletop','functional')),
    scenario text not null,
    planned_at timestamptz not null,
    area_ids uuid[] not null default '{}',       -- empty: the whole site
    coordinator_user_id uuid not null references users(id),
    status text not null default 'planned' check (status in ('planned','held','reviewed','closed','cancelled')),
    revision integer not null default 1,
    started_at timestamptz,
    ended_at timestamptz,
    expected_count integer check (expected_count >= 0),      -- people who should have been accounted for
    accounted_count integer check (accounted_count >= 0),    -- people accounted for at the assembly point
    minutes_to_account numeric check (minutes_to_account >= 0),
    headcount_source text not null default '',
    unaccounted_note text not null default '',
    summary text not null default '',
    held_by uuid references users(id),
    held_at timestamptz,
    debrief text not null default '',
    reviewed_by uuid references users(id),
    reviewed_at timestamptz,
    closed_by uuid references users(id),
    closed_at timestamptz,
    closure_note text not null default '',
    cancel_reason text not null default '',
    planned_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    check (accounted_count is null or accounted_count <= expected_count)
);
create index drills_site on drills (site_id, status);

create table drill_attendance (
    id bigserial primary key,
    drill_id uuid not null references drills(id),
    user_id uuid references users(id),           -- null for a visitor or a contract worker without a login
    name text not null,
    employer text not null default '',
    recorded_by uuid not null references users(id),
    at timestamptz not null default now()
);
create index drill_attendance_drill on drill_attendance (drill_id);
create unique index drill_attendance_user on drill_attendance (drill_id, user_id) where user_id is not null;

create table drill_findings (
    id uuid primary key default gen_random_uuid(),
    drill_id uuid not null references drills(id),
    number integer not null,
    kind text not null check (kind in ('gap','worked_well')),
    description text not null,
    raised_by uuid not null references users(id),
    at timestamptz not null default now(),
    unique (drill_id, number)
);

create table drill_events (
    id bigserial primary key,
    drill_id uuid not null references drills(id),
    kind text not null,
    actor_id uuid references users(id),
    body text not null default '',
    at timestamptz not null default now()
);

alter table actions drop constraint actions_source_type_check;
alter table actions add constraint actions_source_type_check check (source_type in
 ('observation','inspection_answer','incident','root_cause','examination','committee_recommendation','permit_audit','manual',
  'environmental_exception','audit_finding','chemical_spill','drill_finding'));

alter table evidence_links drop constraint evidence_links_record_type_check;
alter table evidence_links add constraint evidence_links_record_type_check check (record_type in
 ('observation','action','incident','inspection_run','examination','permit','site_form','env_result','env_exception','plant_report',
  'audit','management_review','spill','change_request','waste_manifest','esg_period','drill'));
