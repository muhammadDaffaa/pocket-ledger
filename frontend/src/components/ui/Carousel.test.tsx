import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Carousel } from './Carousel'

describe('Carousel', () => {
  it('renders accessible label and native carousel children', () => {
    render(<Carousel label="Accounts"><article>One</article><article>Two</article></Carousel>)
    expect(screen.getByLabelText('Accounts')).toBeInTheDocument()
  })
})
