import '../../shared/broker_boundary.dart';
import '../models/broker_portfolio_models.dart';

/// Repository abstraction for account-scoped broker Holdings, Positions, and
/// Funds so future Django Backend endpoints (`/api/v1/portfolio/...` and
/// `/api/v1/brokers/accounts/<id>/funds/`) can replace the mock source cleanly.
abstract class BrokerPortfolioRepository {
  /// Returns an immediate deterministic snapshot if available locally.
  BrokerAccountPortfolioSnapshot? getSnapshotForAccount(
    ConnectedBrokerAccount account,
  );

  /// Asynchronously fetches or refreshes Holdings, Positions, and Funds for
  /// [account].
  Future<BrokerAccountPortfolioSnapshot> fetchPortfolioForAccount(
    ConnectedBrokerAccount account,
  );
}

/// Development-only deterministic mock repository supplying simulated
/// Holdings, Positions, and Funds scoped to a specific [ConnectedBrokerAccount].
///
/// Strictly avoids any live broker or Backend API calls and always marks
/// returned data with `isSimulated = true`.
class MockBrokerPortfolioRepository implements BrokerPortfolioRepository {
  MockBrokerPortfolioRepository({
    this.simulatedDelay = Duration.zero,
    this.simulateError = false,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now;

  final Duration simulatedDelay;
  bool simulateError;
  final DateTime Function() _clock;

  final Map<String, BrokerAccountPortfolioSnapshot> _cache =
      <String, BrokerAccountPortfolioSnapshot>{};

  @override
  BrokerAccountPortfolioSnapshot? getSnapshotForAccount(
    ConnectedBrokerAccount account,
  ) {
    if (!account.isUsableForOrders) return null;
    return _cache.putIfAbsent(account.id, () => _buildSnapshot(account));
  }

  @override
  Future<BrokerAccountPortfolioSnapshot> fetchPortfolioForAccount(
    ConnectedBrokerAccount account,
  ) async {
    if (simulatedDelay > Duration.zero) {
      await Future<void>.delayed(simulatedDelay);
    }
    if (simulateError) {
      throw StateError(
        'Simulated portfolio sync failure for ${account.displayLabel}. Retry to reload demo holdings and funds.',
      );
    }
    final fresh = _buildSnapshot(account);
    _cache[account.id] = fresh;
    return fresh;
  }

  int _profileBucketFor(ConnectedBrokerAccount account) {
    final match = RegExp(r'(\d+)$').firstMatch(account.brokerClientId);
    if (match != null) {
      final numeric = int.tryParse(match.group(1)!);
      if (numeric != null) {
        return (numeric - 101).abs() % 3;
      }
    }
    final codeSum = account.id.codeUnits.fold<int>(0, (a, b) => a + b);
    return codeSum % 3;
  }

  BrokerAccountPortfolioSnapshot _buildSnapshot(
    ConnectedBrokerAccount account,
  ) {
    final now = _clock();
    final bucket = _profileBucketFor(account);

    return switch (bucket) {
      0 => _buildPrimaryProfile(account, now),
      1 => _buildSecondaryProfile(account, now),
      _ => _buildTertiaryProfile(account, now),
    };
  }

  BrokerAccountPortfolioSnapshot _buildPrimaryProfile(
    ConnectedBrokerAccount account,
    DateTime now,
  ) {
    final holdings = <BrokerHoldingItem>[
      BrokerHoldingItem(
        id: '${account.id}-H1',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'RELIANCE',
        instrumentName: 'Reliance Industries Ltd.',
        exchangeCode: 'NSE',
        quantity: 65,
        averagePrice: 2740.00,
        currentPrice: 2948.50,
      ),
      BrokerHoldingItem(
        id: '${account.id}-H2',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'TCS',
        instrumentName: 'Tata Consultancy Services Ltd.',
        exchangeCode: 'NSE',
        quantity: 32,
        averagePrice: 3890.00,
        currentPrice: 4112.00,
      ),
      BrokerHoldingItem(
        id: '${account.id}-H3',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'HDFCBANK',
        instrumentName: 'HDFC Bank Ltd.',
        exchangeCode: 'NSE',
        quantity: 70,
        averagePrice: 1795.00,
        currentPrice: 1724.60,
      ),
      BrokerHoldingItem(
        id: '${account.id}-H4',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'INFY',
        instrumentName: 'Infosys Ltd.',
        exchangeCode: 'NSE',
        quantity: 50,
        averagePrice: 1690.00,
        currentPrice: 1862.40,
      ),
      BrokerHoldingItem(
        id: '${account.id}-H5',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'NIFTYBEES',
        instrumentName: 'Nippon India ETF Nifty 50 BeES',
        exchangeCode: 'NSE',
        quantity: 420,
        averagePrice: 244.50,
        currentPrice: 268.40,
      ),
    ];

    final positions = <BrokerPositionItem>[
      BrokerPositionItem(
        id: '${account.id}-P1',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'TATAMOTORS',
        instrumentName: 'Tata Motors Ltd.',
        exchangeCode: 'NSE',
        productType: PositionProductType.intraday,
        buyQuantity: 150,
        sellQuantity: 0,
        averageBuyPrice: 912.40,
        averageSellPrice: 0.0,
        lastTradedPrice: 924.80,
        realizedPnl: 0.0,
      ),
      BrokerPositionItem(
        id: '${account.id}-P2',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'NIFTY26DEC24500CE',
        instrumentName: 'NIFTY 31 DEC 24500 CE',
        exchangeCode: 'NFO',
        productType: PositionProductType.carryForward,
        buyQuantity: 0,
        sellQuantity: 75,
        averageBuyPrice: 0.0,
        averageSellPrice: 142.00,
        lastTradedPrice: 156.50,
        realizedPnl: 0.0,
      ),
      BrokerPositionItem(
        id: '${account.id}-P3',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'SBIN',
        instrumentName: 'State Bank of India',
        exchangeCode: 'NSE',
        productType: PositionProductType.intraday,
        buyQuantity: 120,
        sellQuantity: 120,
        averageBuyPrice: 848.00,
        averageSellPrice: 836.50,
        lastTradedPrice: 839.20,
        realizedPnl: -1380.00,
      ),
      BrokerPositionItem(
        id: '${account.id}-P4',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'ITC',
        instrumentName: 'ITC Ltd.',
        exchangeCode: 'NSE',
        productType: PositionProductType.delivery,
        buyQuantity: 80,
        sellQuantity: 80,
        averageBuyPrice: 468.00,
        averageSellPrice: 492.50,
        lastTradedPrice: 491.00,
        realizedPnl: 1960.00,
      ),
    ];

    final availableMargin = account.availableDemoMargin;
    const usedMargin = 98400.00;
    const collateral = 165000.00;
    final availableBalance = availableMargin + usedMargin - collateral;

    final funds = BrokerFundsSummary(
      brokerAccountId: account.id,
      brokerCode: account.brokerCode,
      brokerName: account.brokerName,
      accountLabel: account.displayLabel,
      availableBalance: availableBalance,
      usedMargin: usedMargin,
      availableMargin: availableMargin,
      collateral: collateral,
      lastSyncedAt: now,
      isSimulated: true,
    );

    return BrokerAccountPortfolioSnapshot(
      account: account,
      holdings: holdings,
      positions: positions,
      funds: funds,
      lastSyncedAt: now,
      isSimulated: true,
    );
  }

  BrokerAccountPortfolioSnapshot _buildSecondaryProfile(
    ConnectedBrokerAccount account,
    DateTime now,
  ) {
    final holdings = <BrokerHoldingItem>[
      BrokerHoldingItem(
        id: '${account.id}-H1',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'ICICIBANK',
        instrumentName: 'ICICI Bank Ltd.',
        exchangeCode: 'NSE',
        quantity: 140,
        averagePrice: 1215.00,
        currentPrice: 1318.40,
      ),
      BrokerHoldingItem(
        id: '${account.id}-H2',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'LT',
        instrumentName: 'Larsen & Toubro Ltd.',
        exchangeCode: 'NSE',
        quantity: 45,
        averagePrice: 3680.00,
        currentPrice: 3592.00,
      ),
      BrokerHoldingItem(
        id: '${account.id}-H3',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'SUNPHARMA',
        instrumentName: 'Sun Pharmaceutical Industries Ltd.',
        exchangeCode: 'BSE',
        quantity: 85,
        averagePrice: 1680.00,
        currentPrice: 1844.50,
      ),
      BrokerHoldingItem(
        id: '${account.id}-H4',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'GOLDBEES',
        instrumentName: 'Nippon India ETF Gold BeES',
        exchangeCode: 'NSE',
        quantity: 900,
        averagePrice: 61.20,
        currentPrice: 65.80,
      ),
    ];

    final positions = <BrokerPositionItem>[
      BrokerPositionItem(
        id: '${account.id}-P1',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'BANKNIFTY26DEC52000PE',
        instrumentName: 'BANKNIFTY 31 DEC 52000 PE',
        exchangeCode: 'NFO',
        productType: PositionProductType.carryForward,
        buyQuantity: 30,
        sellQuantity: 0,
        averageBuyPrice: 410.00,
        averageSellPrice: 0.0,
        lastTradedPrice: 468.00,
        realizedPnl: 0.0,
      ),
      BrokerPositionItem(
        id: '${account.id}-P2',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'AXISBANK',
        instrumentName: 'Axis Bank Ltd.',
        exchangeCode: 'NSE',
        productType: PositionProductType.intraday,
        buyQuantity: 90,
        sellQuantity: 90,
        averageBuyPrice: 1142.00,
        averageSellPrice: 1168.00,
        lastTradedPrice: 1164.50,
        realizedPnl: 2340.00,
      ),
    ];

    final availableMargin = account.availableDemoMargin;
    const usedMargin = 142500.00;
    const collateral = 220000.00;
    final availableBalance = availableMargin + usedMargin - collateral;

    final funds = BrokerFundsSummary(
      brokerAccountId: account.id,
      brokerCode: account.brokerCode,
      brokerName: account.brokerName,
      accountLabel: account.displayLabel,
      availableBalance: availableBalance,
      usedMargin: usedMargin,
      availableMargin: availableMargin,
      collateral: collateral,
      lastSyncedAt: now,
      isSimulated: true,
    );

    return BrokerAccountPortfolioSnapshot(
      account: account,
      holdings: holdings,
      positions: positions,
      funds: funds,
      lastSyncedAt: now,
      isSimulated: true,
    );
  }

  BrokerAccountPortfolioSnapshot _buildTertiaryProfile(
    ConnectedBrokerAccount account,
    DateTime now,
  ) {
    final holdings = <BrokerHoldingItem>[
      BrokerHoldingItem(
        id: '${account.id}-H1',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'BAJFINANCE',
        instrumentName: 'Bajaj Finance Ltd.',
        exchangeCode: 'NSE',
        quantity: 25,
        averagePrice: 7120.00,
        currentPrice: 6895.00,
      ),
      BrokerHoldingItem(
        id: '${account.id}-H2',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'ASIANPAINT',
        instrumentName: 'Asian Paints Ltd.',
        exchangeCode: 'NSE',
        quantity: 40,
        averagePrice: 2810.00,
        currentPrice: 2934.00,
      ),
      BrokerHoldingItem(
        id: '${account.id}-H3',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'LIQUIDBEES',
        instrumentName: 'Nippon India ETF Liquid BeES',
        exchangeCode: 'NSE',
        quantity: 120,
        averagePrice: 1000.00,
        currentPrice: 1000.05,
      ),
    ];

    final positions = <BrokerPositionItem>[
      BrokerPositionItem(
        id: '${account.id}-P1',
        brokerAccountId: account.id,
        isSimulated: true,
        brokerCode: account.brokerCode,
        tradingSymbol: 'RELIANCE',
        instrumentName: 'Reliance Industries Ltd.',
        exchangeCode: 'NSE',
        productType: PositionProductType.intraday,
        buyQuantity: 40,
        sellQuantity: 0,
        averageBuyPrice: 2930.00,
        averageSellPrice: 0.0,
        lastTradedPrice: 2948.50,
        realizedPnl: 0.0,
      ),
    ];

    final availableMargin = account.availableDemoMargin;
    const usedMargin = 62000.00;
    const collateral = 110000.00;
    final availableBalance = availableMargin + usedMargin - collateral;

    final funds = BrokerFundsSummary(
      brokerAccountId: account.id,
      brokerCode: account.brokerCode,
      brokerName: account.brokerName,
      accountLabel: account.displayLabel,
      availableBalance: availableBalance,
      usedMargin: usedMargin,
      availableMargin: availableMargin,
      collateral: collateral,
      lastSyncedAt: now,
      isSimulated: true,
    );

    return BrokerAccountPortfolioSnapshot(
      account: account,
      holdings: holdings,
      positions: positions,
      funds: funds,
      lastSyncedAt: now,
      isSimulated: true,
    );
  }
}

/// Production-path repository supplying empty portfolio snapshots when no
/// holdings/positions are retrieved from the connected broker account.
class EmptyBrokerPortfolioRepository implements BrokerPortfolioRepository {
  EmptyBrokerPortfolioRepository({DateTime Function()? clock})
    : _clock = clock ?? DateTime.now;

  final DateTime Function() _clock;

  @override
  BrokerAccountPortfolioSnapshot? getSnapshotForAccount(
    ConnectedBrokerAccount account,
  ) {
    if (!account.isUsableForOrders) return null;
    return _buildEmptySnapshot(account);
  }

  @override
  Future<BrokerAccountPortfolioSnapshot> fetchPortfolioForAccount(
    ConnectedBrokerAccount account,
  ) async {
    return _buildEmptySnapshot(account);
  }

  BrokerAccountPortfolioSnapshot _buildEmptySnapshot(
    ConnectedBrokerAccount account,
  ) {
    final now = _clock();
    return BrokerAccountPortfolioSnapshot(
      account: account,
      holdings: const <BrokerHoldingItem>[],
      positions: const <BrokerPositionItem>[],
      funds: BrokerFundsSummary(
        brokerAccountId: account.id,
        brokerCode: account.brokerCode,
        brokerName: account.brokerName,
        accountLabel: account.displayLabel,
        availableBalance: 0.0,
        usedMargin: 0.0,
        availableMargin: 0.0,
        collateral: 0.0,
        lastSyncedAt: now,
        hasData: false,
        isSimulated: false,
      ),
      lastSyncedAt: now,
      isSimulated: false,
    );
  }
}
