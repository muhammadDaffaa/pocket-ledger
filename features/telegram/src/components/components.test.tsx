import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Bar, Button, Card, EmptyState, Pill, Row, Segmented } from './primitives'
import BrandLogo, { BRAND_LOGO_ATTRIBUTION, brandForName, chipColorFor, monogramFor } from './BrandLogo'

afterEach(cleanup)

describe('core primitives', () => {
  it('Card renders title and children', () => {
    render(<Card title="Accounts">body</Card>)
    expect(screen.getByText('Accounts')).toBeInTheDocument()
    expect(screen.getByText('body')).toBeInTheDocument()
  })
  it('Row renders label/sub/value and fires onClick as button', () => {
    const onClick = vi.fn()
    render(<Row label="BCA" sub="ATM" value="Rp1.000" onClick={onClick} />)
    fireEvent.click(screen.getByRole('button'))
    expect(onClick).toHaveBeenCalledOnce()
    expect(screen.getByText('Rp1.000')).toBeInTheDocument()
  })
  it('Pill renders tone class', () => {
    render(<Pill tone="neg">Overdue</Pill>)
    expect(screen.getByText('Overdue')).toHaveClass('pl-pill-neg')
  })
  it('Bar clamps progress and marks over state', () => {
    render(<Bar value={150} max={100} label="Budget" />)
    const bar = screen.getByRole('progressbar', { name: 'Budget' })
    expect(bar).toHaveAttribute('aria-valuenow', '100')
    expect(bar.firstChild).toHaveClass('over')
    expect((bar.firstChild as HTMLElement).style.transform).toBe('scaleX(1)')
  })
  it('Segmented marks selected tab and reports change', () => {
    const onChange = vi.fn()
    render(<Segmented ariaLabel="View" value="a" onChange={onChange}
      options={[{ id: 'a', label: 'A' }, { id: 'b', label: 'B' }]} />)
    expect(screen.getByRole('tab', { name: 'A' }))
      .toHaveAttribute('aria-selected', 'true')
    fireEvent.click(screen.getByRole('tab', { name: 'B' }))
    expect(onChange).toHaveBeenCalledWith('b')
  })
  it('Button variants and disabled', () => {
    render(<><Button variant="danger">Delete</Button>
      <Button disabled>Save</Button></>)
    expect(screen.getByText('Delete')).toHaveClass('pl-btn-danger')
    expect(screen.getByText('Save')).toBeDisabled()
  })
  it('EmptyState renders honest empty copy', () => {
    render(<EmptyState icon="📭" title="No data yet" hint="Add a transaction" />)
    expect(screen.getByText('No data yet')).toBeInTheDocument()
    expect(screen.getByText('Add a transaction')).toBeInTheDocument()
  })
})

describe('BrandLogo', () => {
  it.each([
    ['BCA', 'BCA'], ['CC BCA', 'BCA'], ['Jago - Monthly Tracker', 'Bank Jago'],
    ['GoPay', 'GoPay'], ['PLN token', 'PLN'], ['XL Home', 'XL Satu'],
    ['XL Satu', 'XL Satu'], ['XL pulsa', 'XL'],
    ['Car Debt', 'TAF Toyota Astra Finance'],
    ['Cicilan Mobil — 12/48', 'TAF Toyota Astra Finance'],

  ])('maps %s to %s logo', (name, brand) => {
    render(<BrandLogo name={name} />)
    expect(screen.getByAltText(brand)).toBeInTheDocument()
    expect(brandForName(name)?.brand).toBe(brand)
  })
  it('cash account falls back to glyph chip, others to monogram', () => {
    const { container } = render(<BrandLogo name="KAS FISIK" />)
    expect(screen.getByRole('img', { name: 'KAS FISIK' })).toBeInTheDocument()
    expect(container.querySelector('svg')).not.toBeNull()
    render(<BrandLogo name="Reimburse istri" />)
    expect(screen.getByRole('img', { name: 'Reimburse istri' }))
      .toHaveTextContent('RI')
  })
  it('monogram letters and deterministic chip color', () => {
    expect(monogramFor('KAS FISIK')).toBe('KF')
    expect(monogramFor('Calm Fund')).toBe('CF')
    expect(monogramFor("Hamzah's Saving IDX")).toBe('HS')
    expect(monogramFor('RDN')).toBe('RD')
    expect(monogramFor('Hutang')).toBe('HU')
    expect(chipColorFor('Calm Fund')).toBe(chipColorFor('calm fund'))
    expect(chipColorFor('Calm Fund')).toMatch(/^#[0-9a-f]{6}$/)
  })
  it('description helps matching (Ajaib/Stockbit accounts)', () => {
    expect(brandForName("Hamzah's Saving RDPU", 'Ajaib · Sucorinvest')?.brand)
      .toBe('Ajaib')
    expect(brandForName("Hamzah's Saving IDX", 'Stockbit · saham')?.brand)
      .toBe('Stockbit')
  })
  it('description helps matching (TAF leasing)', () => {
    expect(brandForName('Cicilan', 'Leasing · cicilan mobil 12/48')?.brand)
      .toBe('TAF Toyota Astra Finance')
  })
  it('decorative logo hides alt text', () => {
    const { container } = render(<BrandLogo name="BCA" decorative />)
    expect(container.querySelector('img')?.getAttribute('alt')).toBe('')
  })
  it('attribution names source and licence', () => {
    expect(BRAND_LOGO_ATTRIBUTION).toContain('idn-finlogos')
    expect(BRAND_LOGO_ATTRIBUTION).toContain('CC BY-NC 4.0')
  })
})
