import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../trading/models/trading_models.dart';
import '../models/recommendation_models.dart';

/// Persists user Accept / Decline decisions and per-suggestion selected broker
/// account choices.
///
/// NOTE: Backend currently exposes `GET recommendations/`,
/// `GET recommendations/<id>/`, and `POST recommendations/<id>/execute/`, without
/// server-side `accept` or `decline` endpoints. Decisions are persisted locally
/// per signed-in user via [SharedPreferences] until backend endpoints are added.
abstract class SuggestionDecisionRepository extends ChangeNotifier {
  List<UserSuggestionDecision> get allDecisions;

  UserSuggestionDecision? decisionFor(int recommendationId);

  Future<void> loadForUser(String userKey);

  Future<void> acceptSuggestion(
    WiseRecommendation recommendation, {
    String? brokerAccountId,
  });

  Future<void> declineSuggestion(WiseRecommendation recommendation);

  Future<void> setSelectedBrokerAccount(
    int recommendationId,
    String? brokerAccountId,
  );

  /// True if the user accepted the current version & parameters of [rec].
  bool isAcceptedCurrent(WiseRecommendation rec) {
    final record = decisionFor(rec.id);
    if (record == null || record.decision != SuggestionDecisionType.accepted) {
      return false;
    }
    if (rec.version > record.acceptedVersion) {
      return false;
    }
    if (rec.legs.isNotEmpty &&
        record.acceptedFingerprint.isNotEmpty &&
        record.acceptedFingerprint != rec.parameterFingerprint) {
      return false;
    }
    return true;
  }

  /// True if the user accepted an older version and the researcher materially
  /// updated parameters or incremented `version`, requiring renewed acceptance.
  bool needsRenewedAcceptance(WiseRecommendation rec, DateTime now) {
    if (rec.isCancelled || rec.isExpiredAt(now) || !rec.status.isActionable) {
      return false;
    }
    final record = decisionFor(rec.id);
    if (record == null || record.decision != SuggestionDecisionType.accepted) {
      return false;
    }
    if (rec.version > record.acceptedVersion) {
      return true;
    }
    if (rec.legs.isNotEmpty &&
        record.acceptedFingerprint.isNotEmpty &&
        record.acceptedFingerprint != rec.parameterFingerprint) {
      return true;
    }
    return false;
  }

  /// Resolves the accurate user-facing state combining backend lifecycle and
  /// user acceptance/decline decisions.
  SuggestionEffectiveState resolveState(WiseRecommendation rec, DateTime now) {
    if (rec.isCancelled) return SuggestionEffectiveState.cancelled;
    if (rec.isExpiredAt(now)) return SuggestionEffectiveState.expired;
    if (rec.status == RecommendationStatus.paused) {
      return SuggestionEffectiveState.paused;
    }
    if (rec.status == RecommendationStatus.completed) {
      return SuggestionEffectiveState.closed;
    }

    final record = decisionFor(rec.id);
    if (record != null) {
      if (record.decision == SuggestionDecisionType.declined) {
        return SuggestionEffectiveState.declined;
      }
      if (needsRenewedAcceptance(rec, now)) {
        return SuggestionEffectiveState.updated;
      }
      return SuggestionEffectiveState.accepted;
    }
    return SuggestionEffectiveState.newSuggestion;
  }

  bool matchesFilter(
    WiseRecommendation rec,
    SuggestionFilter filter,
    DateTime now,
  ) {
    final state = resolveState(rec, now);
    return switch (filter) {
      SuggestionFilter.all => true,
      SuggestionFilter.newSuggestions =>
        state == SuggestionEffectiveState.newSuggestion ||
            state == SuggestionEffectiveState.updated,
      SuggestionFilter.accepted => state == SuggestionEffectiveState.accepted,
      SuggestionFilter.declined => state == SuggestionEffectiveState.declined,
      SuggestionFilter.expired => state == SuggestionEffectiveState.expired,
    };
  }
}

