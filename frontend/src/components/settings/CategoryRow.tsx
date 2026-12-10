import type { CategoryResponse } from '../../types/api'

export function CategoryRow({
  category,
  onToggle,
  onClassification,
  onDelete,
}: {
  category: CategoryResponse
  onToggle: (active: boolean) => void
  onClassification: (classification: string) => void
  onDelete: () => void
}) {
  return (
    <article className="config-row">
      <div>
        <strong>{category.name}</strong>
        <span>{category.tx_type}{category.parent_category_id ? ' · Subcategory' : ' · Root category'}</span>
      </div>
      {category.tx_type === 'EXPENSE' && (
        <label>Classification
          <select value={category.expense_classification} onChange={(event) => onClassification(event.target.value)}>
            <option value="UNCLASSIFIED">Unclassified</option>
            <option value="ESSENTIAL">Essential</option>
            <option value="LIFESTYLE">Lifestyle</option>
          </select>
        </label>
      )}
      <label className="config-toggle">
        <input type="checkbox" checked={category.active} onChange={(event) => onToggle(event.target.checked)} />
        Active
      </label>
      <button type="button" className="config-delete" onClick={onDelete}>Delete</button>
    </article>
  )
}
