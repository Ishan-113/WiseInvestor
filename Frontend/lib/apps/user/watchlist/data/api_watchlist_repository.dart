import '../../../../core/network/api_client.dart';
import '../../markets/data/market_repository.dart';
import '../../shared/api_parsing.dart';
import 'watchlist_repository.dart';

/// Production watchlist repository wired to Django REST endpoints:
/// - `GET market/watchlists/`
/// - `POST market/watchlists/`
/// - `POST market/watchlists/<id>/instruments/`
/// - `DELETE market/watchlists/<id>/instruments/<instrument-id>/`
class ApiWatchlistRepository extends WatchlistRepository {
  ApiWatchlistRepository({
    required this._apiClient,
    required this._marketRepository,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now;

  final ApiClient _apiClient;
  final MarketRepository _marketRepository;
  final DateTime Function() _clock;

  final List<WatchlistEntry> _entries = <WatchlistEntry>[];
  final Map<String, int> _symbolToInstrumentId = <String, int>{};
  int? _activeWatchlistId;
  bool _isLoading = false;
  bool _hasLoaded = false;
  String? _errorMessage;

  @override
  List<WatchlistEntry> get entries =>
      List<WatchlistEntry>.unmodifiable(_entries);

  @override
  Set<String> get trackedSymbols =>
      _entries.map((e) => e.tradingSymbol).toSet();

  @override
  bool get isLoading => _isLoading;

  @override
  bool get isSimulatedMode => false;

  @override
  bool get supportsRemove => true;

  @override
  String? get errorMessage => _errorMessage;

  @override
  void clearError() {
    if (_errorMessage != null) {
      _errorMessage = null;
      notifyListeners();
    }
  }

  @override
  bool isWatched(String tradingSymbol) {
    final normalized = tradingSymbol.trim().toUpperCase();
    return _entries.any((e) => e.tradingSymbol == normalized);
  }

  @override
  Future<void> load() async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final raw = await _apiClient.get('market/watchlists/');
      final watchlists = ApiParsing.extractList(raw);
      Map<String, dynamic>? selected;
      for (final wl in watchlists) {
        if (wl['is_default'] == true) {
          selected = wl;
          break;
        }
      }
      selected ??= watchlists.isEmpty ? null : watchlists.first;

      _entries.clear();
      _symbolToInstrumentId.clear();

      if (selected != null) {
        _activeWatchlistId = ApiParsing.toInt(selected['id']);
        final now = _clock();
        final items = ApiParsing.extractList(selected['items']);
        for (final item in items) {
          final symbol = ApiParsing.nonEmptyString(item['trading_symbol'])
              .toUpperCase();
          final instId = ApiParsing.toInt(item['instrument']);
          if (symbol.isNotEmpty) {
            _entries.add(
              WatchlistEntry(
                tradingSymbol: symbol,
                addedAt: ApiParsing.toDateTime(item['created_at']) ?? now,
              ),
            );
            if (instId > 0) {
              _symbolToInstrumentId[symbol] = instId;
            }
          }
        }
      } else {
        _activeWatchlistId = null;
      }
      _hasLoaded = true;
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to load watchlist from backend.',
      );
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  @override
  Future<void> addInstrument(String tradingSymbol, {String? notes}) async {
    final normalized = tradingSymbol.trim().toUpperCase();
    if (normalized.isEmpty || isWatched(normalized)) return;

    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      if (!_hasLoaded) {
        await load();
      }
      var watchlistId = _activeWatchlistId;
      if (watchlistId == null || watchlistId <= 0) {
        final created = await _apiClient.post(
          'market/watchlists/',
          body: const <String, dynamic>{
            'name': 'My Watchlist',
            'is_default': true,
          },
        );
        watchlistId = ApiParsing.toInt(ApiParsing.asMap(created)['id']);
        _activeWatchlistId = watchlistId;
      }

      var instrumentId =
          _symbolToInstrumentId[normalized] ??
          _marketRepository.findBySymbol(normalized)?.id;
      if (instrumentId == null || instrumentId <= 0) {
        final searchRaw = await _apiClient.get(
          'instruments/',
          queryParameters: <String, String>{'search': normalized},
        );
        final rows = ApiParsing.extractList(searchRaw);
        for (final row in rows) {
          if (ApiParsing.nonEmptyString(row['trading_symbol']).toUpperCase() ==
              normalized) {
            instrumentId = ApiParsing.toInt(row['id']);
            break;
          }
        }
      }

      if (instrumentId == null || instrumentId <= 0) {
        throw StateError('Instrument $normalized was not found on backend.');
      }

      await _apiClient.post(
        'market/watchlists/$watchlistId/instruments/',
        body: <String, dynamic>{
          'instrument': instrumentId,
          'sequence': _entries.length + 1,
        },
      );
      await load();
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to add $normalized to watchlist.',
      );
      _isLoading = false;
      notifyListeners();
      rethrow;
    }
  }

  @override
  Future<void> removeInstrument(String tradingSymbol) async {
    final normalized = tradingSymbol.trim().toUpperCase();
    final instrumentId = _symbolToInstrumentId[normalized];
    final watchlistId = _activeWatchlistId;
    if (normalized.isEmpty ||
        instrumentId == null ||
        watchlistId == null ||
        !isWatched(normalized)) {
      throw StateError('The selected instrument is no longer in this watchlist.');
    }

    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      await _apiClient.delete(
        'market/watchlists/$watchlistId/instruments/$instrumentId/',
      );
      _entries.removeWhere((entry) => entry.tradingSymbol == normalized);
      _symbolToInstrumentId.remove(normalized);
      _isLoading = false;
      notifyListeners();
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to remove $normalized from watchlist. Please try again.',
      );
      _isLoading = false;
      notifyListeners();
      rethrow;
    }
  }

  @override
  Future<bool> toggleInstrument(String tradingSymbol) async {
    if (isWatched(tradingSymbol)) {
      await removeInstrument(tradingSymbol);
      return true;
    }
    await addInstrument(tradingSymbol);
    return true;
  }
}
