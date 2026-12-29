import React, { useState, useEffect, useRef, useCallback } from 'react'
import {
  Crosshair,
  TrendingUp,
  Minus,
  Maximize2,
  Square,
  Hash,
  Trash2,
  ArrowUpRight,
  ArrowRight,
  Circle,
  Triangle,
  Ruler,
  Type,
  Split,
  ChevronRight,
  ArrowUpCircle,
  ArrowDownCircle,
  Compass,
  Radio,
  Target,
  MessageSquare,
  Tag,
  GitCommit,
  Layers,
  Activity,
  Network,
  Clock,
  ArrowUp,
  ArrowDown,
  Star,
  Lock,
  Unlock,
  Eye,
  EyeOff,
  Bookmark,
  MapPin,
  Flag,
  BarChart2,
  Grid,
  Calendar,
  Sparkles,
  MousePointer,
  PenTool,
  Highlighter,
  ZoomIn,
  ZoomOut,
  RotateCcw,
} from 'lucide-react'

// ---------------------------------------------------------------------------
// Authentic TradingView-Style 20x20 Crisp Monochrome SVGs for Primary Rail
// ---------------------------------------------------------------------------

const TvCrosshairSvg = () => (
  <svg width="20" height="20" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="1.4">
    <path d="M14 3v7M14 18v7M3 14h7M18 14h7" strokeLinecap="round" strokeDasharray="2.2 2.2" />
    <circle cx="14" cy="14" r="1.4" fill="currentColor" stroke="none" />
  </svg>
)

const TvDotSvg = () => (
  <svg width="20" height="20" viewBox="0 0 28 28" fill="none">
    <circle cx="14" cy="14" r="3" fill="currentColor" />
  </svg>
)

const TvTrendLineSvg = () => (
  <svg width="20" height="20" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="1.5">
    <line x1="8" y1="20" x2="20" y2="8" strokeLinecap="round" />
    <circle cx="6.5" cy="21.5" r="2.2" fill="var(--tv-tb-bg, #131722)" />
    <circle cx="21.5" cy="6.5" r="2.2" fill="var(--tv-tb-bg, #131722)" />
  </svg>
)

const TvHorizLineSvg = () => (
  <svg width="20" height="20" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="1.5">
    <line x1="3.5" y1="14" x2="11.5" y2="14" strokeLinecap="round" />
    <line x1="16.5" y1="14" x2="24.5" y2="14" strokeLinecap="round" />
    <circle cx="14" cy="14" r="2.3" fill="var(--tv-tb-bg, #131722)" />
  </svg>
)

const TvFibSvg = () => (
  <svg width="20" height="20" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="1.4">
    <line x1="4" y1="7" x2="24" y2="7" strokeLinecap="round" />
    <line x1="4" y1="12" x2="24" y2="12" strokeLinecap="round" strokeOpacity="0.65" />
    <line x1="4" y1="17" x2="24" y2="17" strokeLinecap="round" strokeOpacity="0.65" />
    <line x1="4" y1="22" x2="24" y2="22" strokeLinecap="round" />
    <circle cx="8" cy="7" r="2" fill="var(--tv-tb-bg, #131722)" />
    <circle cx="20" cy="22" r="2" fill="var(--tv-tb-bg, #131722)" />
  </svg>
)

const TvPatternSvg = () => (
  <svg width="20" height="20" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="1.4">
    <polyline points="5,20 10.5,9 15.5,16.5 21,6.5 24,13" strokeLinecap="round" strokeLinejoin="round" />
    <circle cx="5" cy="20" r="1.8" fill="var(--tv-tb-bg, #131722)" />
    <circle cx="10.5" cy="9" r="1.8" fill="var(--tv-tb-bg, #131722)" />
    <circle cx="15.5" cy="16.5" r="1.8" fill="var(--tv-tb-bg, #131722)" />
    <circle cx="21" cy="6.5" r="1.8" fill="var(--tv-tb-bg, #131722)" />
  </svg>
)

const TvProjectionSvg = () => (
  <svg width="20" height="20" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="1.4">
    <rect x="6" y="6" width="16" height="8" rx="1" fill="currentColor" fillOpacity="0.16" />
    <rect x="6" y="14" width="16" height="8" rx="1" fill="none" strokeDasharray="2.5 2" />
    <line x1="4" y1="14" x2="24" y2="14" strokeWidth="1.6" />
    <circle cx="6" cy="14" r="1.8" fill="var(--tv-tb-bg, #131722)" />
  </svg>
)

const TvBrushSvg = () => (
  <svg width="20" height="20" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
    <path d="M18.5 5.5l4 4L12 20H8v-4L18.5 5.5z" />
    <path d="M5 23c1.5 0 2.8-.6 3.5-1.5" />
  </svg>
)

