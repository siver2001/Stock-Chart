/**
 * Prevents modals / bottom sheets from closing when the user selects/drags
 * text inside an input and releases the mouse/pointer outside on the backdrop.
 * Closes only when BOTH pointerdown AND click originate on the backdrop itself.
 */
export function makeBackdropCloseProps(onClose) {
  return {
    onPointerDown: (e) => {
      e.currentTarget.dataset.backdropDown = e.target === e.currentTarget ? '1' : '0'
    },
    onClick: (e) => {
      const startedOnBackdrop = e.currentTarget.dataset.backdropDown === '1'
      e.currentTarget.dataset.backdropDown = '0'
      if (startedOnBackdrop && e.target === e.currentTarget) {
        onClose?.(e)
      }
    },
  }
}
