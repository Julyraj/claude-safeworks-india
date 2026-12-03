import type { I18n, Me } from "./types";
export type GasRule = {
  name: string;
  unit: string;
  intervalMinutes: number;
  minimum?: number | null;
  maximum?: number | null;
  testerSkill: string;
};
export type Rules = {
  controls: string[];
  evidenceControls: string[];
  requiredSkills: string[];
  gasTests: GasRule[];
  isolationRequired: boolean;
  approvalRoles: string[];
  performerRoles: string[];
  activationRoles: string[];
  incompatibleCategories: string[];
  blockedByFireImpairment?: boolean;
};
export type Template = {
  id: string;
  title: string;
  category: string;
  revision: number;
  status: string;
  procedure_ref: string;
  config: Rules;
};
export type Setup = {
  riskForms?: {
    id: string;
    case_no: string;
    title: string;
    revision: number;
  }[];
  templates: Template[];
  areas: { id: string; name_i18n: I18n }[];
  people: { id: string; name: string }[];
  assets: { id: string; tag_no: string }[];
  contractors: { id: string; name: string }[];
  isolations: { id: string; tag: string }[];
  canReadRegisters: boolean;
  canConfigure: boolean;
  canApprove: boolean;
};
export type Gas = {
  name: string;
  value: number;
  unit: string;
  takenAt: string;
  testerId: string;
  instrument: string;
};
export type Job = {
  scope: string;
  areaId: string;
  assetIds: string[];
  contractorId: string;
  crew: string[];
  validFrom: string;
  validUntil: string;
  riskAssessment: string;
  riskFormId?: string | null;
  controls: Record<string, boolean>;
  evidenceRefs: Record<string, string>;
  isolationIds: string[];
  gas: Gas[];
  publicConditions: string;
};
export type Permit = {
  id: string;
  site_id: string;
  case_no: string;
  title: string;
  state: string;
  version: number;
  revision: number;
  template_id: string;
  template_revision: number;
  procedure_ref: string;
  config: Rules;
  public_token: string;
  publicOnly?: boolean;
  valid_from: string;
  valid_until: string;
  payload: Job;
  isResponsible: boolean;
  isIncoming: boolean;
  allowedOperations: string[];
  approvalChain?: string[]; // "line_approver" first where the site has named approvers, then the safety roles
  nextApproval?: string | null;
  lineApprovers?: string[];
  names?: Record<string, string>;
  handover_to?: string;
  revisions: { revision: number }[];
  events: {
    version: number;
    revision: number;
    operation: string;
    at: string;
    actor_id?: string;
    detail?: { reason?: string; by?: string } | null;
  }[];
  approvals: {
    ordinal: number;
    revision: number;
    person_id: string;
    approving_role: string;
  }[];
};
export type SessionMeta = Pick<Me, "id" | "sites" | "roles">;
export function localTime(iso: string) {
  if (!iso) return "";
  const d = new Date(iso);
  return new Date(+d - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}