const TvRectSvg = () => (
  <svg width="20" height="20" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="1.5">
    <rect x="6.5" y="8" width="15" height="12" rx="1" />
    <circle cx="6.5" cy="8" r="2" fill="var(--tv-tb-bg, #131722)" />
    <circle cx="21.5" cy="20" r="2" fill="var(--tv-tb-bg, #131722)" />
  </svg>
)

const TvTextSvg = () => (
  <svg width="20" height="20" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
    <path d="M7 8V6.5h14V8" />
    <line x1="14" y1="6.5" x2="14" y2="21.5" />
    <line x1="10.5" y1="21.5" x2="17.5" y2="21.5" />
  </svg>
)

const TvRulerSvg = () => (
  <svg width="20" height="20" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round">
    <path d="M18.8 5.2l4 4L9.2 22.8l-4-4L18.8 5.2z" />
    <line x1="15.5" y1="8.5" x2="17.5" y2="10.5" />
    <line x1="12.5" y1="11.5" x2="14" y2="13" />
    <line x1="9.5" y1="14.5" x2="11.5" y2="16.5" />
  </svg>
)

const TvMagnetSvg = () => (
  <svg width="20" height="20" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
    <path d="M8 7v7a6 6 0 0012 0V7" />
    <line x1="6.5" y1="10" x2="10.5" y2="10" />
    <line x1="17.5" y1="10" x2="21.5" y2="10" />
    <line x1="8" y1="7" x2="10" y2="7" />
    <line x1="18" y1="7" x2="20" y2="7" />
  </svg>
)

const TvStayDrawSvg = () => (
  <svg width="20" height="20" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="1.45" strokeLinecap="round" strokeLinejoin="round">
    <path d="M16.5 5.5l4 4L10.5 19.5H6.5v-4L16.5 5.5z" />
    <rect x="17" y="16.5" width="6.5" height="5.2" rx="1" />
    <path d="M18.6 16.5v-1.6a1.7 1.7 0 013.4 0v1.6" />
  </svg>
)

