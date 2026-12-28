const paths = {
  dashboard: 'M3 3h7v10H3zM14 3h7v6h-7zM3 17h7v4H3zM14 13h7v8h-7z',
  requests: 'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
  reports: 'M5 21V4q4-2 8 0t7 0v10q-3 2-7 0t-8 0',
  abuse: 'M12 2l9 4v6q-1 6-9 10-8-4-9-10V6zM12 7v5m0 4v.2',
  content: 'M5 3h9l5 5v13H5zM14 3v6h5M9 13h6m-6 4h6',
  origins: 'M12 21V11M12 14Q3 14 3 5q9 0 9 9ZM12 11q0-8 9-8 0 8-9 8Z',
  comments: 'M4 4h16v12H11l-5 5v-5H4zM8 9h8M8 12h5',
  changes: 'M3 5v5h5M3 10a9 9 0 1 1 2 8M12 7v5l4 2',
  blocks: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M5 5l14 14',
  audit: 'M9 5H5v16h14V5h-4M9 3h6v4H9zM9 14l2 2 5-5',
  plugin: 'M8 3v5m8-5v5M5 8h14v3a7 7 0 0 1-14 0zM12 18v4',
  operators: 'M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 20v-1a7 5 0 0 1 14 0v1M17 4a4 4 0 0 1 0 8m1 3q4 1 4 5',
  deployments: 'M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5M12 12v10',
  logs: 'M3 5h1m4 0h2m4 0h7M3 12h1m4 0h2m4 0h7M3 19h1m4 0h2m4 0h7',
  analytics: 'M3 3v18h18M7 15l5-5 4 4 5-6',
  monitoring: 'M2 12Q12-4 22 12 12 28 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  firewall: 'M2 4h20v16H2zM2 9h20M2 15h20M7 4v5m10-5v5m-5 0v6m-5 0v5m10-5v5',
}

export type IconName = keyof typeof paths

export default function NavIcon({ name }: { name: IconName }) {
  return (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={paths[name]} />
    </svg>
  )
}
