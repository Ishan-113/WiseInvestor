import '../models/user_dashboard_models.dart';

/// Abstraction for User Dashboard data so future backend API integration
/// can replace [MockUserDashboardRepository] without modifying UI widgets.
abstract class UserDashboardRepository {
  /// Returns an immediate snapshot when deterministic/cached data is ready.
  UserDashboardSnapshot? getInitialSnapshot();

  /// Loads or refreshes the dashboard snapshot asynchronously.
  Future<UserDashboardSnapshot> fetchDashboard();
}

/// Deterministic mock repository supplying demonstration investment figures
/// for Phase 6 of the WiseInvestor User App.
class MockUserDashboardRepository implements UserDashboardRepository {
  const MockUserDashboardRepository({this.simulatedDelay = Duration.zero});

  final Duration simulatedDelay;

  static const double _totalInvested = 1100000.00;
  static const double _currentValue = 1265000.00;

  @override
  UserDashboardSnapshot getInitialSnapshot() => buildDeterministicSnapshot();

  @override
  Future<UserDashboardSnapshot> fetchDashboard() async {
    if (simulatedDelay > Duration.zero) {
      await Future<void>.delayed(simulatedDelay);
    }
    return buildDeterministicSnapshot();
  }

  /// Builds a mathematically consistent, deterministic demonstration snapshot.
  static UserDashboardSnapshot buildDeterministicSnapshot() {
    const summary = PortfolioSummary(
      totalInvested: _totalInvested,
      currentValue: _currentValue,
      dayChangeAmount: 8450.00,
      dayChangePercent: 0.67,
      totalHoldingsCount: 16,
      availableFunds: 245000.00,
      connectedBrokerCount: 1,
    );

    const allocations = <AssetAllocationItem>[
      AssetAllocationItem(
        id: AssetCategoryId.domesticEquities,
        categoryName: 'Domestic Equities',
        percentage: 44.0,
        amount: 556600.00,
        holdingsCount: 6,
      ),
      AssetAllocationItem(
        id: AssetCategoryId.mutualFundsEtfs,
        categoryName: 'Mutual Funds & ETFs',
        percentage: 28.0,
        amount: 354200.00,
        holdingsCount: 4,
      ),
      AssetAllocationItem(
        id: AssetCategoryId.fixedIncomeBonds,
        categoryName: 'Fixed Income & Bonds',
        percentage: 16.0,
        amount: 202400.00,
        holdingsCount: 3,
      ),
      AssetAllocationItem(
        id: AssetCategoryId.goldCommodities,
        categoryName: 'Gold & Commodities',
        percentage: 7.0,
        amount: 88550.00,
        holdingsCount: 2,
      ),
      AssetAllocationItem(
        id: AssetCategoryId.cashLiquid,
        categoryName: 'Cash & Liquid',
        percentage: 5.0,
        amount: 63250.00,
        holdingsCount: 1,
      ),
    ];

    const performanceByTimeframe = <PerformanceTimeframe, PerformanceSeries>{
      PerformanceTimeframe.oneWeek: PerformanceSeries(
        timeframe: PerformanceTimeframe.oneWeek,
        points: <PerformancePoint>[
          PerformancePoint(dateLabel: '24 Nov', value: 1248200.00),
          PerformancePoint(dateLabel: '25 Nov', value: 1251600.00),
          PerformancePoint(dateLabel: '26 Nov', value: 1249100.00),
          PerformancePoint(dateLabel: '27 Nov', value: 1254800.00),
          PerformancePoint(dateLabel: '28 Nov', value: 1258400.00),
          PerformancePoint(dateLabel: '29 Nov', value: 1256550.00),
          PerformancePoint(dateLabel: '30 Nov', value: _currentValue),
        ],
      ),
      PerformanceTimeframe.oneMonth: PerformanceSeries(
        timeframe: PerformanceTimeframe.oneMonth,
        points: <PerformancePoint>[
          PerformancePoint(dateLabel: '01 Nov', value: 1218500.00),
          PerformancePoint(dateLabel: '05 Nov', value: 1224000.00),
          PerformancePoint(dateLabel: '09 Nov', value: 1219800.00),
          PerformancePoint(dateLabel: '13 Nov', value: 1232400.00),
          PerformancePoint(dateLabel: '17 Nov', value: 1239200.00),
          PerformancePoint(dateLabel: '21 Nov', value: 1246500.00),
          PerformancePoint(dateLabel: '25 Nov', value: 1251600.00),
          PerformancePoint(dateLabel: '30 Nov', value: _currentValue),
        ],
      ),
      PerformanceTimeframe.threeMonths: PerformanceSeries(
        timeframe: PerformanceTimeframe.threeMonths,
        points: <PerformancePoint>[
          PerformancePoint(dateLabel: '01 Sep', value: 1176000.00),
          PerformancePoint(dateLabel: '15 Sep', value: 1189500.00),
          PerformancePoint(dateLabel: '01 Oct', value: 1184200.00),
          PerformancePoint(dateLabel: '15 Oct', value: 1205800.00),
          PerformancePoint(dateLabel: '01 Nov', value: 1218500.00),
          PerformancePoint(dateLabel: '15 Nov', value: 1237000.00),
          PerformancePoint(dateLabel: '30 Nov', value: _currentValue),
        ],
      ),
      PerformanceTimeframe.sixMonths: PerformanceSeries(
        timeframe: PerformanceTimeframe.sixMonths,
        points: <PerformancePoint>[
          PerformancePoint(dateLabel: 'Jun 26', value: 1142000.00),
          PerformancePoint(dateLabel: 'Jul 26', value: 1158500.00),
          PerformancePoint(dateLabel: 'Aug 26', value: 1169000.00),
          PerformancePoint(dateLabel: 'Sep 26', value: 1189500.00),
          PerformancePoint(dateLabel: 'Oct 26', value: 1211000.00),
          PerformancePoint(dateLabel: 'Nov 26', value: _currentValue),
        ],
      ),
      PerformanceTimeframe.oneYear: PerformanceSeries(
        timeframe: PerformanceTimeframe.oneYear,
        points: <PerformancePoint>[
          PerformancePoint(dateLabel: 'Dec 25', value: 1085000.00),
          PerformancePoint(dateLabel: 'Feb 26', value: 1104000.00),
          PerformancePoint(dateLabel: 'Apr 26', value: 1126000.00),
          PerformancePoint(dateLabel: 'Jun 26', value: 1142000.00),
          PerformancePoint(dateLabel: 'Aug 26', value: 1169000.00),
          PerformancePoint(dateLabel: 'Oct 26', value: 1211000.00),
          PerformancePoint(dateLabel: 'Nov 26', value: _currentValue),
        ],
      ),
      PerformanceTimeframe.all: PerformanceSeries(
        timeframe: PerformanceTimeframe.all,
        points: <PerformancePoint>[
          PerformancePoint(dateLabel: 'Inception', value: _totalInvested),
          PerformancePoint(dateLabel: 'Q1', value: 1118000.00),
          PerformancePoint(dateLabel: 'Q2', value: 1142000.00),
          PerformancePoint(dateLabel: 'Q3', value: 1189500.00),
          PerformancePoint(dateLabel: 'Q4', value: 1228000.00),
          PerformancePoint(dateLabel: 'Current', value: _currentValue),
        ],
      ),
    };

    const marketIndices = <MarketIndexItem>[
      MarketIndexItem(
        symbol: 'NIFTY 50',
        name: 'NSE Benchmark (Demo)',
        value: 24185.40,
        changeAmount: 163.20,
        changePercent: 0.68,
      ),
      MarketIndexItem(
        symbol: 'SENSEX',
        name: 'BSE 30 Index (Demo)',
        value: 79642.15,
        changeAmount: 427.60,
        changePercent: 0.54,
      ),
      MarketIndexItem(
        symbol: 'NIFTY BANK',
        name: 'Banking Index (Demo)',
        value: 51910.80,
        changeAmount: -114.50,
        changePercent: -0.22,
      ),
    ];

    const watchlist = <WatchlistItem>[
      WatchlistItem(
        symbol: 'RELIANCE',
        name: 'Reliance Industries Ltd.',
        exchange: 'NSE',
        sector: 'Energy & Retail',
        price: 2948.50,
        dayChangeAmount: 41.25,
        dayChangePercent: 1.42,
      ),
      WatchlistItem(
        symbol: 'TCS',
        name: 'Tata Consultancy Services Ltd.',
        exchange: 'NSE',
        sector: 'IT Services',
        price: 4112.00,
        dayChangeAmount: 34.65,
        dayChangePercent: 0.85,
      ),
      WatchlistItem(
        symbol: 'HDFCBANK',
        name: 'HDFC Bank Ltd.',
        exchange: 'NSE',
        sector: 'Private Banking',
        price: 1724.60,
        dayChangeAmount: -8.30,
        dayChangePercent: -0.48,
      ),
      WatchlistItem(
        symbol: 'INFY',
        name: 'Infosys Ltd.',
        exchange: 'NSE',
        sector: 'IT Services',
        price: 1862.40,
        dayChangeAmount: 21.10,
        dayChangePercent: 1.15,
      ),
      WatchlistItem(
        symbol: 'NIFTYBEES',
        name: 'Nippon India ETF Nifty 50 BeES',
        exchange: 'NSE',
        sector: 'Index ETF',
        price: 268.40,
        dayChangeAmount: 1.78,
        dayChangePercent: 0.67,
      ),
    ];

    const recentActivity = <ActivityTransaction>[
      ActivityTransaction(
        id: 'ACT-101',
        type: ActivityType.sip,
        instrumentName: 'Nippon India ETF Nifty 50 BeES',
        instrumentSymbol: 'NIFTYBEES',
        dateLabel: '28 Nov 2026',
        amount: 15000.00,
        quantityLabel: '55.88 units',
        statusLabel: 'Settled',
      ),
      ActivityTransaction(
        id: 'ACT-102',
        type: ActivityType.buy,
        instrumentName: 'Tata Consultancy Services Ltd.',
        instrumentSymbol: 'TCS',
        dateLabel: '24 Nov 2026',
        amount: 24672.00,
        quantityLabel: '6 shares',
        statusLabel: 'Settled',
      ),
      ActivityTransaction(
        id: 'ACT-103',
        type: ActivityType.dividend,
        instrumentName: 'ITC Ltd.',
        instrumentSymbol: 'ITC',
        dateLabel: '19 Nov 2026',
        amount: 1850.00,
        quantityLabel: 'Cash credit',
        statusLabel: 'Credited',
      ),
      ActivityTransaction(
        id: 'ACT-104',
        type: ActivityType.sip,
        instrumentName: 'Parag Parikh Flexi Cap Fund',
        instrumentSymbol: 'PPFCF',
        dateLabel: '15 Nov 2026',
        amount: 20000.00,
        quantityLabel: '242.10 units',
        statusLabel: 'Settled',
      ),
      ActivityTransaction(
        id: 'ACT-105',
        type: ActivityType.sell,
        instrumentName: 'HDFC Bank Ltd.',
        instrumentSymbol: 'HDFCBANK',
        dateLabel: '08 Nov 2026',
        amount: 17246.00,
        quantityLabel: '10 shares',
        statusLabel: 'Settled',
      ),
    ];

    const positions = <DashboardPositionItem>[
      DashboardPositionItem(
        id: 'POS-DEMO-1',
        tradingSymbol: 'RELIANCE',
        exchangeCode: 'NSE',
        productType: 'CNC',
        netQuantity: 25,
        averagePrice: 2880.00,
        lastMarketPrice: 2948.50,
        realizedPnl: 0.0,
        unrealizedPnl: 1712.50,
        brokerCode: 'ZERODHA',
      ),
      DashboardPositionItem(
        id: 'POS-DEMO-2',
        tradingSymbol: 'NIFTY26DEC24500CE',
        exchangeCode: 'NFO',
        productType: 'NRML',
        netQuantity: 75,
        averagePrice: 182.00,
        lastMarketPrice: 204.50,
        realizedPnl: 450.0,
        unrealizedPnl: 1687.50,
        brokerCode: 'ZERODHA',
      ),
    ];

    return const UserDashboardSnapshot(
      dataNotice: 'Demonstration portfolio & simulated market figures are shown for preview. Values are not live market data.',
      summary: summary,
      performanceByTimeframe: performanceByTimeframe,
      allocations: allocations,
      marketIndices: marketIndices,
      watchlist: watchlist,
      recentActivity: recentActivity,
      positions: positions,
      isDemo: true,
      dataSourceLabel: 'Demo Data',
    );
  }
}

/// Production-path repository supplying an honest, zero-data snapshot when no
/// backend/broker data is available.
class EmptyUserDashboardRepository implements UserDashboardRepository {
  const EmptyUserDashboardRepository();

  @override
  UserDashboardSnapshot? getInitialSnapshot() => buildEmptySnapshot();

  @override
  Future<UserDashboardSnapshot> fetchDashboard() async => buildEmptySnapshot();

  static UserDashboardSnapshot buildEmptySnapshot() {
    const summary = PortfolioSummary(
      totalInvested: 0.0,
      currentValue: 0.0,
      dayChangeAmount: 0.0,
      dayChangePercent: 0.0,
      totalHoldingsCount: 0,
      hasData: false,
      hasDayChange: false,
    );

    return const UserDashboardSnapshot(
      dataNotice: '',
      summary: summary,
      performanceByTimeframe: <PerformanceTimeframe, PerformanceSeries>{},
      allocations: <AssetAllocationItem>[],
      marketIndices: <MarketIndexItem>[],
      watchlist: <WatchlistItem>[],
      recentActivity: <ActivityTransaction>[],
      isDemo: false,
    );
  }
}
