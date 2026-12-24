import '../../../../core/network/api_client.dart';
import '../../shared/api_parsing.dart';
import '../../shared/broker_boundary.dart';

/// Production broker connection repository backed by WiseInvestor Django APIs:
/// - `GET brokers/?include_inactive=true`
/// - `GET brokers/accounts/`
/// - `GET brokers/limits/`
/// - `POST brokers/connect/`
/// - `GET brokers/callback/`
/// - `GET/PATCH/DELETE brokers/accounts/<account_id>/`
/// - `POST brokers/accounts/<account_id>/sync/`
/// - `POST brokers/accounts/<account_id>/reconnect/`
/// - `GET brokers/accounts/<account_id>/events/`
class ApiBrokerConnectionRepository extends BrokerConnectionRepository {
  ApiBrokerConnectionRepository({
    required this._apiClient,
    DateTime Function()? clock,
    this.organizationId,
    this.organizationIdProvider,
  }) : _clock = clock ?? DateTime.now;

  final ApiClient _apiClient;
  final DateTime Function() _clock;

  /// Optional active organization context provider (takes precedence over [organizationId]).
  final int? Function()? organizationIdProvider;

  /// Optional active organization context. The backend expects
  /// `X-Organization-ID`; single-organization users are resolved server-side.
  final int? organizationId;

  final List<BrokerProviderInfo> _brokers = <BrokerProviderInfo>[];
  final List<ConnectedBrokerAccount> _accounts = <ConnectedBrokerAccount>[];
  bool _isLoading = false;
  bool _hasLoaded = false;
  String? _errorMessage;
  BrokerAccountLimits? _accountLimits;
  int? _lastOrganizationId;

  int? get activeOrganizationId =>
      organizationIdProvider?.call() ?? organizationId;

  Map<String, String>? get _organizationHeaders {
    final orgId = activeOrganizationId;
    return orgId == null
        ? null
        : <String, String>{'X-Organization-ID': '$orgId'};
  }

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
  BrokerAccountLimits? get accountLimits => _accountLimits;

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

  void _beginOperation() {
    _isLoading = true;
    _errorMessage = null;
    final currentOrgId = activeOrganizationId;
    if (_lastOrganizationId != currentOrgId) {
      _brokers.clear();
      _accounts.clear();
      _accountLimits = null;
      _hasLoaded = false;
      _lastOrganizationId = currentOrgId;
    }
    notifyListeners();
  }

