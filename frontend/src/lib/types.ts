export type Role = 'super_admin' | 'jurisdiction_lead' | 'department_officer' | 'supervisor' | 'field_staff'
export type Priority = 'low' | 'medium' | 'high' | 'critical'

export interface Jurisdiction {
  id: number
  code: string
  name: string
  district: string
  body_type: string
  center_lat: number | null
  center_lng: number | null
  radius_km: number
  parent_id?: number | null
  has_boundary?: boolean
}

export interface OfficeRef {
  id: number
  code: string
  name: string
  department_id: number
  address: string
  phone: string
  email: string
  latitude: number | null
  longitude: number | null
  area_id: number | null
  location_verified: boolean
  routing_enabled: boolean
  has_service_area: boolean
}

export interface Department {
  id: number
  code: string
  name: string
  category: string
  category_label: string
  jurisdiction_id: number
  head_name: string
  contact_phone: string
  contact_email: string
}

export interface User {
  id: number
  email: string
  full_name: string
  phone: string
  role: Role
  designation: string
  jurisdiction_id: number | null
  department_id: number | null
  jurisdiction: Jurisdiction | null
  department: Department | null
  office_id?: number | null
  office?: OfficeRef | null
}

export interface Evidence {
  id: number
  kind: 'photo' | 'document' | 'completion_photo'
  url: string
  filename: string
  content_type: string
  size_bytes: number
  exif_lat: number | null
  exif_lng: number | null
  captured_at: string | null
  created_at: string
}

export interface ComplaintSummary {
  id: number
  tracking_code: string
  title: string
  description: string
  category: string | null
  category_label: string
  citizen_category: string | null
  priority: Priority
  status: string
  ai_status: string
  latitude: number | null
  longitude: number | null
  address: string
  landmark: string
  jurisdiction: Jurisdiction | null
  department: Department | null
  office?: OfficeRef | null
  routing_status?: string | null
  location_info?: Record<string, string>
  duplicate_of_id: number | null
  duplicate_count: number
  citizen_name: string
  citizen_phone: string
  sla_due_at: string | null
  created_at: string
  updated_at: string
  closed_at: string | null
  thumbnail: string | null
}

export interface RecommendedTask {
  title: string
  department_category: string
  description: string
  estimated_hours: number
  depends_on: number[]
  priority: Priority
  department_id: number | null
  department_code: string | null
  department_name: string | null
}

// The investigation report is open-ended JSON produced by the agents.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Json = any

export interface InvestigationCase {
  id: number
  summary: string
  ai_category: string | null
  ai_priority: Priority | null
  confidence: number
  severity_score: number
  recommended_department: Department | null
  report: Json
  recommended_tasks: RecommendedTask[]
  mode: 'llm' | 'heuristic' | 'mixed'
  version: number
  review_status: string
  reviewed_by: User | null
  reviewed_at: string | null
  review_notes: string
  created_at: string
}

export interface Task {
  id: number
  complaint_id: number
  title: string
  description: string
  status: 'pending' | 'in_progress' | 'blocked' | 'completed' | 'cancelled'
  priority: Priority
  sequence: number
  ai_generated: boolean
  department: Department
  assigned_to: User | null
  assigned_by: User | null
  due_at: string | null
  started_at: string | null
  completed_at: string | null
  completion_notes: string
  depends_on: number[]
  created_at: string
  complaint?: ComplaintSummary
  is_overdue?: boolean
  office?: OfficeRef | null
  /** may start, block or complete it and add photos */
  can_update?: boolean
  /** may give it to a staff member or cancel it */
  can_reassign?: boolean
}

export interface AgentRun {
  id: number
  complaint_id: number | null
  run_group: string
  agent_name: string
  status: 'success' | 'failed' | 'skipped'
  mode: 'llm' | 'heuristic'
  model: string
  input_summary: Json
  output: Json
  error: string
  duration_ms: number
  created_at: string
  tracking_code?: string | null
}

export interface Approval {
  id: number
  approval_type: string
  decision: 'pending' | 'approved' | 'rejected'
  request_notes: string
  decision_notes: string
  requested_by: User | null
  decided_by: User | null
  created_at: string
  decided_at: string | null
}

export interface SLARecord {
  id: number
  complaint_id: number
  task_id: number | null
  sla_hours: number
  due_at: string
  status: string
  escalation_level: number
  recommendation: string
  breached_at: string | null
  met_at: string | null
}

export interface TimelineItem {
  id?: number
  title: string
  message: string
  created_at: string
}

export interface ComplaintDetail extends ComplaintSummary {
  citizen_email: string
  location_source: string
  location_accuracy_m: number | null
  ai_error: string
  duplicate_of: ComplaintSummary | null
  merged_reports: ComplaintSummary[]
  evidence: Evidence[]
  case: InvestigationCase | null
  tasks: Task[]
  agent_runs: AgentRun[]
  agent_run_history: number
  approvals: Approval[]
  sla: SLARecord[]
  timeline: TimelineItem[]
  can_manage: boolean
  can_assign?: boolean
}

export interface NotificationItem {
  id: number
  audience: string
  complaint_id: number | null
  title: string
  message: string
  is_read: boolean
  created_at: string
}
