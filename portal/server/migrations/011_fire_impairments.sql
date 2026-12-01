-- Fire assets join the equipment register (so examinations, certificates and approved intervals apply to them),
-- and a fire-system impairment is tracked from report to authorised return to service.

alter table assets drop constraint assets_asset_class_check;
alter table assets add constraint assets_asset_class_check check (asset_class in
 ('lifting_appliance','lifting_gear','pressure_plant','boiler','extinguisher','first_aid_box','ladder','scaffold','harness',
  'earth_pit','insulating_mat','rcd','earth_moving','vehicle','machine','other',
  'hydrant','hose_reel','fire_alarm','smoke_detector','sprinkler','fire_pump','emergency_light','fire_exit','assembly_point'));

create table fire_impairments (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    case_no text not null unique,
    system text not null,                           -- the affected system in the site's words, e.g. "Hydrant ring main, east"
    whole_site boolean not null default false,
    reason text not null,
    planned boolean not null,
    started_at timestamptz not null,
    expected_restore_at timestamptz,
    interim_measures text not null,
    responsible_user_id uuid not null references users(id),
    status text not null default 'reported' check (status in ('reported','authorised','tested','closed')),
    revision integer not null default 1,
    reported_by uuid not null references users(id),
    reported_at timestamptz not null default now(),
    authorised_by uuid references users(id),        -- interim measures authorised by a second person
    authorised_at timestamptz,
    authorisation_note text not null default '',
    restoration_test text not null default '',
    test_evidence jsonb,
    tested_by uuid references users(id),
    tested_at timestamptz,
    returned_by uuid references users(id),          -- return to service authorised by someone other than the tester
    returned_at timestamptz,
    return_note text not null default '',
    updated_at timestamptz not null default now()
);
create index fire_impairments_open on fire_impairments (site_id, started_at desc) where status <> 'closed';

create table fire_impairment_areas (
    impairment_id uuid not null references fire_impairments(id),
    area_id uuid not null references areas(id),
    primary key (impairment_id, area_id)
);
create index fire_impairment_areas_area on fire_impairment_areas (area_id);

create table fire_impairment_assets (
    impairment_id uuid not null references fire_impairments(id),
    asset_id uuid not null references assets(id),
    taken_out boolean not null default false,       -- this impairment changed the asset to "do not use" and will restore it
    primary key (impairment_id, asset_id)
);

create table fire_impairment_events (
    id uuid primary key default gen_random_uuid(),
    impairment_id uuid not null references fire_impairments(id),
    kind text not null,
    actor_id uuid references users(id),
    at timestamptz not null default now(),
    body text not null default ''
);
create index fire_impairment_events_case on fire_impairment_events (impairment_id, at);
