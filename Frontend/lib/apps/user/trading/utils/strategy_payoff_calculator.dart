import 'dart:math' as math;

import '../models/trading_models.dart';
import 'charges_calculator.dart';

/// Pure validation and payoff analyzer for multi-leg option & equity strategies.
///
/// Design rule:
/// - Maximum profit and maximum loss are ONLY computed when mathematically
///   valid and bounded for same-underlying, same-expiry option legs.
/// - Whenever upside or downside is unbounded (or legs span mixed expiries /
///   instruments), the corresponding bound is returned as `null` with a clear
///   explanation instead of inventing misleading numbers.
abstract final class StrategyPayoffCalculator {
  static StrategyValidationResult validate(MultiLegStrategyDraft draft) {
    final errors = <String>[];
    final warnings = <String>[];

    if (draft.strategyName.trim().isEmpty) {
      errors.add('Strategy name is required.');
    }

    if (draft.legs.isEmpty) {
      errors.add('Add at least two strategy legs before reviewing.');
      return StrategyValidationResult(errors: errors, warnings: warnings);
    }

    if (draft.legs.length < 2) {
      errors.add(
        'Multi-leg strategy requires at least 2 legs. Use Equity Order for single-instrument orders.',
      );
    }

    final underlyings = <String>{};
    final expiries = <String>{};
    final seenExactKeys = <String>{};

    for (final leg in draft.legs) {
      underlyings.add(leg.underlyingSymbol.toUpperCase());
      if (leg.expiryDate != null && leg.expiryDate!.isNotEmpty) {
        expiries.add(leg.expiryDate!);
      }

      if (leg.lots < 1) {
        errors.add('Leg #${leg.legNumber}: lots must be at least 1.');
      }
      if (leg.lotSize < 1) {
        errors.add('Leg #${leg.legNumber}: lot size must be positive.');
      }
      if (leg.isOption) {
        if (leg.optionType == null) {
          errors.add('Leg #${leg.legNumber}: select Call (CE) or Put (PE).');
        }
        if (leg.strikePrice == null || leg.strikePrice! <= 0) {
          errors.add('Leg #${leg.legNumber}: strike price is required.');
        }
        if (leg.expiryDate == null || leg.expiryDate!.trim().isEmpty) {
          errors.add('Leg #${leg.legNumber}: expiry date is required.');
        }
      }

      if (leg.orderType.requiresLimitPrice) {
        if (leg.limitPrice == null || leg.limitPrice! <= 0) {
          errors.add(
            'Leg #${leg.legNumber}: limit price is required for ${leg.orderType.code} orders.',
          );
        } else if (!_isMultipleOfTick(leg.limitPrice!, 0.05)) {
          errors.add(
            'Leg #${leg.legNumber}: limit price must be a multiple of ₹0.05 tick size.',
          );
        }
      }

      if (leg.orderType.requiresTriggerPrice) {
        if (leg.triggerPrice == null || leg.triggerPrice! <= 0) {
          errors.add(
            'Leg #${leg.legNumber}: trigger price is required for ${leg.orderType.code} orders.',
          );
        } else if (!_isMultipleOfTick(leg.triggerPrice!, 0.05)) {
          errors.add(
            'Leg #${leg.legNumber}: trigger price must be a multiple of ₹0.05 tick size.',
          );
        }
      }

      final key =
          '${leg.tradingSymbol}:${leg.optionType?.code ?? 'EQ'}:${leg.strikePrice ?? 0}:${leg.expiryDate ?? ''}:${leg.side.code}';
      if (!seenExactKeys.add(key)) {
        warnings.add(
          'Leg #${leg.legNumber} duplicates an existing leg with the same contract and direction.',
        );
      }

      // Check opposing identical contracts that cancel out
      final oppositeSide = leg.side == TradeSide.buy
          ? TradeSide.sell
          : TradeSide.buy;
      final oppositeKey =
          '${leg.tradingSymbol}:${leg.optionType?.code ?? 'EQ'}:${leg.strikePrice ?? 0}:${leg.expiryDate ?? ''}:${oppositeSide.code}';
      if (seenExactKeys.contains(oppositeKey)) {
        errors.add(
          'Leg #${leg.legNumber}: simultaneous Buy and Sell on the exact same strike and expiry (${leg.tradingSymbol}) cancels out.',
        );
      }
    }

    if (underlyings.length > 1) {
      warnings.add(
        'Legs span multiple underlyings (${underlyings.join(', ')}). Combined expiry payoff bounds are not computed.',
      );
    }

    if (expiries.length > 1) {
      warnings.add(
        'Legs span multiple expiries (${expiries.join(', ')}). Time-spread payoff bounds depend on volatility and are not shown.',
      );
    }

    return StrategyValidationResult(errors: errors, warnings: warnings);
  }

