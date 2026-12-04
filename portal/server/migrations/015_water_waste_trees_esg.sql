-- Site water meters and balance, waste streams and manifests, the tree register, and the ESG workspace.
-- Volumes, stock and survival are never stored totals: they are computed from the entries, so each figure can be
-- traced to its readings, manifests or trees. Only an approved ESG period keeps a frozen copy.

-- ---------------------------------------------------------------- water
create table water_meters (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    code text not null check (code ~ '^[A-Z0-9-]{2,16}$'),
    name text not null,
    role text not null check (role in ('groundwater','purchased','rainwater','consumption','discharge','storage')),
    water_type text not null default 'fresh' check (water_type in ('fresh','recycled')),  -- what a consumption meter carries
    kind text not null check (kind in ('totaliser','volume','level')),   -- running register, volume per entry, or volume held
    area_id uuid references areas(id),
    rollover_at numeric check (rollover_at > 0),                         -- the register returns to zero after this value
    status text not null default 'active' check (status in ('active','retired')),
    retired_on date,                                                     -- its last day in use; later periods leave it out
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    unique (site_id, code),
    check ((status = 'retired') = (retired_on is not null)),
    check ((role = 'storage') = (kind = 'level')),
    check (rollover_at is null or kind = 'totaliser')
);

create table water_readings (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    meter_id uuid not null references water_meters(id),
    reading_on date not null,
    kind text not null check (kind in ('reading','baseline','estimate','volume','level')),
    value numeric check (value >= 0),            -- the register reading, or the volume held (kL)
    volume_kl numeric check (volume_kl >= 0),    -- an estimate for a period without readings, or a delivered volume
    reason text not null default '',
    reference text not null default '',
    document jsonb,
    entered_by uuid not null references users(id),
    entered_at timestamptz not null default now(),
    voided_at timestamptz,
    voided_by uuid references users(id),
    void_reason text not null default '',
    check ((kind in ('reading','baseline','level')) = (value is not null)),
    check ((kind in ('estimate','volume')) = (volume_kl is not null))
);
create index water_readings_meter on water_readings (meter_id, reading_on);

-- ---------------------------------------------------------------- waste
create table waste_streams (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    code text not null check (code ~ '^[A-Z0-9-]{2,16}$'),
    name text not null,
    category text not null check (category in ('hazardous','non_hazardous','used_oil','e_waste','battery','sludge','biomedical','construction','other')),
    unit text not null check (unit in ('kg','L','nos')),
    storage_area_id uuid references areas(id),
    authorisation_ref text not null default '',
    status text not null default 'active' check (status in ('active','retired')),
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    unique (site_id, code)
);

create table waste_entries (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    stream_id uuid not null references waste_streams(id),
    generated_on date not null,
    quantity numeric not null check (quantity > 0),
    source text not null default '',
    entered_by uuid not null references users(id),
    entered_at timestamptz not null default now(),
    voided_at timestamptz,
    voided_by uuid references users(id),
    void_reason text not null default ''
);
create index waste_entries_stream on waste_entries (stream_id, generated_on);

create table waste_manifests (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    case_no text not null unique,
    stream_id uuid not null references waste_streams(id),
    dispatched_on date not null,
    quantity numeric not null check (quantity > 0),
    transporter text not null,
    vehicle_no text not null default '',
    facility text not null,
    route text not null check (route in ('recycling','recovery','co_processing','incineration','landfill','other')),
    manifest_no text not null,
    document jsonb not null,
    status text not null default 'dispatched' check (status in ('dispatched','received','reconciled')),
    revision integer not null default 1,
    received_on date,
    received_quantity numeric check (received_quantity >= 0),
    receipt jsonb,
    receipt_by uuid references users(id),
    receipt_at timestamptz,
    difference_note text not null default '',
    reconciled_by uuid references users(id),
    reconciled_at timestamptz,
    dispatched_by uuid not null references users(id),
    created_at timestamptz not null default now()
);
create index waste_manifests_site on waste_manifests (site_id, status);

-- ---------------------------------------------------------------- trees
create table tree_cohorts (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    code text not null check (code ~ '^[A-Z0-9-]{2,24}$'),
    name text not null,
    kind text not null check (kind in ('existing','planting','replacement')),
    planted_on date,
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    unique (site_id, code)
);