// ---------------------------------------------------------------------------
// Cấu trúc danh mục công cụ vẽ chuẩn 100% TradingView (tách rõ công cụ hay dùng!)
// ---------------------------------------------------------------------------
export const DRAWING_CATEGORIES = [
  // 1. Con trỏ (Cursor)
  {
    category: 'CURSOR',
    title: 'Con trỏ',
    railIcon: <TvCrosshairSvg />,
    sections: [
      {
        title: 'CON TRỎ',
        tools: [
          { id: 'crosshair', name: 'Con trỏ chữ thập (Crosshair)', railIcon: <TvCrosshairSvg />, icon: <Crosshair size={16} /> },
          { id: 'dot', name: 'Dấu chấm (Dot)', railIcon: <TvDotSvg />, icon: <Circle size={10} fill="currentColor" /> },
          { id: 'arrowCursor', name: 'Mũi tên con trỏ (Arrow)', railIcon: <MousePointer size={17} />, icon: <MousePointer size={16} /> },
        ],
      },
    ],
  },

  // 2. Đường xu hướng & Kênh giá (Trend Lines)
  {
    category: 'LINES',
    title: 'Đường xu hướng & Kênh giá',
    railIcon: <TvTrendLineSvg />,
    sections: [
      {
        title: 'ĐƯỜNG XU HƯỚNG',
        tools: [
          { id: 'segment', name: 'Đoạn xu hướng (Trend Line)', railIcon: <TvTrendLineSvg />, icon: <TrendingUp size={16} color="#2962ff" /> },
          { id: 'rayLine', name: 'Tia xu hướng (Ray Line)', hotkey: 'Alt + T', icon: <ArrowUpRight size={16} /> },
          { id: 'infoLine', name: 'Đường thông tin (Info Line - Đo góc, %, nến)', icon: <Activity size={16} color="#089981" /> },
          { id: 'trendAngle', name: 'Góc xu hướng (Trend Angle)', icon: <Compass size={16} color="#e3b341" /> },
          { id: 'straightLine', name: 'Đường thẳng mở rộng (Extended Line)', icon: <Split size={16} /> },
        ],
      },
      {
        title: 'KÊNH GIÁ',
        tools: [
          { id: 'priceChannelLine', name: 'Kênh giá song song (Parallel Channel)', icon: <Maximize2 size={16} color="#089981" /> },
        ],
      },
    ],
  },

  // 3. Đường ngang & Hỗ trợ / Kháng cự (Tách riêng để vẽ S/R cực nhanh 1 chạm!)
  {
    category: 'HORIZONTAL',
    title: 'Đường ngang & Hỗ trợ / Kháng cự',
    railIcon: <TvHorizLineSvg />,
    sections: [
      {
        title: 'ĐƯỜNG NGANG & MỐC GIÁ',
        tools: [
          { id: 'horizontalStraightLine', name: 'Đường nằm ngang (Horizontal Line)', hotkey: 'Alt + H', railIcon: <TvHorizLineSvg />, icon: <Minus size={16} color="#2962ff" /> },
          { id: 'horizontalRayLine', name: 'Tia nằm ngang (Horizontal Ray)', icon: <ArrowRight size={16} color="#58a6ff" /> },
          { id: 'priceLine', name: 'Đường mức giá (Price Line)', icon: <Minus size={16} color="#e3b341" /> },
          { id: 'verticalStraightLine', name: 'Đường thẳng đứng (Vertical Line)', hotkey: 'Alt + V', icon: <Minus size={16} style={{ transform: 'rotate(90deg)' }} /> },
          { id: 'crossLine', name: 'Đường chữ thập tâm điểm (Cross Line)', hotkey: 'Alt + C', icon: <Target size={16} color="#58a6ff" /> },
        ],
      },
    ],
  },

  // 4. Fibonacci & Gann
  {
    category: 'FIBONACCI_GANN',
    title: 'Bộ công cụ Fibonacci & Gann',
    railIcon: <TvFibSvg />,
    sections: [
      {
        title: 'FIBONACCI',
        tools: [
          { id: 'fibonacciLine', name: 'Fib thoái lui (Fib Retracement)', hotkey: 'Alt + F', railIcon: <TvFibSvg />, icon: <Hash size={16} color="#2962ff" /> },
          { id: 'fibExtension', name: 'Phần mở rộng fib dựa trên xu hướng', icon: <Layers size={16} color="#a855f7" /> },
          { id: 'fibChannel', name: 'Kênh Fib', icon: <Maximize2 size={16} color="#089981" /> },
          { id: 'fibTimeZone', name: 'Fib múi giờ', icon: <Clock size={16} color="#f59e0b" /> },
          { id: 'fibFan', name: 'Fib kháng cự dạng quạt', icon: <Radio size={16} color="#ec4899" /> },
          { id: 'trendBasedFibTime', name: 'Thời gian fib dựa trên xu hướng', icon: <Calendar size={16} color="#06b6d4" /> },
          { id: 'fibCircles', name: 'Chu kỳ Fib', icon: <Circle size={16} color="#06b6d4" /> },
          { id: 'fibSpeedResistanceArcs', name: 'Fib kháng cự dạng cung', icon: <Compass size={16} color="#e3b341" /> },
          { id: 'fibSpiral', name: 'Fib xoắn ốc', icon: <Sparkles size={16} color="#ec4899" /> },
        ],
      },
      {
        title: 'GANN',
        tools: [
          { id: 'gannBox', name: 'Mô hình hộp Gann (Gann Box)', icon: <Grid size={16} color="#3b82f6" /> },
          { id: 'gannSquareFixed', name: 'Hình vuông Gann cố định', icon: <Square size={16} color="#8b5cf6" /> },
          { id: 'gannSquare', name: 'Hình vuông Gann', icon: <Square size={16} color="#10b981" /> },
          { id: 'gannFan', name: 'Quạt Gann (Gann Fan)', icon: <Radio size={16} color="#f59e0b" /> },
        ],
      },
    ],
  },

  // 5. Mô hình biểu đồ & Sóng Elliott
  {
    category: 'PATTERNS',
    title: 'Mô hình biểu đồ & Sóng Elliott',
    railIcon: <TvPatternSvg />,
    sections: [
      {
        title: 'MÔ HÌNH BIỂU ĐỒ',
        tools: [
          { id: 'xabcdPattern', name: 'Mô hình XABCD Harmonics (Gartley/Bat/Butterfly)', railIcon: <TvPatternSvg />, icon: <Network size={16} color="#a855f7" /> },
          { id: 'cypherPattern', name: 'Mô hình Cypher', icon: <Network size={16} color="#3b82f6" /> },
          { id: 'headAndShoulders', name: 'Đầu và vai (Head and Shoulders)', icon: <Activity size={16} color="#ec4899" /> },
          { id: 'abcdPattern', name: 'Mô hình ABCD', icon: <Activity size={16} color="#e3b341" /> },
          { id: 'trianglePattern', name: 'Mô hình tam giác (Triangle Pattern)', icon: <Triangle size={16} color="#089981" /> },
          { id: 'threeDrives', name: 'Mô hình Three Drives', icon: <GitCommit size={16} color="#06b6d4" /> },
        ],
      },
      {
        title: 'SÓNG ELLIOTT',
        tools: [
          { id: 'elliottImpulse', name: 'Sóng đẩy Elliott (1-2-3-4-5)', icon: <GitCommit size={16} color="#2962ff" /> },
          { id: 'elliottCorrection', name: 'Sóng điều chỉnh Elliott (A-B-C)', icon: <GitCommit size={16} color="#f23645" /> },
          { id: 'elliottTriangle', name: 'Sóng tam giác Elliott (A-B-C-D-E)', icon: <GitCommit size={16} color="#10b981" /> },
          { id: 'elliottDoubleCombo', name: 'Sóng kết hợp kép Elliott (W-X-Y)', icon: <GitCommit size={16} color="#a855f7" /> },
        ],
      },
      {
        title: 'VÒNG TRÒN / CHU KỲ',
        tools: [
          { id: 'cycleLines', name: 'Các đường chu kỳ (Cycle Lines)', icon: <Split size={16} color="#f59e0b" /> },
        ],
      },
    ],
  },

  // 6. Vị thế Long / Short (R:R) & Dự báo (Tách riêng khỏi Thước đo chuẩn TradingView!)
  {
    category: 'PROJECTION',
    title: 'Vị thế Long / Short & Dự báo',
    railIcon: <TvProjectionSvg />,
    sections: [
      {
        title: 'VỊ THẾ & DỰ BÁO',
        tools: [
          { id: 'longPosition', name: 'Vị thế mua (Long Position R:R)', railIcon: <TvProjectionSvg />, icon: <ArrowUpCircle size={16} color="#089981" /> },
          { id: 'shortPosition', name: 'Vị thế bán (Short Position R:R)', icon: <ArrowDownCircle size={16} color="#f23645" /> },
          { id: 'forecast', name: 'Dự báo vị thế (Forecast)', icon: <Target size={16} color="#3b82f6" /> },
        ],
      },
      {
        title: 'DỰA TRÊN KHỐI LƯỢNG',
        tools: [
          { id: 'anchoredVWAP', name: 'VWAP được neo (Anchored VWAP)', icon: <BarChart2 size={16} color="#f59e0b" /> },
        ],
      },
    ],
  },

  // 7. Cọ vẽ & Bút đánh dấu (Tách riêng chuẩn TradingView!)
  {
    category: 'BRUSH',
    title: 'Cọ vẽ & Đánh dấu',
    railIcon: <TvBrushSvg />,
    sections: [
      {
        title: 'NÉT VẼ TỰ DO',
        tools: [
          { id: 'brush', name: 'Cọ vẽ (Brush)', railIcon: <TvBrushSvg />, icon: <PenTool size={16} color="#f59e0b" /> },
          { id: 'highlighter', name: 'Bút đánh dấu (Highlighter)', icon: <Highlighter size={16} color="#10b981" /> },
        ],
      },
    ],
  },

  // 8. Hình học (Hộp Darvas / Vùng Supply-Demand / Tam giác / Elip)
  {
    category: 'SHAPES',
    title: 'Hình học (Hộp & Vùng giá)',
    railIcon: <TvRectSvg />,
    sections: [
      {
        title: 'HÌNH HỌC',
        tools: [
          { id: 'rect', name: 'Hình chữ nhật / Hộp Darvas', railIcon: <TvRectSvg />, icon: <Square size={16} color="#2962ff" /> },
          { id: 'ellipse', name: 'Hình elip (Ellipse)', icon: <Circle size={16} style={{ transform: 'scaleX(1.3)' }} color="#e3b341" /> },
          { id: 'circle', name: 'Hình tròn (Circle)', icon: <Circle size={16} color="#089981" /> },
          { id: 'triangle', name: 'Hình tam giác (Triangle)', icon: <Triangle size={16} color="#ec4899" /> },
          { id: 'arc', name: 'Cung hình vòm (Arc)', icon: <Compass size={16} color="#a855f7" /> },
        ],
      },
    ],
  },

  // 9. Văn bản & Ghi chú
  {
    category: 'TEXT',
    title: 'Văn bản & Ghi chú',
    railIcon: <TvTextSvg />,
    sections: [
      {
        title: 'VĂN BẢN VÀ GHI CHÚ',
        tools: [
          { id: 'simpleAnnotation', name: 'Văn bản (Text)', railIcon: <TvTextSvg />, icon: <Type size={16} /> },
          { id: 'priceNote', name: 'Ghi chú giá (Price Note)', icon: <Bookmark size={16} color="#089981" /> },
          { id: 'callout', name: 'Chú thích (Callout)', icon: <MessageSquare size={16} color="#58a6ff" /> },
          { id: 'commentBalloon', name: 'Bình luận (Speech Balloon)', icon: <MessageSquare size={16} color="#e3b341" /> },
          { id: 'priceLabel', name: 'Nhãn giá (Price Label)', icon: <Tag size={16} color="#2962ff" /> },
          { id: 'signpost', name: 'Biển chỉ dẫn (Signpost)', icon: <MapPin size={16} color="#ec4899" /> },
          { id: 'flagMark', name: 'Cờ đánh dấu (Flag Mark)', icon: <Flag size={16} color="#f23645" /> },
        ],
      },
      {
        title: 'MŨI TÊN ĐÁNH DẤU',
        tools: [
          { id: 'arrowMarkerUp', name: 'Mũi tên Mua (Arrow Up)', icon: <ArrowUp size={16} color="#089981" /> },
          { id: 'arrowMarkerDown', name: 'Mũi tên Bán (Arrow Down)', icon: <ArrowDown size={16} color="#f23645" /> },
          { id: 'arrow', name: 'Mũi tên chỉ hướng (Arrow)', icon: <ArrowRight size={16} /> },
        ],
      },
    ],
  },

  // 10. Thước đo (Measure — nằm riêng ngay dưới đường kẻ giống hệt TradingView!)
  {
    category: 'MEASUREMENT',
    title: 'Thước đo (Measure)',
    group: 'MEASURE',
    railIcon: <TvRulerSvg />,
    sections: [
      {
        title: 'CÔNG CỤ ĐO LƯỜNG',
        tools: [
          { id: 'datePriceRange', name: 'Phạm vi ngày & giá (Measure % + Nến)', hotkey: 'Alt + M', railIcon: <TvRulerSvg />, icon: <Ruler size={16} color="#58a6ff" /> },
          { id: 'priceRange', name: 'Phạm vi giá (Price Range - Đo giá & %)', icon: <Ruler size={16} color="#2962ff" /> },
          { id: 'dateRange', name: 'Phạm vi ngày (Date Range - Số nến & ngày)', icon: <Calendar size={16} color="#089981" /> },
        ],
      },
    ],
  },
]