  static StrategyPayoffAnalysis analyze(MultiLegStrategyDraft draft) {
    var netCashflow = 0.0;
    var grossTurnover = 0.0;

    for (final leg in draft.legs) {
      final value = leg.effectivePrice * leg.totalQuantity;
      grossTurnover += value;
      netCashflow += leg.side == TradeSide.buy ? value : -value;
    }

    final isNetDebit = netCashflow >= 0;
    final netPremiumAmount = netCashflow.abs();
    final estimatedCharges = ChargesCalculator.estimateStrategy(draft.legs);

    if (draft.legs.isEmpty) {
      return StrategyPayoffAnalysis(
        netPremiumAmount: 0,
        isNetDebit: true,
        grossTurnover: 0,
        estimatedCharges: estimatedCharges,
        maxProfit: null,
        maxLoss: null,
        breakevens: const <double>[],
        riskSummary: 'Add legs to inspect strategy risk and payoff bounds.',
        calculationNote: 'No legs configured.',
      );
    }

    final allOptions = draft.legs.every(
      (l) => l.isOption && l.optionType != null && (l.strikePrice ?? 0) > 0,
    );
    final uniqueUnderlyings = draft.legs
        .map((l) => l.underlyingSymbol.toUpperCase())
        .toSet();
    final uniqueExpiries = draft.legs
        .map((l) => l.expiryDate ?? '')
        .where((e) => e.isNotEmpty)
        .toSet();

    if (!allOptions ||
        uniqueUnderlyings.length != 1 ||
        uniqueExpiries.length != 1) {
      return StrategyPayoffAnalysis(
        netPremiumAmount: _round2(netPremiumAmount),
        isNetDebit: isNetDebit,
        grossTurnover: _round2(grossTurnover),
        estimatedCharges: estimatedCharges,
        maxProfit: null,
        maxLoss: null,
        breakevens: const <double>[],
        riskSummary: 'Payoff bounds are omitted because legs do not share a single option underlying and expiry.',
        calculationNote: 'Estimated debit/credit is derived from leg prices; expiry payoff bounds require same-underlying, same-expiry options.',
      );
    }

    // Exact piecewise-linear European option payoff at expiry.
    // Payoff(S) = sum_legs [ sign * qty * intrinsic(S) ] - netCashflow
    // Note: netCashflow = sum(buy cost) - sum(sell credit).
    final strikes = draft.legs.map((l) => l.strikePrice!).toSet().toList()
      ..sort();

    // Asymptotic call slope as S -> +infinity
    var netCallSlope = 0;
    for (final leg in draft.legs) {
      if (leg.optionType == OptionType.ce) {
        netCallSlope +=
            (leg.side == TradeSide.buy ? 1 : -1) * leg.totalQuantity;
      }
    }

    final minStrike = strikes.first;
    final maxStrike = strikes.last;
    final criticalSpots = <double>[
      0.0,
      math.max(0.0, minStrike * 0.5),
      ...strikes,
      maxStrike * 1.5,
      maxStrike * 2.0,
    ]..sort();

    double payoffAt(double spot) {
      var total = -netCashflow;
      for (final leg in draft.legs) {
        final k = leg.strikePrice!;
        final intrinsic = leg.optionType == OptionType.ce
            ? math.max(0.0, spot - k)
            : math.max(0.0, k - spot);
        final sign = leg.side == TradeSide.buy ? 1.0 : -1.0;
        total += sign * leg.totalQuantity * intrinsic;
      }
      return total;
    }

    final values = criticalSpots.map(payoffAt).toList(growable: false);
    final observedMax = values.reduce(math.max);
    final observedMin = values.reduce(math.min);

    // Upside is unbounded if netCallSlope > 0; downside is unbounded if netCallSlope < 0.
    final double? maxProfit = netCallSlope > 0
        ? null
        : _round2(math.max(0.0, observedMax));
    final double? maxLoss = netCallSlope < 0
        ? null
        : (observedMin < 0 ? _round2(observedMin.abs()) : 0.0);

    // Find exact linear-segment breakevens between consecutive critical spots
    final breakevens = <double>[];
    for (var i = 0; i < criticalSpots.length - 1; i++) {
      final s1 = criticalSpots[i];
      final s2 = criticalSpots[i + 1];
      if ((s2 - s1).abs() < 1e-6) continue;
      final p1 = payoffAt(s1);
      final p2 = payoffAt(s2);
      if (p1.abs() < 1e-6) {
        _addUniqueBreakeven(breakevens, s1);
      } else if ((p1 < 0 && p2 > 0) || (p1 > 0 && p2 < 0)) {
        final ratio = p1.abs() / (p1.abs() + p2.abs());
        _addUniqueBreakeven(breakevens, s1 + (s2 - s1) * ratio);
      }
    }

    final String riskSummary;
    if (maxLoss == null && maxProfit != null) {
      riskSummary = 'Uncapped downside risk on sharp upside rallies (net short call exposure). Profit is capped at expiry.';
    } else if (maxProfit == null && maxLoss != null) {
      riskSummary = 'Defined downside risk capped at expiry with uncapped upside potential.';
    } else if (maxProfit == null && maxLoss == null) {
      riskSummary = 'Both upside and downside profiles vary without fixed cap.';
    } else {
      riskSummary = 'Defined-risk strategy: both maximum profit and maximum loss are bounded at expiry (excluding brokerage & taxes).';
    }

    return StrategyPayoffAnalysis(
      netPremiumAmount: _round2(netPremiumAmount),
      isNetDebit: isNetDebit,
      grossTurnover: _round2(grossTurnover),
      estimatedCharges: estimatedCharges,
      maxProfit: maxProfit,
      maxLoss: maxLoss,
      breakevens: breakevens,
      riskSummary: riskSummary,
      calculationNote: 'Calculated from simulated leg premiums at expiry before statutory charges. Not guaranteed execution prices.',
    );
  }

  static void _addUniqueBreakeven(List<double> list, double val) {
    final rounded = _round2(val);
    if (!list.any((existing) => (existing - rounded).abs() < 0.05)) {
      list.add(rounded);
    }
  }

  static bool _isMultipleOfTick(double value, double tickSize) {
    final scaled = (value / tickSize);
    return (scaled - scaled.round()).abs() < 1e-4;
  }

  static double _round2(double value) => double.parse(value.toStringAsFixed(2));
}
