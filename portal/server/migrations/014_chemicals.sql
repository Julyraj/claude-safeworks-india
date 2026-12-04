-- Chemical register with approved safety data sheets, stock by storage area, spills, and management of change.
-- Stock is never a stored number: it is the sum of the movements, so every figure can be traced to its entries.

create table chemicals (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    code text not null check (code ~ '^[A-Z0-9-]{2,16}$'),
    name text not null,
    cas_no text not null default '',
    supplier text not null default '',
    hazard_classes text[] not null default '{}',     -- the classes on the supplier's SDS, from the fixed list below
    unit text not null check (unit in ('kg','L')),
    status text not null check (status in ('proposed','approved','withdrawn')),
    basis text not null check (basis in ('existing','change_request')),
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    unique (site_id, code),
    check (hazard_classes <@ array['flammable','oxidiser','corrosive','toxic','health_hazard','environmental','gas_under_pressure','explosive','irritant'])
);

create table chemical_sds (
    id uuid primary key default gen_random_uuid(),
    chemical_id uuid not null references chemicals(id),
    revision integer not null,
    supplier_revision text not null,                 -- the revision or date printed on the supplier's sheet
    issued_on date not null,
    review_due date,
    document jsonb not null,
    recorded_by uuid not null references users(id),
    recorded_at timestamptz not null default now(),
    approved_by uuid references users(id),
    approved_at timestamptz,
    unique (chemical_id, revision)
);

create table chemical_movements (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    chemical_id uuid not null references chemicals(id),
    site_id uuid not null references sites(id),
    kind text not null check (kind in ('receipt','issue','transfer','disposal','adjustment')),
    area_id uuid not null references areas(id),      -- where the stock was (or arrived, for a receipt)
    to_area_id uuid references areas(id),            -- transfers only
    quantity numeric not null check (quantity > 0),
    sign smallint not null check (sign in (-1, 1)),  -- an adjustment says which way
    container text not null default '',
    batch_no text not null default '',
    expiry_on date,
    reference text not null default '',
    document jsonb,                                  -- the disposal receipt, where there is one
    note text not null default '',
    recorded_by uuid not null references users(id),
    at timestamptz not null default now(),
    check ((kind = 'transfer') = (to_area_id is not null))
);
create index chemical_movements_chem on chemical_movements (chemical_id, at desc);

-- The site's own reviewed rule that two hazard classes are not stored in the same area.
create table storage_rules (
    id uuid primary key default gen_random_uuid(),
    site_id uuid not null references sites(id),
    class_a text not null,
    class_b text not null,
    rule_ref text not null,
    author_id uuid not null references users(id),
    created_at timestamptz not null default now(),
    approved_by uuid references users(id),
    approved_at timestamptz,
    unique (site_id, class_a, class_b),
    check (class_a < class_b)
);

create table chemical_spills (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    case_no text not null unique,
    chemical_id uuid references chemicals(id),       -- null when the substance is not yet known
    substance text not null,                         -- what the reporter saw, in their words
    area_id uuid not null references areas(id),
    reached text[] not null default '{}',
    drain_ref text not null default '',
    quantity numeric check (quantity >= 0),
    unit text not null default '',
    occurred_at timestamptz not null,
    immediate_action text not null,
    incident_id uuid references incidents(id),
    status text not null default 'reported' check (status in ('reported','investigated','closed')),
    revision integer not null default 1,
    cause text not null default '',
    investigated_by uuid references users(id),
    investigated_at timestamptz,
    closed_by uuid references users(id),
    closed_at timestamptz,
    closure_note text not null default '',
    reopen_count integer not null default 0,
    reported_by uuid not null references users(id),
    reported_at timestamptz not null default now(),
    check (reached <@ array['drain','soil','water','contained'])
);
create index chemical_spills_site on chemical_spills (site_id, status, occurred_at desc);

create table spill_samples (
    id uuid primary key default gen_random_uuid(),
    spill_id uuid not null references chemical_spills(id),
    taken_at timestamptz not null,
    location text not null,
    medium text not null check (medium in ('water','soil','air','other')),
    parameter text not null,
    result text not null default '',
    report jsonb,
    taken_by uuid not null references users(id),
    result_by uuid references users(id),
    result_at timestamptz
);

create table spill_wastes (
    id uuid primary key default gen_random_uuid(),
    spill_id uuid not null references chemical_spills(id),
    description text not null,
    quantity numeric not null check (quantity > 0),
    unit text not null,
    stored_at text not null,
    disposed_on date,
    facility text not null default '',
    manifest_ref text not null default '',
    receipt jsonb,
    recorded_by uuid not null references users(id),
    disposal_by uuid references users(id)
);

create table spill_events (
    id uuid primary key default gen_random_uuid(),
    spill_id uuid not null references chemical_spills(id),
    kind text not null,
    actor_id uuid references users(id),
    at timestamptz not null default now(),
    body text not null default ''
);
create index spill_events_spill on spill_events (spill_id, at);

-- Management of change: a proposal is reviewed topic by topic by named people before a site head decides.
create table change_requests (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    case_no text not null unique,
    kind text not null check (kind in ('chemical','equipment','process','contractor','plant_modification')),
    title text not null,
    description text not null,
    target_on date not null,
    chemical_id uuid references chemicals(id),       -- the proposed chemical, for a chemical change
    planned_area_id uuid references areas(id),
    status text not null default 'in_review' check (status in ('in_review','approved','rejected')),
    revision integer not null default 1,
    proposed_by uuid not null references users(id),
    proposed_at timestamptz not null default now(),
    decided_by uuid references users(id),
    decided_at timestamptz,
    decision_note text not null default ''
);
create index change_requests_site on change_requests (site_id, status, proposed_at desc);

create table change_reviews (
    id uuid primary key default gen_random_uuid(),
    change_id uuid not null references change_requests(id),
    topic text not null check (topic in ('sds','storage','competence','emergency_response','environmental_conditions','permits','risk_assessment')),
    reviewer_user_id uuid not null references users(id),
    due_on date not null,
    outcome text not null default 'pending' check (outcome in ('pending','acceptable','conditions','not_acceptable')),
    note text not null default '',
    decided_at timestamptz,
    unique (change_id, topic)
);

alter table actions drop constraint actions_source_type_check;
alter table actions add constraint actions_source_type_check check (source_type in
 ('observation','inspection_answer','incident','root_cause','examination','committee_recommendation','permit_audit','manual',
  'environmental_exception','audit_finding','chemical_spill'));

alter table evidence_links drop constraint evidence_links_record_type_check;
alter table evidence_links add constraint evidence_links_record_type_check check (record_type in
 ('observation','action','incident','inspection_run','examination','permit','site_form','env_result','env_exception','plant_report',
  'audit','management_review','spill','change_request'));
