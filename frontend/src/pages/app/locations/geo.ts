import type { Geometry } from './types'

/** Leaflet uses [lat, lng]; GeoJSON uses [lng, lat]. */
export type LatLng = [number, number]

export function toLeaflet(g: Geometry | null): LatLng[][][] {
  if (!g) return []
  const polys = g.type === 'Polygon' ? [g.coordinates] : g.coordinates
  return polys.map((rings) => rings.map((ring) => ring.map(([lng, lat]) => [lat, lng] as LatLng)))
}

/** The editable outline of a single-polygon boundary (closing point removed). */
export function outerRing(g: Geometry | null): LatLng[] | null {
  if (!g) return null
  const polys = g.type === 'Polygon' ? [g.coordinates] : g.coordinates
  if (polys.length !== 1 || polys[0].length !== 1) return null // islands or holes: redraw or upload instead
  const ring = polys[0][0].map(([lng, lat]) => [lat, lng] as LatLng)
  const [a, b] = [ring[0], ring[ring.length - 1]]
  if (ring.length > 1 && a[0] === b[0] && a[1] === b[1]) ring.pop()
  return ring
}

export function polygonFrom(points: LatLng[]): Geometry {
  const ring = points.map(([lat, lng]) => [lng, lat])
  ring.push([...ring[0]])
  return { type: 'Polygon', coordinates: [ring] }
}

export function bounds(g: Geometry | null): [LatLng, LatLng] | null {
  const pts = toLeaflet(g).flat(2)
  if (!pts.length) return null
  const lats = pts.map((p) => p[0])
  const lngs = pts.map((p) => p[1])
  return [[Math.min(...lats), Math.min(...lngs)], [Math.max(...lats), Math.max(...lngs)]]
}

/** Read a boundary file the admin uploads: GeoJSON (.geojson/.json) or Google Earth KML (.kml). */
export async function readBoundaryFile(file: File): Promise<unknown> {
  const text = await file.text()
  const name = file.name.toLowerCase()
  if (name.endsWith('.kml') || text.trimStart().startsWith('<')) return kmlToGeoJson(text)
  try {
    return JSON.parse(text)
  } catch {
    throw new Error('The file is not valid GeoJSON or KML')
  }
}

function kmlToGeoJson(text: string): Geometry {
  const doc = new DOMParser().parseFromString(text, 'application/xml')
  if (doc.querySelector('parsererror')) throw new Error('The KML file could not be read')
  const parseCoords = (el: Element | null) =>
    (el?.textContent ?? '').trim().split(/\s+/).filter(Boolean).map((t) => t.split(',').slice(0, 2).map(Number))
  const polys: number[][][][] = []
  doc.querySelectorAll('Polygon').forEach((p) => {
    const outer = parseCoords(p.querySelector('outerBoundaryIs coordinates'))
    if (outer.length < 3) return
    const holes = Array.from(p.querySelectorAll('innerBoundaryIs coordinates')).map(parseCoords).filter((h) => h.length >= 3)
    polys.push([outer, ...holes])
  })
  if (!polys.length) throw new Error('No polygon was found in the KML file')
  return polys.length === 1 ? { type: 'Polygon', coordinates: polys[0] } : { type: 'MultiPolygon', coordinates: polys }
}
