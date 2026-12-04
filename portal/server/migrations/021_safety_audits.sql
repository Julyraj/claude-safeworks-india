-- Safety audits: assigned by the EHS Head to a safety officer for one site or plant and one date.
--
-- They are kept apart from the common observations. The auditor records the points of that audit only; the whole
-- set goes to the EHS Head, who reviews it once, names a responsible person and a due date for each point and shares
-- it with the site in its own group. Each shared point becomes an action (source 'safety_audit_point'), so reminders,
-- the after-photo, and the safety officer's approval of the closure work exactly as they do for observations.
-- The ISO-style internal audits (ims_audits, migration 013) are a different thing and stay as they are.

create table safety_audits (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    case_no text not null unique,
    title text not null,
    scope text not null default '',
    audit_on date not null,
    auditor_id uuid not null references users(id),
    assigned_by uuid not null references users(id),
    assigned_at timestamptz not null default now(),
    status text not null default 'assigned' check (status in ('assigned','in_progress','submitted','returned','shared','closed','cancelled')),
    summary text not null default '',
    submitted_at timestamptz,
    return_note text not null default '',
    review_note text not null default '',
    reviewed_by uuid references users(id),
    shared_at timestamptz,
    closed_at timestamptz,
    cancel_reason text not null default '',
    revision integer not null default 1,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index safety_audits_site on safety_audits (site_id, audit_on desc);
create index safety_audits_auditor on safety_audits (auditor_id, status);

create table safety_audit_points (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    audit_id uuid not null references safety_audits(id),
    number integer not null,
    area_id uuid references areas(id),
    location text not null default '',
    description text not null,
    recommendation text not null default '',
    band text not null check (band in ('low','moderate','high','extreme')),
    photo jsonb,
    status text not null default 'draft' check (status in ('draft','dropped','open','closed')),
    drop_reason text not null default '',
    dropped_by uuid references users(id),
    action_id uuid references actions(id),
    raised_by uuid not null references users(id),
    raised_at timestamptz not null default now(),
    edited_by uuid references users(id),
    edited_at timestamptz,
    closed_at timestamptz,
    unique (audit_id, number)
);
create index safety_audit_points_audit on safety_audit_points (audit_id, number);
create index safety_audit_points_action on safety_audit_points (action_id) where action_id is not null;

create table safety_audit_events (
    id bigserial primary key,
    audit_id uuid not null references safety_audits(id),
    kind text not null,
    actor_id uuid references users(id),
    body text not null default '',
    at timestamptz not null default now()
);
create index safety_audit_events_audit on safety_audit_events (audit_id, id);

alter table actions drop constraint actions_source_type_check;
alter table actions add constraint actions_source_type_check check (source_type in
 ('observation','inspection_answer','incident','root_cause','examination','committee_recommendation','permit_audit','manual',
  'environmental_exception','audit_finding','chemical_spill','drill_finding','safety_audit_point'));
