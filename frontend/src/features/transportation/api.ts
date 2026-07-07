import type { TransportationRequest, TransportationResponse } from '../../types/api'

export async function submitTransportation(
  payload: TransportationRequest,
): Promise<TransportationResponse> {
  const res = await fetch('/api/transportation', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) throw new Error(await res.text())
  return res.json() as Promise<TransportationResponse>
}
