interface SidebarPanelIconProps {
  direction: 'open' | 'close'
}

export function SidebarPanelIcon({
  direction,
}: SidebarPanelIconProps) {
  const arrowPath = direction === 'open'
    ? 'M13 8l4 4-4 4'
    : 'M17 8l-4 4 4 4'

  return (
    <svg
      aria-hidden="true"
      className="chat-sidebar-toggle-icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <rect x="3.5" y="4.5" width="17" height="15" rx="3" />
      <path d="M9 4.5v15" />
      <path d={arrowPath} />
    </svg>
  )
}