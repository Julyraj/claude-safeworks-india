-- Preserve the original observation, case number and evidence for every existing escalation.
alter table incidents
    add column revision integer not null default 1,
    add column investigator_id uuid references users(id),
    add column actual_consequence text not null default '',
    add column potential_severity smallint check (potential_severity between 1 and 5),
    add column immediate_measures text not null default '',
    add column contributing_causes text not null default '',
    add column root_causes text not null default '',
    add column updated_at timestamptz not null default now();
create index incidents_site_status on incidents (site_id, status, learned_at desc);

create table incident_events (
    id uuid primary key default gen_random_uuid(),
    incident_id uuid not null references incidents(id),
    revision integer not null,
    kind text not null,
    author_id uuid not null references users(id),
    happened_at timestamptz not null,
    recorded_at timestamptz not null default now(),
    body text not null default '',
    unique (incident_id, revision)
);

create table incident_private_notes (
    id uuid primary key default gen_random_uuid(),
    incident_id uuid not null references incidents(id),
    kind text not null check (kind in ('witness','medical')),
    payload_enc text not null,
    author_id uuid not null references users(id),
    created_at timestamptz not null default now()
);

create table incident_reports (
    incident_id uuid not null references incidents(id),
    revision integer not null,
    created_at timestamptz not null default now(),
    created_by uuid not null references users(id),
    snapshot jsonb not null,
    primary key (incident_id, revision)
);

create table incident_notices (
    id uuid primary key default gen_random_uuid(),
    incident_id uuid not null references incidents(id),
    timer_rule_id uuid references timer_rules(id),
    revision integer not null default 1,
    state text not null check (state in ('requires_review','draft','authorized','submitted','acknowledged')),
    rule_snapshot jsonb not null,
    due_at timestamptz,
    drafted_by uuid references users(id),
    authorized_by uuid references users(id),
    submitted_by uuid references users(id),
    submitted_at timestamptz,
    receipt text not null default '',
    acknowledgement text not null default '',
    updated_at timestamptz not null default now()
);
create unique index incident_notice_rule on incident_notices(incident_id,timer_rule_id) where timer_rule_id is not null;
create unique index incident_notice_review on incident_notices(incident_id) where timer_rule_id is null;
create index incident_notice_queue on incident_notices(state, due_at);
insert into incident_notices(incident_id,state,rule_snapshot)
select i.id,'requires_review',jsonb_build_object('jurisdiction',s.state,'siteType',s.establishment_type,
       'ruleSet',s.rule_set_code,'eventClass',i.event_class,'status','unverified')
from incidents i join sites s on s.id=i.site_id;

alter table observations drop constraint observations_type_check;
alter table observations add constraint observations_type_check check (type in
 ('good_practice','unsafe_act','unsafe_condition','near_miss','accident','injury','occupational_illness','property_damage','environmental_event','unclassified'));
