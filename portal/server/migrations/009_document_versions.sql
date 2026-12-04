alter table form_templates add column library_snapshot jsonb;
alter table examination_policies add column library_snapshot jsonb;
alter table site_forms add column document_key text;
alter table site_forms add column document_revision integer;
create unique index site_document_revision on site_forms(site_id,document_key,document_revision) where document_key is not null;
