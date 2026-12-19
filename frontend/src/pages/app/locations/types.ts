export type Geometry = { type: 'Polygon'; coordinates: number[][][] } | { type: 'MultiPolygon'; coordinates: number[][][][] }

export interface GeoJurisdiction {
  id: number
  code: string
  name: string
  district: string
  body_type: string
  level: 'district' | 'mandal' | 'municipality'
  parent_id: number | null
  center_lat: number | null
  center_lng: number | null
  radius_km: number
  boundary: Geometry | null
  has_boundary: boolean
  source: string
  is_active: boolean
}

export interface GeoArea {
  id: number
  kind: 'ward' | 'village'
  name: string
  code: string
  jurisdiction_id: number | null
  boundary: Geometry | null
}

export interface GeoDepartment {
  id: number
  code: string
  name: string
  category: string
  category_label: string
  jurisdiction_id: number
  jurisdiction_name: string
  head_name: string
  contact_phone: string
  contact_email: string
  office_count: number
  officer_count: number
}

export interface StaffMember {
  id: number
  full_name: string
  email: string
  designation: string
  role?: string
}

export interface GeoOffice {
  id: number
  code: string
  name: string
  department_id: number
  department_name: string
  department_code: string
  category: string
  jurisdiction_id: number
  address: string
  phone: string
  email: string
  latitude: number | null
  longitude: number | null
  area_id: number | null
  area_name: string | null
  service_area: Geometry | null
  service_area_km2: number | null
  location_verified: boolean
  routing_enabled: boolean
  has_service_area: boolean
  source: string
  notes: string
  staff: StaffMember[]
}

export interface Officer {
  id: number
  full_name: string
  email: string
  department_id: number | null
  office_id: number | null
  designation: string
}

export interface Overview {
  categories: { key: string; label: string }[]
  jurisdictions: GeoJurisdiction[]
  areas: GeoArea[]
  departments: GeoDepartment[]
  offices: GeoOffice[]
  officers: Officer[]
  stats: {
    offices: number
    offices_located: number
    offices_verified: number
    offices_with_area: number
    offices_routing: number
    departments: number
    jurisdictions: number
    manual_review: number
  }
}

/** What the map is currently editing. Boundaries are kept here until the admin presses Save. */
export type Selection =
  | { kind: 'office'; id: number | null }
  | { kind: 'jurisdiction'; id: number }
  | { kind: 'area'; id: number }
  | null

export interface DraftOffice {
  id: number | null
  department_id: number | ''
  name: string
  code: string
  address: string
  phone: string
  email: string
  latitude: number | null
  longitude: number | null
  service_area: Geometry | null
  location_verified: boolean
  routing_enabled: boolean
  notes: string
}

export interface TestRouteResult {
  status: 'office' | 'department' | 'manual_review'
  reason: string
  office: { id: number; name: string } | null
  department: { id: number; name: string; code: string } | null
  location: Record<string, string>
  candidates: { office_id: number; office_name: string; department: string; inside_service_area: boolean; distance_km: number | null }[]
}
