export type Role = "designer" | "design_lead" | "brand_manager" | "regulatory" | "quality" | "print_vendor";

export interface User { id: number; name: string; role: Role; email: string }

export interface Box { x: number; y: number; w: number; h: number }

export interface Finding {
  rule_id: string;
  error_type: string;
  detail: string;
  severity: "error" | "warning";
  panel: string | null;
  box: Box | null;
}

export interface Action {
  step: string;
  step_label: string;
  decision: "approve" | "reject";
  comment: string;
  user: User;
  at: string;
  waited_seconds: number;
}

export interface Version {
  id: number;
  number: number;
  status: "in_review" | "rejected" | "ready_to_print" | "superseded";
  uploaded_by: User;
  uploaded_at: string;
  file_sha256: string;
  waiting_on: string | null;
  waiting_on_label: string | null;
  step_index: number;
  in_step_seconds: number | null;
  check_passed: boolean;
  error_count: number;
  warning_count: number;
  check?: { product_code: string | null; product_name: string | null; passed: boolean; ocr_confidence: number; findings: Finding[] };
  actions?: Action[];
}

export interface Artwork {
  id: number;
  code: string;
  product_code: string | null;
  product_name: string | null;
  latest: Version | null;
  version_count: number;
  ready_version: number | null;
  versions?: Version[];
  steps?: { key: string; label: string }[];
}

export interface AuditEvent {
  id: number;
  at: string;
  action: string;
  actor: User | null;
  artwork: string | null;
  artwork_id: number | null;
  version_id: number | null;
  payload: Record<string, unknown>;
  hash: string;
  prev_hash: string;
}

export interface Verification { valid: boolean; events: number; broken_at: number | null; head?: string }
