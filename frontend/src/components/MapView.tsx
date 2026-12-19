import 'leaflet/dist/leaflet.css'
import L from 'leaflet'
import { useEffect } from 'react'
import { Circle, CircleMarker, MapContainer, Marker, Popup, TileLayer, useMap, useMapEvents } from 'react-leaflet'
import { Link } from 'react-router-dom'
import { PRIORITY_COLORS } from '../lib/format'

const TILE_URL = 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png'
const ATTRIBUTION = '&copy; OpenStreetMap contributors'
export const DEFAULT_CENTER: [number, number] = [16.9891, 82.2475] // Kakinada

const pinIcon = L.divIcon({
  className: '',
  html: '<div style="width:22px;height:22px;border-radius:50% 50% 50% 0;background:#2563eb;border:3px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.4);transform:rotate(-45deg)"></div>',
  iconSize: [22, 22],
  iconAnchor: [11, 22],
})

function Recenter({ center, zoom }: { center: [number, number]; zoom?: number }) {
  const map = useMap()
  useEffect(() => {
    map.setView(center, zoom ?? map.getZoom())
  }, [center[0], center[1]]) // eslint-disable-line react-hooks/exhaustive-deps
  return null
}

function ClickToMove({ onPick }: { onPick: (lat: number, lng: number) => void }) {
  useMapEvents({ click: (e) => onPick(e.latlng.lat, e.latlng.lng) })
  return null
}

/** Single location: used on the report form (editable) and detail pages (read-only). */
export function LocationMap({ lat, lng, onChange, height = 260, accuracy }: {
  lat: number | null; lng: number | null; onChange?: (lat: number, lng: number) => void; height?: number; accuracy?: number | null
}) {
  const center: [number, number] = lat !== null && lng !== null ? [lat, lng] : DEFAULT_CENTER
  return (
    <div className="overflow-hidden rounded-lg border border-slate-200" style={{ height }}>
      <MapContainer center={center} zoom={lat !== null ? 16 : 12} style={{ height: '100%', width: '100%' }} scrollWheelZoom={false}>
        <TileLayer url={TILE_URL} attribution={ATTRIBUTION} />
        <Recenter center={center} />
        {onChange && <ClickToMove onPick={onChange} />}
        {lat !== null && lng !== null && (
          <>
            {accuracy ? <Circle center={center} radius={accuracy} pathOptions={{ color: '#2563eb', weight: 1, fillOpacity: 0.08 }} /> : null}
            <Marker
              position={center}
              icon={pinIcon}
              draggable={Boolean(onChange)}
              eventHandlers={onChange ? { dragend: (e) => { const p = (e.target as L.Marker).getLatLng(); onChange(p.lat, p.lng) } } : undefined}
            />
          </>
        )}
      </MapContainer>
    </div>
  )
}

export interface MapPoint {
  id: number
  tracking_code: string
  title: string
  category: string | null
  priority: string
  status: string
  latitude: number
  longitude: number
}

/** Many complaints, coloured by priority. */
export function ComplaintsMap({ points, height = 360, center }: { points: MapPoint[]; height?: number; center?: [number, number] }) {
  const c = center ?? (points.length ? [points[0].latitude, points[0].longitude] as [number, number] : DEFAULT_CENTER)
  return (
    <div className="overflow-hidden rounded-lg border border-slate-200" style={{ height }}>
      <MapContainer center={c} zoom={12} style={{ height: '100%', width: '100%' }} scrollWheelZoom={false}>
        <TileLayer url={TILE_URL} attribution={ATTRIBUTION} />
        {points.map((p) => (
          <CircleMarker key={p.id} center={[p.latitude, p.longitude]} radius={7}
            pathOptions={{ color: '#fff', weight: 2, fillColor: PRIORITY_COLORS[p.priority] ?? '#2563eb', fillOpacity: ['closed', 'rejected', 'duplicate'].includes(p.status) ? 0.35 : 0.95 }}>
            <Popup>
              <div className="text-sm">
                <div className="font-semibold">{p.tracking_code}</div>
                <div>{p.title}</div>
                <div className="text-xs text-slate-500">{p.priority} · {p.status.replace('_', ' ')}</div>
                <Link to={`/app/complaints/${p.id}`} className="text-blue-600 underline">Open</Link>
              </div>
            </Popup>
          </CircleMarker>
        ))}
      </MapContainer>
    </div>
  )
}
