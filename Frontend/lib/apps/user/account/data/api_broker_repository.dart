import '../../../../core/network/api_client.dart';
import '../../shared/api_parsing.dart';
import '../../shared/broker_boundary.dart';

/// Production broker connection repository backed by WiseInvestor Django APIs:
/// - `GET brokers/?include_inactive=true`
/// - `GET brokers/accounts/`
/// - `POST brokers/connect/`
/// - `GET brokers/callback/`
/// - `DELETE brokers/accounts/<account_id>/`
class ApiBrokerConnectionRepository extends BrokerConnectionRepository {
  ApiBrokerConnectionRepository({
    required this._apiClient,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now;

  final ApiClient _apiClient;
  final DateTime Function() _clock;

  final List<BrokerProviderInfo> _brokers = <BrokerProviderInfo>[];
  final List<ConnectedBrokerAccount> _accounts = <ConnectedBrokerAccount>[];
  bool _isLoading = false;
  bool _hasLoaded = false;
  String? _errorMessage;

  @override
  List<BrokerProviderInfo> get availableBrokers =>
      List<BrokerProviderInfo>.unmodifiable(_brokers);

  @override
  List<ConnectedBrokerAccount> get accounts =>
      List<ConnectedBrokerAccount>.unmodifiable(_accounts);

  @override
  List<ConnectedBrokerAccount> get usableAccounts =>
      List<ConnectedBrokerAccount>.unmodifiable(
        _accounts.where((account) => account.isUsableForOrders),
      );

  @override
  bool get isLoading => _isLoading;

  @override
  bool get hasLoaded => _hasLoaded;

  @override
  bool get isSimulatedMode => false;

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
  Future<void> refresh() async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final results = await Future.wait<dynamic>(<Future<dynamic>>[
        _apiClient.get(
          'brokers/',
          queryParameters: const <String, String>{'include_inactive': 'true'},
        ),
        _apiClient.get('brokers/accounts/'),
      ]);

      final parsedBrokers = ApiParsing.extractList(
        results[0],
      ).map(_mapBrokerProvider).toList(growable: false)..sort(_sortBrokers);

      final parsedAccounts = ApiParsing.extractList(results[1])
          .map(_mapConnectedAccount)
          .toList(growable: false);

      _brokers
        ..clear()
        ..addAll(parsedBrokers);
      _accounts
        ..clear()
        ..addAll(parsedAccounts);
      _hasLoaded = true;
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to load broker connections from backend.',
      );
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  @override
  Future<BrokerAuthInitiation> initiateConnection({
    required String brokerCode,
    String accountAlias = '',
    String brokerClientId = '',
  }) async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final body = <String, dynamic>{
        'broker_code': brokerCode.trim().toUpperCase(),
      };
      if (accountAlias.trim().isNotEmpty) {
        body['account_alias'] = accountAlias.trim();
      }
      if (brokerClientId.trim().isNotEmpty) {
        body['broker_client_id'] = brokerClientId.trim().toUpperCase();
      }

      final raw = await _apiClient.post('brokers/connect/', body: body);
      final map = ApiParsing.asMap(raw);
      final authUrl = ApiParsing.nonEmptyString(map['authorization_url']);
      final state = ApiParsing.nonEmptyString(map['state']);
      if (authUrl.isEmpty || state.isEmpty) {
        throw const FormatException(
          'Backend did not return an authorization URL and OAuth state.',
        );
      }

      return BrokerAuthInitiation(
        brokerCode: ApiParsing.nonEmptyString(
          map['broker_code'],
          fallback: brokerCode.toUpperCase(),
        ),
        brokerName: ApiParsing.nonEmptyString(
          map['broker_name'],
          fallback: brokerCode.toUpperCase(),
        ),
        state: state,
        authorizationUrl: authUrl,
      );
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to start broker authorization.',
      );
      rethrow;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  @override
  Future<ConnectedBrokerAccount> completeConnectionCallback({
    required String brokerCode,
    required String state,
    required String requestToken,
    String? brokerClientId,
    String? accountAlias,
  }) async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final params = <String, String>{
        'broker_code': brokerCode.trim().toUpperCase(),
        'state': state.trim(),
        'request_token': requestToken.trim(),
      };
      if (brokerClientId != null && brokerClientId.trim().isNotEmpty) {
        params['client_id'] = brokerClientId.trim().toUpperCase();
      }
      if (accountAlias != null && accountAlias.trim().isNotEmpty) {
        params['account_alias'] = accountAlias.trim();
      }

