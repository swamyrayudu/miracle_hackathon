import 'leaflet/dist/leaflet.css'
import L from 'leaflet'
import { useEffect, useMemo } from 'react'
import { CircleMarker, MapContainer, Marker, Polygon, Polyline, TileLayer, Tooltip, useMap, useMapEvents } from 'react-leaflet'
import { DEFAULT_CENTER } from '../../../components/MapView'
import { CATEGORY_COLORS } from '../../../lib/format'
import { toLeaflet, type LatLng } from './geo'
import type { Geometry, GeoArea, GeoJurisdiction, GeoOffice } from './types'

export type MapMode = 'view' | 'add-office' | 'place-office' | 'draw' | 'test'
export interface FlyTarget { key: number; center?: LatLng; zoom?: number; bounds?: [LatLng, LatLng] }

const TILE_URL = 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png'
const iconCache = new Map<string, L.DivIcon>()

function officeIcon(color: string, verified: boolean, selected: boolean) {
  const key = `${color}-${verified}-${selected}`
  let icon = iconCache.get(key)
  if (!icon) {
    const size = selected ? 30 : 24
    const fill = verified ? color : '#ffffff'
    const border = verified ? '#ffffff' : color
    icon = L.divIcon({
      className: '',
      html: `<div style="width:${size}px;height:${size}px;border-radius:50% 50% 50% 0;background:${fill};border:3px ${verified ? 'solid' : 'dashed'} ${border};box-shadow:0 1px 5px rgba(0,0,0,.45);transform:rotate(-45deg)${selected ? ';outline:3px solid #1d4ed8;outline-offset:2px' : ''}"></div>`,
      iconSize: [size, size],
      iconAnchor: [size / 2, size],
    })
    iconCache.set(key, icon)
  }
  return icon
}

const vertexIcon = L.divIcon({
  className: '',
  html: '<div style="width:12px;height:12px;background:#fff;border:2px solid #1d4ed8;border-radius:2px;box-shadow:0 1px 3px rgba(0,0,0,.4)"></div>',
  iconSize: [12, 12],
  iconAnchor: [6, 6],
})

const testIcon = L.divIcon({
  className: '',
  html: '<div style="width:18px;height:18px;border-radius:50%;background:#111827;border:3px solid #fde047;box-shadow:0 1px 5px rgba(0,0,0,.5)"></div>',
  iconSize: [18, 18],
  iconAnchor: [9, 9],
})

function FlyTo({ target }: { target: FlyTarget | null }) {
  const map = useMap()
  useEffect(() => {
    if (!target) return
    if (target.bounds) map.flyToBounds(target.bounds, { padding: [30, 30], maxZoom: 17, duration: 0.6 })
    else if (target.center) map.flyTo(target.center, target.zoom ?? Math.max(map.getZoom(), 15), { duration: 0.6 })
  }, [target?.key]) // eslint-disable-line react-hooks/exhaustive-deps
  return null
}

function Clicks({ onClick }: { onClick: (lat: number, lng: number) => void }) {
  useMapEvents({ click: (e) => onClick(e.latlng.lat, e.latlng.lng) })
  return null
}

