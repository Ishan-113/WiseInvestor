import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Independent Watchlist domain entry (strictly decoupled from broker Holdings).
@immutable
class WatchlistEntry {
  const WatchlistEntry({
    required this.tradingSymbol,
    required this.addedAt,
    this.notes,
  });

  final String tradingSymbol;
  final DateTime addedAt;
  final String? notes;
}

/// Repository abstraction for personal watchlists.
///
/// Future Backend Integration Boundary:
/// - `GET /api/v1/market/watchlists/` -> fetch server watchlists
/// - `POST /api/v1/market/watchlists/` -> create watchlist
/// - `POST /api/v1/market/watchlists/<id>/instruments/` -> add instrument
/// - Note: Backend currently lacks a `DELETE` endpoint to remove instruments
///   from a watchlist (documented as missing backend capability).
abstract class WatchlistRepository extends ChangeNotifier {
  List<WatchlistEntry> get entries;

  Set<String> get trackedSymbols;

  bool get isLoading => false;

  bool get isSimulatedMode => false;

  bool get supportsRemove => true;

  String? get errorMessage => null;

  bool isWatched(String tradingSymbol);

  Future<void> load();

  Future<void> addInstrument(String tradingSymbol, {String? notes});

  Future<void> removeInstrument(String tradingSymbol);

  Future<bool> toggleInstrument(String tradingSymbol);

  void clearError() {}
}

/// Session + local persistence Watchlist repository using [SharedPreferences]
/// when available, with safe in-memory fallback for isolated tests.
class LocalWatchlistRepository extends WatchlistRepository {
  LocalWatchlistRepository({
    List<String>? initialSymbols,
    Future<SharedPreferences> Function()? preferencesLoader,
    DateTime Function()? clock,
    this.enablePersistence = true,
  }) : _preferencesLoader = preferencesLoader ?? SharedPreferences.getInstance,
       _clock = clock ?? DateTime.now {
    final seed = initialSymbols ?? defaultDemoSymbols;
    final now = _clock();
    for (final sym in seed) {
      final normalized = sym.trim().toUpperCase();
      if (normalized.isNotEmpty &&
          !_entries.any((e) => e.tradingSymbol == normalized)) {
        _entries.add(WatchlistEntry(tradingSymbol: normalized, addedAt: now));
      }
    }
  }

  static const String preferenceKey = 'wiseinvestor.user.demo_watchlist.v1';

  static const List<String> defaultDemoSymbols = <String>[
    'RELIANCE',
    'TCS',
    'HDFCBANK',
    'INFY',
    'NIFTYBEES',
  ];

  final Future<SharedPreferences> Function() _preferencesLoader;
  final DateTime Function() _clock;
  final bool enablePersistence;
  final List<WatchlistEntry> _entries = <WatchlistEntry>[];
  bool _hasLoaded = false;

  @override
  bool get isSimulatedMode => true;

  @override
  List<WatchlistEntry> get entries =>
      List<WatchlistEntry>.unmodifiable(_entries);

  @override
  Set<String> get trackedSymbols =>
      _entries.map((e) => e.tradingSymbol).toSet();

  @override
  bool isWatched(String tradingSymbol) {
    final normalized = tradingSymbol.trim().toUpperCase();
    return _entries.any((e) => e.tradingSymbol == normalized);
  }

  @override
  Future<void> load() async {
    if (_hasLoaded || !enablePersistence) return;
    _hasLoaded = true;
    try {
      final prefs = await _preferencesLoader();
      final saved = prefs.getStringList(preferenceKey);
      if (saved != null) {
        final now = _clock();
        _entries
          ..clear()
          ..addAll(
            saved
                .map((s) => s.trim().toUpperCase())
                .where((s) => s.isNotEmpty)
                .toSet()
                .map((s) => WatchlistEntry(tradingSymbol: s, addedAt: now)),
          );
        notifyListeners();
      }
    } catch (_) {
      // Ignore storage errors and retain in-memory demonstration list.
    }
  }

  @override
  Future<void> addInstrument(String tradingSymbol, {String? notes}) async {
    final normalized = tradingSymbol.trim().toUpperCase();
    if (normalized.isEmpty || isWatched(normalized)) return;

    _entries.insert(
      0,
      WatchlistEntry(
        tradingSymbol: normalized,
        addedAt: _clock(),
        notes: notes,
      ),
    );
    notifyListeners();
    await _persist();
  }

  @override
  Future<void> removeInstrument(String tradingSymbol) async {
    final normalized = tradingSymbol.trim().toUpperCase();
    final beforeLen = _entries.length;
    _entries.removeWhere((e) => e.tradingSymbol == normalized);
    if (_entries.length != beforeLen) {
      notifyListeners();
      await _persist();
    }
  }

  @override
  Future<bool> toggleInstrument(String tradingSymbol) async {
    if (isWatched(tradingSymbol)) {
      await removeInstrument(tradingSymbol);
      return false;
    } else {
      await addInstrument(tradingSymbol);
      return true;
    }
  }

  Future<void> _persist() async {
    if (!enablePersistence) return;
    try {
      final prefs = await _preferencesLoader();
      await prefs.setStringList(
        preferenceKey,
        _entries.map((e) => e.tradingSymbol).toList(growable: false),
      );
    } catch (_) {
      // Safe fallback when SharedPreferences is unavailable.
    }
  }
}

/// Empty production watchlist fallback when no backend client is available.
class EmptyWatchlistRepository extends WatchlistRepository {
  EmptyWatchlistRepository();

  @override
  List<WatchlistEntry> get entries => const <WatchlistEntry>[];

  @override
  Set<String> get trackedSymbols => const <String>{};

  @override
  bool isWatched(String tradingSymbol) => false;

  @override
  Future<void> load() async {}

  @override
  Future<void> addInstrument(String tradingSymbol, {String? notes}) async {}

  @override
  Future<void> removeInstrument(String tradingSymbol) async {}

  @override
  Future<bool> toggleInstrument(String tradingSymbol) async => false;
}