/// SharedPreferences-backed decision store scoped to the active user and tenant.
class LocalSuggestionDecisionRepository extends SuggestionDecisionRepository {
  LocalSuggestionDecisionRepository({
    DateTime Function()? clock,
    this._persistToStorage = true,
  }) : _clock = clock ?? DateTime.now;

  final DateTime Function() _clock;
  final bool _persistToStorage;
  final Map<int, UserSuggestionDecision> _decisions =
      <int, UserSuggestionDecision>{};
  String _userKey = '';
  int _loadGeneration = 0;
  bool _isDisposed = false;
  Future<void> _pendingSave = Future<void>.value();
  Future<void>? _pendingLoad;

  @override
  void dispose() {
    _isDisposed = true;
    _loadGeneration++;
    super.dispose();
  }

  static const String _keyPrefix = 'wise_investor.suggestion_decisions.';

  @override
  List<UserSuggestionDecision> get allDecisions {
    final list = _decisions.values.toList()
      ..sort((a, b) => b.decidedAt.compareTo(a.decidedAt));
    return List<UserSuggestionDecision>.unmodifiable(list);
  }

  @override
  UserSuggestionDecision? decisionFor(int recommendationId) =>
      _decisions[recommendationId];

  @override
  Future<void> loadForUser(String userKey) async {
    if (_isDisposed) return;
    final clean = userKey.trim();
    final generation = ++_loadGeneration;
    _userKey = clean;
    _decisions.clear();
    notifyListeners();

    // Missing identity must never fall back to a shared persisted namespace.
    if (!_persistToStorage || clean.isEmpty) {
      _pendingLoad = null;
      return;
    }
    final pending = _readDecisions(clean, generation);
    _pendingLoad = pending;
    await pending;
    if (identical(_pendingLoad, pending)) _pendingLoad = null;
  }

  Future<void> _readDecisions(String clean, int generation) async {
    try {
      await _pendingSave;
      final prefs = await SharedPreferences.getInstance();
      if (_isDisposed || generation != _loadGeneration) return;
      final raw = prefs.getString('$_keyPrefix$clean');
      if (raw != null && raw.trim().isNotEmpty) {
        final decoded = jsonDecode(raw);
        if (decoded is List) {
          for (final entry in decoded) {
            if (entry is Map) {
              final mapped = UserSuggestionDecision.fromJson(
                entry.map((k, v) => MapEntry(k.toString(), v)),
              );
              if (mapped != null) {
                // Mutations wait until the current scope is loaded.
                _decisions[mapped.recommendationId] = mapped;
              }
            }
          }
        }
      }
    } catch (_) {
      // Keep in-memory state if SharedPreferences is unavailable in tests.
    }
    if (!_isDisposed && generation == _loadGeneration) notifyListeners();
  }

  @override
  Future<void> acceptSuggestion(
    WiseRecommendation recommendation, {
    String? brokerAccountId,
  }) async {
    if (_isDisposed) return;
    final pending = _pendingLoad;
    final generation = _loadGeneration;
    if (pending != null) await pending;
    if (_isDisposed || generation != _loadGeneration) return;
    final existing = _decisions[recommendation.id];
    _decisions[recommendation.id] = UserSuggestionDecision(
      recommendationId: recommendation.id,
      recommendationCode: recommendation.recommendationCode,
      decision: SuggestionDecisionType.accepted,
      decidedAt: _clock(),
      acceptedVersion: recommendation.version,
      acceptedFingerprint: recommendation.parameterFingerprint,
      selectedBrokerAccountId:
          brokerAccountId ?? existing?.selectedBrokerAccountId,
      underlyingSymbol: recommendation.underlyingSymbol,
      title: recommendation.title,
    );
    final saved = _save();
    notifyListeners();
    await saved;
  }

