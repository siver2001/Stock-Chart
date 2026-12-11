import React, { useState } from 'react'
import { Search, X, Check, Star, Sparkles, Activity, BarChart2 } from 'lucide-react'

export const AVAILABLE_INDICATORS = [
  // Custom VN Indicators & High-impact TradingView Community
  {
    name: 'SUPERTREND',
    title: 'SuperTrend (Olivier Seban)',
    author: 'Olivier Seban',
    category: 'TREND',
    isOverlay: true,
    description: 'Chỉ báo xu hướng hàng đầu TradingView dựa trên biến động ATR (10, 3.0). Dải Xanh (#089981) báo điểm Mua & giữ vị thế tăng, dải Đỏ (#f23645) báo điểm Bán & cắt lỗ.',
    tags: ['SuperTrend', 'Xu hướng', 'Điểm Mua Bán', 'ATR', 'Overlay', 'Custom VN'],
  },
  {
    name: 'VOLUME_PROFILE',
    title: 'Volume Profile (Volume Kháng cự & Hỗ trợ)',
    author: 'TradingView Style',
    category: 'VOLUME',
    isOverlay: true,
    description: 'Khối lượng giao dịch theo bước giá (Volume by Price). Tự động xác định đường POC (vùng tập trung volume khủng nhất) cùng dải giá trị VAH / VAL (70% volume).',
    tags: ['Volume Profile', 'Kháng cự', 'Hỗ trợ', 'POC', 'VAH', 'VAL', 'Vùng biến động', 'Overlay'],
  },
  {
    name: 'ICHIMOKU',
    title: 'Mây Ichimoku Kinko Hyo',
    author: 'Goichi Hosoda',
    category: 'TREND',
    isOverlay: true,
    description: 'Hệ thống giao dịch toàn diện chuẩn Nhật Bản: Tenkan-sen (9), Kijun-sen (26), Mây Kumo hỗ trợ/kháng cự (Senkou Span A & B 52), Chikou Span (26).',
    tags: ['Ichimoku', 'Mây Kumo', 'Tenkan', 'Kijun', 'Xu hướng', 'Overlay'],
  },
  {
    name: 'VWAP',
    title: 'VWAP (Volume Weighted Average Price)',
    author: 'Institutional',
    category: 'TREND',
    isOverlay: true,
    description: 'Giá bình quân gia quyền theo khối lượng kèm dải độ lệch chuẩn. Chuẩn mực đo lường vị thế gom hàng/xả hàng của dòng tiền tổ chức trong phiên.',
    tags: ['VWAP', 'Dòng tiền', 'Giá bình quân', 'Lướt sóng', 'Overlay'],
  },
  {
    name: 'SQUEEZE_MOMENTUM',
    title: 'Squeeze Momentum Indicator (Top #1 TradingView)',
    author: 'LazyBear',
    category: 'CUSTOM_VN',
    isOverlay: false,
    description: 'Chỉ báo #1 nhiều like nhất TradingView (~92.000 likes). Phát hiện các giai đoạn nén chặt tích lũy (Bollinger Bands trong Keltner Channel) và bùng nổ xu hướng kèm động lượng hồi quy tuyến tính.',
    tags: ['Squeeze Momentum', 'LazyBear', 'Top 1 TV', 'Nén giá', 'Bùng nổ', 'Động lượng', 'Custom VN'],
  },
  {
    name: 'WAVETREND',
    title: 'WaveTrend Oscillator (Top #3 TradingView)',
    author: 'LazyBear',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Chỉ báo dao động đỉnh cao (~55.000 likes). Bắt trọn chân sóng đảo chiều nhờ giao cắt WT1/WT2 tại vùng quá bán (<-50) và cảnh báo chốt lời tại vùng quá mua (>+50).',
    tags: ['WaveTrend', 'LazyBear', 'Dao động', 'Đảo chiều', 'Quá mua/Quá bán', 'Top 3 TV'],
  },
  {
    name: 'CM_MACD_MTF',
    title: 'CM MACD Custom MTF',
    author: 'ChrisMoody',
    category: 'CUSTOM_VN',
    isOverlay: false,
    description: 'Chỉ báo MACD đa khung thời gian chuẩn ChrisMoody. Signal dùng SMA(9), Histogram 4 màu động lượng, MACD đổi màu động Xanh/Đỏ, chấm tròn giao cắt.',
    tags: ['MACD', 'MTF', 'Động lượng', 'Custom VN'],
  },
  {
    name: 'ADX_DI',
    title: 'ADX and DI',
    author: 'BeikabuOyaji',
    category: 'CUSTOM_VN',
    isOverlay: false,
    description: 'Đo lường sức mạnh và phương hướng xu hướng. DI+/DI- làm mượt chuẩn Wilder, đường ADX dùng SMA(DX, 14) thay vì RMA, kèm ngưỡng tham chiếu 20.',
    tags: ['ADX', 'DI', 'Sức mạnh xu hướng', 'Custom VN'],
  },
  {
    name: 'WEIS_WAVE',
    title: 'Weis Wave Volume',
    author: 'LazyBear',
    category: 'CUSTOM_VN',
    isOverlay: false,
    description: 'Thuật toán cộng dồn khối lượng theo sóng giá (trendDetectionLength = 2), định dạng số lớn gọn gàng (1.5M, 250K), sóng tăng Xanh, sóng giảm Đỏ.',
    tags: ['Weis Wave', 'Volume', 'Dòng tiền', 'Custom VN'],
  },
  {
    name: 'MFI',
    title: 'Money Flow Index (MFI - Chỉ số Dòng tiền)',
    author: 'Gene Quong & Avrum Soudack',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Chỉ báo đo lường áp lực mua bán kết hợp cả Giá và Khối lượng (RSI có trọng số Volume). Vùng quá mua > 80, quá bán < 20, báo hiệu phân kỳ đảo chiều sớm.',
    tags: ['MFI', 'Dòng tiền', 'Động lượng', 'Quá mua/Quá bán'],
  },
  {
    name: 'OBV',
    title: 'On Balance Volume (OBV - Khối lượng cân bằng)',
    author: 'Joseph Granville',
    category: 'VOLUME',
    isOverlay: false,
    description: 'Chỉ số khối lượng cân bằng cộng dồn theo các phiên tăng giảm. Nhận biết sớm dòng tiền cá mập âm thầm gom hàng trước khi giá bùng nổ.',
    tags: ['OBV', 'Khối lượng', 'Tích lũy', 'Dòng tiền'],
  },
  // Technical Overlays (Chồng lên biểu đồ nến)
  {
    name: 'EMA',
    title: 'Moving Average Exponential (EMA)',
    author: 'KLineCharts',
    category: 'TREND',
    isOverlay: true,
    description: 'Đường trung bình động hàm mũ gán trọng số lớn hơn cho các phiên giao dịch gần nhất, phản ứng nhanh hơn với biến động giá.',
    tags: ['Xu hướng', 'Overlay'],
  },
  {
    name: 'MA',
    title: 'Moving Average (MA / SMA)',
    author: 'KLineCharts',
    category: 'TREND',
    isOverlay: true,
    description: 'Đường trung bình động giản đơn (SMA) làm mượt biến động giá để xác định xu hướng chủ đạo.',
    tags: ['Xu hướng', 'Overlay'],
  },
  {
    name: 'BOLL',
    title: 'Bollinger Bands (BOLL)',
    author: 'John Bollinger',
    category: 'TREND',
    isOverlay: true,
    description: 'Dải Bollinger Bands gồm dải giữa (SMA 20) và 2 dải biên đo lường độ lệch chuẩn và độ biến động thị trường.',
    tags: ['Biến động', 'Kênh giá', 'Overlay'],
  },
  {
    name: 'SAR',
    title: 'Parabolic SAR',
    author: 'J. Welles Wilder',
    category: 'TREND',
    isOverlay: true,
    description: 'Chỉ báo điểm dừng và đảo chiều (Stop and Reverse) hỗ trợ xác định xu hướng và điểm đặt cắt lỗ di động.',
    tags: ['Đảo chiều', 'Overlay'],
  },
  // Technical Sub-panes & Overlays
  {
    name: 'VOL',
    title: 'Volume (Khối lượng giao dịch chân nến)',
    author: 'TradingView Style',
    category: 'VOLUME',
    isOverlay: true,
    description: 'Khối lượng giao dịch chân nến (tối đa 18% chiều cao), không làm lệch trục giá bên phải, rê chuột xem số lượng CP.',
    tags: ['Volume', 'Thanh khoản', 'Overlay'],
  },
  {
    name: 'RSI',
    title: 'Relative Strength Index (RSI)',
    author: 'J. Welles Wilder',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Chỉ số sức mạnh tương đối (RSI 14) đo lường tốc độ và sự thay đổi của biến động giá, vùng quá mua > 70, quá bán < 30.',
    tags: ['Động lượng', 'Quá mua/Quá bán'],
  },
  {
    name: 'MACD',
    title: 'MACD Chuẩn (Standard)',
    author: 'Gerald Appel',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Đường trung bình động hội tụ phân kỳ tiêu chuẩn (12, 26, 9) với đường Signal EMA và Histogram.',
    tags: ['Động lượng', 'Xu hướng'],
  },
  {
    name: 'KDJ',
    title: 'KDJ Indicator',
    author: 'George Lane',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Chỉ báo ngẫu nhiên mở rộng từ Stochastic Oscillator với 3 đường %K, %D, và %J xác định vùng đảo chiều.',
    tags: ['Động lượng', 'Ngẫu nhiên'],
  },
  // 18 TradingView Sub-pane Indicators (Oscillators, Volatility, Volume & Trend)
  {
    name: 'STOCH_RSI',
    title: 'Stochastic RSI (StochRSI)',
    author: 'Tushar Chande & Stanley Kroll',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Áp dụng công thức Stochastic lên chính chỉ số RSI (3, 3, 14, 14). Rất nhạy trong việc bắt điểm đảo chiều sớm tại vùng Quá bán (<20) và Quá mua (>80).',
    tags: ['StochRSI', 'Động lượng', 'Quá mua/Quá bán', 'TradingView', 'Backtest'],
  },
  {
    name: 'WILLIAMS_VIX_FIX',
    title: 'CM Williams Vix Fix (Bắt đáy Top #2 TradingView)',
    author: 'ChrisMoody',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Chỉ báo #2 nhiều like nhất TradingView (~65k likes). Đo lường tâm lý hoảng loạn để phát hiện chính xác đáy ngắn/trung hạn (cột Xanh lá nổi bật khi chạm ngưỡng đáy).',
    tags: ['Vix Fix', 'Bắt đáy', 'ChrisMoody', 'Top 2 TV', 'TradingView', 'Backtest'],
  },
  {
    name: 'STC',
    title: 'Schaff Trend Cycle (STC)',
    author: 'Doug Schaff',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Kết hợp ưu điểm chu kỳ Stochastic và MACD (10, 23, 50) giúp phát hiện đảo chiều xu hướng nhanh hơn MACD truyền thống. Cắt lên 25 báo Mua, cắt xuống 75 báo Bán.',
    tags: ['STC', 'Chu kỳ', 'MACD', 'TradingView', 'Backtest'],
  },
  {
    name: 'CMF',
    title: 'Chaikin Money Flow (CMF - Dòng tiền tổ chức)',
    author: 'Marc Chaikin',
    category: 'VOLUME',
    isOverlay: false,
    description: 'Đo lường dòng tiền tích lũy hay phân phối trong 20 phiên dựa trên vị trí giá đóng cửa trong biên độ nến và khối lượng. CMF > 0 xác nhận dòng tiền lớn đang vào.',
    tags: ['CMF', 'Dòng tiền', 'Volume', 'TradingView', 'Backtest'],
  },
  {
    name: 'TSI',
    title: 'True Strength Index (TSI)',
    author: 'William Blau',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Chỉ số sức mạnh thực tế làm mượt 2 lần EMA (25, 13, 13) giúp lọc nhiễu cực tốt. Giao cắt TSI/Signal báo hiệu chuyển pha xu hướng tin cậy.',
    tags: ['TSI', 'Động lượng', 'Giao cắt', 'TradingView', 'Backtest'],
  },
  {
    name: 'UO',
    title: 'Ultimate Oscillator (UO)',
    author: 'Larry Williams',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Tổng hợp áp lực mua ở 3 khung thời gian ngắn-trung-dài (7, 14, 28) để hạn chế tín hiệu nhiễu phân kỳ giả so với chỉ báo 1 chu kỳ.',
    tags: ['UO', 'Đa chu kỳ', 'Quá mua/Quá bán', 'TradingView', 'Backtest'],
  },
  {
    name: 'ELDER_RAY',
    title: 'Elder-Ray Index (Bull & Bear Power)',
    author: 'Dr. Alexander Elder',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Đo lường sức mạnh phe Bò (High - EMA13) và phe Gấu (Low - EMA13). Nhận biết lực đẩy thực sự của bên mua/bán so với giá trị hợp lý.',
    tags: ['Elder Ray', 'Bull Power', 'Bear Power', 'TradingView', 'Backtest'],
  },
  {
    name: 'CMO',
    title: 'Chande Momentum Oscillator (CMO)',
    author: 'Tushar Chande',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Chỉ báo động lượng dao động từ -100 đến +100 với hai ngưỡng ±50, phản ánh thuần túy chênh lệch sức tăng và sức giảm trong 14 phiên.',
    tags: ['CMO', 'Động lượng', 'TradingView', 'Backtest'],
  },
  {
    name: 'FORCE_INDEX',
    title: "Elder's Force Index (EFI - Chỉ số Lực đẩy)",
    author: 'Dr. Alexander Elder',
    category: 'VOLUME',
    isOverlay: false,
    description: 'Kết hợp biên độ thay đổi giá và khối lượng (EMA 13) để đo sức mạnh thực chất đằng sau mỗi nhịp tăng/giảm giá.',
    tags: ['Force Index', 'EFI', 'Volume', 'Dòng tiền', 'TradingView', 'Backtest'],
  },
  {
    name: 'CHOP',
    title: 'Choppiness Index (CHOP - Đo thị trường đi ngang)',
    author: 'E.W. Dreiss',
    category: 'TREND',
    isOverlay: false,
    description: 'Xác định thị trường đang có sóng xu hướng (<38.2) hay tích lũy đi ngang (>61.8) để tránh bị cắt lỗ liên tục trong vùng sideway.',
    tags: ['CHOP', 'Sideway', 'Xu hướng', 'TradingView', 'Backtest'],
  },
  {
    name: 'VORTEX',
    title: 'Vortex Indicator (VI+ / VI-)',
    author: 'Etienne Botes & Douglas Siepman',
    category: 'TREND',
    isOverlay: false,
    description: 'Hai đường VI+ (Xanh) và VI- (Đỏ) bắt nhịp khởi đầu và kết thúc của một xu hướng mới thông qua giao cắt quanh trục 1.0.',
    tags: ['Vortex', 'Xu hướng', 'Giao cắt', 'TradingView', 'Backtest'],
  },
  {
    name: 'RVI',
    title: 'Relative Vigor Index (RVI)',
    author: 'John Ehlers',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Đo năng lượng xu hướng bằng tỷ lệ giữa giá Đóng-Mở cửa so với biên độ Cao-Thấp kèm đường Signal mượt mà.',
    tags: ['RVI', 'Động lượng', 'John Ehlers', 'TradingView', 'Backtest'],
  },
  {
    name: 'ATR',
    title: 'Average True Range (ATR - Biên độ biến động)',
    author: 'J. Welles Wilder',
    category: 'TREND',
    isOverlay: false,
    description: 'Đo lường độ biến động thực trung bình 14 phiên. Hữu ích để đặt khoảng cắt lỗ Stop-Loss hợp lý và nhận biết phiên bùng nổ biến động.',
    tags: ['ATR', 'Biến động', 'Stop Loss', 'TradingView', 'Backtest'],
  },
  {
    name: 'CCI',
    title: 'Commodity Channel Index (CCI 20)',
    author: 'Donald Lambert',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Đo độ lệch giá so với mức trung bình thống kê (20 phiên). Vượt +100 báo xung lực mạnh/quá mua, cắt lên từ -100 báo hiệu hồi phục tạo đáy.',
    tags: ['CCI', 'Động lượng', 'Quá mua/Quá bán', 'TradingView', 'Backtest'],
  },
  {
    name: 'WR',
    title: 'Williams %R (Williams Percent Range)',
    author: 'Larry Williams',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Dao động từ 0 đến -100 đo vị thế giá đóng cửa so với đỉnh/đáy 14 phiên. Vùng -80 đến -100 là quá bán; 0 đến -20 là quá mua.',
    tags: ['Williams %R', 'WR', 'Đảo chiều', 'TradingView', 'Backtest'],
  },
  {
    name: 'AO',
    title: 'Awesome Oscillator (AO - Động lượng Bill Williams)',
    author: 'Bill Williams',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Chênh lệch giữa SMA(5) và SMA(34) của giá trung vị (HL/2). Histogram chuyển xanh vượt trục 0 báo hiệu động lượng tăng áp đảo.',
    tags: ['AO', 'Awesome Oscillator', 'Bill Williams', 'TradingView', 'Backtest'],
  },
  {
    name: 'ROC',
    title: 'Rate of Change (ROC - Tốc độ thay đổi giá)',
    author: 'Momentum Classic',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Đo tỷ lệ phần trăm thay đổi giá hiện tại so với 12 phiên trước. ROC vượt trục 0 và dốc lên cho thấy đà tăng giá đang gia tốc.',
    tags: ['ROC', 'Tốc độ giá', 'Động lượng', 'TradingView', 'Backtest'],
  },
  {
    name: 'TRIX',
    title: 'TRIX (Triple Exponential Average)',
    author: 'Jack Hutson',
    category: 'TREND',
    isOverlay: false,
    description: 'Tốc độ biến thiên của đường EMA làm mượt 3 lần (12, 9), lọc bỏ hoàn toàn nhiễu ngắn hạn để giữ trọn các sóng tăng trung hạn.',
    tags: ['TRIX', 'Xu hướng', 'EMA', 'TradingView', 'Backtest'],
  },

  // === 12 NEW OPEN-SOURCE TRADINGVIEW COMMUNITY OVERLAYS ===
  {
    name: 'HULL_SUITE',
    title: 'Hull Suite (MHULL / SHULL Trend Ribbon)',
    author: 'InSilico (Open-Source TV)',
    category: 'CUSTOM_VN',
    isOverlay: true,
    description: 'Chỉ báo xu hướng siêu mượt nổi tiếng của InSilico (35k+ likes). Dải Hull MA(55) chuyển Xanh khi MHULL > SHULL và Đỏ khi đảo chiều giảm, độ trễ cực thấp.',
    tags: ['Hull Suite', 'InSilico', 'HMA', 'Xu hướng', 'Overlay', 'TradingView', 'Backtest'],
  },
  {
    name: 'UT_BOT',
    title: 'UT Bot Alerts (ATR Trailing Stop)',
    author: 'QuantNomad / Yo_yo_traders',
    category: 'CUSTOM_VN',
    isOverlay: true,
    description: 'Top #5 chỉ báo mở phổ biến nhất TradingView. Đường cắt lỗ động theo ATR (1.0, 10) tự động đảo màu Xanh/Đỏ báo điểm Mua/Bán cực sắc nét.',
    tags: ['UT Bot', 'QuantNomad', 'ATR', 'Trailing Stop', 'Overlay', 'TradingView', 'Backtest'],
  },
  {
    name: 'HALF_TREND',
    title: 'HalfTrend (Adaptive ATR Channel)',
    author: 'Everget (Open-Source TV)',
    category: 'CUSTOM_VN',
    isOverlay: true,
    description: 'Thuật toán bám sóng huyền thoại của Everget trên TradingView (amplitude=2). Vẽ đường xu hướng thích nghi Xanh/Đỏ kèm 2 biên kênh ATR.',
    tags: ['HalfTrend', 'Everget', 'Xu hướng', 'ATR', 'Overlay', 'TradingView', 'Backtest'],
  },
  {
    name: 'ALPHA_TREND',
    title: 'AlphaTrend (MFI/ATR Smart Trailing)',
    author: 'KivancOzbilgic (Open-Source TV)',
    category: 'CUSTOM_VN',
    isOverlay: true,
    description: 'Siêu chỉ báo hơn 40k likes của tác giả KivancOzbilgic. Kết hợp biến động ATR(14) với bộ lọc dòng tiền MFI ≥ 50 để tránh phá vỡ giả.',
    tags: ['AlphaTrend', 'KivancOzbilgic', 'MFI', 'ATR', 'Overlay', 'TradingView', 'Backtest'],
  },
  {
    name: 'KELTNER',
    title: 'Keltner Channels (EMA 20 ± 2×ATR)',
    author: 'LazyBear / Chester Keltner',
    category: 'TREND',
    isOverlay: true,
    description: 'Kênh biến động dựa trên EMA(20) và biên độ ATR(10), mượt hơn Bollinger Bands và rất hiệu quả để bắt breakout và kiểm soát xu hướng.',
    tags: ['Keltner', 'LazyBear', 'ATR', 'Kênh giá', 'Overlay', 'TradingView', 'Backtest'],
  },
  {
    name: 'DONCHIAN',
    title: 'Donchian Channels (Turtle Trading 20)',
    author: 'Richard Donchian',
    category: 'TREND',
    isOverlay: true,
    description: 'Hệ thống kênh đỉnh/đáy 20 phiên huyền thoại của nhóm Turtle Traders. Báo phá đỉnh 20 phiên mua vào và gãy đường giữa thoát lệnh.',
    tags: ['Donchian', 'Turtle', 'Breakout', 'Kênh giá', 'Overlay', 'TradingView', 'Backtest'],
  },
  {
    name: 'SSL_CHANNEL',
    title: 'SSL Channel / SSL Hybrid (SMA High/Low 10)',
    author: 'ErwinBeckers / Mihkel00',
    category: 'CUSTOM_VN',
    isOverlay: true,
    description: 'Kênh xu hướng SSL nổi tiếng cộng đồng TradingView: đường SSL Up (Xanh) cắt lên SSL Down (Đỏ) xác nhận đổi chiều xu hướng rõ ràng.',
    tags: ['SSL', 'SSL Channel', 'Mihkel00', 'Xu hướng', 'Overlay', 'TradingView', 'Backtest'],
  },
  {
    name: 'TEMA',
    title: 'Triple Exponential Moving Average (TEMA 20/50)',
    author: 'Patrick Mulloy / Everget',
    category: 'TREND',
    isOverlay: true,
    description: 'Đường EMA 3 lần (3×EMA1 - 3×EMA2 + EMA3) triệt tiêu độ trễ kinh điển của MA truyền thống, giúp cắt lên sớm hơn 3–5 phiên.',
    tags: ['TEMA', 'Everget', 'EMA', 'Xu hướng', 'Overlay', 'TradingView', 'Backtest'],
  },
  {
    name: 'DEMA',
    title: 'Double Exponential Moving Average (DEMA 20/50)',
    author: 'Patrick Mulloy',
    category: 'TREND',
    isOverlay: true,
    description: 'Đường EMA kép (2×EMA1 - EMA2) cân bằng giữa độ nhạy và độ mượt để giao cắt xu hướng trung hạn chính xác.',
    tags: ['DEMA', 'EMA', 'Xu hướng', 'Overlay', 'TradingView', 'Backtest'],
  },
  {
    name: 'ZLMA',
    title: 'Zero-Lag Moving Average (ZLMA 20)',
    author: 'John Ehlers / Everget',
    category: 'TREND',
    isOverlay: true,
    description: 'Đường trung bình triệt tiêu độ trễ bằng phép bù pha (close + close - close[lag]), cắt lên đường EMA chuẩn để phát tín hiệu sớm.',
    tags: ['ZLMA', 'Zero Lag', 'John Ehlers', 'Everget', 'Overlay', 'TradingView', 'Backtest'],
  },
  {
    name: 'MCGINLEY',
    title: 'McGinley Dynamic Indicator (14)',
    author: 'John McGinley / Everget',
    category: 'TREND',
    isOverlay: true,
    description: 'Đường trung bình tự điều chỉnh tốc độ theo biến động thị trường (hệ số lũy thừa bậc 4), hạn chế tối đa whipsaw so với EMA.',
    tags: ['McGinley', 'Everget', 'Dynamic MA', 'Overlay', 'TradingView', 'Backtest'],
  },
  {
    name: 'ALLIGATOR',
    title: 'Williams Alligator (Jaw 13 / Teeth 8 / Lips 5)',
    author: 'Bill Williams',
    category: 'TREND',
    isOverlay: true,
    description: 'Hệ thống 3 đường SMMA Hàm-Răng-Môi của Bill Williams. Khi 3 đường mở miệng hướng lên báo hiệu sóng tăng mạnh đang thức giấc.',
    tags: ['Alligator', 'Bill Williams', 'SMMA', 'Xu hướng', 'Overlay', 'TradingView', 'Backtest'],
  },

  // === 20 NEW OPEN-SOURCE TRADINGVIEW COMMUNITY SUB-PANE INDICATORS ===
  {
    name: 'QQE_MOD',
    title: 'QQE Mod (Quantitative Qualitative Estimation)',
    author: 'Mihkel00 (Open-Source TV)',
    category: 'CUSTOM_VN',
    isOverlay: false,
    description: 'Chỉ báo dao động cực hot trên TradingView của Mihkel00. Làm mượt RSI(6) qua EMA(5) kết hợp đường cắt lỗ động ATR RSI xác nhận đà tăng/giảm cực sạch.',
    tags: ['QQE', 'QQE Mod', 'Mihkel00', 'RSI', 'Động lượng', 'TradingView', 'Backtest'],
  },
  {
    name: 'WAE',
    title: 'Waddah Attar Explosion (Bùng nổ Động lượng)',
    author: 'LazyBear / Waddah Attar',
    category: 'CUSTOM_VN',
    isOverlay: false,
    description: 'Bản mã nguồn mở huyền thoại của LazyBear (~28k likes). Cột động lượng MACD vượt đường Explosion (Bollinger) xác nhận pha bùng nổ thật, lọc sạch sideway.',
    tags: ['WAE', 'Waddah Attar', 'LazyBear', 'Breakout', 'Động lượng', 'TradingView', 'Backtest'],
  },
  {
    name: 'FISHER',
    title: 'Fisher Transform (Biến đổi Gaussian)',
    author: 'John Ehlers / LazyBear',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Chuyển phân phối giá sang phân phối chuẩn Gaussian giúp đỉnh và đáy đảo chiều sắc nhọn, rõ ràng hơn hẳn RSI hay Stochastic.',
    tags: ['Fisher', 'John Ehlers', 'LazyBear', 'Đảo chiều', 'TradingView', 'Backtest'],
  },
  {
    name: 'COPPOCK',
    title: 'Coppock Curve (Đường cong Đảo chiều Chu kỳ)',
    author: 'Edwin Coppock / LazyBear',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'WMA(10) của tổng ROC(14) + ROC(11). Chỉ báo kinh điển của giới quỹ đầu tư dùng để nhận diện sớm chân sóng tăng dài hạn.',
    tags: ['Coppock', 'LazyBear', 'Chu kỳ', 'Động lượng', 'TradingView', 'Backtest'],
  },
  {
    name: 'CHAIKIN_OSC',
    title: 'Chaikin Oscillator (EMA 3/10 của A/D Line)',
    author: 'Marc Chaikin',
    category: 'VOLUME',
    isOverlay: false,
    description: 'Đo động lượng dòng tiền tích lũy/phân phối (EMA3 - EMA10 của ADL). Vượt trục 0 báo hiệu lực gom của dòng tiền lớn áp đảo.',
    tags: ['Chaikin', 'ADL', 'Dòng tiền', 'Volume', 'TradingView', 'Backtest'],
  },
  {
    name: 'KVO',
    title: 'Klinger Volume Oscillator (KVO 34/55/13)',
    author: 'Stephen Klinger / LazyBear',
    category: 'VOLUME',
    isOverlay: false,
    description: 'Kết hợp xu hướng giá và lực khối lượng (Volume Force) dài hạn/ngắn hạn để phát hiện dòng tiền tổ chức đảo chiều sớm.',
    tags: ['KVO', 'Klinger', 'LazyBear', 'Volume', 'Dòng tiền', 'TradingView', 'Backtest'],
  },
  {
    name: 'PPO',
    title: 'Percentage Price Oscillator (PPO 12/26/9)',
    author: 'LazyBear / Classic',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Phiên bản chuẩn hóa theo phần trăm của MACD ((EMA12-EMA26)/EMA26), giúp so sánh trực tiếp sức mạnh động lượng giữa các mã giá khác nhau.',
    tags: ['PPO', 'MACD', 'LazyBear', 'Động lượng', 'TradingView', 'Backtest'],
  },
  {
    name: 'DPO',
    title: 'Detrended Price Oscillator (DPO 20)',
    author: 'Cycle Classic',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Loại bỏ xu hướng dài hạn để làm lộ rõ các chu kỳ dao động ngắn hạn và vùng quá mua/quá bán theo chu kỳ.',
    tags: ['DPO', 'Chu kỳ', 'Dao động', 'TradingView', 'Backtest'],
  },
  {
    name: 'AROON',
    title: 'Aroon Up & Down (14)',
    author: 'Tushar Chande',
    category: 'TREND',
    isOverlay: false,
    description: 'Đo số phiên kể từ đỉnh cao nhất (Aroon Up - Xanh) và đáy thấp nhất (Aroon Down - Đỏ) để bắt chính xác thời điểm xu hướng mới hình thành.',
    tags: ['Aroon', 'Tushar Chande', 'Xu hướng', 'TradingView', 'Backtest'],
  },
  {
    name: 'BOP',
    title: 'Balance of Power (Cán cân Phe Mua / Bán)',
    author: 'Igor Livshin / LazyBear',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Đo trực tiếp sức mạnh kiểm soát phiên của phe Mua so với phe Bán qua tỷ lệ (Close-Open)/(High-Low) làm mượt 14 phiên.',
    tags: ['BOP', 'Balance of Power', 'LazyBear', 'Phe mua bán', 'TradingView', 'Backtest'],
  },
  {
    name: 'MASS_INDEX',
    title: 'Mass Index (Phình biên độ Đảo chiều)',
    author: 'Donald Dorsey',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Đo độ giãn nở biên độ High-Low qua 25 phiên. Khi đường Mass Index vượt 27 rồi hạ xuống dưới 26.5 (Reversal Bulge) báo hiệu đảo chiều lớn.',
    tags: ['Mass Index', 'Donald Dorsey', 'Biến động', 'Đảo chiều', 'TradingView', 'Backtest'],
  },
  {
    name: 'EOM',
    title: 'Ease of Movement (Độ thanh thoát của Giá)',
    author: 'Richard Arms',
    category: 'VOLUME',
    isOverlay: false,
    description: 'Đo mức độ dễ dàng tăng giá trên mỗi đơn vị khối lượng. EOM dương cao nghĩa là cổ phiếu tăng nhẹ nhàng với ít lực cản cung.',
    tags: ['EOM', 'Ease of Movement', 'Volume', 'Thanh khoản', 'TradingView', 'Backtest'],
  },
  {
    name: 'CONNORS_RSI',
    title: 'Connors RSI — CRSI (3, 2, 100) [Pullback Win Cao]',
    author: 'Larry Connors / Everget',
    category: 'CUSTOM_VN',
    isOverlay: false,
    description: 'Chỉ báo định lượng nổi tiếng của Larry Connors: trung bình của RSI(3) + Streak RSI(2) + PercentRank(100). Chuyên săn nhịp chỉnh ngắn hạn (≤ 30 mua, ≥ 70 chốt) Win Rate rất cao!',
    tags: ['Connors RSI', 'CRSI', 'Larry Connors', 'Everget', 'Pullback', 'Win cao', 'TradingView', 'Backtest'],
  },
  {
    name: 'SMI',
    title: 'Stochastic Momentum Index (SMI 10/3/3)',
    author: 'William Blau / LazyBear',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Phiên bản nâng cấp mượt gấp đôi của Stochastic: đo khoảng cách giá đóng cửa so với điểm giữa khung giá High-Low, ít tín hiệu nhiễu hơn.',
    tags: ['SMI', 'Stochastic', 'LazyBear', 'William Blau', 'TradingView', 'Backtest'],
  },
  {
    name: 'RMI',
    title: 'Relative Momentum Index (RMI 14, 5)',
    author: 'Roger Altman / Everget',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Biến thể mượt hơn của RSI khi tính độ biến thiên giá theo khung 5 phiên thay vì 1 phiên, rất hiệu quả trong thị trường có sóng rõ.',
    tags: ['RMI', 'RSI', 'Everget', 'Động lượng', 'TradingView', 'Backtest'],
  },
  {
    name: 'AC_OSC',
    title: 'Accelerator Oscillator (AC - Gia tốc Sóng)',
    author: 'Bill Williams',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Chênh lệch giữa Awesome Oscillator và SMA(5) của nó — cảnh báo sự thay đổi gia tốc động lượng trước cả khi giá đảo chiều.',
    tags: ['AC', 'Accelerator', 'Bill Williams', 'Động lượng', 'TradingView', 'Backtest'],
  },
  {
    name: 'PMO',
    title: 'DecisionPoint Price Momentum Oscillator (PMO)',
    author: 'Carl Swenlin / LazyBear',
    category: 'MOMENTUM',
    isOverlay: false,
    description: 'Chỉ báo động lượng làm mượt kép (35, 20) kèm đường Signal(10) cực kỳ được ưa chuộng trên TradingView để bắt sóng trung hạn.',
    tags: ['PMO', 'DecisionPoint', 'LazyBear', 'Động lượng', 'TradingView', 'Backtest'],
  },
  {
    name: 'LINREG_SLOPE',
    title: 'Linear Regression Slope (Độ dốc Hồi quy 20)',
    author: 'LazyBear (Open-Source TV)',
    category: 'TREND',
    isOverlay: false,
    description: 'Đo độ dốc phần trăm của đường hồi quy tuyến tính 20 phiên kèm đường Signal EMA(5) giúp nhận diện trực quan góc tăng/giảm của xu hướng.',
    tags: ['LinReg', 'Linear Regression', 'Slope', 'LazyBear', 'Xu hướng', 'TradingView', 'Backtest'],
  },
  {
    name: 'ZSCORE',
    title: 'Mean-Reversion Z-Score (20) [Thống kê Định lượng]',
    author: 'QuantNomad (Open-Source TV)',
    category: 'CUSTOM_VN',
    isOverlay: false,
    description: 'Đo khoảng cách độ lệch chuẩn của giá so với SMA(20). Z ≤ -1.5 đến -2 báo vùng lệch chuẩn quá bán sâu để bắt nhịp hồi về trung bình.',
    tags: ['Z-Score', 'QuantNomad', 'Mean Reversion', 'Pullback', 'Thống kê', 'TradingView', 'Backtest'],
  },
  {
    name: 'AD_LINE',
    title: 'Accumulation / Distribution Line (A/D Line)',
    author: 'Marc Chaikin',
    category: 'VOLUME',
    isOverlay: false,
    description: 'Đường cộng dồn dòng tiền tích lũy/phân phối theo vị trí giá đóng cửa trong biên độ nến, kèm đường EMA(20) xác nhận dòng tiền vào.',
    tags: ['ADL', 'AD Line', 'Accumulation', 'Marc Chaikin', 'Volume', 'Dòng tiền', 'TradingView', 'Backtest'],
  },
]