// Build a fast lookup map for all tools (100% backwards-compatible with Cloud Favorites!)
export const ALL_DRAWING_TOOLS_MAP = {}
DRAWING_CATEGORIES.forEach((cat) => {
  cat.sections.forEach((sec) => {
    sec.tools.forEach((t) => {
      ALL_DRAWING_TOOLS_MAP[t.id] = t
    })
  })
})

const PRIMARY_DRAW_CATS = DRAWING_CATEGORIES.filter((c) => c.group !== 'MEASURE')
const MEASURE_CAT = DRAWING_CATEGORIES.find((c) => c.category === 'MEASUREMENT')

const LAST_USED_STORAGE_KEY = 'vn_tv_toolbar_last_used_v1'
const CURSOR_TOOLS = new Set(['crosshair', 'dot', 'arrowCursor'])

export default function DrawingToolbar({
  activeTool: externalActiveTool,
  onSelectTool,
  onSelectOverlay,
  onClearOverlays,
  onZoomChart,
  favorites = [],
  onToggleFavorite,
  showFavoriteToolbar = true,
  onToggleFavoriteToolbar,
  magnetMode = 'off',
  onToggleMagnetMode,
  onSetMagnetMode,
  isContinuousDrawing = false,
  onToggleContinuousDrawing,
  isDrawingsLocked = false,
  onToggleLockDrawings,
  isDrawingsHidden = false,
  onToggleHideDrawings,
}) {
  const [internalActiveTool, setInternalActiveTool] = useState('crosshair')
  const activeTool = externalActiveTool !== undefined ? externalActiveTool : internalActiveTool
  const setActiveTool = onSelectTool || setInternalActiveTool

  // Remember the last-used tool per category (exact TradingView behavior!)
  const [lastUsedByCat, setLastUsedByCat] = useState(() => {
    try {
      const raw = localStorage.getItem(LAST_USED_STORAGE_KEY)
      return raw ? JSON.parse(raw) : {}
    } catch {
      return {}
    }
  })

  // openFlyout: null | { key: string, top: number }
  const [openFlyout, setOpenFlyout] = useState(null)
  const asideRef = useRef(null)

  const closeFlyout = useCallback(() => setOpenFlyout(null), [])

  // Close flyout cleanly when clicking outside or pressing Escape
  useEffect(() => {
    if (!openFlyout) return
    const onPointerDown = (e) => {
      if (asideRef.current && !asideRef.current.contains(e.target)) {
        setOpenFlyout(null)
      }
    }
    const onKeyDown = (e) => {
      if (e.key === 'Escape') setOpenFlyout(null)
    }
    window.addEventListener('pointerdown', onPointerDown)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('pointerdown', onPointerDown)
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [openFlyout])

  const rememberCatTool = useCallback((catId, toolId) => {
    if (!catId || !toolId) return
    setLastUsedByCat((prev) => {
      if (prev[catId] === toolId) return prev
      const next = { ...prev, [catId]: toolId }
      try {
        localStorage.setItem(LAST_USED_STORAGE_KEY, JSON.stringify(next))
      } catch {}
      return next
    })
  }, [])

  const handleSelect = (toolId, catId = null) => {
    if (catId) rememberCatTool(catId, toolId)
    else {
      for (const c of DRAWING_CATEGORIES) {
        if (c.sections.some((s) => s.tools.some((t) => t.id === toolId))) {
          rememberCatTool(c.category, toolId)
          break
        }
      }
    }
    setActiveTool(toolId)
    setOpenFlyout(null)
    if (CURSOR_TOOLS.has(toolId)) {
      onSelectOverlay(toolId === 'crosshair' ? null : toolId)
    } else {
      onSelectOverlay(toolId)
    }
  }

  const toggleFlyoutAt = (key, e, estHeight = 360) => {
    e.stopPropagation()
    if (openFlyout?.key === key) {
      setOpenFlyout(null)
      return
    }
    const rect = e.currentTarget.getBoundingClientRect()
    const maxTop = Math.max(48, window.innerHeight - estHeight - 12)
    const clampedTop = Math.max(48, Math.min(rect.top - 4, maxTop))
    setOpenFlyout({ key, top: Math.round(clampedTop) })
  }

  const getCurrentForCategory = (cat) => {
    const allTools = cat.sections.flatMap((s) => s.tools)
    const activeMatch = allTools.find((t) => t.id === activeTool)
    if (activeMatch) return activeMatch
    const rememberedId = lastUsedByCat[cat.category]
    if (rememberedId) {
      const remMatch = allTools.find((t) => t.id === rememberedId)
      if (remMatch) return remMatch
    }
    return allTools[0] || { id: 'crosshair', icon: cat.railIcon, railIcon: cat.railIcon, name: cat.title }
  }

  const renderCategorySlot = (cat) => {
    const current = getCurrentForCategory(cat)
    const allCatTools = cat.sections.flatMap((s) => s.tools)
    const isCatActive = allCatTools.some((t) => t.id === activeTool)
    const isFlyoutOpen = openFlyout?.key === cat.category
    const hasMultiple = allCatTools.length > 1
    // Use crisp monochrome TradingView SVG on rail; normalize secondary icons to monochrome currentColor!
    const displayIcon = current.railIcon
      ? current.railIcon
      : React.isValidElement(current.icon)
      ? React.cloneElement(current.icon, { color: 'currentColor', size: 18, strokeWidth: 1.65 })
      : cat.railIcon
    const estH = Math.min(540, 72 + cat.sections.length * 32 + allCatTools.length * 34)

    return (
      <div
        key={cat.category}
        className={`tv-tool-slot ${isFlyoutOpen ? 'flyout-open' : ''}`}
      >
        <button
          type="button"
          className={`tv-draw-btn ${isCatActive ? 'active' : ''}`}
          onClick={() => handleSelect(current.id, cat.category)}
          title={`${current.name}${current.hotkey ? ` (${current.hotkey})` : ''}`}
        >
          <span className="tv-draw-icon-wrap">{displayIcon}</span>
        </button>

        {hasMultiple && (
          <button
            type="button"
            className="tv-tool-expand-btn"
            onClick={(e) => toggleFlyoutAt(cat.category, e, estH)}
            title={`Mở danh sách ${cat.title}`}
            aria-label={`Mở danh sách ${cat.title}`}
          >
            <ChevronRight size={10} strokeWidth={2.4} />
          </button>
        )}

        {isFlyoutOpen && (
          <div
            className="tv-tool-flyout"
            style={{ top: `${openFlyout.top}px` }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="tv-flyout-header-title">{cat.title}</div>
            <div className="tv-flyout-scroll-area">
              {cat.sections.map((section) => (
                <div key={section.title} className="tv-flyout-section">
                  <div className="tv-flyout-section-heading">{section.title}</div>
                  {section.tools.map((t) => {
                    const isFav = favorites.includes(t.id)
                    return (
                      <div
                        key={t.id}
                        className={`tv-flyout-item ${activeTool === t.id ? 'active' : ''}`}
                        onClick={() => handleSelect(t.id, cat.category)}
                      >
                        <span className="tv-flyout-icon">{t.icon}</span>
                        <span className="tv-flyout-name">{t.name}</span>
                        {t.hotkey && <span className="tv-flyout-hotkey">{t.hotkey}</span>}
                        {onToggleFavorite && (
                          <button
                            type="button"
                            className={`tv-flyout-star-btn ${isFav ? 'starred' : ''}`}
                            onClick={(e) => {
                              e.stopPropagation()
                              onToggleFavorite(t.id)
                            }}
                            title={isFav ? 'Bỏ khỏi thanh yêu thích' : 'Thêm vào thanh yêu thích'}
                          >
                            <Star
                              size={13}
                              fill={isFav ? '#f59e0b' : 'none'}
                              color={isFav ? '#f59e0b' : '#6b7280'}
                            />
                          </button>
                        )}
                      </div>
                    )
                  })}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    )
  }

  return (
    <aside className="tv-drawing-toolbar" ref={asideRef}>
      {/* Scrollable main TradingView tool rail (never leaves a huge empty void!) */}
      <div className="tv-drawing-rail-scroll">
        {/* Section 1: Main Drawing Tool Categories */}
        <div className="tv-drawing-tools-group">
          {PRIMARY_DRAW_CATS.map((cat) => renderCategorySlot(cat))}
        </div>

        <div className="tv-drawing-tools-divider" />

        {/* Section 2: Measure & Zoom (Exact TradingView Middle Rail) */}
        <div className="tv-drawing-tools-group">
          {MEASURE_CAT && renderCategorySlot(MEASURE_CAT)}

          {onZoomChart && (
            <div className={`tv-tool-slot ${openFlyout?.key === 'ZOOM' ? 'flyout-open' : ''}`}>
              <button
                type="button"
                className="tv-draw-btn"
                onClick={() => onZoomChart('in')}
                title="Phóng to biểu đồ (Zoom In)"
              >
                <span className="tv-draw-icon-wrap"><ZoomIn size={18} strokeWidth={1.65} /></span>
              </button>
              <button
                type="button"
                className="tv-tool-expand-btn"
                onClick={(e) => toggleFlyoutAt('ZOOM', e, 165)}
                title="Tùy chọn phóng to / thu nhỏ"
              >
                <ChevronRight size={10} strokeWidth={2.4} />
              </button>
              {openFlyout?.key === 'ZOOM' && (
                <div
                  className="tv-tool-flyout tv-tool-flyout-compact"
                  style={{ top: `${openFlyout.top}px` }}
                  onClick={(e) => e.stopPropagation()}
                >
                  <div className="tv-flyout-header-title">Thu phóng biểu đồ</div>
                  <div className="tv-flyout-scroll-area">
                    <div className="tv-flyout-item" onClick={() => { onZoomChart('in'); closeFlyout() }}>
                      <span className="tv-flyout-icon"><ZoomIn size={15} /></span>
                      <span className="tv-flyout-name">Phóng to (Zoom In)</span>
                    </div>
                    <div className="tv-flyout-item" onClick={() => { onZoomChart('out'); closeFlyout() }}>
                      <span className="tv-flyout-icon"><ZoomOut size={15} /></span>
                      <span className="tv-flyout-name">Thu nhỏ (Zoom Out)</span>
                    </div>
                    <div className="tv-flyout-item" onClick={() => { onZoomChart('reset'); closeFlyout() }}>
                      <span className="tv-flyout-icon"><RotateCcw size={15} /></span>
                      <span className="tv-flyout-name">Khôi phục khung nhìn chuẩn</span>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        <div className="tv-drawing-tools-divider" />

        {/* Section 3: Drawing Aids (Magnet, Stay in Drawing Mode, Lock, Hide, Remove) */}
        <div className="tv-drawing-tools-group">
          {/* Magnet Mode with TradingView W/S badge & selector flyout */}
          {onToggleMagnetMode && (
            <div className={`tv-tool-slot ${openFlyout?.key === 'MAGNET' ? 'flyout-open' : ''}`}>
              <button
                type="button"
                className={`tv-draw-btn ${magnetMode !== 'off' ? 'active active-magnet' : ''}`}
                onClick={onToggleMagnetMode}
                title={
                  magnetMode === 'strong'
                    ? 'Nam châm mạnh (Strong Magnet): Hút chặt vào O/H/L/C nến'
                    : magnetMode === 'weak'
                    ? 'Nam châm yếu (Weak Magnet): Bắt dính khi lại gần nến'
                    : 'Chế độ Nam châm (Magnet Mode: Tắt)'
                }
              >
                <span className="tv-draw-icon-wrap"><TvMagnetSvg /></span>
                {magnetMode !== 'off' && (
                  <span className={`tv-magnet-badge ${magnetMode === 'strong' ? 'strong' : ''}`}>
                    {magnetMode === 'strong' ? 'S' : 'W'}
                  </span>
                )}
              </button>
              {onSetMagnetMode && (
                <button
                  type="button"
                  className="tv-tool-expand-btn"
                  onClick={(e) => toggleFlyoutAt('MAGNET', e, 165)}
                  title="Chọn chế độ Nam châm"
                >
                  <ChevronRight size={10} strokeWidth={2.4} />
                </button>
              )}
              {openFlyout?.key === 'MAGNET' && onSetMagnetMode && (
                <div
                  className="tv-tool-flyout tv-tool-flyout-compact"
                  style={{ top: `${openFlyout.top}px` }}
                  onClick={(e) => e.stopPropagation()}
                >
                  <div className="tv-flyout-header-title">Chế độ Nam châm</div>
                  <div className="tv-flyout-scroll-area">
                    <div
                      className={`tv-flyout-item ${magnetMode === 'weak' ? 'active' : ''}`}
                      onClick={() => { onSetMagnetMode('weak'); closeFlyout() }}
                    >
                      <span className="tv-flyout-icon"><TvMagnetSvg /></span>
                      <span className="tv-flyout-name">Nam châm yếu (Weak Magnet)</span>
                    </div>
                    <div
                      className={`tv-flyout-item ${magnetMode === 'strong' ? 'active' : ''}`}
                      onClick={() => { onSetMagnetMode('strong'); closeFlyout() }}
                    >
                      <span className="tv-flyout-icon"><TvMagnetSvg /></span>
                      <span className="tv-flyout-name">Nam châm mạnh (Strong Magnet)</span>
                    </div>
                    <div
                      className={`tv-flyout-item ${magnetMode === 'off' ? 'active' : ''}`}
                      onClick={() => { onSetMagnetMode('off'); closeFlyout() }}
                    >
                      <span className="tv-flyout-icon"><Minus size={15} /></span>
                      <span className="tv-flyout-name">Tắt nam châm</span>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Stay in Drawing Mode */}
          {onToggleContinuousDrawing && (
            <div className="tv-tool-slot">
              <button
                type="button"
                className={`tv-draw-btn ${isContinuousDrawing ? 'active' : ''}`}
                onClick={onToggleContinuousDrawing}
                title={
                  isContinuousDrawing
                    ? 'Đang giữ chế độ vẽ liên tục (Click để tắt)'
                    : 'Giữ chế độ vẽ liên tục (Stay in Drawing Mode)'
                }
              >
                <span className="tv-draw-icon-wrap"><TvStayDrawSvg /></span>
              </button>
            </div>
          )}

          {/* Lock All Drawings */}
          {onToggleLockDrawings && (
            <div className="tv-tool-slot">
              <button
                type="button"
                className={`tv-draw-btn ${isDrawingsLocked ? 'active active-warn' : ''}`}
                onClick={onToggleLockDrawings}
                title={
                  isDrawingsLocked
                    ? 'Mở khóa tất cả công cụ vẽ'
                    : 'Khóa tất cả công cụ vẽ (Lock All Drawing Tools)'
                }
              >
                <span className="tv-draw-icon-wrap">
                  {isDrawingsLocked ? <Lock size={17} strokeWidth={1.7} /> : <Unlock size={17} strokeWidth={1.65} />}
                </span>
              </button>
            </div>
          )}

          {/* Hide / Show Drawings */}
          {onToggleHideDrawings && (
            <div className="tv-tool-slot">
              <button
                type="button"
                className={`tv-draw-btn ${isDrawingsHidden ? 'active active-danger' : ''}`}
                onClick={onToggleHideDrawings}
                title={isDrawingsHidden ? 'Hiện tất cả hình vẽ' : 'Ẩn tất cả hình vẽ (Hide All Drawings)'}
              >
                <span className="tv-draw-icon-wrap">
                  {isDrawingsHidden ? <EyeOff size={17} strokeWidth={1.7} /> : <Eye size={17} strokeWidth={1.65} />}
                </span>
              </button>
            </div>
          )}

          {/* Remove All Drawings */}
          <div className="tv-tool-slot">
            <button
              type="button"
              className="tv-draw-btn tv-draw-trash"
              onClick={() => {
                onClearOverlays()
                handleSelect('crosshair', 'CURSOR')
              }}
              title="Xóa tất cả hình vẽ trên biểu đồ (Remove Drawings)"
            >
              <span className="tv-draw-icon-wrap"><Trash2 size={17} strokeWidth={1.65} /></span>
            </button>
          </div>
        </div>
      </div>

      {/* Bottom Footer: TradingView Favorites Floating Bar Toggle (⭐) */}
      {onToggleFavoriteToolbar && (
        <div className="tv-drawing-footer">
          <button
            type="button"
            className={`tv-draw-btn tv-draw-fav-toggle ${showFavoriteToolbar ? 'fav-on' : ''}`}
            onClick={onToggleFavoriteToolbar}
            title={
              showFavoriteToolbar
                ? 'Ẩn thanh công cụ Yêu thích nổi'
                : 'Hiện thanh công cụ Yêu thích nổi'
            }
          >
            <Star
              size={17}
              strokeWidth={1.65}
              fill={showFavoriteToolbar ? '#f59e0b' : 'none'}
              color={showFavoriteToolbar ? '#f59e0b' : 'currentColor'}
            />
          </button>
        </div>
      )}
    </aside>
  )
}