  @override
  Future<void> declineSuggestion(WiseRecommendation recommendation) async {
    if (_isDisposed) return;
    final pending = _pendingLoad;
    final generation = _loadGeneration;
    if (pending != null) await pending;
    if (_isDisposed || generation != _loadGeneration) return;
    _decisions[recommendation.id] = UserSuggestionDecision(
      recommendationId: recommendation.id,
      recommendationCode: recommendation.recommendationCode,
      decision: SuggestionDecisionType.declined,
      decidedAt: _clock(),
      acceptedVersion: recommendation.version,
      acceptedFingerprint: recommendation.parameterFingerprint,
      underlyingSymbol: recommendation.underlyingSymbol,
      title: recommendation.title,
    );
    final saved = _save();
    notifyListeners();
    await saved;
  }

  @override
  Future<void> setSelectedBrokerAccount(
    int recommendationId,
    String? brokerAccountId,
  ) async {
    if (_isDisposed) return;
    final pending = _pendingLoad;
    final generation = _loadGeneration;
    if (pending != null) await pending;
    if (_isDisposed || generation != _loadGeneration) return;
    final existing = _decisions[recommendationId];
    if (existing == null) return;
    _decisions[recommendationId] = existing.copyWith(
      selectedBrokerAccountId: brokerAccountId,
      clearBrokerAccount: brokerAccountId == null || brokerAccountId.isEmpty,
    );
    final saved = _save();
    notifyListeners();
    await saved;
  }

  Future<void> _save() {
    if (!_persistToStorage || _isDisposed || _userKey.isEmpty) {
      return Future<void>.value();
    }
    // Capture both key and data before awaiting: a tenant switch must not
    // redirect an in-flight write to the next investor's namespace.
    final key = '$_keyPrefix$_userKey';
    final encoded = jsonEncode(
      _decisions.values.map((d) => d.toJson()).toList(growable: false),
    );
    _pendingSave = _pendingSave.then((_) async {
      try {
        final prefs = await SharedPreferences.getInstance();
        await prefs.setString(key, encoded);
      } catch (_) {
        // Non-fatal in isolated widget tests without SharedPreferences channel.
      }
    });
    return _pendingSave;
  }
}

/// Evaluates whether a suggestion has already been executed (blocking duplicate
/// execution across all broker accounts) or has prior failed attempts requiring
/// explicit broker order status verification before retry.
@immutable
class SuggestionExecutionStatusCheck {
  const SuggestionExecutionStatusCheck({
    this.blockingExecution,
    this.failedExecutions = const <SimulatedStrategyExecution>[],
  });

  /// Non-null when an execution for this suggestion is Pending, Submitted,
  /// Partially Executed, or Completed — preventing duplicate execution across
  /// ALL connected broker accounts.
  final SimulatedStrategyExecution? blockingExecution;

  /// Prior Failed executions when no active/completed execution exists.
  final List<SimulatedStrategyExecution> failedExecutions;

  bool get hasBlockingExecution => blockingExecution != null;

  bool get requiresFailureVerification =>
      blockingExecution == null && failedExecutions.isNotEmpty;

  static SuggestionExecutionStatusCheck evaluate({
    required int recommendationId,
    required List<SimulatedStrategyExecution> executions,
  }) {
    final matching =
        executions.where((e) => e.recommendationId == recommendationId).toList()
          ..sort((a, b) => b.initiatedAt.compareTo(a.initiatedAt));

    SimulatedStrategyExecution? blocking;
    final failed = <SimulatedStrategyExecution>[];

    for (final exec in matching) {
      switch (exec.status) {
        case StrategyExecutionStatus.pending:
        case StrategyExecutionStatus.submitted:
        case StrategyExecutionStatus.partiallyExecuted:
        case StrategyExecutionStatus.completed:
          blocking ??= exec;
        case StrategyExecutionStatus.failed:
          failed.add(exec);
        case StrategyExecutionStatus.cancelled:
          // Cancelled execution has no live/filled position, allow fresh review
          // unless user also wants to inspect history in My Trades.
          break;
      }
    }

    return SuggestionExecutionStatusCheck(
      blockingExecution: blocking,
      failedExecutions: List<SimulatedStrategyExecution>.unmodifiable(failed),
    );
  }
}
