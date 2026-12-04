create table examination_policies (
    id uuid primary key default gen_random_uuid(),
    site_id uuid not null references sites(id),
    asset_class text not null,
    revision integer not null,
    interval_days integer not null check(interval_days between 1 and 36500),
    procedure_ref text not null,
    approved_by uuid not null references users(id),
    approved_at timestamptz not null default now(),
    unique(site_id,asset_class,revision)
);
create table equipment_examinations (
    id uuid primary key default gen_random_uuid(),
    asset_id uuid not null references assets(id),
    client_id uuid not null unique,
    policy_id uuid not null references examination_policies(id),
    examined_on date not null,
    next_due date not null,
    condition text not null check(condition in ('serviceable','out_of_service')),
    finding text not null,
    examiner text not null,
    certificate_reference text not null,
    certificate jsonb not null,
    recorded_by uuid not null references users(id),
    recorded_at timestamptz not null default now()
);
create index equipment_exam_history on equipment_examinations(asset_id,examined_on desc,recorded_at desc);
