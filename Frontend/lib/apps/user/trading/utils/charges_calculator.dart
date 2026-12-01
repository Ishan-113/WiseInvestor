import '../models/trading_models.dart';

/// Deterministic statutory charge & brokerage estimator for Indian markets.
///
/// Clearly produces *estimated* values for demonstration preview only.
/// Actual broker/exchange levies depend on executed fill prices and broker plan.
abstract final class ChargesCalculator {
  static double _round2(double value) => double.parse(value.toStringAsFixed(2));

  static OrderChargesEstimate estimateEquity({
    required double orderValue,
    required TradeSide side,
    required ProductType productType,
  }) {
    if (orderValue <= 0) {
      return const OrderChargesEstimate(
        brokerage: 0,
        exchangeCharges: 0,
        stt: 0,
        stampDuty: 0,
        sebiCharges: 0,
        gst: 0,
      );
    }

    final brokerage = productType == ProductType.cnc
        ? 0.0
        : (orderValue * 0.0003).clamp(0.0, 20.0);

    final exchangeCharges = orderValue * 0.0000325;
    final stt = switch (productType) {
      ProductType.cnc => orderValue * 0.001,
      ProductType.mis ||
      ProductType.nrml => side == TradeSide.sell ? orderValue * 0.00025 : 0.0,
    };
    final stampDuty = side == TradeSide.buy
        ? orderValue * (productType == ProductType.cnc ? 0.00015 : 0.00003)
        : 0.0;
    final sebiCharges = orderValue * 0.000001;
    final gst = (brokerage + exchangeCharges + sebiCharges) * 0.18;

    return OrderChargesEstimate(
      brokerage: _round2(brokerage),
      exchangeCharges: _round2(exchangeCharges),
      stt: _round2(stt),
      stampDuty: _round2(stampDuty),
      sebiCharges: _round2(sebiCharges),
      gst: _round2(gst),
    );
  }

  static OrderChargesEstimate estimateStrategy(List<StrategyLegDraft> legs) {
    if (legs.isEmpty) {
      return const OrderChargesEstimate(
        brokerage: 0,
        exchangeCharges: 0,
        stt: 0,
        stampDuty: 0,
        sebiCharges: 0,
        gst: 0,
      );
    }

    var brokerage = 0.0;
    var exchangeCharges = 0.0;
    var stt = 0.0;
    var stampDuty = 0.0;
    var sebiCharges = 0.0;

    for (final leg in legs) {
      final turnover = leg.effectivePrice * leg.totalQuantity;
      if (turnover <= 0) continue;

      // Flat ₹20 simulated estimate per F&O/intraday leg
      brokerage += leg.productType == ProductType.cnc && !leg.isOption
          ? 0.0
          : 20.0;

      if (leg.isOption) {
        exchangeCharges += turnover * 0.0005;
        if (leg.side == TradeSide.sell) {
          stt += turnover * 0.000625;
        } else {
          stampDuty += turnover * 0.00003;
        }
      } else {
        exchangeCharges += turnover * 0.0000325;
        if (leg.side == TradeSide.sell) {
          stt += turnover * 0.00025;
        } else {
          stampDuty += turnover * 0.00003;
        }
      }
      sebiCharges += turnover * 0.000001;
    }

    final gst = (brokerage + exchangeCharges + sebiCharges) * 0.18;

    return OrderChargesEstimate(
      brokerage: _round2(brokerage),
      exchangeCharges: _round2(exchangeCharges),
      stt: _round2(stt),
      stampDuty: _round2(stampDuty),
      sebiCharges: _round2(sebiCharges),
      gst: _round2(gst),
    );
  }
}
