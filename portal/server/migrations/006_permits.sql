create table permit_templates (
    id uuid primary key default gen_random_uuid(), site_id uuid not null references sites(id),
    category text not null, revision integer not null, title text not null, config jsonb not null,
    procedure_ref text not null, library_snapshot jsonb, status text not null default 'draft' check(status in ('draft','approved','retired')),
    author_id uuid not null references users(id), approver_id uuid references users(id), approved_at timestamptz,
    unique(site_id,category,revision)
);
create unique index approved_permit_template on permit_templates(site_id,category) where status='approved';
create table work_permits (
    id uuid primary key default gen_random_uuid(), client_id uuid not null unique,
    site_id uuid not null references sites(id), case_no text not null unique, template_id uuid not null references permit_templates(id),
    revision integer not null default 1, version integer not null default 1, state text not null default 'draft',
    payload jsonb not null, responsible_id uuid not null references users(id), handover_to uuid references users(id),
    valid_from timestamptz not null, valid_until timestamptz not null, public_token text not null unique,
    created_by uuid not null references users(id), created_at timestamptz not null default now(), updated_at timestamptz not null default now(),
    check(valid_until>valid_from), check(state in ('draft','submitted','returned','authorized','accepted','active','suspended','expired','cancelled','handed_back','closed'))
);
create index permit_shift on work_permits(site_id,state,valid_until);
create table permit_revisions (
    permit_id uuid not null references work_permits(id), revision integer not null, payload jsonb not null,
    template_id uuid not null references permit_templates(id), recorded_by uuid not null references users(id),
    recorded_at timestamptz not null default now(), primary key(permit_id,revision)
);
create table permit_decisions (
    id uuid primary key default gen_random_uuid(), permit_id uuid not null references work_permits(id), revision integer not null,
    ordinal integer not null, approving_role text not null, person_id uuid not null references users(id), at timestamptz not null default now(),
    unique(permit_id,revision,ordinal), unique(permit_id,revision,person_id)
);
create table permit_events (
    id bigserial primary key, permit_id uuid not null references work_permits(id), revision integer not null, version integer not null,
    operation text not null, actor_id uuid references users(id), at timestamptz not null default now(),
    detail jsonb not null, unique(permit_id,version)
);
create table site_isolations (
    id uuid primary key default gen_random_uuid(), site_id uuid not null references sites(id), tag text not null,
    reason text not null, applied_by uuid not null references users(id), applied_at timestamptz not null default now(),
    released_by uuid references users(id), released_at timestamptz, release_record text, unique(site_id,tag,applied_at)
);
create unique index live_isolation on site_isolations(site_id,tag) where released_at is null;
create table permit_isolations (
    permit_id uuid not null references work_permits(id), isolation_id uuid not null references site_isolations(id),
    revision integer not null, held_at timestamptz not null default now(), handed_back_at timestamptz,
    primary key(permit_id,isolation_id,revision)
);
create index isolation_dependents on permit_isolations(isolation_id) where handed_back_at is null;
create table site_competencies (
    id uuid primary key default gen_random_uuid(), site_id uuid not null references sites(id), person_id uuid not null references users(id),
    skill text not null, evidence_ref text not null, valid_until date not null, issued_by uuid not null references users(id), issued_at timestamptz not null default now()
);
create index competency_lookup on site_competencies(site_id,person_id,skill,valid_until);
