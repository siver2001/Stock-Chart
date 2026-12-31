import { registerOverlay as _klineRegisterOverlay } from 'klinecharts'

let registered = false

const hexToRgba = (hex, alpha = 0.16) => {
  if (typeof hex !== 'string') return hex
  const m = hex.trim().match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i)
  if (!m) return hex
  let h = m[1]
  if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2]
  const n = parseInt(h, 16)
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`
}

const contrastTextForHex = (hex) => {
  if (typeof hex !== 'string') return '#ffffff'
  const m = hex.trim().match(/^#([0-9a-f]{6})$/i)
  if (!m) return '#ffffff'
  const n = parseInt(m[1], 16)
  const r = (n >> 16) & 255
  const g = (n >> 8) & 255
  const b = n & 255
  const lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255
  return lum > 0.62 ? '#111827' : '#ffffff'
}

// Wrap KLineCharts registerOverlay so ALL 55 custom overlays honor overlay.styles
// (SelectedOverlayToolbar color/width overrides + dashed orange alert priceLine!)
// without touching default figures when overlay.styles is empty ({}).
const registerOverlay = (spec) => {
  if (!spec || typeof spec.createPointFigures !== 'function') {
    return _klineRegisterOverlay(spec)
  }
  const origCreate = spec.createPointFigures
  const isHighlighter = spec.name === 'highlighter'
  return _klineRegisterOverlay({
    ...spec,
    createPointFigures: (params) => {
      const figs = origCreate(params)
      const userStyles = params?.overlay?.styles
      if (!userStyles || !Array.isArray(figs) || figs.length === 0) return figs
      const uLine = userStyles.line
      const uPoly = userStyles.polygon || userStyles.rect
      const uCircle = userStyles.circle
      const uArc = userStyles.arc
      const uText = userStyles.text
      const hasLine = Boolean(uLine && (uLine.color || uLine.size != null || uLine.style || uLine.dashedValue))
      const hasShape = Boolean(
        (uPoly && (uPoly.color || uPoly.borderColor || uPoly.borderSize != null || uPoly.style)) ||
        (uCircle && (uCircle.color || uCircle.borderColor || uCircle.borderSize != null)) ||
        (uArc && (uArc.color || uArc.size != null))
      )
      const hasText = Boolean(uText && (uText.color || uText.backgroundColor || uText.size != null))
      if (!hasLine && !hasShape && !hasText) return figs

      return figs.map((fig) => {
        if (!fig || !fig.type) return fig
        if (fig.type === 'line' && hasLine) {
          const lineColor = uLine.color
            ? (isHighlighter ? hexToRgba(uLine.color, 0.28) : uLine.color)
            : undefined
          const lineSize = uLine.size != null
            ? (isHighlighter ? Math.max(8, Number(uLine.size) * 4) : uLine.size)
            : undefined
          return {
            ...fig,
            styles: {
              ...fig.styles,
              ...(lineColor ? { color: lineColor } : {}),
              ...(lineSize != null ? { size: lineSize } : {}),
              ...(uLine.style ? { style: uLine.style } : {}),
              ...(uLine.dashedValue ? { dashedValue: uLine.dashedValue } : {}),
            },
          }
        }
        if ((fig.type === 'polygon' || fig.type === 'rect' || fig.type === 'circle' || fig.type === 'arc') && (hasShape || hasLine)) {
          if (fig.type === 'circle' && fig.attrs?.r <= 5.5 && fig.styles?.color === '#131722') {
            const hc = uCircle?.borderColor || uLine?.color
            return hc ? { ...fig, styles: { ...fig.styles, borderColor: hc } } : fig
          }
          const shapeSrc = fig.type === 'circle' ? (uCircle || uPoly) : fig.type === 'arc' ? (uArc || uLine) : uPoly
          const borderColor = shapeSrc?.borderColor || shapeSrc?.color || uLine?.color
          const borderSize = shapeSrc?.borderSize ?? shapeSrc?.size ?? uLine?.size
          const borderStyle = shapeSrc?.borderStyle || uLine?.style
          const borderDashedValue = shapeSrc?.borderDashedValue || uLine?.dashedValue
          const isStrokeOnly = fig.type === 'arc' || fig.styles?.style === 'stroke'
          const fillColor = !isStrokeOnly
            ? (shapeSrc?.color && shapeSrc.color !== borderColor ? shapeSrc.color : (borderColor ? hexToRgba(borderColor, 0.16) : undefined))
            : undefined
          return {
            ...fig,
            styles: {
              ...fig.styles,
              ...(isStrokeOnly
                ? {
                    ...(borderColor ? { color: borderColor, borderColor } : {}),
                    ...(borderSize != null ? { size: borderSize, borderSize } : {}),
                  }
                : {
                    ...(fillColor ? { color: fillColor } : {}),
                    ...(borderColor ? { borderColor } : {}),
                    ...(borderSize != null ? { borderSize } : {}),
                  }),
              ...(borderStyle ? { borderStyle } : {}),
              ...(borderDashedValue ? { borderDashedValue } : {}),
            },
          }
        }
        if (fig.type === 'text' && (hasText || (hasLine && uLine.color))) {
          const hasSolidBg = Boolean(fig.styles?.backgroundColor && fig.styles.backgroundColor !== 'transparent')
          if (uText?.backgroundColor) {
            return {
              ...fig,
              styles: {
                ...fig.styles,
                backgroundColor: uText.backgroundColor,
                ...(uText.color ? { color: uText.color } : {}),
                ...(uText.size != null ? { size: uText.size } : {}),
              },
            }
          }
          if (hasSolidBg && uLine?.color) {
            return {
              ...fig,
              styles: {
                ...fig.styles,
                backgroundColor: uLine.color,
                color: contrastTextForHex(uLine.color),
                ...(uText?.size != null ? { size: uText.size } : {}),
              },
            }
          }
          return {
            ...fig,
            styles: {
              ...fig.styles,
              ...(uText?.color || uLine?.color ? { color: uText?.color || uLine?.color } : {}),
              ...(uText?.size != null ? { size: uText.size } : {}),
            },
          }
        }
        return fig
      })
    },
  })
}

const formatNum = (v) =>
  v != null
    ? new Intl.NumberFormat('vi-VN', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      }).format(v)
    : '--'

// TradingView-style circular anchor handle + dashed diagonal drag line
const makeAnchorHandle = (pt, borderColor = '#2962ff', r = 4.5) => ({
  type: 'circle',
  attrs: { x: pt.x, y: pt.y, r },
  styles: {
    style: 'stroke_fill',
    color: '#131722',
    borderColor,
    borderSize: 2,
  },
})

const makeAnchorDragLine = (p1, p2, color = '#9598a1', handleColor = '#2962ff') => [
  {
    type: 'line',
    attrs: { coordinates: [p1, p2] },
    styles: { color, size: 1.5, style: 'dashed', dashedValue: [5, 4] },
  },
  makeAnchorHandle(p1, handleColor),
  makeAnchorHandle(p2, handleColor),
]

const makeProgressivePolyline = (coordinates, labels, color, r = 9) => {
  const figures = []
  if (coordinates.length >= 2) {
    figures.push({
      type: 'line',
      attrs: { coordinates },
      styles: { color, size: 2 },
    })
  }
  coordinates.forEach((pt, idx) => {
    const lbl = labels[idx] ?? `${idx + 1}`
    figures.push({
      type: 'circle',
      attrs: { x: pt.x, y: pt.y, r },
      styles: { style: 'stroke_fill', color: '#131722', borderColor: color, borderSize: 1.6 },
    })
    figures.push({
      type: 'text',
      attrs: { x: pt.x, y: pt.y, text: lbl, align: 'center', baseline: 'middle' },
      styles: { color: '#ffffff', backgroundColor: 'transparent', size: 10, weight: 'bold' },
    })
  })
  return figures
}

export function registerCustomOverlays() {
  if (registered) return

  // 1. Rectangle (Hộp Darvas / Vùng giá tích lũy)
  registerOverlay({
    name: 'rect',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 1) {
        return [
          {
            type: 'polygon',
            attrs: {
              coordinates: [
                coordinates[0],
                { x: coordinates[1].x, y: coordinates[0].y },
                coordinates[1],
                { x: coordinates[0].x, y: coordinates[1].y },
              ],
            },
            styles: {
              style: 'stroke_fill',
              color: 'rgba(41, 98, 255, 0.18)',
              borderColor: '#2962ff',
              borderSize: 1.5,
            },
          },
        ]
      }
      return []
    },
  })

  // 2. Circle (Vòng tròn)
  registerOverlay({
    name: 'circle',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 1) {
        const radius = Math.sqrt(
          Math.pow(coordinates[0].x - coordinates[1].x, 2) +
          Math.pow(coordinates[0].y - coordinates[1].y, 2)
        )
        return [
          {
            type: 'circle',
            attrs: {
              ...coordinates[0],
              r: radius,
            },
            styles: {
              style: 'stroke_fill',
              color: 'rgba(235, 168, 52, 0.15)',
              borderColor: '#e3b341',
              borderSize: 1.5,
            },
          },
        ]
      }
      return []
    },
  })

  // 3. Triangle (Mô hình tam giác - hiển thị đường kéo ngay từ điểm 1 -> 2)
  registerOverlay({
    name: 'triangle',
    totalStep: 4,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length === 2) {
        return [
          {
            type: 'line',
            attrs: { coordinates: [coordinates[0], coordinates[1]] },
            styles: { color: '#a371f7', size: 1.8 },
          },
          makeAnchorHandle(coordinates[0], '#a371f7'),
          makeAnchorHandle(coordinates[1], '#a371f7'),
        ]
      }
      if (coordinates.length > 2) {
        return [
          {
            type: 'polygon',
            attrs: {
              coordinates: [coordinates[0], coordinates[1], coordinates[2]],
            },
            styles: {
              style: 'stroke_fill',
              color: 'rgba(163, 113, 247, 0.18)',
              borderColor: '#a371f7',
              borderSize: 1.5,
            },
          },
        ]
      }
      return []
    },
  })

  // 4. Arrow (Mũi tên chỉ hướng)
  registerOverlay({
    name: 'arrow',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 1) {
        const start = coordinates[0]
        const end = coordinates[1]
        const angle = Math.atan2(end.y - start.y, end.x - start.x)
        const arrowLength = 12
        const arrowAngle = Math.PI / 6

        const arrowPoint1 = {
          x: end.x - arrowLength * Math.cos(angle - arrowAngle),
          y: end.y - arrowLength * Math.sin(angle - arrowAngle),
        }
        const arrowPoint2 = {
          x: end.x - arrowLength * Math.cos(angle + arrowAngle),
          y: end.y - arrowLength * Math.sin(angle + arrowAngle),
        }

        return [
          {
            type: 'line',
            attrs: { coordinates: [start, end] },
            styles: { color: '#089981', size: 2 },
          },
          {
            type: 'polygon',
            attrs: { coordinates: [end, arrowPoint1, arrowPoint2] },
            styles: { style: 'fill', color: '#089981' },
          },
        ]
      }
      return []
    },
  })

  // 5. Price Range / Measure Ruler (Thước đo khoảng giá & % & số nến)
  registerOverlay({
    name: 'priceRange',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, overlay }) => {
      if (coordinates.length > 1) {
        const p1 = overlay.points?.[0]
        const p2 = overlay.points?.[1]
        let diffPct = 0
        let diffVal = 0
        let barsCount = 0
        if (p1 && p2 && p1.value) {
          diffVal = p2.value - p1.value
          diffPct = (diffVal / p1.value) * 100
          if (p1.dataIndex != null && p2.dataIndex != null) {
            barsCount = Math.abs(p2.dataIndex - p1.dataIndex)
          }
        }
        const isUp = diffVal >= 0
        const color = isUp ? '#089981' : '#f23645'
        const sign = isUp ? '+' : ''
        const textVal = `${sign}${formatNum(diffVal)} (${sign}${diffPct.toFixed(2)}%)`
        const textBars = barsCount > 0 ? `${barsCount} nến` : ''
        const fullText = textBars ? `${textVal} • ${textBars}` : textVal

        const midY = (coordinates[0].y + coordinates[1].y) / 2
        const midX = (coordinates[0].x + coordinates[1].x) / 2

        return [
          {
            type: 'polygon',
            attrs: {
              coordinates: [
                coordinates[0],
                { x: coordinates[1].x, y: coordinates[0].y },
                coordinates[1],
                { x: coordinates[0].x, y: coordinates[1].y },
              ],
            },
            styles: {
              style: 'stroke_fill',
              color: isUp ? 'rgba(8, 153, 129, 0.16)' : 'rgba(242, 54, 69, 0.16)',
              borderColor: color,
              borderSize: 1.5,
              borderStyle: 'dashed',
            },
          },
          {
            type: 'line',
            attrs: { coordinates: [coordinates[0], coordinates[1]] },
            styles: {
              color,
              size: 1.5,
              style: 'dashed',
              dashedValue: [3, 3],
            },
          },
          {
            type: 'text',
            attrs: {
              x: midX,
              y: midY,
              text: fullText,
              align: 'center',
              baseline: 'middle',
            },
            styles: {
              color: '#ffffff',
              backgroundColor: color,
              paddingLeft: 8,
              paddingRight: 8,
              paddingTop: 4,
              paddingBottom: 4,
              borderRadius: 4,
              size: 11,
              weight: 'bold',
            },
          },
        ]
      }
      return []
    },
  })

  // 6. Long Position (Vị thế Mua: Mục tiêu Lời / Cắt Lỗ / Tỷ lệ R:R)
  registerOverlay({
    name: 'longPosition',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, overlay }) => {
      if (coordinates.length > 1) {
        const c1 = coordinates[0]
        const c2 = coordinates[1]
        const p1 = overlay.points?.[0]
        const p2 = overlay.points?.[1]

        const entryVal = p1?.value || 0
        const targetVal = p2?.value || 0
        const diffVal = targetVal - entryVal
        const profit = Math.abs(diffVal)
        const profitPct = entryVal ? (profit / entryVal) * 100 : 0
        const risk = profit / 2 // Default R:R = 2.0
        const riskPct = entryVal ? (risk / entryVal) * 100 : 0
        const rr = '2.00'

        const leftX = Math.min(c1.x, c2.x)
        const rightX = Math.max(c1.x, c2.x)
        const width = Math.max(rightX - leftX, 120)
        const entryY = c1.y
        const targetY = c2.y
        const heightTarget = Math.abs(targetY - entryY)
        const topY = Math.min(entryY, targetY)
        const bottomY = entryY + (heightTarget > 0 ? heightTarget / 2 : 40)

        return [
          // Target Green Box (Chốt Lời)
          {
            type: 'polygon',
            attrs: {
              coordinates: [
                { x: leftX, y: topY },
                { x: leftX + width, y: topY },
                { x: leftX + width, y: entryY },
                { x: leftX, y: entryY },
              ],
            },
            styles: {
              style: 'stroke_fill',
              color: 'rgba(8, 153, 129, 0.22)',
              borderColor: '#089981',
              borderSize: 1.5,
            },
          },
          // Risk Red Box (Cắt Lỗ)
          {
            type: 'polygon',
            attrs: {
              coordinates: [
                { x: leftX, y: entryY },
                { x: leftX + width, y: entryY },
                { x: leftX + width, y: bottomY },
                { x: leftX, y: bottomY },
              ],
            },
            styles: {
              style: 'stroke_fill',
              color: 'rgba(242, 54, 69, 0.22)',
              borderColor: '#f23645',
              borderSize: 1.5,
            },
          },
          // Entry Line
          {
            type: 'line',
            attrs: {
              coordinates: [
                { x: leftX, y: entryY },
                { x: leftX + width, y: entryY },
              ],
            },
            styles: {
              color: '#ffffff',
              size: 2,
              style: 'dashed',
              dashedValue: [4, 4],
            },
          },
          // Text Target
          {
            type: 'text',
            attrs: {
              x: leftX + width / 2,
              y: topY + 12,
              text: `MỤC TIÊU: +${formatNum(profit)} (+${profitPct.toFixed(2)}%) | R:R: ${rr}`,
              align: 'center',
              baseline: 'middle',
            },
            styles: {
              color: '#ffffff',
              backgroundColor: '#089981',
              paddingLeft: 6,
              paddingRight: 6,
              paddingTop: 3,
              paddingBottom: 3,
              borderRadius: 3,
              size: 11,
              weight: 'bold',
            },
          },
          // Text Stop Loss
          {
            type: 'text',
            attrs: {
              x: leftX + width / 2,
              y: bottomY - 12,
              text: `CẮT LỖ: -${formatNum(risk)} (-${riskPct.toFixed(2)}%)`,
              align: 'center',
              baseline: 'middle',
            },
            styles: {
              color: '#ffffff',
              backgroundColor: '#f23645',
              paddingLeft: 6,
              paddingRight: 6,
              paddingTop: 3,
              paddingBottom: 3,
              borderRadius: 3,
              size: 11,
              weight: 'bold',
            },
          },
          // Text Entry
          {
            type: 'text',
            attrs: {
              x: leftX + 4,
              y: entryY - 10,
              text: `VÀO LỆNH: ${formatNum(entryVal)}`,
              align: 'left',
              baseline: 'middle',
            },
            styles: {
              color: '#ffffff',
              backgroundColor: '#1e222d',
              paddingLeft: 4,
              paddingRight: 4,
              paddingTop: 2,
              paddingBottom: 2,
              borderRadius: 2,
              size: 10,
              weight: '600',
            },
          },
        ]
      }
      return []
    },
  })

  // 7. Short Position (Vị thế Bán: Mục tiêu Lời / Cắt Lỗ / Tỷ lệ R:R)
  registerOverlay({
    name: 'shortPosition',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, overlay }) => {
      if (coordinates.length > 1) {
        const c1 = coordinates[0]
        const c2 = coordinates[1]
        const p1 = overlay.points?.[0]
        const p2 = overlay.points?.[1]

        const entryVal = p1?.value || 0
        const targetVal = p2?.value || 0
        const diffVal = entryVal - targetVal
        const profit = Math.abs(diffVal)
        const profitPct = entryVal ? (profit / entryVal) * 100 : 0
        const risk = profit / 2
        const riskPct = entryVal ? (risk / entryVal) * 100 : 0
        const rr = '2.00'

        const leftX = Math.min(c1.x, c2.x)
        const rightX = Math.max(c1.x, c2.x)
        const width = Math.max(rightX - leftX, 120)
        const entryY = c1.y
        const targetY = c2.y
        const heightTarget = Math.abs(targetY - entryY)
        const bottomY = Math.max(entryY, targetY)
        const topY = entryY - (heightTarget > 0 ? heightTarget / 2 : 40)

        return [
          // Risk Red Box on Top (Cắt Lỗ khi giá tăng vượt ngưỡng)
          {
            type: 'polygon',
            attrs: {
              coordinates: [
                { x: leftX, y: topY },
                { x: leftX + width, y: topY },
                { x: leftX + width, y: entryY },
                { x: leftX, y: entryY },
              ],
            },
            styles: {
              style: 'stroke_fill',
              color: 'rgba(242, 54, 69, 0.22)',
              borderColor: '#f23645',
              borderSize: 1.5,
            },
          },
          // Target Green Box at Bottom (Chốt Lời khi giá giảm)
          {
            type: 'polygon',
            attrs: {
              coordinates: [
                { x: leftX, y: entryY },
                { x: leftX + width, y: entryY },
                { x: leftX + width, y: bottomY },
                { x: leftX, y: bottomY },
              ],
            },
            styles: {
              style: 'stroke_fill',
              color: 'rgba(8, 153, 129, 0.22)',
              borderColor: '#089981',
              borderSize: 1.5,
            },
          },
          // Entry Line
          {
            type: 'line',
            attrs: {
              coordinates: [
                { x: leftX, y: entryY },
                { x: leftX + width, y: entryY },
              ],
            },
            styles: {
              color: '#ffffff',
              size: 2,
              style: 'dashed',
              dashedValue: [4, 4],
            },
          },
          // Text Stop Loss
          {
            type: 'text',
            attrs: {
              x: leftX + width / 2,
              y: topY + 12,
              text: `CẮT LỖ: -${formatNum(risk)} (-${riskPct.toFixed(2)}%)`,
              align: 'center',
              baseline: 'middle',
            },
            styles: {
              color: '#ffffff',
              backgroundColor: '#f23645',
              paddingLeft: 6,
              paddingRight: 6,
              paddingTop: 3,
              paddingBottom: 3,
              borderRadius: 3,
              size: 11,
              weight: 'bold',
            },
          },
          // Text Target
          {
            type: 'text',
            attrs: {
              x: leftX + width / 2,
              y: bottomY - 12,
              text: `MỤC TIÊU: +${formatNum(profit)} (+${profitPct.toFixed(2)}%) | R:R: ${rr}`,
              align: 'center',
              baseline: 'middle',
            },
            styles: {
              color: '#ffffff',
              backgroundColor: '#089981',
              paddingLeft: 6,
              paddingRight: 6,
              paddingTop: 3,
              paddingBottom: 3,
              borderRadius: 3,
              size: 11,
              weight: 'bold',
            },
          },
          // Text Entry
          {
            type: 'text',
            attrs: {
              x: leftX + 4,
              y: entryY - 10,
              text: `BÁN KHỐNG: ${formatNum(entryVal)}`,
              align: 'left',
              baseline: 'middle',
            },
            styles: {
              color: '#ffffff',
              backgroundColor: '#1e222d',
              paddingLeft: 4,
              paddingRight: 4,
              paddingTop: 2,
              paddingBottom: 2,
              borderRadius: 2,
              size: 10,
              weight: '600',
            },
          },
        ]
      }
      return []
    },
  })

  // 8. Horizontal Straight Line (Đường nằm ngang)
  registerOverlay({
    name: 'horizontalStraightLine',
    totalStep: 2,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, bounding }) => {
      if (coordinates.length > 0) {
        const y = coordinates[0].y
        return [
          {
            type: 'line',
            attrs: {
              coordinates: [
                { x: 0, y },
                { x: bounding.width, y },
              ],
            },
            styles: {
              color: '#2962ff',
              size: 1.5,
              style: 'solid',
            },
          },
        ]
      }
      return []
    },
  })

  // 9. Horizontal Ray Line (Tia nằm ngang)
  registerOverlay({
    name: 'horizontalRayLine',
    totalStep: 2,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, bounding }) => {
      if (coordinates.length > 0) {
        const { x, y } = coordinates[0]
        return [
          {
            type: 'line',
            attrs: {
              coordinates: [
                { x, y },
                { x: bounding.width, y },
              ],
            },
            styles: {
              color: '#f59e0b',
              size: 1.5,
              style: 'dashed',
              dashedValue: [4, 4],
            },
          },
        ]
      }
      return []
    },
  })

  // 10. Vertical Straight Line (Đường thẳng đứng)
  registerOverlay({
    name: 'verticalStraightLine',
    totalStep: 2,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, bounding }) => {
      if (coordinates.length > 0) {
        const { x } = coordinates[0]
        return [
          {
            type: 'line',
            attrs: {
              coordinates: [
                { x, y: 0 },
                { x, y: bounding.height },
              ],
            },
            styles: {
              color: '#a855f7',
              size: 1.5,
              style: 'dashed',
              dashedValue: [4, 4],
            },
          },
        ]
      }
      return []
    },
  })

  // 11. Price Line (Đường mức giá)
  registerOverlay({
    name: 'priceLine',
    totalStep: 2,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, bounding, overlay }) => {
      if (coordinates.length > 0) {
        const { y } = coordinates[0]
        const val = overlay.points?.[0]?.value
        const label = val != null ? formatNum(val) : ''
        return [
          {
            type: 'line',
            attrs: {
              coordinates: [
                { x: 0, y },
                { x: bounding.width, y },
              ],
            },
            styles: {
              color: '#e3b341',
              size: 1.5,
              style: 'solid',
            },
          },
          {
            type: 'text',
            attrs: {
              x: bounding.width - 60,
              y: y - 10,
              text: label,
              align: 'left',
              baseline: 'middle',
            },
            styles: {
              color: '#131722',
              backgroundColor: '#e3b341',
              paddingLeft: 4,
              paddingRight: 4,
              paddingTop: 2,
              paddingBottom: 2,
              borderRadius: 2,
              size: 11,
              weight: 'bold',
            },
          },
        ]
      }
      return []
    },
  })

  // 12. Fibonacci Retracement (Chuẩn 100% TradingView: có đường kéo chéo P1->P2, chiều 1->0 & dải màu trực quan)
  registerOverlay({
    name: 'fibonacciLine',
    totalStep: 3,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates, overlay }) => {
      if (coordinates.length > 1) {
        const c1 = coordinates[0]
        const c2 = coordinates[1]
        const p1 = overlay.points?.[0]
        const p2 = overlay.points?.[1]

        // TradingView convention: P2 = 0 (extreme), P1 = 1 (origin) so retracement from P2 goes 0 -> 0.236 -> 0.382 -> 0.5 -> 0.618 -> 0.786 -> 1
        const endY = c2.y
        const diffY = c1.y - c2.y
        const endVal = p2?.value ?? 0
        const diffVal = (p1?.value ?? 0) - endVal

        const fibLevels = [
          { ratio: 0, color: '#787b86', fill: '#787b8618' },
          { ratio: 0.236, color: '#f23645', fill: '#f2364516' },
          { ratio: 0.382, color: '#f59e0b', fill: '#f59e0b16' },
          { ratio: 0.5, color: '#089981', fill: '#08998118' },
          { ratio: 0.618, color: '#2962ff', fill: '#2962ff1c' },
          { ratio: 0.786, color: '#38bdf8', fill: '#38bdf816' },
          { ratio: 1, color: '#787b86', fill: '#787b8616' },
        ]

        const leftX = Math.min(c1.x, c2.x)
        const rightX = Math.max(Math.max(c1.x, c2.x), leftX + 120)

        const figures = []

        // Translucent colored zone bands between consecutive Fib levels (TradingView style)
        for (let i = 0; i < fibLevels.length - 1; i++) {
          const yTop = endY + diffY * fibLevels[i].ratio
          const yBottom = endY + diffY * fibLevels[i + 1].ratio
          figures.push({
            type: 'polygon',
            attrs: {
              coordinates: [
                { x: leftX, y: yTop },
                { x: rightX, y: yTop },
                { x: rightX, y: yBottom },
                { x: leftX, y: yBottom },
              ],
            },
            styles: {
              style: 'fill',
              color: fibLevels[i + 1].fill,
            },
          })
        }

        // Horizontal Fib level lines & TradingView left-aligned labels
        fibLevels.forEach((fib) => {
          const y = endY + diffY * fib.ratio
          const val = endVal + diffVal * fib.ratio
          const isKey = fib.ratio === 0 || fib.ratio === 0.5 || fib.ratio === 0.618 || fib.ratio === 1
          figures.push({
            type: 'line',
            attrs: {
              coordinates: [
                { x: leftX, y },
                { x: rightX, y },
              ],
            },
            styles: {
              color: fib.color,
              size: isKey ? 1.5 : 1.15,
              style: 'solid',
            },
          })
          figures.push({
            type: 'text',
            attrs: {
              x: leftX + 6,
              y: y - 9,
              text: `${fib.ratio} (${formatNum(val)})`,
              align: 'left',
              baseline: 'middle',
            },
            styles: {
              color: fib.color,
              backgroundColor: 'transparent',
              size: 11,
              weight: fib.ratio === 0.618 || fib.ratio === 0.5 ? 'bold' : '600',
            },
          })
        })

        // TradingView diagonal anchor trendline connecting Point 1 -> Point 2 with crisp circular handles
        figures.push(...makeAnchorDragLine(c1, c2, '#b2b5be', '#2962ff'))

        return figures
      }
      return []
    },
  })

  // 13. Parallel Channel (Kênh giá song song - hiển thị đường xu hướng kéo ngay từ bước 1 -> 2)
  registerOverlay({
    name: 'priceChannelLine',
    totalStep: 4,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length === 2) {
        const [p1, p2] = coordinates
        return [
          {
            type: 'line',
            attrs: { coordinates: [p1, p2] },
            styles: { color: '#2962ff', size: 2 },
          },
          makeAnchorHandle(p1, '#2962ff'),
          makeAnchorHandle(p2, '#2962ff'),
        ]
      }
      if (coordinates.length > 2) {
        const [p1, p2, p3] = coordinates
        const dx = p2.x - p1.x
        const dy = p2.y - p1.y
        const p4 = { x: p3.x - dx, y: p3.y - dy }

        const mid1 = { x: (p1.x + p4.x) / 2, y: (p1.y + p4.y) / 2 }
        const mid2 = { x: (p2.x + p3.x) / 2, y: (p2.y + p3.y) / 2 }

        return [
          {
            type: 'polygon',
            attrs: { coordinates: [p1, p2, p3, p4] },
            styles: {
              style: 'stroke_fill',
              color: 'rgba(41, 98, 255, 0.14)',
              borderColor: '#2962ff',
              borderSize: 1.5,
            },
          },
          {
            type: 'line',
            attrs: { coordinates: [mid1, mid2] },
            styles: {
              color: '#2962ff',
              size: 1.2,
              style: 'dashed',
              dashedValue: [4, 4],
            },
          },
          makeAnchorHandle(p1, '#2962ff'),
          makeAnchorHandle(p2, '#2962ff'),
          makeAnchorHandle(p3, '#2962ff'),
        ]
      }
      return []
    },
  })

  // 14. Simple Text Annotation (Ghi chú chữ - hỗ trợ custom text từ extendData)
  registerOverlay({
    name: 'simpleAnnotation',
    totalStep: 2,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, overlay }) => {
      if (coordinates.length > 0) {
        const { x, y } = coordinates[0]
        const customText =
          typeof overlay?.extendData === 'string' && overlay.extendData.trim()
            ? overlay.extendData
            : overlay?.extendData?.text || 'Ghi chú kỹ thuật (Bấm đúp để sửa)'
        const bg = overlay?.styles?.text?.backgroundColor || 'rgba(30, 34, 45, 0.9)'
        const fg = overlay?.styles?.text?.color || '#f0f3fa'
        const sz = overlay?.styles?.text?.size || 11
        return [
          {
            type: 'text',
            attrs: {
              x,
              y: y - 10,
              text: customText,
              align: 'left',
              baseline: 'middle',
            },
            styles: {
              color: fg,
              backgroundColor: bg,
              paddingLeft: 6,
              paddingRight: 6,
              paddingTop: 3,
              paddingBottom: 3,
              borderRadius: 4,
              size: sz,
              weight: 'bold',
            },
          },
        ]
      }
      return []
    },
  })

  // 15. Trend-Based Fibonacci Extension (Fibonacci Mở rộng 3 điểm - hiện ngay đường kéo P1->P2 từ bước đầu!)
  registerOverlay({
    name: 'fibExtension',
    totalStep: 4,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates, bounding, overlay }) => {
      if (coordinates.length === 2) {
        const [c1, c2] = coordinates
        const p1 = overlay.points?.[0]
        const p2 = overlay.points?.[1]
        const diffVal = (p2?.value ?? 0) - (p1?.value ?? 0)
        const pct = p1?.value ? (diffVal / p1.value) * 100 : 0
        const sign = diffVal >= 0 ? '+' : ''
        return [
          ...makeAnchorDragLine(c1, c2, '#a855f7', '#a855f7'),
          {
            type: 'text',
            attrs: {
              x: (c1.x + c2.x) / 2,
              y: (c1.y + c2.y) / 2 - 12,
              text: `Sóng 1: ${sign}${pct.toFixed(1)}% · Chọn điểm 3`,
              align: 'center',
              baseline: 'middle',
            },
            styles: {
              color: '#ffffff',
              backgroundColor: 'rgba(168, 85, 247, 0.88)',
              paddingLeft: 6,
              paddingRight: 6,
              paddingTop: 2,
              paddingBottom: 2,
              borderRadius: 4,
              size: 10.5,
              weight: 'bold',
            },
          },
        ]
      }
      if (coordinates.length > 2) {
        const [c1, c2, c3] = coordinates
        const p1 = overlay.points?.[0]
        const p2 = overlay.points?.[1]
        const p3 = overlay.points?.[2]

        const wave1Y = c2.y - c1.y
        const wave1Val = (p2?.value || 0) - (p1?.value || 0)
        const startY = c3.y
        const startVal = p3?.value || 0

        const fibExtLevels = [
          { ratio: 0.0, color: '#787b86' },
          { ratio: 0.382, color: '#f23645' },
          { ratio: 0.5, color: '#e3b341' },
          { ratio: 0.618, color: '#089981' },
          { ratio: 0.786, color: '#2962ff' },
          { ratio: 1.0, color: '#2962ff' },
          { ratio: 1.272, color: '#a855f7' },
          { ratio: 1.618, color: '#a855f7' },
          { ratio: 2.0, color: '#f97316' },
          { ratio: 2.618, color: '#f23645' },
        ]

        const rightX = Math.max(c3.x + 200, Math.min(bounding.width - 20, Math.max(c1.x, c2.x, c3.x) + 260))

        const figures = []

        // Translucent background bands
        for (let i = 0; i < fibExtLevels.length - 1; i++) {
          const y1 = startY + wave1Y * fibExtLevels[i].ratio
          const y2 = startY + wave1Y * fibExtLevels[i + 1].ratio
          figures.push({
            type: 'polygon',
            attrs: {
              coordinates: [
                { x: c3.x, y: y1 },
                { x: rightX, y: y1 },
                { x: rightX, y: y2 },
                { x: c3.x, y: y2 },
              ],
            },
            styles: {
              style: 'fill',
              color: `${fibExtLevels[i + 1].color}14`,
            },
          })
        }

        // Fib Extension levels lines and text
        fibExtLevels.forEach((fib) => {
          const y = startY + wave1Y * fib.ratio
          const val = startVal + wave1Val * fib.ratio
          figures.push({
            type: 'line',
            attrs: { coordinates: [{ x: c3.x, y }, { x: rightX, y }] },
            styles: {
              color: fib.color,
              size: fib.ratio === 1.0 || fib.ratio === 1.618 ? 1.7 : 1.15,
              style: 'solid',
            },
          })
          figures.push({
            type: 'text',
            attrs: {
              x: c3.x + 6,
              y: y - 9,
              text: `${fib.ratio} (${formatNum(val)})`,
              align: 'left',
              baseline: 'middle',
            },
            styles: {
              color: fib.color,
              backgroundColor: 'transparent',
              size: 11,
              weight: fib.ratio === 1.618 || fib.ratio === 1.0 ? 'bold' : '600',
            },
          })
        })

        // Wave 1 & Retracement dashed guide lines + anchor handles on top
        figures.push({
          type: 'line',
          attrs: { coordinates: [c1, c2] },
          styles: { color: '#a855f7', size: 1.6, style: 'dashed', dashedValue: [5, 4] },
        })
        figures.push({
          type: 'line',
          attrs: { coordinates: [c2, c3] },
          styles: { color: '#e3b341', size: 1.6, style: 'dashed', dashedValue: [5, 4] },
        })
        figures.push(makeAnchorHandle(c1, '#a855f7'), makeAnchorHandle(c2, '#a855f7'), makeAnchorHandle(c3, '#e3b341'))

        return figures
      }
      return []
    },
  })

  // 16. Fibonacci Channel (Kênh Fibonacci - 3 điểm, hiển thị đường kéo ngay từ điểm 1 -> 2)
  registerOverlay({
    name: 'fibChannel',
    totalStep: 4,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length === 2) {
        const [p1, p2] = coordinates
        return [
          {
            type: 'line',
            attrs: { coordinates: [p1, p2] },
            styles: { color: '#089981', size: 2 },
          },
          makeAnchorHandle(p1, '#089981'),
          makeAnchorHandle(p2, '#089981'),
        ]
      }
      if (coordinates.length > 2) {
        const [p1, p2, p3] = coordinates
        const dx = p2.x - p1.x
        const dy = p2.y - p1.y
        const offsetX = p3.x - p1.x
        const offsetY = p3.y - p1.y

        const ratios = [0, 0.382, 0.5, 0.618, 1.0, 1.618, 2.0]
        const colors = ['#787b86', '#f23645', '#e3b341', '#089981', '#2962ff', '#a855f7', '#f97316']

        const figures = []
        for (let i = 0; i < ratios.length - 1; i++) {
          const r1 = ratios[i]
          const r2 = ratios[i + 1]
          const s1 = { x: p1.x + offsetX * r1, y: p1.y + offsetY * r1 }
          const e1 = { x: s1.x + dx, y: s1.y + dy }
          const s2 = { x: p1.x + offsetX * r2, y: p1.y + offsetY * r2 }
          const e2 = { x: s2.x + dx, y: s2.y + dy }
          figures.push({
            type: 'polygon',
            attrs: { coordinates: [s1, e1, e2, s2] },
            styles: { style: 'fill', color: `${colors[i + 1]}14` },
          })
        }
        for (let i = 0; i < ratios.length; i++) {
          const r = ratios[i]
          const c = colors[i]
          const start = { x: p1.x + offsetX * r, y: p1.y + offsetY * r }
          const end = { x: start.x + dx, y: start.y + dy }

          figures.push({
            type: 'line',
            attrs: { coordinates: [start, end] },
            styles: { color: c, size: r === 1.0 || r === 0 ? 1.6 : 1.2, style: 'solid' },
          })
          figures.push({
            type: 'text',
            attrs: { x: start.x + 6, y: start.y - 9, text: `${r}`, align: 'left', baseline: 'middle' },
            styles: { color: c, backgroundColor: 'transparent', size: 10.5, weight: r === 0.618 || r === 1.0 ? 'bold' : '600' },
          })
        }
        figures.push(...makeAnchorDragLine(p1, p3, '#9598a1', '#089981'))
        figures.push(makeAnchorHandle(p2, '#089981'))
        return figures
      }
      return []
    },
  })

  // 17. Fibonacci Time Zone (Vùng thời gian Fibonacci - 2 điểm + đường kéo neo P1->P2)
  registerOverlay({
    name: 'fibTimeZone',
    totalStep: 3,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    createPointFigures: ({ coordinates, bounding }) => {
      if (coordinates.length > 1) {
        const [p1, p2] = coordinates
        const stepX = Math.max(Math.abs(p2.x - p1.x), 10)
        const dir = p2.x >= p1.x ? 1 : -1
        const startX = p1.x
        const fibNumbers = [0, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89]
        const colors = ['#787b86', '#ef4444', '#f97316', '#eab308', '#22c55e', '#06b6d4', '#3b82f6', '#8b5cf6', '#d946ef', '#ec4899', '#64748b']

        const figures = []
        fibNumbers.forEach((f, idx) => {
          const x = startX + dir * f * stepX
          if (x >= -20 && x <= bounding.width + 50) {
            const col = colors[idx % colors.length]
            figures.push({
              type: 'line',
              attrs: {
                coordinates: [
                  { x, y: 0 },
                  { x, y: bounding.height },
                ],
              },
              styles: { color: col, size: 1.2, style: f === 0 || f === 1 ? 'solid' : 'dashed', dashedValue: [3, 3] },
            })
            figures.push({
              type: 'text',
              attrs: { x: x + 4, y: 20, text: `${f}`, align: 'left', baseline: 'middle' },
              styles: { color: col, size: 10, weight: 'bold', backgroundColor: 'rgba(19, 23, 34, 0.85)', paddingLeft: 4, paddingRight: 4, paddingTop: 2, paddingBottom: 2, borderRadius: 3 },
            })
          }
        })
        figures.push(...makeAnchorDragLine(p1, p2, '#f59e0b', '#f59e0b'))
        return figures
      }
      return []
    },
  })

  // 18. Fibonacci Speed Resistance Fan (Quạt Fibonacci - 2 điểm + đường kéo chéo chuẩn TV)
  registerOverlay({
    name: 'fibFan',
    totalStep: 3,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates, bounding }) => {
      if (coordinates.length > 1) {
        const [p1, p2] = coordinates
        const dy = p2.y - p1.y
        const ratios = [0.236, 0.382, 0.5, 0.618, 0.786, 1.0]
        const colors = ['#787b86', '#f23645', '#e3b341', '#089981', '#2962ff', '#a855f7']

        const figures = []
        ratios.forEach((r, idx) => {
          const targetY = p1.y + dy * r
          const targetX = p2.x
          const dxSafe = targetX - p1.x
          const extendX = dxSafe >= 0 ? Math.max(bounding.width, targetX + 200) : Math.min(0, targetX - 200)
          const slope = dxSafe !== 0 ? (targetY - p1.y) / dxSafe : 0
          const extendY = p1.y + slope * (extendX - p1.x)
          const col = colors[idx]

          figures.push({
            type: 'line',
            attrs: { coordinates: [p1, { x: extendX, y: extendY }] },
            styles: { color: col, size: r === 0.618 || r === 0.5 ? 1.6 : 1.15 },
          })
          figures.push({
            type: 'text',
            attrs: { x: targetX + 5, y: targetY - 6, text: `${r}`, align: 'left', baseline: 'middle' },
            styles: { color: col, backgroundColor: 'transparent', size: 10.5, weight: r === 0.618 ? 'bold' : '600' },
          })
        })
        figures.push(...makeAnchorDragLine(p1, p2, '#b2b5be', '#ec4899'))
        return figures
      }
      return []
    },
  })

  // 19. Fibonacci Circles (Vòng tròn Fibonacci - 2 điểm + đường kéo bán kính P1->P2)
  registerOverlay({
    name: 'fibCircles',
    totalStep: 3,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 1) {
        const [p1, p2] = coordinates
        const baseR = Math.sqrt(Math.pow(p2.x - p1.x, 2) + Math.pow(p2.y - p1.y, 2))
        const ratios = [0.382, 0.5, 0.618, 0.786, 1.0, 1.618]
        const colors = ['#f23645', '#e3b341', '#089981', '#2962ff', '#a855f7', '#f97316']

        const figures = []
        ratios.forEach((r, idx) => {
          const radius = baseR * r
          const col = colors[idx]
          figures.push({
            type: 'circle',
            attrs: { ...p1, r: radius },
            styles: { style: 'stroke', color: col, size: r === 0.618 || r === 1.0 ? 1.6 : 1.15 },
          })
          figures.push({
            type: 'text',
            attrs: { x: p1.x, y: p1.y - radius - 4, text: `${r}`, align: 'center', baseline: 'bottom' },
            styles: { color: col, backgroundColor: 'transparent', size: 10.5, weight: r === 0.618 ? 'bold' : '600' },
          })
        })
        figures.push(...makeAnchorDragLine(p1, p2, '#b2b5be', '#06b6d4'))
        return figures
      }
      return []
    },
  })

  // 20. Info Line (Đoạn xu hướng kèm thông tin giá, %, góc, số nến - 2 điểm)
  registerOverlay({
    name: 'infoLine',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, overlay }) => {
      if (coordinates.length > 1) {
        const [c1, c2] = coordinates
        const p1 = overlay.points?.[0]
        const p2 = overlay.points?.[1]

        const diffVal = (p2?.value || 0) - (p1?.value || 0)
        const pct = p1?.value ? (diffVal / p1.value) * 100 : 0
        const isUp = diffVal >= 0
        const col = isUp ? '#089981' : '#f23645'

        const angleRad = Math.atan2(-(c2.y - c1.y), c2.x - c1.x)
        const angleDeg = Math.round((angleRad * 180) / Math.PI)
        const bars = p1?.dataIndex != null && p2?.dataIndex != null ? Math.abs(p2.dataIndex - p1.dataIndex) : 0

        const midX = (c1.x + c2.x) / 2
        const midY = (c1.y + c2.y) / 2
        const sign = isUp ? '+' : ''
        const text = `${sign}${formatNum(diffVal)} (${sign}${pct.toFixed(2)}%) | ${bars} nến | ${angleDeg}°`

        return [
          {
            type: 'line',
            attrs: { coordinates: [c1, c2] },
            styles: { color: col, size: 2 },
          },
          {
            type: 'text',
            attrs: { x: midX, y: midY - 14, text, align: 'center', baseline: 'middle' },
            styles: {
              color: '#ffffff',
              backgroundColor: col,
              paddingLeft: 6,
              paddingRight: 6,
              paddingTop: 3,
              paddingBottom: 3,
              borderRadius: 3,
              size: 11,
              weight: 'bold',
            },
          },
        ]
      }
      return []
    },
  })

  // 21. Trend Angle (Góc xu hướng - 2 điểm)
  registerOverlay({
    name: 'trendAngle',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 1) {
        const [c1, c2] = coordinates
        const angleRad = Math.atan2(-(c2.y - c1.y), c2.x - c1.x)
        const angleDeg = Math.round((angleRad * 180) / Math.PI)
        const col = angleDeg >= 0 ? '#089981' : '#f23645'

        const horizEnd = { x: c1.x + Math.abs(c2.x - c1.x), y: c1.y }
        return [
          {
            type: 'line',
            attrs: { coordinates: [c1, horizEnd] },
            styles: { color: '#787b86', size: 1.2, style: 'dashed', dashedValue: [3, 3] },
          },
          {
            type: 'line',
            attrs: { coordinates: [c1, c2] },
            styles: { color: col, size: 2 },
          },
          {
            type: 'text',
            attrs: { x: c1.x + 30, y: c1.y - 12, text: `${angleDeg}°`, align: 'left', baseline: 'middle' },
            styles: {
              color: '#ffffff',
              backgroundColor: col,
              paddingLeft: 5,
              paddingRight: 5,
              paddingTop: 2,
              paddingBottom: 2,
              borderRadius: 3,
              size: 11,
              weight: 'bold',
            },
          },
        ]
      }
      return []
    },
  })

  // 22. Cross Line (Đường chữ thập - 1 điểm)
  registerOverlay({
    name: 'crossLine',
    totalStep: 2,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, bounding }) => {
      if (coordinates.length > 0) {
        const { x, y } = coordinates[0]
        return [
          {
            type: 'line',
            attrs: { coordinates: [{ x: 0, y }, { x: bounding.width, y }] },
            styles: { color: '#58a6ff', size: 1.5, style: 'dashed', dashedValue: [4, 4] },
          },
          {
            type: 'line',
            attrs: { coordinates: [{ x, y: 0 }, { x, y: bounding.height }] },
            styles: { color: '#58a6ff', size: 1.5, style: 'dashed', dashedValue: [4, 4] },
          },
        ]
      }
      return []
    },
  })

  // 23. Ellipse (Hình elip - 2 điểm)
  registerOverlay({
    name: 'ellipse',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 1) {
        const [c1, c2] = coordinates
        const rx = Math.abs(c2.x - c1.x)
        const ry = Math.abs(c2.y - c1.y)
        const points = []
        const steps = 36
        for (let i = 0; i < steps; i++) {
          const theta = (i / steps) * 2 * Math.PI
          points.push({
            x: c1.x + rx * Math.cos(theta),
            y: c1.y + ry * Math.sin(theta),
          })
        }
        return [
          {
            type: 'polygon',
            attrs: { coordinates: points },
            styles: {
              style: 'stroke_fill',
              color: 'rgba(235, 168, 52, 0.16)',
              borderColor: '#e3b341',
              borderSize: 1.5,
            },
          },
        ]
      }
      return []
    },
  })

  // 24. Arc (Cung hình vòm - 3 điểm, hiện đường kéo dây cung ngay từ điểm 1 -> 2)
  registerOverlay({
    name: 'arc',
    totalStep: 4,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length === 2) {
        return [
          {
            type: 'line',
            attrs: { coordinates: [coordinates[0], coordinates[1]] },
            styles: { color: '#a855f7', size: 2, style: 'dashed', dashedValue: [5, 4] },
          },
          makeAnchorHandle(coordinates[0], '#a855f7'),
          makeAnchorHandle(coordinates[1], '#a855f7'),
        ]
      }
      if (coordinates.length > 2) {
        const [p1, p2, p3] = coordinates
        const curvePoints = []
        for (let t = 0; t <= 1; t += 0.05) {
          const x = (1 - t) * (1 - t) * p1.x + 2 * (1 - t) * t * p2.x + t * t * p3.x
          const y = (1 - t) * (1 - t) * p1.y + 2 * (1 - t) * t * p2.y + t * t * p3.y
          curvePoints.push({ x, y })
        }
        const figures = [
          {
            type: 'line',
            attrs: { coordinates: curvePoints },
            styles: { color: '#a855f7', size: 2 },
          },
          {
            type: 'line',
            attrs: { coordinates: [p1, p2, p3] },
            styles: { color: 'rgba(168, 85, 247, 0.45)', size: 1, style: 'dashed', dashedValue: [3, 3] },
          },
          makeAnchorHandle(p1, '#a855f7'),
          makeAnchorHandle(p2, '#a855f7'),
          makeAnchorHandle(p3, '#a855f7'),
        ]
        return figures
      }
      return []
    },
  })

  // 25. Callout (Bong bóng chú thích kèm đuôi chỉ - 2 điểm)
  registerOverlay({
    name: 'callout',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 1) {
        const [p1, p2] = coordinates
        const boxWidth = 140
        const boxHeight = 44
        const bx = p2.x
        const by = p2.y

        return [
          {
            type: 'line',
            attrs: { coordinates: [p1, { x: bx + boxWidth / 2, y: by + boxHeight / 2 }] },
            styles: { color: '#58a6ff', size: 1.5, style: 'dashed', dashedValue: [3, 3] },
          },
          {
            type: 'circle',
            attrs: { x: p1.x, y: p1.y, r: 4 },
            styles: { style: 'fill', color: '#58a6ff' },
          },
          {
            type: 'polygon',
            attrs: {
              coordinates: [
                { x: bx, y: by },
                { x: bx + boxWidth, y: by },
                { x: bx + boxWidth, y: by + boxHeight },
                { x: bx, y: by + boxHeight },
              ],
            },
            styles: {
              style: 'stroke_fill',
              color: 'rgba(30, 34, 45, 0.95)',
              borderColor: '#58a6ff',
              borderSize: 1.5,
            },
          },
          {
            type: 'text',
            attrs: {
              x: bx + boxWidth / 2,
              y: by + boxHeight / 2,
              text: 'Chú thích kỹ thuật',
              align: 'center',
              baseline: 'middle',
            },
            styles: { color: '#f0f3fa', size: 12, weight: '600' },
          },
        ]
      }
      return []
    },
  })

  // 26. Price Label (Nhãn mốc giá TradingView - 1 điểm)
  registerOverlay({
    name: 'priceLabel',
    totalStep: 2,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, overlay }) => {
      if (coordinates.length > 0) {
        const { x, y } = coordinates[0]
        const val = overlay.points?.[0]?.value
        const label = val != null ? formatNum(val) : ''
        return [
          {
            type: 'circle',
            attrs: { x, y, r: 4 },
            styles: { style: 'fill', color: '#2962ff' },
          },
          {
            type: 'polygon',
            attrs: {
              coordinates: [
                { x: x + 6, y: y - 10 },
                { x: x + 70, y: y - 10 },
                { x: x + 70, y: y + 10 },
                { x: x + 6, y: y + 10 },
                { x, y },
              ],
            },
            styles: {
              style: 'stroke_fill',
              color: '#2962ff',
              borderColor: '#ffffff',
              borderSize: 1,
            },
          },
          {
            type: 'text',
            attrs: { x: x + 38, y, text: label, align: 'center', baseline: 'middle' },
            styles: { color: '#ffffff', size: 11, weight: 'bold' },
          },
        ]
      }
      return []
    },
  })

  // 27. Arrow Marker Up (Mũi tên Mua - 1 điểm)
  registerOverlay({
    name: 'arrowMarkerUp',
    totalStep: 2,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 0) {
        const { x, y } = coordinates[0]
        return [
          {
            type: 'polygon',
            attrs: {
              coordinates: [
                { x, y: y - 16 },
                { x: x + 10, y: y - 4 },
                { x: x + 4, y: y - 4 },
                { x: x + 4, y: y + 10 },
                { x: x - 4, y: y + 10 },
                { x: x - 4, y: y - 4 },
                { x: x - 10, y: y - 4 },
              ],
            },
            styles: { style: 'fill', color: '#089981' },
          },
        ]
      }
      return []
    },
  })

  // 28. Arrow Marker Down (Mũi tên Bán - 1 điểm)
  registerOverlay({
    name: 'arrowMarkerDown',
    totalStep: 2,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 0) {
        const { x, y } = coordinates[0]
        return [
          {
            type: 'polygon',
            attrs: {
              coordinates: [
                { x, y: y + 16 },
                { x: x + 10, y: y + 4 },
                { x: x + 4, y: y + 4 },
                { x: x + 4, y: y - 10 },
                { x: x - 4, y: y - 10 },
                { x: x - 4, y: y + 4 },
                { x: x - 10, y: y + 4 },
              ],
            },
            styles: { style: 'fill', color: '#f23645' },
          },
        ]
      }
      return []
    },
  })

  // 29. Head and Shoulders (Mô hình Vai - Đầu - Vai - 7 điểm)
  registerOverlay({
    name: 'headAndShoulders',
    totalStep: 8,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length < 2) return []
      const labels = ['Vai Trái', 'Cổ 1', 'ĐẦU', 'Cổ 2', 'Vai Phải', 'NL1', 'NL2']
      if (coordinates.length <= 6) {
        return makeProgressivePolyline(coordinates, labels, '#a855f7', 9)
      }
      const [ls, v1, head, v2, rs, nl, nr] = coordinates
      return [
        {
          type: 'line',
          attrs: { coordinates: [ls, v1, head, v2, rs] },
          styles: { color: '#a855f7', size: 2 },
        },
        {
          type: 'line',
          attrs: { coordinates: [nl, nr] },
          styles: { color: '#f23645', size: 2, style: 'dashed', dashedValue: [4, 4] },
        },
        {
          type: 'text',
          attrs: { x: ls.x, y: ls.y - 12, text: 'Vai Trái (LS)', align: 'center', baseline: 'middle' },
          styles: { color: '#ffffff', backgroundColor: '#a855f7', paddingLeft: 4, paddingRight: 4, paddingTop: 2, paddingBottom: 2, borderRadius: 2, size: 10, weight: 'bold' },
        },
        {
          type: 'text',
          attrs: { x: head.x, y: head.y - 14, text: 'ĐẦU (Head)', align: 'center', baseline: 'middle' },
          styles: { color: '#ffffff', backgroundColor: '#f23645', paddingLeft: 5, paddingRight: 5, paddingTop: 2, paddingBottom: 2, borderRadius: 2, size: 11, weight: 'bold' },
        },
        {
          type: 'text',
          attrs: { x: rs.x, y: rs.y - 12, text: 'Vai Phải (RS)', align: 'center', baseline: 'middle' },
          styles: { color: '#ffffff', backgroundColor: '#a855f7', paddingLeft: 4, paddingRight: 4, paddingTop: 2, paddingBottom: 2, borderRadius: 2, size: 10, weight: 'bold' },
        },
        {
          type: 'text',
          attrs: { x: (nl.x + nr.x) / 2, y: (nl.y + nr.y) / 2 + 12, text: 'Đường Viền Cổ (Neckline)', align: 'center', baseline: 'middle' },
          styles: { color: '#f23645', backgroundColor: 'transparent', size: 10, weight: 'bold' },
        },
      ]
    },
  })

  // 30. Elliott Wave Impulse (Sóng đẩy Elliott 12345 - vẽ trực quan từng sóng ngay khi kéo!)
  registerOverlay({
    name: 'elliottImpulse',
    totalStep: 7,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length < 2) return []
      return makeProgressivePolyline(coordinates, ['(0)', '(1)', '(2)', '(3)', '(4)', '(5)'], '#2962ff', 10)
    },
  })

  // 31. Elliott Wave Correction (Sóng điều chỉnh Elliott A-B-C - vẽ từng sóng trực quan)
  registerOverlay({
    name: 'elliottCorrection',
    totalStep: 5,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length < 2) return []
      return makeProgressivePolyline(coordinates, ['(0)', '(A)', '(B)', '(C)'], '#f23645', 10)
    },
  })

  // 32. ABCD Pattern (Mô hình ABCD - vẽ từng đoạn trực quan ngay từ A->B)
  registerOverlay({
    name: 'abcdPattern',
    totalStep: 5,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length < 2) return []
      const figures = []
      if (coordinates.length >= 3) {
        figures.push({
          type: 'line',
          attrs: { coordinates: [coordinates[0], coordinates[2]] },
          styles: { color: '#787b86', size: 1, style: 'dashed', dashedValue: [3, 3] },
        })
      }
      if (coordinates.length >= 4) {
        figures.push({
          type: 'line',
          attrs: { coordinates: [coordinates[1], coordinates[3]] },
          styles: { color: '#787b86', size: 1, style: 'dashed', dashedValue: [3, 3] },
        })
      }
      figures.push(...makeProgressivePolyline(coordinates, ['A', 'B', 'C', 'D'], '#e3b341', 9))
      return figures
    },
  })

  // 33. Date Range (Phạm vi ngày & số nến)
  registerOverlay({
    name: 'dateRange',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, bounding, overlay }) => {
      if (coordinates.length > 1) {
        const p1 = overlay.points?.[0]
        const p2 = overlay.points?.[1]
        let barsCount = 0
        let daysCount = 0
        if (p1 && p2) {
          if (p1.dataIndex != null && p2.dataIndex != null) {
            barsCount = Math.abs(p2.dataIndex - p1.dataIndex)
          }
          if (p1.timestamp && p2.timestamp) {
            daysCount = Math.max(1, Math.round(Math.abs(p2.timestamp - p1.timestamp) / (1000 * 86400)))
          }
        }
        const leftX = Math.min(coordinates[0].x, coordinates[1].x)
        const rightX = Math.max(coordinates[0].x, coordinates[1].x)
        const midX = (leftX + rightX) / 2
        const midY = (bounding?.height || 300) / 2
        const text = `${barsCount} thanh (${daysCount} ngày)`

        return [
          {
            type: 'polygon',
            attrs: {
              coordinates: [
                { x: leftX, y: 0 },
                { x: rightX, y: 0 },
                { x: rightX, y: bounding?.height || 600 },
                { x: leftX, y: bounding?.height || 600 },
              ],
            },
            styles: {
              style: 'stroke_fill',
              color: 'rgba(41, 98, 255, 0.12)',
              borderColor: '#2962ff',
              borderSize: 1.5,
              borderStyle: 'dashed',
            },
          },
          {
            type: 'text',
            attrs: { x: midX, y: midY, text, align: 'center', baseline: 'middle' },
            styles: {
              color: '#ffffff',
              backgroundColor: '#2962ff',
              paddingLeft: 8,
              paddingRight: 8,
              paddingTop: 4,
              paddingBottom: 4,
              borderRadius: 4,
              size: 11,
              weight: 'bold',
            },
          },
        ]
      }
      return []
    },
  })

  // 34. Date and Price Range (Phạm vi ngày và giá kết hợp chuẩn TradingView)
  registerOverlay({
    name: 'datePriceRange',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, overlay }) => {
      if (coordinates.length > 1) {
        const p1 = overlay.points?.[0]
        const p2 = overlay.points?.[1]
        let diffPct = 0
        let diffVal = 0
        let barsCount = 0
        let daysCount = 0
        if (p1 && p2 && p1.value) {
          diffVal = p2.value - p1.value
          diffPct = (diffVal / p1.value) * 100
          if (p1.dataIndex != null && p2.dataIndex != null) {
            barsCount = Math.abs(p2.dataIndex - p1.dataIndex)
          }
          if (p1.timestamp && p2.timestamp) {
            daysCount = Math.max(1, Math.round(Math.abs(p2.timestamp - p1.timestamp) / (1000 * 86400)))
          }
        }
        const isUp = diffVal >= 0
        const color = isUp ? '#089981' : '#f23645'
        const sign = isUp ? '+' : ''
        const priceText = `${sign}${formatNum(diffVal)} (${sign}${diffPct.toFixed(2)}%)`
        const dateText = `${barsCount} thanh (${daysCount} ngày)`
        const fullText = `${priceText} • ${dateText}`

        const minX = Math.min(coordinates[0].x, coordinates[1].x)
        const maxX = Math.max(coordinates[0].x, coordinates[1].x)
        const minY = Math.min(coordinates[0].y, coordinates[1].y)
        const maxY = Math.max(coordinates[0].y, coordinates[1].y)
        const midX = (minX + maxX) / 2
        const midY = (minY + maxY) / 2

        return [
          {
            type: 'polygon',
            attrs: {
              coordinates: [
                { x: minX, y: minY },
                { x: maxX, y: minY },
                { x: maxX, y: maxY },
                { x: minX, y: maxY },
              ],
            },
            styles: {
              style: 'stroke_fill',
              color: isUp ? 'rgba(8, 153, 129, 0.18)' : 'rgba(242, 54, 69, 0.18)',
              borderColor: color,
              borderSize: 1.5,
            },
          },
          {
            type: 'line',
            attrs: { coordinates: [coordinates[0], coordinates[1]] },
            styles: { color, size: 1.5, style: 'dashed', dashedValue: [4, 4] },
          },
          {
            type: 'text',
            attrs: { x: midX, y: midY, text: fullText, align: 'center', baseline: 'middle' },
            styles: {
              color: '#ffffff',
              backgroundColor: color,
              paddingLeft: 8,
              paddingRight: 8,
              paddingTop: 4,
              paddingBottom: 4,
              borderRadius: 4,
              size: 11,
              weight: 'bold',
            },
          },
        ]
      }
      return []
    },
  })

  // 35. Anchored VWAP
  registerOverlay({
    name: 'anchoredVWAP',
    totalStep: 2,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, bounding }) => {
      if (coordinates.length > 0) {
        const pt = coordinates[0]
        const rightX = bounding?.width || 1200
        return [
          {
            type: 'circle',
            attrs: { ...pt, r: 5 },
            styles: { style: 'stroke_fill', color: '#f59e0b', borderColor: '#ffffff', borderSize: 1.5 },
          },
          {
            type: 'line',
            attrs: { coordinates: [pt, { x: rightX, y: pt.y }] },
            styles: { color: '#f59e0b', size: 2 },
          },
          {
            type: 'text',
            attrs: { x: pt.x + 8, y: pt.y - 12, text: 'Anchored VWAP', align: 'left', baseline: 'middle' },
            styles: { color: '#f59e0b', size: 10, weight: 'bold' },
          },
        ]
      }
      return []
    },
  })

  // 36. XABCD Harmonics Pattern (Mô hình Harmonics 5 điểm - vẽ từng nhánh + tỷ lệ Fib trực tiếp khi kéo!)
  registerOverlay({
    name: 'xabcdPattern',
    totalStep: 6,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length < 2) return []
      const labels = ['X', 'A', 'B', 'C', 'D']
      const figures = []
      const [x, a, b, c, d] = coordinates

      if (coordinates.length >= 3) {
        figures.push({
          type: 'polygon',
          attrs: { coordinates: [x, a, b] },
          styles: { style: 'stroke_fill', color: 'rgba(168, 85, 247, 0.16)', borderColor: '#a855f7', borderSize: 1.5 },
        })
        figures.push({
          type: 'line',
          attrs: { coordinates: [x, b] },
          styles: { color: '#9598a1', size: 1, style: 'dashed', dashedValue: [3, 3] },
        })
        const ratioB = (Math.abs(b.y - a.y) / (Math.abs(a.y - x.y) || 1)).toFixed(3)
        figures.push({
          type: 'text',
          attrs: { x: (x.x + b.x) / 2, y: (x.y + b.y) / 2 - 8, text: ratioB, align: 'center', baseline: 'middle' },
          styles: { color: '#e3b341', backgroundColor: 'rgba(19, 23, 34, 0.78)', paddingLeft: 4, paddingRight: 4, paddingTop: 1, paddingBottom: 1, borderRadius: 3, size: 10, weight: 'bold' },
        })
      }
      if (coordinates.length >= 4) {
        figures.push({
          type: 'line',
          attrs: { coordinates: [a, c] },
          styles: { color: '#9598a1', size: 1, style: 'dashed', dashedValue: [3, 3] },
        })
        const ratioC = (Math.abs(c.y - b.y) / (Math.abs(b.y - a.y) || 1)).toFixed(3)
        figures.push({
          type: 'text',
          attrs: { x: (a.x + c.x) / 2, y: (a.y + c.y) / 2 - 8, text: ratioC, align: 'center', baseline: 'middle' },
          styles: { color: '#e3b341', backgroundColor: 'rgba(19, 23, 34, 0.78)', paddingLeft: 4, paddingRight: 4, paddingTop: 1, paddingBottom: 1, borderRadius: 3, size: 10, weight: 'bold' },
        })
      }
      if (coordinates.length >= 5) {
        figures.push({
          type: 'polygon',
          attrs: { coordinates: [b, c, d] },
          styles: { style: 'stroke_fill', color: 'rgba(168, 85, 247, 0.16)', borderColor: '#a855f7', borderSize: 1.5 },
        })
        figures.push({
          type: 'line',
          attrs: { coordinates: [x, d] },
          styles: { color: '#9598a1', size: 1, style: 'dashed', dashedValue: [3, 3] },
        })
        const ratioD = (Math.abs(d.y - c.y) / (Math.abs(c.y - b.y) || 1)).toFixed(3)
        figures.push({
          type: 'text',
          attrs: { x: (b.x + d.x) / 2, y: (b.y + d.y) / 2 - 8, text: ratioD, align: 'center', baseline: 'middle' },
          styles: { color: '#e3b341', backgroundColor: 'rgba(19, 23, 34, 0.78)', paddingLeft: 4, paddingRight: 4, paddingTop: 1, paddingBottom: 1, borderRadius: 3, size: 10, weight: 'bold' },
        })
      }

      figures.push(...makeProgressivePolyline(coordinates, labels, '#a855f7', 9))
      return figures
    },
  })

  // 37. Cypher Pattern (vẽ từng nhánh trực quan từ X->A->B->C->D)
  registerOverlay({
    name: 'cypherPattern',
    totalStep: 6,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length < 2) return []
      const [x, a, b, c, d] = coordinates
      const figures = []
      if (coordinates.length >= 3) {
        figures.push({
          type: 'polygon',
          attrs: { coordinates: [x, a, b] },
          styles: { style: 'stroke_fill', color: 'rgba(59, 130, 246, 0.16)', borderColor: '#3b82f6', borderSize: 1.5 },
        })
      }
      if (coordinates.length >= 5) {
        figures.push({
          type: 'polygon',
          attrs: { coordinates: [b, c, d] },
          styles: { style: 'stroke_fill', color: 'rgba(59, 130, 246, 0.16)', borderColor: '#3b82f6', borderSize: 1.5 },
        })
      }
      figures.push(...makeProgressivePolyline(coordinates, ['X', 'A', 'B', 'C', 'D'], '#3b82f6', 9))
      return figures
    },
  })

  // 38. Triangle Pattern (Mô hình tam giác nén giá - vẽ từng cạnh ngay khi kéo)
  registerOverlay({
    name: 'trianglePattern',
    totalStep: 5,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length < 2) return []
      const figures = []
      if (coordinates.length >= 4) {
        const [a, b, c, d] = coordinates
        figures.push({
          type: 'polygon',
          attrs: { coordinates: [a, b, d, c] },
          styles: { style: 'stroke_fill', color: 'rgba(8, 153, 129, 0.16)', borderColor: '#089981', borderSize: 1.5 },
        })
        figures.push({
          type: 'line',
          attrs: { coordinates: [a, c] },
          styles: { color: '#089981', size: 2 },
        })
        figures.push({
          type: 'line',
          attrs: { coordinates: [b, d] },
          styles: { color: '#089981', size: 2 },
        })
      }
      figures.push(...makeProgressivePolyline(coordinates, ['A', 'B', 'C', 'D'], '#089981', 8))
      return figures
    },
  })

  // 39. Elliott Triangle (Sóng tam giác Elliott A-B-C-D-E - vẽ trực quan từng bước)
  registerOverlay({
    name: 'elliottTriangle',
    totalStep: 7,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length < 2) return []
      return makeProgressivePolyline(coordinates, ['0', 'A', 'B', 'C', 'D', 'E'], '#10b981', 9)
    },
  })

  // 40. Elliott Double Combo (Sóng kết hợp kép W-X-Y - vẽ trực quan từng bước)
  registerOverlay({
    name: 'elliottDoubleCombo',
    totalStep: 5,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length < 2) return []
      return makeProgressivePolyline(coordinates, ['0', 'W', 'X', 'Y'], '#a855f7', 9)
    },
  })

  // 41. Cycle Lines (Các đường chu kỳ song song + đường kéo neo khoảng cách P1->P2)
  registerOverlay({
    name: 'cycleLines',
    totalStep: 3,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    createPointFigures: ({ coordinates, bounding }) => {
      if (coordinates.length > 1) {
        const dx = Math.abs(coordinates[1].x - coordinates[0].x)
        const figures = [...makeAnchorDragLine(coordinates[0], coordinates[1], '#f59e0b', '#f59e0b')]
        if (dx < 8) return figures
        const width = bounding?.width || 1200
        const height = bounding?.height || 600
        const baseLeft = Math.min(coordinates[0].x, coordinates[1].x)

        for (let x = baseLeft; x <= width; x += dx) {
          figures.push({
            type: 'line',
            attrs: { coordinates: [{ x, y: 0 }, { x, y: height }] },
            styles: { color: '#f59e0b', size: 1.4, style: 'dashed', dashedValue: [4, 4] },
          })
        }
        for (let x = baseLeft - dx; x >= 0; x -= dx) {
          figures.push({
            type: 'line',
            attrs: { coordinates: [{ x, y: 0 }, { x, y: height }] },
            styles: { color: '#f59e0b', size: 1.4, style: 'dashed', dashedValue: [4, 4] },
          })
        }
        return figures
      }
      return []
    },
  })

  // 42. Gann Box (Mô hình hộp Gann + đường kéo chéo & tay nắm chuẩn TradingView)
  registerOverlay({
    name: 'gannBox',
    totalStep: 3,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 1) {
        const [p1, p2] = coordinates
        const minX = Math.min(p1.x, p2.x)
        const maxX = Math.max(p1.x, p2.x)
        const minY = Math.min(p1.y, p2.y)
        const maxY = Math.max(p1.y, p2.y)
        const w = maxX - minX
        const h = maxY - minY
        const figures = [
          {
            type: 'polygon',
            attrs: {
              coordinates: [
                { x: minX, y: minY },
                { x: maxX, y: minY },
                { x: maxX, y: maxY },
                { x: minX, y: maxY },
              ],
            },
            styles: { style: 'stroke_fill', color: 'rgba(59, 130, 246, 0.08)', borderColor: '#3b82f6', borderSize: 1.5 },
          },
          {
            type: 'line',
            attrs: { coordinates: [{ x: minX, y: minY }, { x: maxX, y: maxY }] },
            styles: { color: '#3b82f6', size: 1.2 },
          },
          {
            type: 'line',
            attrs: { coordinates: [{ x: minX, y: maxY }, { x: maxX, y: minY }] },
            styles: { color: '#3b82f6', size: 1.2 },
          },
        ]
        ;[0.25, 0.382, 0.5, 0.618, 0.75].forEach((ratio) => {
          const gx = minX + w * ratio
          const gy = minY + h * ratio
          figures.push({
            type: 'line',
            attrs: { coordinates: [{ x: gx, y: minY }, { x: gx, y: maxY }] },
            styles: { color: 'rgba(59, 130, 246, 0.5)', size: 1, style: 'dashed', dashedValue: [2, 2] },
          })
          figures.push({
            type: 'line',
            attrs: { coordinates: [{ x: minX, y: gy }, { x: maxX, y: gy }] },
            styles: { color: 'rgba(59, 130, 246, 0.5)', size: 1, style: 'dashed', dashedValue: [2, 2] },
          })
        })
        figures.push(...makeAnchorDragLine(p1, p2, '#b2b5be', '#3b82f6'))
        return figures
      }
      return []
    },
  })

  // 43. Gann Fan (Quạt Gann + đường kéo chuẩn 1x1 nổi bật)
  registerOverlay({
    name: 'gannFan',
    totalStep: 3,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 1) {
        const [p1, p2] = coordinates
        const dx = p2.x - p1.x
        const dy = p2.y - p1.y
        const figures = []
        const ratios = [
          { r: 8, label: '1x8' },
          { r: 4, label: '1x4' },
          { r: 3, label: '1x3' },
          { r: 2, label: '1x2' },
          { r: 1, label: '1x1' },
          { r: 0.5, label: '2x1' },
          { r: 0.33, label: '3x1' },
          { r: 0.25, label: '4x1' },
          { r: 0.125, label: '8x1' },
        ]
        ratios.forEach(({ r, label }) => {
          const targetX = p1.x + dx * 2.5
          const targetY = p1.y + dy * r * 2.5
          figures.push({
            type: 'line',
            attrs: { coordinates: [p1, { x: targetX, y: targetY }] },
            styles: { color: r === 1 ? '#f59e0b' : '#3b82f6', size: r === 1 ? 2 : 1.1 },
          })
          figures.push({
            type: 'text',
            attrs: { x: p1.x + dx * 1.5, y: p1.y + dy * r * 1.5, text: label, align: 'left', baseline: 'middle' },
            styles: { color: '#ffffff', size: 9.5, backgroundColor: 'rgba(19, 23, 34, 0.85)', paddingLeft: 3, paddingRight: 3, borderRadius: 2 },
          })
        })
        figures.push(...makeAnchorDragLine(p1, p2, '#f59e0b', '#f59e0b'))
        return figures
      }
      return []
    },
  })

  // 44. Price Note (Ghi chú giá)
  registerOverlay({
    name: 'priceNote',
    totalStep: 2,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, overlay }) => {
      if (coordinates.length > 0) {
        const pt = coordinates[0]
        const val = overlay.points?.[0]?.value
        const text = val != null ? `Ghi chú giá: ${formatNum(val)} VND` : 'Ghi chú giá'
        return [
          {
            type: 'line',
            attrs: { coordinates: [{ x: pt.x, y: pt.y - 30 }, pt] },
            styles: { color: '#089981', size: 1.5 },
          },
          {
            type: 'circle',
            attrs: { ...pt, r: 4 },
            styles: { style: 'stroke_fill', color: '#089981', borderColor: '#ffffff', borderSize: 1.5 },
          },
          {
            type: 'text',
            attrs: { x: pt.x, y: pt.y - 38, text, align: 'center', baseline: 'middle' },
            styles: {
              color: '#ffffff',
              backgroundColor: '#089981',
              paddingLeft: 8,
              paddingRight: 8,
              paddingTop: 4,
              paddingBottom: 4,
              borderRadius: 4,
              size: 11,
              weight: 'bold',
            },
          },
        ]
      }
      return []
    },
  })

  // 45. Comment Balloon (Bình luận bong bóng)
  registerOverlay({
    name: 'commentBalloon',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 0) {
        const targetPt = coordinates[0]
        const bubblePt = coordinates.length > 1 ? coordinates[1] : { x: targetPt.x + 40, y: targetPt.y - 40 }
        const text = 'Bình luận / Ghi chú'
        return [
          {
            type: 'line',
            attrs: { coordinates: [targetPt, bubblePt] },
            styles: { color: '#e3b341', size: 1.5 },
          },
          {
            type: 'circle',
            attrs: { ...targetPt, r: 4 },
            styles: { style: 'stroke_fill', color: '#e3b341', borderColor: '#ffffff', borderSize: 1.5 },
          },
          {
            type: 'text',
            attrs: { x: bubblePt.x, y: bubblePt.y, text, align: 'center', baseline: 'middle' },
            styles: {
              color: '#131722',
              backgroundColor: '#e3b341',
              paddingLeft: 10,
              paddingRight: 10,
              paddingTop: 6,
              paddingBottom: 6,
              borderRadius: 6,
              size: 11,
              weight: 'bold',
            },
          },
        ]
      }
      return []
    },
  })

  // 46. Flag Mark (Cờ đánh dấu)
  registerOverlay({
    name: 'flagMark',
    totalStep: 2,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 0) {
        const pt = coordinates[0]
        return [
          {
            type: 'line',
            attrs: { coordinates: [pt, { x: pt.x, y: pt.y - 35 }] },
            styles: { color: '#ffffff', size: 2 },
          },
          {
            type: 'polygon',
            attrs: {
              coordinates: [
                { x: pt.x, y: pt.y - 35 },
                { x: pt.x + 22, y: pt.y - 25 },
                { x: pt.x, y: pt.y - 15 },
              ],
            },
            styles: { style: 'stroke_fill', color: '#f23645', borderColor: '#ff4d4f', borderSize: 1 },
          },
        ]
      }
      return []
    },
  })

  // 47. Signpost (Biển chỉ dẫn)
  registerOverlay({
    name: 'signpost',
    totalStep: 2,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 0) {
        const pt = coordinates[0]
        return [
          {
            type: 'line',
            attrs: { coordinates: [pt, { x: pt.x, y: pt.y - 45 }] },
            styles: { color: '#9ca3af', size: 2 },
          },
          {
            type: 'text',
            attrs: { x: pt.x, y: pt.y - 45, text: '📍 Mốc sự kiện', align: 'center', baseline: 'middle' },
            styles: {
              color: '#ffffff',
              backgroundColor: '#ec4899',
              paddingLeft: 8,
              paddingRight: 8,
              paddingTop: 4,
              paddingBottom: 4,
              borderRadius: 4,
              size: 11,
              weight: 'bold',
            },
          },
        ]
      }
      return []
    },
  })

  // 48. Forecast (Dự báo vị thế)
  registerOverlay({
    name: 'forecast',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 1) {
        const [p1, p2] = coordinates
        const isUp = p2.y <= p1.y
        const color = isUp ? '#089981' : '#f23645'
        return [
          {
            type: 'line',
            attrs: { coordinates: [p1, p2] },
            styles: { color, size: 2, style: 'dashed', dashedValue: [4, 4] },
          },
          {
            type: 'circle',
            attrs: { ...p2, r: 6 },
            styles: { style: 'stroke_fill', color, borderColor: '#ffffff', borderSize: 1.5 },
          },
          {
            type: 'text',
            attrs: { x: p2.x + 8, y: p2.y, text: 'Mục tiêu dự báo', align: 'left', baseline: 'middle' },
            styles: { color, size: 11, weight: 'bold' },
          },
        ]
      }
      return []
    },
  })

  // 42. Screener Auto-Plotted Trade Setup (Vùng Mua / SL / TP1 / TP2 kiểu TradingView)
  registerOverlay({
    name: 'screenerTradeSetup',
    totalStep: 6,
    needDefaultPointFigure: false,
    createPointFigures: ({ coordinates, bounding, overlay }) => {
      if (coordinates.length < 5) return []
      // points: [entryHigh, entryLow, sl, tp1, tp2]
      const [cEntryHi, cEntryLo, cSl, cTp1, cTp2] = coordinates
      const xStart = Math.max(20, Math.min(cEntryHi.x, bounding.width - 260))
      const xEnd = bounding.width
      const meta = overlay?.extendData || {}

      const figures = [
        // Profit zone fill (Entry High -> TP2)
        {
          type: 'polygon',
          attrs: {
            coordinates: [
              { x: xStart, y: cTp2.y },
              { x: xEnd, y: cTp2.y },
              { x: xEnd, y: cEntryHi.y },
              { x: xStart, y: cEntryHi.y },
            ],
          },
          styles: { style: 'fill', color: 'rgba(8, 153, 129, 0.11)' },
        },
        // Entry zone fill (Entry High -> Entry Low)
        {
          type: 'polygon',
          attrs: {
            coordinates: [
              { x: xStart, y: cEntryHi.y },
              { x: xEnd, y: cEntryHi.y },
              { x: xEnd, y: cEntryLo.y },
              { x: xStart, y: cEntryLo.y },
            ],
          },
          styles: { style: 'fill', color: 'rgba(56, 189, 248, 0.22)' },
        },
        // Stop-Loss risk zone fill (Entry Low -> SL)
        {
          type: 'polygon',
          attrs: {
            coordinates: [
              { x: xStart, y: cEntryLo.y },
              { x: xEnd, y: cEntryLo.y },
              { x: xEnd, y: cSl.y },
              { x: xStart, y: cSl.y },
            ],
          },
          styles: { style: 'fill', color: 'rgba(242, 54, 69, 0.13)' },
        },
        // TP2 line & tag
        {
          type: 'line',
          attrs: { coordinates: [{ x: xStart, y: cTp2.y }, { x: xEnd, y: cTp2.y }] },
          styles: { color: '#10b981', size: 1.6, style: 'dashed', dashedValue: [6, 4] },
        },
        {
          type: 'text',
          attrs: {
            x: xStart + 6,
            y: cTp2.y - 10,
            text: meta.tp2Label || 'TP2',
            align: 'left',
            baseline: 'middle',
          },
          styles: {
            color: '#ffffff',
            backgroundColor: '#059669',
            paddingLeft: 6,
            paddingRight: 6,
            paddingTop: 2,
            paddingBottom: 2,
            borderRadius: 4,
            size: 10.5,
            weight: 'bold',
          },
        },
        // TP1 line & tag
        {
          type: 'line',
          attrs: { coordinates: [{ x: xStart, y: cTp1.y }, { x: xEnd, y: cTp1.y }] },
          styles: { color: '#22c55e', size: 1.5, style: 'dashed', dashedValue: [4, 4] },
        },
        {
          type: 'text',
          attrs: {
            x: xStart + 6,
            y: cTp1.y - 10,
            text: meta.tp1Label || 'TP1',
            align: 'left',
            baseline: 'middle',
          },
          styles: {
            color: '#ffffff',
            backgroundColor: '#16a34a',
            paddingLeft: 6,
            paddingRight: 6,
            paddingTop: 2,
            paddingBottom: 2,
            borderRadius: 4,
            size: 10.5,
            weight: 'bold',
          },
        },
        // Entry High & Entry Low lines & tag
        {
          type: 'line',
          attrs: { coordinates: [{ x: xStart, y: cEntryHi.y }, { x: xEnd, y: cEntryHi.y }] },
          styles: { color: '#38bdf8', size: 2, style: 'solid' },
        },
        {
          type: 'line',
          attrs: { coordinates: [{ x: xStart, y: cEntryLo.y }, { x: xEnd, y: cEntryLo.y }] },
          styles: { color: '#2962ff', size: 1.5, style: 'dashed', dashedValue: [3, 3] },
        },
        {
          type: 'text',
          attrs: {
            x: xStart + 6,
            y: cEntryHi.y - 11,
            text: meta.entryLabel || '▲ VÙNG MUA',
            align: 'left',
            baseline: 'middle',
          },
          styles: {
            color: '#ffffff',
            backgroundColor: '#0284c7',
            paddingLeft: 6,
            paddingRight: 6,
            paddingTop: 2,
            paddingBottom: 2,
            borderRadius: 4,
            size: 11,
            weight: 'bold',
          },
        },
        // SL line & tag
        {
          type: 'line',
          attrs: { coordinates: [{ x: xStart, y: cSl.y }, { x: xEnd, y: cSl.y }] },
          styles: { color: '#f23645', size: 1.8, style: 'dashed', dashedValue: [5, 4] },
        },
        {
          type: 'text',
          attrs: {
            x: xStart + 6,
            y: cSl.y + 11,
            text: meta.slLabel || '✕ SL',
            align: 'left',
            baseline: 'middle',
          },
          styles: {
            color: '#ffffff',
            backgroundColor: '#dc2626',
            paddingLeft: 6,
            paddingRight: 6,
            paddingTop: 2,
            paddingBottom: 2,
            borderRadius: 4,
            size: 10.5,
            weight: 'bold',
          },
        },
      ]
      return figures
    },
  })

  // 49. Trend-Based Fib Time (Thời gian Fib dựa trên xu hướng - 3 điểm, kéo trực quan)
  registerOverlay({
    name: 'trendBasedFibTime',
    totalStep: 4,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    createPointFigures: ({ coordinates, bounding }) => {
      if (coordinates.length === 2) {
        return makeAnchorDragLine(coordinates[0], coordinates[1], '#06b6d4', '#06b6d4')
      }
      if (coordinates.length > 2) {
        const [p1, p2, p3] = coordinates
        const baseDx = p2.x - p1.x
        const ratios = [0, 0.382, 0.5, 0.618, 1, 1.618, 2.618]
        const colors = ['#787b86', '#f23645', '#e3b341', '#089981', '#06b6d4', '#a855f7', '#f97316']
        const figures = []
        ratios.forEach((r, idx) => {
          const x = p3.x + baseDx * r
          if (x >= -20 && x <= (bounding?.width || 1600) + 40) {
            const col = colors[idx % colors.length]
            figures.push({
              type: 'line',
              attrs: { coordinates: [{ x, y: 0 }, { x, y: bounding?.height || 600 }] },
              styles: { color: col, size: r === 1 || r === 0.618 ? 1.5 : 1.1, style: 'dashed', dashedValue: [4, 3] },
            })
            figures.push({
              type: 'text',
              attrs: { x: x + 4, y: 22, text: `${r}`, align: 'left', baseline: 'middle' },
              styles: { color: col, backgroundColor: 'transparent', size: 10.5, weight: 'bold' },
            })
          }
        })
        figures.push(...makeAnchorDragLine(p1, p2, '#06b6d4', '#06b6d4'))
        figures.push({
          type: 'line',
          attrs: { coordinates: [p2, p3] },
          styles: { color: '#e3b341', size: 1.4, style: 'dashed', dashedValue: [4, 4] },
        })
        figures.push(makeAnchorHandle(p3, '#e3b341'))
        return figures
      }
      return []
    },
  })

  // 50. Fib Speed Resistance Arcs (Fib kháng cự dạng cung - 2 điểm + đường kéo chéo)
  registerOverlay({
    name: 'fibSpeedResistanceArcs',
    totalStep: 3,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 1) {
        const [p1, p2] = coordinates
        const baseR = Math.sqrt(Math.pow(p2.x - p1.x, 2) + Math.pow(p2.y - p1.y, 2))
        const ratios = [0.236, 0.382, 0.5, 0.618, 0.786, 1.0]
        const colors = ['#787b86', '#f23645', '#e3b341', '#089981', '#2962ff', '#a855f7']
        const dirY = p2.y >= p1.y ? 1 : -1
        const figures = []
        ratios.forEach((r, idx) => {
          const rad = baseR * r
          const pts = []
          for (let i = 0; i <= 32; i++) {
            const ang = (i / 32) * Math.PI
            pts.push({ x: p2.x - Math.cos(ang) * rad, y: p2.y - dirY * Math.sin(ang) * rad })
          }
          figures.push({
            type: 'line',
            attrs: { coordinates: pts },
            styles: { color: colors[idx], size: r === 0.618 ? 1.6 : 1.15 },
          })
          figures.push({
            type: 'text',
            attrs: { x: p2.x, y: p2.y - dirY * rad - 4, text: `${r}`, align: 'center', baseline: 'middle' },
            styles: { color: colors[idx], backgroundColor: 'transparent', size: 10.5, weight: '600' },
          })
        })
        figures.push(...makeAnchorDragLine(p1, p2, '#b2b5be', '#e3b341'))
        return figures
      }
      return []
    },
  })

  // 51. Fib Spiral (Fib xoắn ốc - 2 điểm + đường kéo tâm)
  registerOverlay({
    name: 'fibSpiral',
    totalStep: 3,
    needDefaultPointFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length > 1) {
        const [p1, p2] = coordinates
        const r0 = Math.max(8, Math.sqrt(Math.pow(p2.x - p1.x, 2) + Math.pow(p2.y - p1.y, 2)))
        const a0 = Math.atan2(p2.y - p1.y, p2.x - p1.x)
        const pts = []
        const b = Math.log(1.6180339887) / (Math.PI / 2)
        for (let i = 0; i <= 140; i++) {
          const t = (i / 25) * Math.PI
          const r = r0 * 0.15 * Math.exp(b * t * 0.55)
          if (r > 1200) break
          pts.push({ x: p1.x + r * Math.cos(a0 + t), y: p1.y + r * Math.sin(a0 + t) })
        }
        return [
          { type: 'line', attrs: { coordinates: pts }, styles: { color: '#ec4899', size: 1.6 } },
          ...makeAnchorDragLine(p1, p2, '#b2b5be', '#ec4899'),
        ]
      }
      return []
    },
  })

  // 52. Gann Square & Gann Square Fixed (Hình vuông Gann + đường kéo chéo chuẩn TV)
  ;['gannSquare', 'gannSquareFixed'].forEach((sqName, idx) => {
    const col = idx === 0 ? '#10b981' : '#8b5cf6'
    registerOverlay({
      name: sqName,
      totalStep: 3,
      needDefaultPointFigure: true,
      needDefaultXAxisFigure: true,
      needDefaultYAxisFigure: true,
      createPointFigures: ({ coordinates }) => {
        if (coordinates.length > 1) {
          const [p1, p2] = coordinates
          const side = sqName === 'gannSquareFixed'
            ? Math.max(Math.abs(p2.x - p1.x), Math.abs(p2.y - p1.y))
            : null
          const x2 = side != null ? p1.x + (p2.x >= p1.x ? side : -side) : p2.x
          const y2 = side != null ? p1.y + (p2.y >= p1.y ? side : -side) : p2.y
          const minX = Math.min(p1.x, x2)
          const maxX = Math.max(p1.x, x2)
          const minY = Math.min(p1.y, y2)
          const maxY = Math.max(p1.y, y2)
          const w = maxX - minX
          const h = maxY - minY
          const figures = [
            {
              type: 'polygon',
              attrs: {
                coordinates: [
                  { x: minX, y: minY },
                  { x: maxX, y: minY },
                  { x: maxX, y: maxY },
                  { x: minX, y: maxY },
                ],
              },
              styles: { style: 'stroke_fill', color: `${col}14`, borderColor: col, borderSize: 1.5 },
            },
            { type: 'line', attrs: { coordinates: [{ x: minX, y: minY }, { x: maxX, y: maxY }] }, styles: { color: col, size: 1.2 } },
            { type: 'line', attrs: { coordinates: [{ x: minX, y: maxY }, { x: maxX, y: minY }] }, styles: { color: col, size: 1.2 } },
          ]
          ;[0.2, 0.4, 0.5, 0.6, 0.8].forEach((r) => {
            figures.push({
              type: 'line',
              attrs: { coordinates: [{ x: minX + w * r, y: minY }, { x: minX + w * r, y: maxY }] },
              styles: { color: `${col}66`, size: 1, style: 'dashed', dashedValue: [2, 2] },
            })
            figures.push({
              type: 'line',
              attrs: { coordinates: [{ x: minX, y: minY + h * r }, { x: maxX, y: minY + h * r }] },
              styles: { color: `${col}66`, size: 1, style: 'dashed', dashedValue: [2, 2] },
            })
          })
          figures.push(...makeAnchorDragLine(p1, p2, '#b2b5be', col))
          return figures
        }
        return []
      },
    })
  })

  // 53. Three Drives Pattern (Mô hình Three Drives 6 điểm - vẽ trực quan từng bước)
  registerOverlay({
    name: 'threeDrives',
    totalStep: 7,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length < 2) return []
      return makeProgressivePolyline(coordinates, ['0', '1', 'A', '2', 'B', '3'], '#06b6d4', 9)
    },
  })

  // 54. Brush & Highlighter (Nét vẽ & Bút đánh dấu nhiều đoạn - vẽ trực quan từng nét, double-click để kết thúc)
  registerOverlay({
    name: 'brush',
    totalStep: 20,
    needDefaultPointFigure: false,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length < 2) return []
      return [
        {
          type: 'line',
          attrs: { coordinates },
          styles: { color: '#f59e0b', size: 2.5 },
        },
      ]
    },
  })
  registerOverlay({
    name: 'highlighter',
    totalStep: 20,
    needDefaultPointFigure: false,
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length < 2) return []
      return [
        {
          type: 'line',
          attrs: { coordinates },
          styles: { color: 'rgba(16, 185, 129, 0.42)', size: 14 },
        },
      ]
    },
  })

  registered = true
}