create table trees (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    tag text not null check (tag ~ '^[A-Z0-9-]{1,16}$'),
    species text not null,
    cohort_id uuid not null references tree_cohorts(id),
    area_id uuid not null references areas(id),
    location_note text not null default '',
    registered_on date not null,                 -- the day it was planted, or first counted for existing stock
    age_years numeric check (age_years >= 0),    -- estimated age when registered, for existing stock
    replaces_tree_id uuid unique references trees(id),
    status text not null default 'alive' check (status in ('alive','dead','removed','transferred')),
    status_on date,                              -- the day it left the stock
    condition text not null default 'good' check (condition in ('good','fair','poor')),
    responsible text not null default '',
    photo jsonb,
    removal_state text check (removal_state in ('requested','approved')),
    removal_requested_by uuid references users(id),
    last_inspected_on date,
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    unique (site_id, tag),
    check ((status = 'alive') = (status_on is null))
);
create index trees_site on trees (site_id, status);

create table tree_events (
    id bigserial primary key,
    client_id uuid not null unique,
    tree_id uuid not null references trees(id),
    kind text not null check (kind in ('registered','inspection','watering','maintenance','damage','disease','relocated','death',
                                       'removal_requested','removal_approved','removal_refused','removed','transferred','replaced')),
    on_date date not null,
    condition text check (condition in ('good','fair','poor')),
    note text not null default '',
    from_area_id uuid references areas(id),
    to_area_id uuid references areas(id),
    photo jsonb,
    actor_id uuid not null references users(id),
    at timestamptz not null default now()
);
create index tree_events_tree on tree_events (tree_id, on_date);

-- ---------------------------------------------------------------- ESG workspace
create table esg_metrics (
    id uuid primary key default gen_random_uuid(),
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    code text not null check (code ~ '^[A-Z0-9-]{2,24}$'),
    name text not null,
    pillar text not null check (pillar in ('environmental','social','governance')),
    unit text not null,
    definition text not null,
    boundary text not null,
    method text not null,
    source text not null check (source in ('computed','entered')),
    computed_key text check (computed_key in ('water_withdrawal','water_reused','water_discharged','waste_generated','waste_dispatched',
                                              'tree_survival','env_exceedances')),
    framework_ref text not null default '',      -- a mapping to a reporting framework; a label, unverified until a reviewer says so
    owner_user_id uuid not null references users(id),
    status text not null default 'active' check (status in ('active','retired')),
    created_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    unique (site_id, code),
    check ((source = 'computed') = (computed_key is not null))
);

create table esg_periods (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    case_no text not null unique,
    period_from date not null,
    period_to date not null,
    status text not null default 'open' check (status in ('open','approved','restating')),
    revision integer not null default 1,
    version integer not null default 0,          -- the latest approved version; 0 until the first approval
    reviewer_user_id uuid not null references users(id),
    restate_reason text not null default '',
    opened_by uuid not null references users(id),
    created_at timestamptz not null default now(),
    unique (site_id, period_from, period_to),
    check (period_to >= period_from)
);

create table esg_figures (
    id uuid primary key default gen_random_uuid(),
    period_id uuid not null references esg_periods(id),
    metric_id uuid not null references esg_metrics(id),
    value numeric,
    qualifier text not null default 'missing' check (qualifier in ('measured','estimated','missing','zero')),
    note text not null default '',
    reference text not null default '',
    document jsonb,
    source jsonb,                                -- for a computed figure: the entries it was added up from
    entered_by uuid references users(id),
    entered_at timestamptz,
    reviewed_by uuid references users(id),
    reviewed_at timestamptz,
    review_note text not null default '',
    unique (period_id, metric_id),
    check ((qualifier = 'missing') = (value is null)),
    check (qualifier <> 'zero' or value = 0)
);

create table esg_versions (
    id uuid primary key default gen_random_uuid(),
    period_id uuid not null references esg_periods(id),
    version integer not null,
    kind text not null check (kind in ('approval','restatement')),
    reason text not null default '',
    snapshot jsonb not null,
    approved_by uuid not null references users(id),
    approved_at timestamptz not null default now(),
    unique (period_id, version)
);

alter table evidence_links drop constraint evidence_links_record_type_check;
alter table evidence_links add constraint evidence_links_record_type_check check (record_type in
 ('observation','action','incident','inspection_run','examination','permit','site_form','env_result','env_exception','plant_report',
  'audit','management_review','spill','change_request','waste_manifest','esg_period'));
