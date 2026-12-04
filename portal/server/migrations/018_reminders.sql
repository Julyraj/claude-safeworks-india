-- Reminders: what is due across the registers, and a record of what was sent so nobody is told twice.
-- The due list itself is not stored: it is worked out from the registers each time. Lead times are the
-- organisation's own choice (defaults in safeworks/reminders.py); none of them is a legal deadline.

create table reminder_rules (
    org_id uuid not null references organisations(id),
    kind text not null check (kind in ('consent_expiry','renewal_submit','renewal_step','sds_review','plan_review','drill_planned','fire_restore',
                                       'waste_receipt','meter_reading','health_exam','health_exam_self')),
    lead_days integer not null check (lead_days between 0 and 365),
    repeat_days integer not null check (repeat_days between 0 and 90),   -- 0: remind once per stage
    enabled boolean not null default true,
    updated_by uuid not null references users(id),
    updated_at timestamptz not null default now(),
    primary key (org_id, kind)
);

create table reminders_sent (
    id bigserial primary key,
    org_id uuid not null references organisations(id),
    kind text not null,
    record_id uuid not null,
    user_id uuid not null references users(id),
    stage text not null check (stage in ('soon','overdue')),
    due_on date not null,
    first_sent_on date not null,
    last_sent_on date not null,
    sent_count integer not null default 1,
    unique (kind, record_id, user_id, stage, due_on)
);
