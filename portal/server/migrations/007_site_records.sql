create table permit_evidence (
    id uuid primary key default gen_random_uuid(), site_id uuid not null references sites(id),
    evidence jsonb not null, recorded_by uuid not null references users(id), created_at timestamptz not null default now()
);
create table toolbox_sessions (
    id uuid primary key default gen_random_uuid(), site_id uuid not null references sites(id), title text not null,
    location text not null, starts_at timestamptz not null, ends_at timestamptz not null, facilitator uuid not null references users(id),
    procedure jsonb not null, version_hash text not null, token text not null unique, created_at timestamptz not null default now(),
    check(ends_at>starts_at)
);
create table toolbox_attendance (
    session_id uuid not null references toolbox_sessions(id), person_id uuid not null references users(id),
    present boolean not null default true, first_seen timestamptz not null default now(), corrected_at timestamptz,
    primary key(session_id,person_id)
);
create table toolbox_corrections (
    id uuid primary key default gen_random_uuid(), session_id uuid not null references toolbox_sessions(id), person_id uuid not null references users(id),
    actor_id uuid not null references users(id), present boolean not null, reason text not null, at timestamptz not null default now()
);
create table site_emergency_instructions (
    id uuid primary key default gen_random_uuid(), site_id uuid not null references sites(id), revision integer not null,
    instructions jsonb not null, procedure_ref text not null, author_id uuid not null references users(id), approved_by uuid references users(id),
    approved_at timestamptz, unique(site_id,revision)
);
create table notice_receipts (
    notice_id uuid not null references incident_notices(id), stage text not null, document jsonb not null,
    actor_id uuid not null references users(id), at timestamptz not null default now(), primary key(notice_id,stage)
);
