import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ResizeHandle } from './resize-handle'

function setup(edge: 'left' | 'right', value: number, onChange = vi.fn()) {
  render(
    <ResizeHandle
      edge={edge}
      label="resize"
      value={value}
      min={240}
      max={380}
      onChange={onChange}
    />,
  )
  return { handle: screen.getByRole('separator', { name: 'resize' }), onChange }
}

describe('ResizeHandle', () => {
  it('widens a right-edge panel with ArrowRight and narrows it with ArrowLeft', () => {
    const { handle, onChange } = setup('right', 300)
    fireEvent.keyDown(handle, { key: 'ArrowRight' })
    expect(onChange).toHaveBeenLastCalledWith(316)
    fireEvent.keyDown(handle, { key: 'ArrowLeft' })
    expect(onChange).toHaveBeenLastCalledWith(284)
  })

  it('widens a left-edge panel with ArrowLeft', () => {
    const { handle, onChange } = setup('left', 360)
    fireEvent.keyDown(handle, { key: 'ArrowLeft' })
    expect(onChange).toHaveBeenLastCalledWith(376)
    fireEvent.keyDown(handle, { key: 'ArrowRight' })
    expect(onChange).toHaveBeenLastCalledWith(344)
  })

  it('clamps to the configured range and exposes aria values', () => {
    const { handle, onChange } = setup('right', 370)
    expect(handle).toHaveAttribute('aria-valuemin', '240')
    expect(handle).toHaveAttribute('aria-valuemax', '380')
    expect(handle).toHaveAttribute('aria-valuenow', '370')
    fireEvent.keyDown(handle, { key: 'ArrowRight' })
    expect(onChange).toHaveBeenLastCalledWith(380)
  })
})
