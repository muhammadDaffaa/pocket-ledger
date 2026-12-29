// Action sheet (Fase 5, 29 Dec 2026): tap a row in Settings,
// choose Edit/Delete here; delete still goes through the existing
// confirmation Sheet before any write.
import { EditorSheet } from '../components'
import { Icon, type IconName } from '../components/icons'
import './fase5.css'

export type SheetAction = {
  label: string
  icon: IconName
  danger?: boolean
  onSelect: () => void
}

export default function ActionSheet({ title, subtitle, actions,
  onClose }: {
  title: string
  subtitle?: string
  actions: SheetAction[]
  onClose: () => void
}) {
  return (
    <EditorSheet label={title} onClose={onClose}>
      <div className="pl2-action-head">
        <strong>{title}</strong>
        {subtitle && <small>{subtitle}</small>}
      </div>
      <div className="pl2-action-list">
        {actions.map((a) => (
          <button key={a.label} type="button"
            className={`pl2-action${a.danger ? ' is-danger' : ''}`}
            onClick={() => { onClose(); a.onSelect() }}>
            <Icon name={a.icon} size={20} />
            <span>{a.label}</span>
            <Icon name="chevronRight" size={18} />
          </button>
        ))}
        <button type="button" className="pl2-action is-cancel"
          onClick={onClose}>
          <Icon name="x" size={20} />
          <span>Cancel</span>
        </button>
      </div>
    </EditorSheet>
  )
}