      final raw = await _apiClient.get(
        'brokers/callback/',
        queryParameters: params,
      );
      final mapped = _mapConnectedAccount(ApiParsing.asMap(raw));
      _upsertAccount(mapped);
      _hasLoaded = true;
      return mapped;
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to complete broker callback verification.',
      );
      rethrow;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  @override
  Future<ConnectedBrokerAccount> connectAccount({
    required String brokerCode,
    required String accountAlias,
    required String brokerClientId,
  }) async {
    const message =
        'Use the backend-mediated OAuth authorization flow to connect a broker account.';
    _errorMessage = message;
    notifyListeners();
    throw StateError(message);
  }

  @override
  Future<ConnectedBrokerAccount> reconnectAccount(String accountId) async {
    const message =
        'Reconnect requires re-authorizing with the broker via backend OAuth.';
    _errorMessage = message;
    notifyListeners();
    throw StateError(message);
  }

  @override
  Future<void> disconnectAccount(String accountId) async {
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      await _apiClient.delete('brokers/accounts/$accountId/');
      final idx = _accounts.indexWhere((a) => a.id == accountId);
      if (idx >= 0) {
        _accounts[idx] = _accounts[idx].copyWith(
          status: BrokerAccountStatus.disconnected,
        );
      }
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to disconnect broker account.',
      );
      rethrow;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  void _upsertAccount(ConnectedBrokerAccount account) {
    final idx = _accounts.indexWhere((a) => a.id == account.id);
    if (idx >= 0) {
      _accounts[idx] = account;
    } else {
      _accounts.insert(0, account);
    }
  }

  BrokerProviderInfo _mapBrokerProvider(Map<String, dynamic> map) {
    final code = ApiParsing.nonEmptyString(map['broker_code']).toUpperCase();
    final name = ApiParsing.nonEmptyString(map['broker_name'], fallback: code);
    final isActive = map['is_active'] == true;
    final supportsOrders = map['supports_orders'] == true;
    final supportsQuotes = map['supports_quotes'] == true;
    final supportsWebsocket = map['supports_websocket'] == true;
    final orgCode = ApiParsing.nonEmptyString(map['organization_code']);

    final tagline = switch (code) {
      'ZERODHA' =>
        'Kite Connect (Equity, F&O, Holdings & Orders via Backend OAuth)',
      'MOCK' => 'Backend mock broker adapter for integration validation',
      'UPSTOX' => 'Upstox broker integration slot',
      'ANGELONE' || 'ANGEL_ONE' => 'Angel One SmartAPI broker slot',
      'DHAN' => 'Dhan broker integration slot',
      _ => 'Backend broker integration',
    };

    final availabilityNote = isActive
        ? 'Active on Backend'
        : 'Backend Adapter Inactive';

    return BrokerProviderInfo(
      brokerCode: code,
      brokerName: name,
      tagline: tagline,
      isEnabledForDemo: false,
      isActive: isActive,
      isBackendAdapterReady: isActive,
      supportsOrders: supportsOrders,
      supportsQuotes: supportsQuotes,
      supportsWebsocket: supportsWebsocket,
      supportsEquity: true,
      supportsDerivatives: code != 'MUTUAL_FUNDS',
      organizationCode: orgCode.isEmpty ? null : orgCode,
      availabilityNote: availabilityNote,
      isSimulated: false,
    );
  }

  ConnectedBrokerAccount _mapConnectedAccount(Map<String, dynamic> map) {
    final broker = ApiParsing.asMap(map['broker']);
    final brokerCode = ApiParsing.nonEmptyString(
      broker['broker_code'],
      fallback: ApiParsing.nonEmptyString(
        map['broker_code'],
        fallback: 'BROKER',
      ),
    ).toUpperCase();
    final brokerName = ApiParsing.nonEmptyString(
      broker['broker_name'],
      fallback: brokerCode == 'ZERODHA' ? 'Zerodha' : brokerCode,
    );

    final isConnected = map['is_connected'] == true;
    final isTokenExpired = map['is_token_expired'] == true;
    final BrokerAccountStatus status;
    if (!isConnected) {
      status = BrokerAccountStatus.disconnected;
    } else if (isTokenExpired) {
      status = BrokerAccountStatus.reconnectRequired;
    } else {
      status = BrokerAccountStatus.connected;
    }

    final now = _clock();
    return ConnectedBrokerAccount(
      id: ApiParsing.nonEmptyString(map['id']),
      brokerCode: brokerCode,
      brokerName: brokerName,
      brokerClientId: ApiParsing.nonEmptyString(map['broker_client_id']),
      accountAlias: ApiParsing.nonEmptyString(map['account_alias']),
      status: status,
      lastAuthenticatedAt:
          ApiParsing.toDateTime(map['last_authenticated_at']) ??
          ApiParsing.toDateTime(map['created_at']) ??
          now,
      lastSyncAt:
          ApiParsing.toDateTime(map['last_sync_at']) ??
          ApiParsing.toDateTime(map['last_authenticated_at']) ??
          now,
      tokenExpiry: ApiParsing.toDateTime(map['token_expiry']),
      availableMargin: null,
      availableDemoMargin: 0.0,
      isSimulated: false,
    );
  }

  static int _sortBrokers(BrokerProviderInfo a, BrokerProviderInfo b) {
    if (a.brokerCode == 'ZERODHA' && b.brokerCode != 'ZERODHA') return -1;
    if (b.brokerCode == 'ZERODHA' && a.brokerCode != 'ZERODHA') return 1;
    if (a.isActive != b.isActive) return a.isActive ? -1 : 1;
    return a.brokerName.compareTo(b.brokerName);
  }
}