export default function IndicatorsModal({ isOpen, onClose, activeIndicators, onToggleIndicator }) {
  const [search, setSearch] = useState('')
  const [activeCategory, setActiveCategory] = useState('ALL')

  if (!isOpen) return null

  const filtered = AVAILABLE_INDICATORS.filter((ind) => {
    const matchesCategory =
      activeCategory === 'ALL' ||
      (activeCategory === 'OVERLAY' && ind.isOverlay) ||
      (activeCategory === 'CUSTOM_VN' && ind.category === 'CUSTOM_VN') ||
      (activeCategory === 'SUB_PANE' && !ind.isOverlay) ||
      (activeCategory === 'TREND' && ind.category === 'TREND') ||
      (activeCategory === 'MOMENTUM' && (ind.category === 'MOMENTUM' || ind.category === 'VOLUME'))

    const q = search.trim().toLowerCase()
    const matchesSearch =
      !q ||
      ind.name.toLowerCase().includes(q) ||
      ind.title.toLowerCase().includes(q) ||
      (ind.author || '').toLowerCase().includes(q) ||
      ind.description.toLowerCase().includes(q) ||
      ind.tags.some((t) => t.toLowerCase().includes(q))

    return matchesCategory && matchesSearch
  })

  return (
    <div className="tv-modal-backdrop" onClick={onClose}>
      <div className="tv-modal-box tv-indicators-modal" onClick={(e) => e.stopPropagation()}>
        <div className="tv-modal-header">
          <div className="tv-modal-title">
            <Sparkles size={18} color="#58a6ff" />
            <span>Bảng chỉ báo, Số liệu &amp; Chiến lược (Indicators)</span>
          </div>
          <button className="tv-modal-close-btn" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <div className="tv-indicators-search-bar">
          <Search size={16} className="tv-search-icon" />
          <input
            type="text"
            placeholder="Tìm chỉ báo hoặc tác giả (VD: LazyBear, Everget, UT Bot, Hull, QQE, Connors RSI)..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="tv-indicators-search-input"
            autoFocus
          />
          {search && (
            <button className="tv-icon-btn" onClick={() => setSearch('')}>
              <X size={14} />
            </button>
          )}
        </div>

        <div className="tv-indicators-body">
          <div className="tv-indicators-sidebar">
            {[
              { id: 'ALL', label: `Tất cả (${AVAILABLE_INDICATORS.length})`, icon: <Star size={14} /> },
              { id: 'OVERLAY', label: `Trên nến (${AVAILABLE_INDICATORS.filter((i) => i.isOverlay).length})`, icon: <Activity size={14} color="#58a6ff" /> },
              { id: 'SUB_PANE', label: `Chỉ báo phụ (${AVAILABLE_INDICATORS.filter((i) => !i.isOverlay).length})`, icon: <BarChart2 size={14} color="#38bdf8" /> },
              { id: 'CUSTOM_VN', label: 'Chỉ báo Custom VN', icon: <Sparkles size={14} color="#f1e05a" /> },
              { id: 'TREND', label: 'Xu hướng & Biến động', icon: <Activity size={14} /> },
              { id: 'MOMENTUM', label: 'Động lượng & Volume', icon: <BarChart2 size={14} /> },
            ].map((cat) => (
              <button
                key={cat.id}
                className={`tv-cat-btn ${activeCategory === cat.id ? 'active' : ''}`}
                onClick={() => setActiveCategory(cat.id)}
              >
                {cat.icon}
                <span>{cat.label}</span>
              </button>
            ))}
          </div>

          <div className="tv-indicators-list">
            {filtered.length === 0 && (
              <div className="tv-list-empty">Không tìm thấy chỉ báo phù hợp</div>
            )}
            {filtered.map((ind) => {
              const isActive = activeIndicators.some((ai) => ai.name === ind.name)
              const isCustom = ind.category === 'CUSTOM_VN'
              return (
                <div key={ind.name} className={`tv-ind-card ${isActive ? 'is-active' : ''}`}>
                  <div className="tv-ind-card-info">
                    <div className="tv-ind-card-title-row">
                      <span className="tv-ind-name">{ind.title}</span>
                      <span className="tv-ind-code">({ind.name})</span>
                      {isCustom && <span className="tv-tag-custom-vn">VN Custom</span>}
                      {ind.isOverlay ? (
                        <span className="tv-tag-overlay">Trên nến</span>
                      ) : (
                        <span className="tv-tag-subpane">Khung phụ</span>
                      )}
                    </div>
                    <div className="tv-ind-desc">{ind.description}</div>
                    <div className="tv-ind-meta-row">
                      <span className="tv-ind-author">
                        Tác giả: <b>{ind.author}</b>
                      </span>
                      <div className="tv-ind-tags">
                        {ind.tags.map((tag) => (
                          <span key={tag} className="tv-mini-tag">
                            {tag}
                          </span>
                        ))}
                      </div>
                    </div>
                  </div>
                  <div className="tv-ind-card-action">
                    {isActive ? (
                      <button
                        className="tv-btn-remove-ind"
                        onClick={() => onToggleIndicator(ind.name)}
                        title="Tắt chỉ báo này"
                      >
                        <Check size={14} />
                        Đang bật • Tắt
                      </button>
                    ) : (
                      <button
                        className="tv-btn-add-ind"
                        onClick={() => onToggleIndicator(ind.name)}
                        title="Thêm chỉ báo vào biểu đồ"
                      >
                        + Thêm vào biểu đồ
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      </div>
    </div>
  )
}