  @override
  Future<void> refresh() async {
    _beginOperation();

    try {
      final results = await Future.wait<dynamic>(<Future<dynamic>>[
        _apiClient.get(
          'brokers/',
          queryParameters: const <String, String>{'include_inactive': 'true'},
          headers: _organizationHeaders,
        ),
        _apiClient.get('brokers/accounts/', headers: _organizationHeaders),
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
      await _loadLimits();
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

  /// Limits are auxiliary metadata; a failure must not hide the catalog or
  /// connected accounts that already loaded successfully.
  Future<void> _loadLimits() async {
    try {
      final raw = await _apiClient.get(
        'brokers/limits/',
        headers: _organizationHeaders,
      );
      final map = ApiParsing.asMap(raw);
      if (map.isEmpty || !map.containsKey('max_accounts')) return;
      _accountLimits = BrokerAccountLimits(
        maxAccounts: ApiParsing.toInt(map['max_accounts']),
        usedAccounts: ApiParsing.toInt(map['used_accounts']),
        remainingAccounts: ApiParsing.toInt(map['remaining_accounts']),
        canConnect: map['can_connect'] == true,
        planCode: ApiParsing.nonEmptyString(map['plan_code']).isEmpty
            ? null
            : ApiParsing.nonEmptyString(map['plan_code']),
        source: ApiParsing.nonEmptyString(map['source'], fallback: 'DEFAULT'),
      );
    } catch (_) {
      // Keep the previously known limits (if any).
    }
  }

  @override
  Future<ZerodhaSetupInfo> fetchZerodhaSetup({String? accountId}) async {
    _errorMessage = null;
    try {
      final cleanAccountId = accountId?.trim() ?? '';
      final raw = await _apiClient.get(
        'brokers/zerodha/setup/',
        queryParameters: cleanAccountId.isEmpty
            ? null
            : <String, String>{'account_id': cleanAccountId},
        headers: _organizationHeaders,
      );
      final map = ApiParsing.asMap(raw);
      final brokerRaw = ApiParsing.asMap(map['broker']);
      final accountsRaw = ApiParsing.extractList(map['accounts'])
          .map(_mapConnectedAccount)
          .toList(growable: false);
      final selectedRaw = ApiParsing.asMap(map['selected_account']);
      return ZerodhaSetupInfo(
        broker: brokerRaw.isEmpty ? null : _mapBrokerProvider(brokerRaw),
        callbackUrl: ApiParsing.nonEmptyString(map['callback_url']),
        callbackUrlConfigured: map['callback_url_configured'] == true,
        callbackUrlError: ApiParsing.nonEmptyString(map['callback_url_error']),
        developerPortalUrl: ApiParsing.nonEmptyString(
          map['developer_portal_url'],
          fallback: 'https://developers.kite.trade/',
        ),
        docsUrl: ApiParsing.nonEmptyString(
          map['docs_url'],
          fallback: 'https://kite.trade/docs/connect/v3/',
        ),
        accounts: accountsRaw,
        selectedAccount: selectedRaw.isEmpty
            ? null
            : _mapConnectedAccount(selectedRaw),
      );
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to load Zerodha setup details.',
      );
      notifyListeners();
      rethrow;
    }
  }

  @override
  Future<ZerodhaCredentialsSaveResult> saveZerodhaCredentials({
    String? accountId,
    String accountAlias = '',
    String brokerClientId = '',
    required String apiKey,
    required String apiSecret,
  }) async {
    _beginOperation();

    try {
      final cleanAccountId = accountId?.trim() ?? '';
      final body = <String, dynamic>{
        'api_key': apiKey.trim(),
        'api_secret': apiSecret.trim(),
      };
      if (accountAlias.trim().isNotEmpty) {
        body['account_alias'] = accountAlias.trim();
      }
      if (brokerClientId.trim().isNotEmpty) {
        body['broker_client_id'] = brokerClientId.trim().toUpperCase();
      }

      final dynamic raw;
      if (cleanAccountId.isNotEmpty) {
        raw = await _apiClient.put(
          'brokers/accounts/$cleanAccountId/credentials/',
          body: body,
          headers: _organizationHeaders,
        );
      } else {
        raw = await _apiClient.post(
          'brokers/zerodha/credentials/',
          body: body,
          headers: _organizationHeaders,
        );
      }

      final map = ApiParsing.asMap(raw);
      final accountMap = ApiParsing.asMap(map['account']);
      final mapped = _mapConnectedAccount(
        accountMap.isNotEmpty ? accountMap : map,
      );
      _upsertAccount(mapped);
      _hasLoaded = true;
      await _loadLimits();
      return ZerodhaCredentialsSaveResult(
        account: mapped,
        callbackUrl: ApiParsing.nonEmptyString(map['callback_url']),
      );
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to save Zerodha credentials.',
      );
      rethrow;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  @override
  Future<BrokerAuthInitiation> initiateConnection({
    required String brokerCode,
    String? accountId,
    String accountAlias = '',
    String brokerClientId = '',
  }) async {
    _beginOperation();

    try {
      final body = <String, dynamic>{
        'broker_code': brokerCode.trim().toUpperCase(),
      };
      final cleanAccountId = accountId?.trim() ?? '';
      if (cleanAccountId.isNotEmpty) {
        body['account_id'] = int.tryParse(cleanAccountId) ?? cleanAccountId;
      }
      if (accountAlias.trim().isNotEmpty) {
        body['account_alias'] = accountAlias.trim();
      }
      if (brokerClientId.trim().isNotEmpty) {
        body['broker_client_id'] = brokerClientId.trim().toUpperCase();
      }

      final raw = await _apiClient.post(
        'brokers/connect/',
        body: body,
        headers: _organizationHeaders,
      );
      return _mapAuthInitiation(
        ApiParsing.asMap(raw),
        fallbackBrokerCode: brokerCode,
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
  Future<ConnectedBrokerAccount> connectGrowwApproval(
    Map<String, dynamic> details,
  ) async {
    final raw = await _apiClient.post(
      'brokers/groww/approval/connect/',
      body: details,
      headers: _organizationHeaders,
    );
    final account = _mapConnectedAccount(ApiParsing.asMap(raw));
    _upsertAccount(account);
    _hasLoaded = true;
    notifyListeners();
    return account;
  }

  @override
  Future<Map<String, dynamic>> checkGrowwApiIp() async {
    final raw = await _apiClient.post(
      'brokers/groww/approval/ip/',
      body: const <String, dynamic>{},
      headers: _organizationHeaders,
    );
    return ApiParsing.asMap(raw);
  }

  @override
  Future<Map<String, dynamic>> startUpstoxPersonal(
    Map<String, dynamic> details,
  ) async {
    final org = activeOrganizationId;
    final raw = await _apiClient.post(
      'brokers/upstox/personal/start/',
      body: details,
      headers: _organizationHeaders,
    );
    if (activeOrganizationId != org)
      throw StateError('Workspace changed. Restart sign-in.');
    return ApiParsing.asMap(raw);
  }

  @override
  Future<ConnectedBrokerAccount> finishUpstoxPersonal(
    Map<String, dynamic> details,
  ) async {
    final org = activeOrganizationId;
    final raw = await _apiClient.post(
      'brokers/upstox/personal/finish/',
      body: details,
      headers: _organizationHeaders,
    );
    if (activeOrganizationId != org)
      throw StateError('Workspace changed. Restart sign-in.');
    final account = _mapConnectedAccount(ApiParsing.asMap(raw));
    if (account.brokerCode != 'UPSTOX' ||
        !account.personalUpstox ||
        account.supportsOrders ||
        (org != null && account.organizationId != org)) {
      throw StateError('Unexpected personal Upstox account response.');
    }
    _upsertAccount(account);
    _hasLoaded = true;
    notifyListeners();
    return account;
  }

  @override
  Future<Map<String, dynamic>> startDhanConsent(
    Map<String, dynamic> details,
  ) async {
    final raw = await _apiClient.post(
      'brokers/dhan/consent/start/',
      body: details,
      headers: _organizationHeaders,
    );
    return ApiParsing.asMap(raw);
  }

  @override
  Future<ConnectedBrokerAccount> finishDhanConsent(
    Map<String, dynamic> details,
  ) async {
    final raw = await _apiClient.post(
      'brokers/dhan/consent/finish/',
      body: details,
      headers: _organizationHeaders,
    );
    final account = _mapConnectedAccount(ApiParsing.asMap(raw));
    _upsertAccount(account);
    _hasLoaded = true;
    notifyListeners();
    return account;
  }

  @override
  Future<ConnectedBrokerAccount> connectWithCredentials({
    required String brokerCode,
    required String accessToken,
    String? accountId,
    String accountAlias = '',
    String brokerClientId = '',
    String? apiKey,
    String? apiSecret,
    String? requestToken,
    String? brokerPin,
    String? otpCode,
  }) async {
    _beginOperation();

    try {
      final body = <String, dynamic>{
        'broker_code': brokerCode.trim().toUpperCase(),
        if (accessToken.trim().isNotEmpty) 'access_token': accessToken.trim(),
        if (apiKey != null) 'api_key': apiKey.trim(),
        if (apiSecret != null) 'api_secret': apiSecret.trim(),
        if (requestToken != null) 'request_token': requestToken.trim(),
        if (brokerPin != null) 'broker_pin': brokerPin.trim(),
        if (otpCode != null) 'otp_code': otpCode.trim(),
      };
      final cleanAccountId = accountId?.trim() ?? '';
      if (cleanAccountId.isNotEmpty) {
        body['account_id'] = int.tryParse(cleanAccountId) ?? cleanAccountId;
      }
      if (accountAlias.trim().isNotEmpty) {
        body['account_alias'] = accountAlias.trim();
      }
      if (brokerClientId.trim().isNotEmpty) {
        body['broker_client_id'] = brokerClientId.trim();
      }

      final raw = await _apiClient.post(
        'brokers/credentials/connect/',
        body: body,
        headers: _organizationHeaders,
      );
      final mapped = _mapConnectedAccount(ApiParsing.asMap(raw));
      _upsertAccount(mapped);
      _hasLoaded = true;
      await _loadLimits();
      return mapped;
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to connect broker with the supplied credentials.',
      );
      rethrow;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  @override
  Future<BrokerAuthInitiation> initiateReconnect(String accountId) async {
    _beginOperation();

    try {
      final raw = await _apiClient.post(
        'brokers/accounts/$accountId/reconnect/',
        headers: _organizationHeaders,
      );
      final map = ApiParsing.asMap(raw);
      var fallbackBrokerCode = '';
      for (final account in _accounts) {
        if (account.id == accountId) {
          fallbackBrokerCode = account.brokerCode;
          break;
        }
      }
      return _mapAuthInitiation(map, fallbackBrokerCode: fallbackBrokerCode);
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to start broker reconnect authorization.',
      );
      rethrow;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  BrokerAuthInitiation _mapAuthInitiation(
    Map<String, dynamic> map, {
    required String fallbackBrokerCode,
  }) {
    final authUrl = ApiParsing.nonEmptyString(map['authorization_url']);
    final state = ApiParsing.nonEmptyString(map['state']);
    if (authUrl.isEmpty || state.isEmpty) {
      throw const FormatException(
        'Backend did not return an authorization URL and OAuth state.',
      );
    }

    final rawAccountId = ApiParsing.nonEmptyString(map['account_id']);
    final rawCredVersion = map['credential_version'];
    return BrokerAuthInitiation(
      brokerCode: ApiParsing.nonEmptyString(
        map['broker_code'],
        fallback: fallbackBrokerCode.toUpperCase(),
      ),
      brokerName: ApiParsing.nonEmptyString(
        map['broker_name'],
        fallback: fallbackBrokerCode.toUpperCase(),
      ),
      state: state,
      authorizationUrl: authUrl,
      accountId: rawAccountId.isEmpty ? null : rawAccountId,
      credentialVersion: rawCredVersion == null
          ? null
          : ApiParsing.toInt(rawCredVersion),
    );
  }

  @override
  Future<ConnectedBrokerAccount> completeConnectionCallback({
    required String brokerCode,
    required String state,
    required String requestToken,
    String? brokerClientId,
    String? accountAlias,
  }) async {
    _beginOperation();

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
        headers: _organizationHeaders,
      );
      final mapped = _mapConnectedAccount(ApiParsing.asMap(raw));
      _upsertAccount(mapped);
      _hasLoaded = true;
      await _loadLimits();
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
  Future<BrokerSyncResult> syncAccount(String accountId) async {
    _beginOperation();

    try {
      final raw = await _apiClient.post(
        'brokers/accounts/$accountId/sync/',
        headers: _organizationHeaders,
      );
      final map = ApiParsing.asMap(raw);
      final syncedAt = ApiParsing.toDateTime(map['synced_at']) ?? _clock();
      final result = BrokerSyncResult(
        accountId: ApiParsing.nonEmptyString(
          map['account_id'],
          fallback: accountId,
        ),
        brokerCode: ApiParsing.nonEmptyString(map['broker_code']),
        brokerName: ApiParsing.nonEmptyString(map['broker_name']),
        clientId: ApiParsing.nonEmptyString(map['client_id']),
        profileName: ApiParsing.nonEmptyString(map['profile_name']),
        availableCash: ApiParsing.toNullableDouble(
          ApiParsing.asMap(map['funds'])['available_cash'],
        ),
        utilizedMargin: ApiParsing.toNullableDouble(
          ApiParsing.asMap(map['funds'])['utilized_margin'],
        ),
        totalBalance: ApiParsing.toNullableDouble(
          ApiParsing.asMap(map['funds'])['total_balance'],
        ),
        holdingsCount: ApiParsing.toInt(map['holdings_count']),
        positionsCount: ApiParsing.toInt(map['positions_count']),
        syncedAt: syncedAt,
      );

      final idx = _accounts.indexWhere((account) => account.id == accountId);
      if (idx >= 0) {
        _accounts[idx] = _accounts[idx].copyWith(
          lastSyncAt: syncedAt,
          lastSyncStatus: BrokerSyncStatus.ok,
          clearLastSyncError: true,
        );
      }
      return result;
    } catch (error) {
      final idx = _accounts.indexWhere((account) => account.id == accountId);
      if (idx >= 0) {
        _accounts[idx] = _accounts[idx].copyWith(
          lastSyncStatus: BrokerSyncStatus.failed,
          lastSyncError: ApiParsing.friendlyError(
            error,
            fallback: 'Broker sync failed.',
          ),
        );
      }
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to sync broker account.',
      );
      rethrow;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  @override
  Future<ConnectedBrokerAccount> updateAccountSettings(
    String accountId, {
    String? accountAlias,
    bool? syncEnabled,
    bool? isPrimary,
  }) async {
    _beginOperation();

    try {
      final body = <String, dynamic>{};
      if (accountAlias != null) body['account_alias'] = accountAlias.trim();
      if (syncEnabled != null) body['sync_enabled'] = syncEnabled;
      if (isPrimary != null) body['is_primary'] = isPrimary;

      final raw = await _apiClient.patch(
        'brokers/accounts/$accountId/',
        body: body,
        headers: _organizationHeaders,
      );
      final mapped = _mapConnectedAccount(ApiParsing.asMap(raw));
      if (isPrimary == true) {
        for (var index = 0; index < _accounts.length; index++) {
          if (_accounts[index].id != mapped.id && _accounts[index].isPrimary) {
            _accounts[index] = _accounts[index].copyWith(isPrimary: false);
          }
        }
      }
      _upsertAccount(mapped);
      return mapped;
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to update broker account settings.',
      );
      rethrow;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  @override
  Future<String> checkUpstoxRegisteredIp(String accountId) async {
    final raw = await _apiClient.get(
      'brokers/accounts/$accountId/upstox/registered-ip/',
      headers: _organizationHeaders,
    );
    return ApiParsing.nonEmptyString(ApiParsing.asMap(raw)['result']);
  }

  @override
  Future<List<BrokerConnectionEvent>> fetchAccountEvents(
    String accountId,
  ) async {
    _errorMessage = null;
    try {
      final raw = await _apiClient.get(
        'brokers/accounts/$accountId/events/',
        headers: _organizationHeaders,
      );
      return ApiParsing.extractList(raw)
          .map(_mapConnectionEvent)
          .toList(growable: false);
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to load broker account activity.',
      );
      notifyListeners();
      rethrow;
    }
  }

  @override
  Future<void> removeDisconnectedAccount(String accountId) async {
    _beginOperation();
    try {
      await _apiClient.delete(
        'brokers/accounts/$accountId/',
        queryParameters: const {'remove': '1'},
        headers: _organizationHeaders,
      );
      _accounts.removeWhere((account) => account.id == accountId);
    } catch (error) {
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to remove the disconnected broker account.',
      );
      rethrow;
    } finally {
      _isLoading = false;
      notifyListeners();
    }
  }

  @override
  Future<void> disconnectAccount(String accountId) async {
    _beginOperation();

    try {
      final raw = await _apiClient.delete(
        'brokers/accounts/$accountId/',
        headers: _organizationHeaders,
      );
      final map = ApiParsing.asMap(raw);
      final idx = _accounts.indexWhere((account) => account.id == accountId);
      if (idx >= 0) {
        final disconnected = map['id'] != null
            ? _mapConnectedAccount(map)
            : _accounts[idx].copyWith(
                status: BrokerAccountStatus.disconnected,
                disconnectedAt: _clock(),
              );
        _accounts[idx] = disconnected;
        final limits = _accountLimits;
        if (limits != null && limits.usedAccounts > 0) {
          final used = limits.usedAccounts - 1;
          _accountLimits = BrokerAccountLimits(
            maxAccounts: limits.maxAccounts,
            usedAccounts: used,
            remainingAccounts: limits.maxAccounts - used,
            canConnect: used < limits.maxAccounts,
            planCode: limits.planCode,
            source: limits.source,
          );
        }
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
    final adapterReady = map.containsKey('adapter_ready')
        ? map['adapter_ready'] == true
        : isActive;
    final isConfigured = map.containsKey('is_configured')
        ? map['is_configured'] == true
        : (map.containsKey('is_available_for_connection')
              ? map['is_available_for_connection'] == true
              : true);
    final supportsOrders = map['supports_orders'] == true;
    final supportsQuotes = map['supports_quotes'] == true;
    final supportsWebsocket = map['supports_websocket'] == true;
    final supportsFunds = map['supports_funds'] == true;
    final supportsHoldings = map['supports_holdings'] == true;
    final supportsPositions = map['supports_positions'] == true;
    final orgCode = ApiParsing.nonEmptyString(map['organization_code']);
    final docsUrl = ApiParsing.nonEmptyString(map['docs_url']);
    final connectionMode = ApiParsing.nonEmptyString(map['connection_mode']);
    final connectionModeLabel = ApiParsing.nonEmptyString(
      map['connection_mode_label'],
    );
    final supportedExchanges = _parseStringList(map['supported_exchanges']);
    final supportedProducts = _parseStringList(map['supported_products']);
    final setupFields = _parseSetupFields(map['setup_fields']);

    final fallbackTagline = switch (code) {
      'ZERODHA' =>
        supportsOrders
            ? 'Kite Connect (Equity, F&O, Holdings & Orders via Backend OAuth)'
            : 'Portfolio holdings, positions & margins via Kite Connect v3 (Read-only)',
      'MOCK' => 'Backend mock broker adapter for integration validation',
      'UPSTOX' => 'Upstox broker integration slot',
      'ANGELONE' || 'ANGEL_ONE' => 'Angel One SmartAPI broker slot',
      'DHAN' =>
        'Portfolio holdings, positions & margins via DhanHQ v2 (Read-only)',
      _ => 'Backend broker integration',
    };
    final tagline = ApiParsing.nonEmptyString(
      map['tagline'],
      fallback: fallbackTagline,
    );
    final description = ApiParsing.nonEmptyString(map['description']);

    final availabilityNote = !isActive
        ? 'Backend Adapter Inactive'
        : (!adapterReady
              ? 'Adapter Not Ready'
              : (!isConfigured
                    ? 'Configuration Required'
                    : 'Active on Backend'));

    return BrokerProviderInfo(
      brokerCode: code,
      brokerName: name,
      tagline: tagline,
      description: description,
      docsUrl: docsUrl,
      connectionMode: connectionMode,
      connectionModeLabel: connectionModeLabel,
      executionIp: ApiParsing.nonEmptyString(map['execution_ip']),
      authenticationRouteReady: map['authentication_route_ready'] is bool
          ? map['authentication_route_ready'] as bool
          : null,
      personalUpstoxAvailable: map['personal_upstox_available'] == true,
      setupRedirectUrl: ApiParsing.nonEmptyString(map['setup_redirect_url']),
      supportedExchanges: supportedExchanges,
      supportedProducts: supportedProducts,
      setupFields: setupFields,
      isEnabledForDemo: false,
      isActive: isActive,
      isBackendAdapterReady: adapterReady,
      isConfigured: isConfigured,
      supportsOrders: supportsOrders,
      supportsQuotes: supportsQuotes,
      supportsWebsocket: supportsWebsocket,
      supportsFunds: supportsFunds,
      supportsHoldings: supportsHoldings,
      supportsPositions: supportsPositions,
      supportsEquity:
          supportedExchanges.isEmpty ||
          supportedExchanges.contains('NSE') ||
          supportedExchanges.contains('BSE'),
      supportsDerivatives: supportedExchanges.isEmpty
          ? code != 'MUTUAL_FUNDS'
          : (supportedExchanges.contains('NFO') ||
                supportedExchanges.contains('BFO') ||
                supportedExchanges.contains('MCX')),
      organizationCode: orgCode.isEmpty ? null : orgCode,
      availabilityNote: availabilityNote,
      isSimulated: false,
    );
  }

  static List<String> _parseStringList(Object? raw) {
    if (raw is! List) return const <String>[];
    return raw
        .map((item) => item?.toString().trim() ?? '')
        .where((item) => item.isNotEmpty)
        .toList(growable: false);
  }

  static List<BrokerSetupField> _parseSetupFields(Object? raw) {
    if (raw is! List) return const <BrokerSetupField>[];
    final fields = <BrokerSetupField>[];
    for (final entry in raw) {
      final map = ApiParsing.asMap(entry);
      final key = ApiParsing.nonEmptyString(map['key']);
      if (key.isEmpty) continue;
      final fieldType = ApiParsing.nonEmptyString(
        map['field_type'],
        fallback: 'text',
      );
      final lowerKey = key.toLowerCase();
      final inferredSensitive =
          fieldType.trim().toLowerCase() == 'password' ||
          lowerKey.contains('secret') ||
          lowerKey.contains('password') ||
          lowerKey.contains('pin') ||
          lowerKey.contains('totp') ||
          lowerKey.contains('token') ||
          lowerKey.contains('api_key');
      final isSensitive = map.containsKey('is_sensitive')
          ? (map['is_sensitive'] == true ||
                fieldType.trim().toLowerCase() == 'password')
          : inferredSensitive;
      fields.add(
        BrokerSetupField(
          key: key,
          label: ApiParsing.nonEmptyString(map['label'], fallback: key),
          fieldType: fieldType,
          isSensitive: isSensitive,
          required: map['required'] == true,
          hintText: ApiParsing.nonEmptyString(map['placeholder']),
          helpText: ApiParsing.nonEmptyString(map['help_text']),
          defaultValue: isSensitive
              ? ''
              : ApiParsing.nonEmptyString(map['default_value']),
        ),
      );
    }
    return List<BrokerSetupField>.unmodifiable(fields);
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

    final rawStatus = ApiParsing.nonEmptyString(map['status']);
    final BrokerAccountStatus status;
    if (rawStatus.isNotEmpty) {
      status = BrokerAccountStatus.fromBackendCode(rawStatus);
    } else {
      final isConnected = map['is_connected'] == true;
      final isTokenExpired = map['is_token_expired'] == true;
      if (!isConnected) {
        status = BrokerAccountStatus.disconnected;
      } else if (isTokenExpired) {
        status = BrokerAccountStatus.reconnectRequired;
      } else {
        status = BrokerAccountStatus.connected;
      }
    }

    final capabilities = ApiParsing.asMap(map['capabilities']);
    final supportsOrders = capabilities.isEmpty
        ? map['supports_orders'] != false
        : capabilities['orders'] != false;

    final now = _clock();
    final lastSyncError = ApiParsing.nonEmptyString(map['last_sync_error']);
    final lastError = ApiParsing.nonEmptyString(map['last_error']);
    final lastErrorCode = ApiParsing.nonEmptyString(map['last_error_code']);
    final rawOrganizationId = map['organization_id'];
    final maskedApiKey = ApiParsing.nonEmptyString(map['masked_api_key']);
    final rawProfile = ApiParsing.asMap(map['profile']);
    final profile = rawProfile.isEmpty
        ? null
        : ZerodhaAccountProfile(
            userId: ApiParsing.nonEmptyString(rawProfile['user_id']),
            userName: ApiParsing.nonEmptyString(rawProfile['user_name']),
            userShortname: ApiParsing.nonEmptyString(
              rawProfile['user_shortname'],
            ),
            email: ApiParsing.nonEmptyString(rawProfile['email']),
            userType: ApiParsing.nonEmptyString(rawProfile['user_type']),
            exchanges: _parseStringList(rawProfile['exchanges']),
            products: _parseStringList(rawProfile['products']),
          );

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
      availableMargin: ApiParsing.toNullableDouble(map['available_margin']),
      availableDemoMargin: 0.0,
      supportsOrders: supportsOrders,
      supportsAmo: capabilities['amo'] == true,
      isSimulated: brokerCode.toUpperCase() == 'MOCK',
      isPrimary: map['is_primary'] == true,
      syncEnabled: map['sync_enabled'] != false,
      lastSyncStatus: BrokerSyncStatus.fromBackendCode(
        ApiParsing.nonEmptyString(map['last_sync_status']),
      ),
      lastSyncError: lastSyncError.isEmpty ? null : lastSyncError,
      lastError: lastError.isEmpty ? null : lastError,
      lastErrorCode: lastErrorCode.isEmpty ? null : lastErrorCode,
      disconnectedAt: ApiParsing.toDateTime(map['disconnected_at']),
      organizationId: rawOrganizationId == null
          ? null
          : ApiParsing.toInt(rawOrganizationId),
      hasCredentials: map['has_credentials'] == true || maskedApiKey.isNotEmpty,
      personalUpstox: map['personal_upstox'] == true,
      maskedApiKey: maskedApiKey,
      credentialVersion: ApiParsing.toInt(map['credential_version']),
      credentialsConfiguredAt: ApiParsing.toDateTime(
        map['credentials_configured_at'],
      ),
      executionIp: ApiParsing.nonEmptyString(map['execution_ip']),
      profile: (profile == null || profile.isEmpty) ? null : profile,
    );
  }

  BrokerConnectionEvent _mapConnectionEvent(Map<String, dynamic> map) {
    return BrokerConnectionEvent(
      id: ApiParsing.nonEmptyString(map['id']),
      eventType: ApiParsing.nonEmptyString(map['event_type']),
      eventTypeLabel: ApiParsing.nonEmptyString(
        map['event_type_label'],
        fallback: ApiParsing.nonEmptyString(
          map['event_type'],
          fallback: 'Broker event',
        ),
      ),
      detail: ApiParsing.asMap(map['detail']),
      actorEmail: ApiParsing.nonEmptyString(map['actor_email']).isEmpty
          ? null
          : ApiParsing.nonEmptyString(map['actor_email']),
      createdAt: ApiParsing.toDateTime(map['created_at']) ?? _clock(),
    );
  }

  static int _sortBrokers(BrokerProviderInfo a, BrokerProviderInfo b) {
    if (a.brokerCode == 'ZERODHA' && b.brokerCode != 'ZERODHA') return -1;
    if (b.brokerCode == 'ZERODHA' && a.brokerCode != 'ZERODHA') return 1;
    if (a.isAvailableForConnection != b.isAvailableForConnection) {
      return a.isAvailableForConnection ? -1 : 1;
    }
    if (a.isActive != b.isActive) return a.isActive ? -1 : 1;
    return a.brokerName.compareTo(b.brokerName);
  }
}
