"""Roles per site (brief §4) and the scope rules every route applies on the server.

A record outside the caller's sites answers 404 (never 403) so ids cannot be probed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .errors import HttpError, forbidden, not_found

# The company's hierarchy (migration 019), top to bottom:
#   ceo                  CEO: every site, read-only
#   hse_manager          EHS Head: every site, may act anywhere
#   ho_safety_officer    head-office safety officer: every site, read-only
#   site_head            plant head / project head
#   department_head      department head (plant) / site manager (construction site)
#   site_incharge        department in-charge (plant) / site in-charge (construction site)
#   site_safety_officer  safety officer of the site or plant
# Beside the hierarchy, two roles that set the system up and take no safety decision (migration 022):
#   admin                main administrator: every site and plant
#   site_admin           site administrator: the people, logins, roles, locations and QR codes of one site or plant
ROLES = ["reporter", "action_owner", "verifier", "site_safety_officer", "site_incharge", "department_head", "site_head", "ho_safety_officer",
         "hse_manager", "ceo", "admin", "site_admin", "auditor"]
OVERSIGHT_ROLES = {"auditor", "ceo", "ho_safety_officer"}  # see every record of their sites and change nothing
GROUP_ROLES = {"site_incharge", "department_head"}  # the site group: sees what the safety officer has approved and posted
STAFF_ROLES = {"site_safety_officer", "site_head", "hse_manager", "admin", "site_admin"} | OVERSIGHT_ROLES | GROUP_ROLES
ALL_SITES_ROLES = {"hse_manager", "admin"} | OVERSIGHT_ROLES
OFFICER_PLUS = {"site_safety_officer", "site_head", "hse_manager"}
# Who approves the closure of an action: the safety officers of the location and the EHS Head. Neither the separate
# "verifier" role nor the plant or project head does (owner decisions, 4 December 2026); both still read the records.
VERIFY_ROLES = {"site_safety_officer", "hse_manager"}
SITE_VIEW_ROLES = {"verifier", "site_safety_officer", "site_head", "hse_manager", "admin", "site_admin"} | OVERSIGHT_ROLES
# What a site administrator may give at their own site. Not site_admin itself (the main administrator names the site
# administrators) and none of the all-sites roles.
SITE_ADMIN_GRANTS = {"reporter", "action_owner", "verifier", "site_safety_officer", "site_incharge", "department_head", "site_head"}
IDENTITY_ROLES = {"site_safety_officer", "site_head", "hse_manager", "ho_safety_officer"}  # see named reporters
CONSOLE_ROLES = {"admin", "site_admin", "hse_manager", "site_head", "site_safety_officer"} | OVERSIGHT_ROLES
SAFETY_CONFIG_ROLES = {"hse_manager"}  # templates, categories, matrix, due dates, ladders, rule sets
READ_ONLY_MESSAGE = "This account can view records and cannot change them."
# What a read-only account may still send: its own sign-in, password, language, device and notification housekeeping.
READ_ONLY_OWN_PATHS = ("/api/v1/auth/", "/api/v1/me/", "/api/v1/sync/")  # each synced command is checked by require_writer


@dataclass
class SiteRole:
    site_id: str | None
    role: str
    medical_data: bool = False
    expires_at: datetime | None = None

    def to_json(self) -> dict:
        return {"siteId": self.site_id, "role": self.role, "medicalData": self.medical_data, "expiresAt": self.expires_at}


@dataclass
class AuthUser:
    id: str
    org_id: str
    name: str
    employee_code: str
    email: str
    language: str
    login_type: str
    must_change_password: bool
    mfa_enabled: bool
    employer_id: str | None
    department_id: str | None = None
    roles: list[SiteRole] = field(default_factory=list)
    all_site_ids: list[str] = field(default_factory=list)  # every active site of the organisation
    session_id: str = ""
    kind: str = "field"
    mfa_passed: bool = False
    device_id: str = ""
    ip: str = ""

    # ---- role helpers ----
    def role_set(self) -> set[str]:
        return {r.role for r in self.roles}

    def roles_at(self, site_id: str | None) -> set[str]:
        return {r.role for r in self.roles if r.site_id is None or (site_id is not None and r.site_id == site_id)}

    @property
    def is_admin(self) -> bool:
        return "admin" in self.role_set()

    @property
    def is_auditor(self) -> bool:
        return "auditor" in self.role_set()

    @property
    def is_hse(self) -> bool:
        return "hse_manager" in self.role_set()

    @property
    def is_read_only(self) -> bool:
        """Auditor, CEO and head-office safety officer accounts look and do not touch (unless they hold a working role too)."""
        held = self.role_set()
        return bool(held) and held <= OVERSIGHT_ROLES

    def is_overseer(self, site_id: str | None) -> bool:
        return bool(self.roles_at(site_id) & OVERSIGHT_ROLES)

    def in_site_group(self, site_id: str | None) -> bool:
        """Site / department in-charge or department head / site manager of this site."""
        return self.in_scope(site_id) and bool(self.roles_at(site_id) & GROUP_ROLES)

    def group_sites(self) -> list[str]:
        """Sites whose group posts this person sees: their own as a group member, and every site they may view in full."""
        return [s for s in self.sites_in_scope() if self.roles_at(s) & (GROUP_ROLES | SITE_VIEW_ROLES)]

    @property
    def is_all_sites_role(self) -> bool:
        return any(r.site_id is None and r.role in ALL_SITES_ROLES for r in self.roles)

    @property
    def is_staff(self) -> bool:
        return bool(self.role_set() & STAFF_ROLES)

    def sites_in_scope(self) -> list[str]:
        if self.is_all_sites_role:
            return list(self.all_site_ids)
        out: list[str] = []
        for r in self.roles:
            if r.site_id and r.site_id in self.all_site_ids and r.site_id not in out:
                out.append(r.site_id)
        return out

    def in_scope(self, site_id: str | None) -> bool:
        return site_id is not None and site_id in self.sites_in_scope()

    def is_officer_plus(self, site_id: str | None) -> bool:
        return bool(self.roles_at(site_id) & OFFICER_PLUS)

    def can_verify(self, site_id: str | None) -> bool:
        return bool(self.roles_at(site_id) & VERIFY_ROLES)

    def can_view_site(self, site_id: str | None) -> bool:
        """May see every record of the site (not only their own)."""
        return self.in_scope(site_id) and bool(self.roles_at(site_id) & SITE_VIEW_ROLES)

    def sees_reporter_identity(self, site_id: str | None) -> bool:
        return bool(self.roles_at(site_id) & IDENTITY_ROLES)

    def is_site_head(self, site_id: str | None) -> bool:
        return bool(self.roles_at(site_id) & {"site_head", "hse_manager"})

    def can_configure_site(self, site_id: str | None) -> bool:
        """Officers and the site administrator manage their site's areas, QR codes, schedules and template copies;
        the main administrator manages everything."""
        return self.is_admin or bool(self.roles_at(site_id) & (OFFICER_PLUS | {"site_admin"}))

    def admin_sites(self) -> list[str]:
        """Sites whose people, logins and roles this person administers: every site for the main administrator,
        their own site or plant for a site administrator."""
        if self.is_admin:
            return list(self.all_site_ids)
        return [r.site_id for r in self.roles if r.site_id and r.role == "site_admin" and r.site_id in self.all_site_ids]

    def is_people_admin(self, site_id: str | None) -> bool:
        return site_id is not None and site_id in self.admin_sites()

    @property
    def is_any_admin(self) -> bool:
        """Main administrator, or site administrator of at least one site."""
        return self.is_admin or bool(self.admin_sites())

    @property
    def can_use_admin_console(self) -> bool:
        return bool(self.role_set() & CONSOLE_ROLES)

    @property
    def can_safety_config(self) -> bool:
        return bool(self.role_set() & SAFETY_CONFIG_ROLES)

    def officer_sites(self) -> list[str]:
        """Sites where the user is officer or above (all sites for an HSE manager)."""
        if self.is_hse:
            return list(self.all_site_ids)
        return [r.site_id for r in self.roles if r.site_id and r.role in OFFICER_PLUS and r.site_id in self.all_site_ids]


# ---- shared checks (raise HttpError) ----

def require_scope(user: AuthUser, site_id: str | None) -> None:
    """404 when the record's site is outside the caller's scope."""
    if not user.in_scope(site_id):
        raise not_found()


def require_writer(user: AuthUser | None) -> None:
    """Read-only accounts (auditor, CEO, head-office safety officer) change nothing anywhere: the console (need_write)
    and the field API (reports, comments, inspection runs, sync commands). The sign-in dependency refuses their
    changing requests as well; this stays as the check next to each rule."""
    if user is not None and user.is_read_only:
        raise HttpError(403, READ_ONLY_MESSAGE, "forbidden", key="err.read_only")


def require_officer(user: AuthUser, site_id: str | None) -> None:
    require_scope(user, site_id)
    if not user.is_officer_plus(site_id):
        if user.is_admin:
            raise forbidden("Admins configure the system; triage is for safety officers.", key="err.admin_no_triage")
        raise forbidden()


def require_site_view(user: AuthUser, site_id: str | None) -> None:
    require_scope(user, site_id)
    if not user.can_view_site(site_id):
        raise not_found()


def require_role(user: AuthUser, *roles: str, site_id: str | None = None) -> None:
    have = user.roles_at(site_id) if site_id else user.role_set()
    if not (have & set(roles)):
        raise forbidden()


def require_admin(user: AuthUser) -> None:
    if not user.is_admin:
        raise forbidden()


def require_not_auditor(user: AuthUser) -> None:
    """Auditors and the other read-only accounts change nothing."""
    require_writer(user)


def refuse_read_only_change(user: AuthUser, method: str, path: str) -> None:
    """The one place that makes read-only mean read-only: any request that changes something, from an account that
    holds only oversight roles, is refused before the route runs. A route added later is covered without a new check."""
    if method in ("GET", "HEAD", "OPTIONS") or not user.is_read_only:
        return
    if path.startswith(READ_ONLY_OWN_PATHS):
        return
    raise HttpError(403, READ_ONLY_MESSAGE, "forbidden", key="err.read_only")
