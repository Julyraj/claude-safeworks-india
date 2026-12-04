-- Renewal of a regulatory approval, and the history of what was submitted under each condition.
-- A renewal is "granted" only by pointing at a new, confirmed revision of the approval recorded from the authority's
-- document. Until then the earlier revision is all the site holds, and it stays retrievable afterwards.

create table instrument_renewals (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    series_id uuid not null,
    from_instrument_id uuid not null references regulatory_instruments(id),
    case_no text not null unique,
    status text not null default 'preparing' check (status in ('preparing','submitted','acknowledged','granted','refused','withdrawn')),
    revision integer not null default 1,
    responsible_user_id uuid not null references users(id),
    submit_by date not null,                         -- the site's own target date, not a legal deadline
    notes text not null default '',
    started_by uuid not null references users(id),
    started_at timestamptz not null default now(),
    submitted_on date,
    submission_ref text not null default '',
    submission_document jsonb,
    submitted_by uuid references users(id),
    acknowledged_on date,
    acknowledgement_ref text not null default '',
    acknowledgement_document jsonb,
    acknowledged_by uuid references users(id),
    decided_on date,
    decision_note text not null default '',
    decision_document jsonb,                         -- the authority's refusal; a grant's document is the new revision's
    decided_by uuid references users(id),
    granted_instrument_id uuid references regulatory_instruments(id),
    updated_at timestamptz not null default now()
);
create unique index instrument_renewal_open on instrument_renewals (series_id) where status in ('preparing','submitted','acknowledged');
create index instrument_renewals_site on instrument_renewals (site_id, status, submit_by);

create table renewal_milestones (
    id uuid primary key default gen_random_uuid(),
    renewal_id uuid not null references instrument_renewals(id),
    title text not null,
    due_on date not null,
    done_at timestamptz,
    done_by uuid references users(id),
    note text not null default '',
    created_by uuid not null references users(id),
    created_at timestamptz not null default now()
);
create index renewal_milestones_renewal on renewal_milestones (renewal_id, due_on);

create table renewal_events (
    id uuid primary key default gen_random_uuid(),
    renewal_id uuid not null references instrument_renewals(id),
    kind text not null,
    actor_id uuid references users(id),
    at timestamptz not null default now(),
    body text not null default ''
);
create index renewal_events_renewal on renewal_events (renewal_id, at);

-- What the site sent to the authority under one condition (a return, a report, a test certificate). Keyed by the
-- approval series and the condition number so the history carries across revisions of the approval.
create table condition_submissions (
    id uuid primary key default gen_random_uuid(),
    client_id uuid not null unique,
    org_id uuid not null references organisations(id),
    site_id uuid not null references sites(id),
    series_id uuid not null,
    condition_no text not null,
    instrument_id uuid not null references regulatory_instruments(id),   -- the revision in force when it was sent
    period text not null,
    submitted_on date not null,
    reference text not null,
    document jsonb not null,
    recorded_by uuid not null references users(id),
    recorded_at timestamptz not null default now()
);
create index condition_submissions_series on condition_submissions (series_id, condition_no, submitted_on desc);