export default function GeoMap(props: {
  jurisdictions: GeoJurisdiction[]
  areas: GeoArea[]
  offices: GeoOffice[]
  mode: MapMode
  selectedOfficeId: number | null
  selectedBoundary: { kind: 'jurisdiction' | 'area'; id: number } | null
  draftPosition: LatLng | null
  draftGeometry: Geometry | null
  draftColor: string
  drawPoints: LatLng[]
  testPoint: LatLng | null
  fly: FlyTarget | null
  height: number | string
  onMapClick: (lat: number, lng: number) => void
  onSelectOffice: (id: number) => void
  onDraftMove: (lat: number, lng: number) => void
  onDrawPointsChange: (pts: LatLng[]) => void
}) {
  const { mode, drawPoints, selectedBoundary } = props
  const crosshair = mode !== 'view'

  const jurPolys = useMemo(() => props.jurisdictions.filter((j) => j.boundary).map((j) => ({ j, rings: toLeaflet(j.boundary) })), [props.jurisdictions])
  const areaPolys = useMemo(() => props.areas.filter((a) => a.boundary).map((a) => ({ a, rings: toLeaflet(a.boundary) })), [props.areas])
  const editingBoundary = Boolean(props.draftGeometry) || mode === 'draw'

  return (
    <div className={`relative overflow-hidden rounded-xl border border-slate-200 ${crosshair ? '[&_.leaflet-container]:cursor-crosshair' : ''}`}
      style={{ height: props.height }}>
      <MapContainer center={DEFAULT_CENTER} zoom={12} style={{ height: '100%', width: '100%' }} doubleClickZoom={mode !== 'draw'}>
        <TileLayer url={TILE_URL} attribution="&copy; OpenStreetMap contributors" />
        <FlyTo target={props.fly} />
        <Clicks onClick={props.onMapClick} />

        {jurPolys.map(({ j, rings }) => {
          const sel = selectedBoundary?.kind === 'jurisdiction' && selectedBoundary.id === j.id
          if (sel && editingBoundary) return null
          return (
            <Polygon key={`j${j.id}`} positions={rings} interactive={false}
              pathOptions={{ color: sel ? '#1d4ed8' : '#2563eb', weight: sel ? 3 : j.level === 'district' ? 2.5 : 1.5, dashArray: '6 6', fillOpacity: sel ? 0.08 : 0 }} />
          )
        })}
        {areaPolys.map(({ a, rings }) => {
          const sel = selectedBoundary?.kind === 'area' && selectedBoundary.id === a.id
          if (sel && editingBoundary) return null
          return <Polygon key={`a${a.id}`} positions={rings} interactive={false}
            pathOptions={{ color: sel ? '#1d4ed8' : '#64748b', weight: sel ? 3 : 1, dashArray: '3 5', fillOpacity: sel ? 0.08 : 0 }} />
        })}

        {props.offices.filter((o) => o.service_area && !(o.id === props.selectedOfficeId && editingBoundary)).map((o) => {
          const color = CATEGORY_COLORS[o.category] ?? '#475569'
          const sel = o.id === props.selectedOfficeId
          return (
            <Polygon key={`s${o.id}`} positions={toLeaflet(o.service_area)} interactive={mode === 'view'}
              eventHandlers={{ click: () => props.onSelectOffice(o.id) }}
              pathOptions={{ color, weight: sel ? 3 : 1.5, fillColor: color, fillOpacity: sel ? 0.22 : 0.1, dashArray: o.routing_enabled ? undefined : '5 5' }}>
              <Tooltip sticky>{o.name} service area{o.routing_enabled ? '' : ' (routing off)'}</Tooltip>
            </Polygon>
          )
        })}

        {props.draftGeometry && mode !== 'draw' && (
          <Polygon positions={toLeaflet(props.draftGeometry)} interactive={false}
            pathOptions={{ color: props.draftColor, weight: 3, fillColor: props.draftColor, fillOpacity: 0.2 }} />
        )}

        {props.offices.filter((o) => o.latitude !== null && o.longitude !== null && o.id !== props.selectedOfficeId).map((o) => (
          <Marker key={`o${o.id}`} position={[o.latitude!, o.longitude!]} icon={officeIcon(CATEGORY_COLORS[o.category] ?? '#475569', o.location_verified, false)}
            eventHandlers={{ click: () => mode === 'view' && props.onSelectOffice(o.id) }}>
            <Tooltip direction="top" offset={[0, -20]}>
              <div className="text-xs"><div className="font-semibold">{o.name}</div><div>{o.department_name}</div>
                {!o.location_verified && <div className="text-amber-700">Location not verified</div>}</div>
            </Tooltip>
          </Marker>
        ))}

        {props.draftPosition && (
          <Marker position={props.draftPosition} draggable={mode === 'view' || mode === 'place-office'} zIndexOffset={1000}
            icon={officeIcon(props.draftColor, true, true)}
            eventHandlers={{ dragend: (e) => { const p = (e.target as L.Marker).getLatLng(); props.onDraftMove(p.lat, p.lng) } }}>
            <Tooltip direction="top" offset={[0, -26]}>Drag to adjust the office location</Tooltip>
          </Marker>
        )}

        {mode === 'draw' && drawPoints.length > 0 && (
          <>
            {drawPoints.length >= 3
              ? <Polygon positions={drawPoints} interactive={false} pathOptions={{ color: '#1d4ed8', weight: 2, fillOpacity: 0.15 }} />
              : <Polyline positions={drawPoints} interactive={false} pathOptions={{ color: '#1d4ed8', weight: 2 }} />}
            {drawPoints.map((p, i) => (
              <Marker key={`v${i}-${drawPoints.length}`} position={p} icon={vertexIcon} draggable
                eventHandlers={{
                  drag: (e) => {
                    const ll = (e.target as L.Marker).getLatLng()
                    props.onDrawPointsChange(drawPoints.map((q, k) => (k === i ? [ll.lat, ll.lng] : q)))
                  },
                  contextmenu: () => props.onDrawPointsChange(drawPoints.filter((_, k) => k !== i)),
                }} />
            ))}
          </>
        )}

        {props.testPoint && (
          <>
            <Marker position={props.testPoint} icon={testIcon} />
            <CircleMarker center={props.testPoint} radius={22} interactive={false} pathOptions={{ color: '#facc15', weight: 2, fillOpacity: 0 }} />
          </>
        )}
      </MapContainer>
    </div>
  )
}
