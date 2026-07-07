import { useQuery } from '@tanstack/react-query'
import type { JobStatusResponse } from '../types/api'

async function fetchJobStatus(jobId: string): Promise<JobStatusResponse> {
  const res = await fetch(`/api/status/${jobId}`)
  if (!res.ok) throw new Error(await res.text())
  return res.json() as Promise<JobStatusResponse>
}

export function useJobPoller(jobId: string | null) {
  return useQuery({
    queryKey: ['job', jobId],
    queryFn: () => fetchJobStatus(jobId!),
    enabled: !!jobId,
    refetchInterval: (query) =>
      query.state.data?.status === 'processing' ? 2000 : false,
  })
}
