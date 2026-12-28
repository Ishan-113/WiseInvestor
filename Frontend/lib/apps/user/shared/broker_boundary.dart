import 'package:flutter/foundation.dart';

/// Broker-independent execution & account adapter boundary for the User App.
///
/// Design rules:
/// - UI and trading repositories depend only on these canonical abstractions,
///   never on Zerodha-specific SDK types or secrets.
/// - Broker authentication, API keys, secrets, and access tokens stay strictly
///   on the Django Backend (`apps/brokers` and `integrations/brokers`).
/// - Backend endpoints used by real repository wiring:
///   - `GET brokers/?include_inactive=true`
///   - `POST brokers/connect/`
///   - `GET brokers/callback/`
///   - `GET brokers/accounts/`
///   - `DELETE brokers/accounts/<account_id>/`
///   - `GET brokers/accounts/<account_id>/funds/`
enum BrokerConnectionState {
  simulatedDemo('Simulated Trading', 'Local simulation — no broker connected'),
  disconnected('Not Connected', 'Connect a supported broker via Backend'),
  connected('Connected', 'Authenticated via WiseInvestor Backend');

  const BrokerConnectionState(this.label, this.description);

  final String label;
  final String description;
}

/// Lifecycle status of a user's linked broker account, aligned with Backend
/// `UserBrokerAccount.Status`.
///
/// The backend `status` field is authoritative. Older payloads that only send
/// `is_connected`/`is_token_expired` are mapped to the closest equivalent by
/// [ApiBrokerConnectionRepository].
enum BrokerAccountStatus {
  pending('Pending', 'Broker authorization is pending'),
  connected('Connected', 'Authenticated broker session ready'),
  reconnectRequired(
    'Reconnect Required',
    'Broker session expired — reconnect before syncing or executing orders',
  ),
  disconnected('Disconnected', 'Account disconnected'),
  error(
    'Error',
    'Broker connection reported an error — reconnect or contact support',
  );

  const BrokerAccountStatus(this.label, this.description);

  final String label;
  final String description;

  bool get isUsableForOrders => this == BrokerAccountStatus.connected;

  static BrokerAccountStatus fromBackendCode(String? value) {
    return switch ((value ?? '').trim().toUpperCase()) {
      'PENDING' => BrokerAccountStatus.pending,
      'CONNECTED' => BrokerAccountStatus.connected,
      'RECONNECT_REQUIRED' => BrokerAccountStatus.reconnectRequired,
      'DISCONNECTED' => BrokerAccountStatus.disconnected,
      'ERROR' => BrokerAccountStatus.error,
      _ => BrokerAccountStatus.disconnected,
    };
  }

  String labelFor({required bool isSimulated}) {
    if (!isSimulated) return label;
    return switch (this) {
      BrokerAccountStatus.pending => 'Pending (Simulated)',
      BrokerAccountStatus.connected => 'Connected (Simulated)',
      BrokerAccountStatus.reconnectRequired => 'Reconnect Required (Simulated)',
      BrokerAccountStatus.disconnected => 'Disconnected',
      BrokerAccountStatus.error => 'Error (Simulated)',
    };
  }

  String descriptionFor({required bool isSimulated}) {
    if (!isSimulated) return description;
    return switch (this) {
      BrokerAccountStatus.pending => 'Simulated authorization pending',
      BrokerAccountStatus.connected =>
        'Active simulated session ready for review',
      BrokerAccountStatus.reconnectRequired =>
        'Simulated session expired — reconnect before placing orders',
      BrokerAccountStatus.disconnected => 'Account disconnected',
      BrokerAccountStatus.error =>
        'Simulated broker error — reconnect to continue',
    };
  }
}

/// Last known sync outcome for a linked broker account.
enum BrokerSyncStatus {
  never('Never synced'),
  ok('Sync succeeded'),
  failed('Sync failed');

  const BrokerSyncStatus(this.label);

  final String label;

  static BrokerSyncStatus fromBackendCode(String? value) {
    return switch ((value ?? '').trim().toUpperCase()) {
      'OK' => BrokerSyncStatus.ok,
      'FAILED' => BrokerSyncStatus.failed,
      _ => BrokerSyncStatus.never,
    };
  }
}

/// Field descriptor for rendering dynamic broker setup forms.
@immutable
class BrokerSetupField {
  const BrokerSetupField({
    required this.key,
    required this.label,
    this.fieldType = 'text',
    this.isSensitive = false,
    this.required = false,
    this.hintText = '',
    this.helpText = '',
    this.defaultValue = '',
  });

  final String key;
  final String label;
  final String fieldType;
  final bool isSensitive;
  final bool required;
  final String hintText;
  final String helpText;
  final String defaultValue;
}

/// Supported broker provider catalog model aligned with Backend `BrokerSerializer`.
@immutable
class BrokerProviderInfo {
  const BrokerProviderInfo({
    required this.brokerCode,
    required this.brokerName,
    required this.tagline,
    this.isEnabledForDemo = false,
    this.isActive = false,
    this.isBackendAdapterReady = false,
    this.isConfigured = true,
    this.supportsOrders = true,
    this.supportsQuotes = true,
    this.supportsWebsocket = false,
    this.supportsFunds = false,
    this.supportsHoldings = false,
    this.supportsPositions = false,
    this.supportsEquity = true,
    this.supportsDerivatives = true,
    this.organizationCode,
    this.description = '',
    this.docsUrl = '',
    this.connectionMode = '',
    this.connectionModeLabel = '',
    this.executionIp = '',
    this.authenticationRouteReady,
    this.personalUpstoxAvailable = false,
    this.setupRedirectUrl = '',
    this.supportedExchanges = const <String>[],
    this.supportedProducts = const <String>[],
    this.setupFields = const <BrokerSetupField>[],
    this.availabilityNote = 'Backend Adapter Status Unknown',
    this.isSimulated = false,
  });

  final String brokerCode;
  final String brokerName;
  final String tagline;
  final bool isEnabledForDemo;
  final bool isActive;
  final bool isBackendAdapterReady;
  final bool isConfigured;
  final bool supportsOrders;
  final bool supportsQuotes;
  final bool supportsWebsocket;
  final bool supportsFunds;
  final bool supportsHoldings;
  final bool supportsPositions;
  final bool supportsEquity;
  final bool supportsDerivatives;
  final String? organizationCode;
  final String description;
  final String docsUrl;
  final String connectionMode;
  final String connectionModeLabel;
  final String executionIp;
  final bool? authenticationRouteReady;
  final bool personalUpstoxAvailable;
  final String setupRedirectUrl;
  final List<String> supportedExchanges;
  final List<String> supportedProducts;
  final List<BrokerSetupField> setupFields;
  final String availabilityNote;
  final bool isSimulated;

  String get orderReadinessLabel =>
      supportsOrders ? 'Orders supported' : _pendingOrderLabel(brokerCode);

  bool get isCredentialsMode =>
      connectionMode.trim().toUpperCase() == 'CREDENTIALS';

  bool get isAvailableForConnection => isSimulated
      ? isEnabledForDemo
      : isActive && isBackendAdapterReady && isConfigured;

  List<BrokerSetupField> get effectiveSetupFields {
    if (setupFields.isNotEmpty) return setupFields;
    return <BrokerSetupField>[
      const BrokerSetupField(
        key: 'account_alias',
        label: 'Account Alias',
        required: false,
        hintText: 'e.g. Primary Equity, Family Account',
        helpText: 'Friendly display name for distinguishing linked accounts.',
      ),
      BrokerSetupField(
        key: 'broker_client_id',
        label: '$brokerName Client ID',
        required: false,
        hintText: 'Optional client ID / UCC',
      ),
    ];
  }
}

/// Backend authorization initiation payload returned by `POST brokers/connect/`.
@immutable
class BrokerAuthInitiation {
  const BrokerAuthInitiation({
    required this.brokerCode,
    required this.brokerName,
    required this.state,
    required this.authorizationUrl,
    this.accountId,
    this.credentialVersion,
  });

  final String brokerCode;
  final String brokerName;
  final String state;
  final String authorizationUrl;
  final String? accountId;
  final int? credentialVersion;
}

/// Non-sensitive identity/profile metadata returned by Zerodha Kite Connect.
@immutable
class ZerodhaAccountProfile {
  const ZerodhaAccountProfile({
    this.userId = '',
    this.userName = '',
    this.userShortname = '',
    this.email = '',
    this.userType = '',
    this.exchanges = const <String>[],
    this.products = const <String>[],
  });

  final String userId;
  final String userName;
  final String userShortname;
  final String email;
  final String userType;
  final List<String> exchanges;
  final List<String> products;

  bool get isEmpty =>
      userId.isEmpty &&
      userName.isEmpty &&
      userShortname.isEmpty &&
      email.isEmpty &&
      exchanges.isEmpty &&
      products.isEmpty;
}

/// Setup status and trusted callback URL for per-user Zerodha Kite Connect.
@immutable
class ZerodhaSetupInfo {
  const ZerodhaSetupInfo({
    this.broker,
    required this.callbackUrl,
    required this.callbackUrlConfigured,
    this.callbackUrlError = '',
    this.developerPortalUrl = 'https://developers.kite.trade/',
    this.docsUrl = 'https://kite.trade/docs/connect/v3/',
    this.accounts = const <ConnectedBrokerAccount>[],
    this.selectedAccount,
  });

  final BrokerProviderInfo? broker;
  final String callbackUrl;
  final bool callbackUrlConfigured;
  final String callbackUrlError;
  final String developerPortalUrl;
  final String docsUrl;
  final List<ConnectedBrokerAccount> accounts;
  final ConnectedBrokerAccount? selectedAccount;
}

/// Response payload when saving per-user Zerodha API Key & Secret.
@immutable
class ZerodhaCredentialsSaveResult {
  const ZerodhaCredentialsSaveResult({
    required this.account,
    this.callbackUrl = '',
  });

  final ConnectedBrokerAccount account;
  final String callbackUrl;
}

/// Plan allowance and current usage for linked broker accounts, aligned with
/// Backend `BrokerAccountLimitSerializer`.
@immutable
class BrokerAccountLimits {
  const BrokerAccountLimits({
    required this.maxAccounts,
    required this.usedAccounts,
    required this.remainingAccounts,
    required this.canConnect,
    required this.source,
    this.planCode,
  });

  final int maxAccounts;
  final int usedAccounts;
  final int remainingAccounts;
  final bool canConnect;
  final String? planCode;
  final String source;

  String get usageLabel => '$usedAccounts of $maxAccounts accounts used';

  String get planLabel {
    final code = planCode?.trim();
    if (code == null || code.isEmpty) return 'Default allowance';
    return 'Plan $code';
  }
}

/// Result of a broker portfolio sync request, aligned with the Backend sync
/// endpoint payload.
@immutable
class BrokerSyncResult {
  const BrokerSyncResult({
    required this.accountId,
    required this.brokerCode,
    required this.brokerName,
    this.clientId = '',
    this.profileName = '',
    this.availableCash,
    this.utilizedMargin,
    this.totalBalance,
    required this.holdingsCount,
    required this.positionsCount,
    required this.syncedAt,
  });

  final String accountId;
  final String brokerCode;
  final String brokerName;
  final String clientId;
  final String profileName;
  final double? availableCash;
  final double? utilizedMargin;
  final double? totalBalance;
  final int holdingsCount;
  final int positionsCount;
  final DateTime syncedAt;
}

/// Append-only audit event for one broker account, aligned with Backend
/// `BrokerConnectionEventSerializer`.
@immutable
class BrokerConnectionEvent {
  const BrokerConnectionEvent({
    required this.id,
    required this.eventType,
    required this.eventTypeLabel,
    required this.createdAt,
    this.detail = const <String, dynamic>{},
    this.actorEmail,
  });

  final String id;
  final String eventType;
  final String eventTypeLabel;
  final DateTime createdAt;
  final Map<String, dynamic> detail;
  final String? actorEmail;
}

/// Connected user broker account model aligned with Backend
/// `UserBrokerAccountSerializer`, supporting multiple brokers and multiple
/// accounts per user.
@immutable
class ConnectedBrokerAccount {
  const ConnectedBrokerAccount({
    required this.id,
    required this.brokerCode,
    required this.brokerName,
    required this.brokerClientId,
    required this.accountAlias,
    required this.status,
    required this.lastAuthenticatedAt,
    required this.lastSyncAt,
    this.tokenExpiry,
    this.availableMargin,
    this.availableDemoMargin = 0.0,
    this.supportsOrders = true,
    this.manualOrderReviewAllowed = false,
    this.supportsAmo = false,
    this.personalUpstox = false,
    this.isSimulated = false,
    this.isPrimary = false,
    this.syncEnabled = true,
    this.lastSyncStatus = BrokerSyncStatus.never,
    this.lastSyncError,
    this.lastError,
    this.lastErrorCode,
    this.disconnectedAt,
    this.organizationId,
    this.hasCredentials = false,
    this.maskedApiKey = '',
    this.credentialVersion = 0,
    this.credentialsConfiguredAt,
    this.executionIp = '',
    this.profile,
  });

  final String id;
  final String brokerCode;
  final String brokerName;
  final String brokerClientId;
  final String accountAlias;
  final BrokerAccountStatus status;
  final DateTime lastAuthenticatedAt;
  final DateTime lastSyncAt;
  final DateTime? tokenExpiry;
  final double? availableMargin;
  final double availableDemoMargin;
  final bool supportsOrders;
  final bool manualOrderReviewAllowed;
  final bool supportsAmo;
  final bool personalUpstox;
  final bool isSimulated;
  final bool isPrimary;
  final bool syncEnabled;
  final BrokerSyncStatus lastSyncStatus;
  final String? lastSyncError;
  final String? lastError;
  final String? lastErrorCode;
  final DateTime? disconnectedAt;
  final int? organizationId;
  final bool hasCredentials;
  final String maskedApiKey;
  final int credentialVersion;
  final DateTime? credentialsConfiguredAt;
  final String executionIp;
  final ZerodhaAccountProfile? profile;

  double? get marginIfKnown =>
      availableMargin ?? (isSimulated ? availableDemoMargin : null);

  bool get isZerodha => brokerCode.trim().toUpperCase() == 'ZERODHA';

  bool get hasPendingClientId =>
      brokerClientId.trim().toUpperCase().startsWith('PENDING-');

  String get displayClientId => hasPendingClientId ? '' : brokerClientId.trim();

  bool get isConfiguredPendingLogin =>
      !isSimulated && hasCredentials && status == BrokerAccountStatus.pending;

  bool get isUsableForOrders => status.isUsableForOrders && supportsOrders;

  String get orderReadinessLabel {
    if (status == BrokerAccountStatus.reconnectRequired)
      return 'Reconnect to trade';
    if (status != BrokerAccountStatus.connected) return 'Connect to trade';
    if (isUsableForOrders) return 'Order review available';
    return _pendingOrderLabel(brokerCode);
  }

  String get orderReadinessMessage {
    if (status != BrokerAccountStatus.connected) return status.description;
    if (isUsableForOrders)
      return 'You can review and personally confirm an order.';
    return switch (brokerCode.trim().toUpperCase()) {
      'ZERODHA' || 'DHAN' =>
        executionIp.isEmpty
            ? 'Assign and register a static IP, then verify the account trading route.'
            : 'Your assigned IP needs a verified account trading route.',
      'SHOONYA' || 'ANGELONE' || 'ANGEL_ONE' => 'Broker trading authorization and an approved, verified order route are required.',
      'GROWW' || 'ALICEBLUE' => 'Portfolio connected; the executable order integration is not enabled yet.',
      'UPSTOX' =>
        personalUpstox
            ? 'The personal pilot supports portfolio access only; hosted trading requires approval.'
            : 'Approved hosted trading authorization and a verified order route are required.',
      _ => 'The backend has not confirmed order eligibility for this account.',
    };
  }

  bool get canSync => status == BrokerAccountStatus.connected;

  bool get needsReconnect =>
      status == BrokerAccountStatus.reconnectRequired ||
      status == BrokerAccountStatus.disconnected ||
      status == BrokerAccountStatus.error;

  bool get hasSyncError =>
      lastSyncStatus == BrokerSyncStatus.failed ||
      (lastSyncError?.trim().isNotEmpty ?? false);

  String get displayLabel {
    final alias = accountAlias.trim();
    final client = displayClientId;
    if (alias.isEmpty && client.isEmpty) {
      return '$brokerName (#$id)';
    }
    if (alias.isEmpty) {
      return '$brokerName ($client)';
    }
    if (client.isEmpty) {
      return '$brokerName • $alias';
    }
    return '$brokerName • $alias ($client)';
  }

  String get shortAccountLabel {
    final alias = accountAlias.trim();
    final client = displayClientId;
    if (alias.isEmpty && client.isEmpty) {
      return '$brokerName #$id';
    }
    if (alias.isEmpty) {
      return client;
    }
    if (client.isEmpty) {
      return alias;
    }
    return '$alias ($client)';
  }

  ConnectedBrokerAccount copyWith({
    String? accountAlias,
    BrokerAccountStatus? status,
    DateTime? lastAuthenticatedAt,
    DateTime? lastSyncAt,
    DateTime? tokenExpiry,
    double? availableMargin,
    double? availableDemoMargin,
    bool? supportsOrders,
    bool? manualOrderReviewAllowed,
    bool? isPrimary,
    bool? syncEnabled,
    BrokerSyncStatus? lastSyncStatus,
    String? lastSyncError,
    String? lastError,
    String? lastErrorCode,
    DateTime? disconnectedAt,
    int? organizationId,
    bool? hasCredentials,
    String? maskedApiKey,
    int? credentialVersion,
    DateTime? credentialsConfiguredAt,
    ZerodhaAccountProfile? profile,
    bool clearLastSyncError = false,
    bool clearLastError = false,
  }) {
    return ConnectedBrokerAccount(
      id: id,
      brokerCode: brokerCode,
      brokerName: brokerName,
      brokerClientId: brokerClientId,
      accountAlias: accountAlias ?? this.accountAlias,
      status: status ?? this.status,
      lastAuthenticatedAt: lastAuthenticatedAt ?? this.lastAuthenticatedAt,
      lastSyncAt: lastSyncAt ?? this.lastSyncAt,
      tokenExpiry: tokenExpiry ?? this.tokenExpiry,
      availableMargin: availableMargin ?? this.availableMargin,
      availableDemoMargin: availableDemoMargin ?? this.availableDemoMargin,
      supportsOrders: supportsOrders ?? this.supportsOrders,
      manualOrderReviewAllowed: manualOrderReviewAllowed ?? this.manualOrderReviewAllowed,
      supportsAmo: supportsAmo,
      personalUpstox: personalUpstox,
      isSimulated: isSimulated,
      isPrimary: isPrimary ?? this.isPrimary,
      syncEnabled: syncEnabled ?? this.syncEnabled,
      lastSyncStatus: lastSyncStatus ?? this.lastSyncStatus,
      lastSyncError: clearLastSyncError
          ? null
          : (lastSyncError ?? this.lastSyncError),
      lastError: clearLastError ? null : (lastError ?? this.lastError),
      lastErrorCode: lastErrorCode ?? this.lastErrorCode,
      disconnectedAt: disconnectedAt ?? this.disconnectedAt,
      organizationId: organizationId ?? this.organizationId,
      hasCredentials: hasCredentials ?? this.hasCredentials,
      maskedApiKey: maskedApiKey ?? this.maskedApiKey,
      credentialVersion: credentialVersion ?? this.credentialVersion,
      credentialsConfiguredAt:
          credentialsConfiguredAt ?? this.credentialsConfiguredAt,
      executionIp: executionIp,
      profile: profile ?? this.profile,
    );
  }
}

String _pendingOrderLabel(String brokerCode) => switch (brokerCode
    .trim()
    .toUpperCase()) {
  'ZERODHA' || 'DHAN' => 'Verified account required',
  'SHOONYA' || 'ANGELONE' || 'ANGEL_ONE' => 'Trading authorization required',
  'GROWW' || 'ALICEBLUE' => 'Order integration pending',
  'UPSTOX' => 'Hosted approval required',
  _ => 'Trading unavailable',
};

/// Shared broker connection repository abstraction for Account Management
/// and Trade account selection.
abstract class BrokerConnectionRepository extends ChangeNotifier {
  List<BrokerProviderInfo> get availableBrokers;

  List<ConnectedBrokerAccount> get accounts;

  List<ConnectedBrokerAccount> get usableAccounts;

  ConnectedBrokerAccount? findById(String accountId) {
    for (final account in accounts) {
      if (account.id == accountId) return account;
    }
    return null;
  }

  bool get isLoading;

  bool get hasLoaded => true;

  bool get isSimulatedMode => false;

  /// Plan allowance for linked broker accounts, when the backend exposes it.
  BrokerAccountLimits? get accountLimits => null;

  String? get errorMessage;

  Future<void> refresh();

  Future<BrokerSyncResult> syncAccount(String accountId) {
    throw UnsupportedError(
      'Broker account sync is not implemented in this repository.',
    );
  }

  Future<ConnectedBrokerAccount> updateAccountSettings(
    String accountId, {
    String? accountAlias,
    bool? syncEnabled,
    bool? isPrimary,
  }) {
    throw UnsupportedError(
      'Broker account settings are not implemented in this repository.',
    );
  }

  Future<String> checkUpstoxRegisteredIp(String accountId) {
    throw UnsupportedError('Upstox registered IP checks are unavailable.');
  }

  Future<List<BrokerConnectionEvent>> fetchAccountEvents(String accountId) {
    throw UnsupportedError(
      'Broker account audit events are not implemented in this repository.',
    );
  }

  Future<BrokerAuthInitiation> initiateReconnect(String accountId) {
    throw UnsupportedError(
      'Backend broker reconnect initiation is not implemented in this repository.',
    );
  }

  Future<ZerodhaSetupInfo> fetchZerodhaSetup({String? accountId}) {
    throw UnsupportedError(
      'Zerodha setup retrieval is not implemented in this repository.',
    );
  }

  Future<ZerodhaCredentialsSaveResult> saveZerodhaCredentials({
    String? accountId,
    String accountAlias = '',
    String brokerClientId = '',
    required String apiKey,
    required String apiSecret,
  }) {
    throw UnsupportedError(
      'Saving per-user Zerodha credentials is not implemented in this repository.',
    );
  }

  Future<BrokerAuthInitiation> initiateConnection({
    required String brokerCode,
    String? accountId,
    String accountAlias = '',
    String brokerClientId = '',
  }) {
    throw UnsupportedError(
      'Backend OAuth initiation is not implemented in this repository.',
    );
  }

  Future<ConnectedBrokerAccount> connectGrowwApproval(
    Map<String, dynamic> details,
  ) {
    throw UnsupportedError(
      'Groww daily approval requires the WiseInvestor backend.',
    );
  }

  Future<Map<String, dynamic>> checkGrowwApiIp() {
    throw UnsupportedError(
      'Groww API IP check requires the WiseInvestor backend.',
    );
  }

  Future<Map<String, dynamic>> startUpstoxPersonal(
    Map<String, dynamic> details,
  ) {
    throw UnsupportedError('Personal Upstox requires the local backend.');
  }

  Future<ConnectedBrokerAccount> finishUpstoxPersonal(
    Map<String, dynamic> details,
  ) {
    throw UnsupportedError('Personal Upstox requires the local backend.');
  }

  Future<Map<String, dynamic>> startDhanConsent(Map<String, dynamic> details) {
    throw UnsupportedError('Dhan sign-in requires the WiseInvestor backend.');
  }

  Future<ConnectedBrokerAccount> finishDhanConsent(
    Map<String, dynamic> details,
  ) {
    throw UnsupportedError('Dhan sign-in requires the WiseInvestor backend.');
  }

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
  }) {
    throw UnsupportedError(
      'Direct credential broker connection is not implemented in this repository.',
    );
  }

  Future<ConnectedBrokerAccount> completeConnectionCallback({
    required String brokerCode,
    required String state,
    required String requestToken,
    String? brokerClientId,
    String? accountAlias,
  }) {
    throw UnsupportedError(
      'Backend OAuth callback completion is not implemented in this repository.',
    );
  }

  Future<ConnectedBrokerAccount> connectAccount({
    required String brokerCode,
    required String accountAlias,
    required String brokerClientId,
  });

  Future<ConnectedBrokerAccount> reconnectAccount(String accountId);

  Future<void> disconnectAccount(String accountId);

  Future<void> removeDisconnectedAccount(String accountId) {
    throw UnsupportedError('Removing a broker account requires the backend.');
  }

  void clearError();
}

@immutable
class BrokerAccountSummary {
  const BrokerAccountSummary({
    required this.accountId,
    required this.brokerCode,
    required this.brokerName,
    required this.accountAlias,
    required this.connectionState,
    required this.supportedExchanges,
    required this.supportedOrderTypes,
    required this.supportedProducts,
    this.availableMargin,
    this.availableDemoMargin = 0.0,
    this.isSimulated = false,
  });

  final String accountId;
  final String brokerCode;
  final String brokerName;
  final String accountAlias;
  final BrokerConnectionState connectionState;
  final List<String> supportedExchanges;
  final List<String> supportedOrderTypes;
  final List<String> supportedProducts;
  final double? availableMargin;
  final double availableDemoMargin;
  final bool isSimulated;

  double? get effectiveMargin =>
      availableMargin ?? (isSimulated ? availableDemoMargin : null);
}

/// Abstract adapter boundary separating WiseInvestor UI workflows from
/// backend-mediated broker execution adapters (e.g. Zerodha Kite).
abstract class BrokerGateway {
  BrokerAccountSummary getActiveAccount();

  bool get isSimulatedMode;
}

/// Production-path gateway backed by [BrokerConnectionRepository].
class ApiBrokerGateway implements BrokerGateway {
  const ApiBrokerGateway({this.connectionRepository});

  final BrokerConnectionRepository? connectionRepository;

  @override
  bool get isSimulatedMode => false;

  @override
  BrokerAccountSummary getActiveAccount() {
    final usable =
        connectionRepository?.usableAccounts ??
        const <ConnectedBrokerAccount>[];
    if (usable.isNotEmpty) {
      final first = usable.first;
      return BrokerAccountSummary(
        accountId: first.id,
        brokerCode: first.brokerCode,
        brokerName: first.brokerName,
        accountAlias: first.shortAccountLabel,
        connectionState: BrokerConnectionState.connected,
        supportedExchanges: const <String>['NSE', 'BSE', 'NFO'],
        supportedOrderTypes: const <String>['MARKET', 'LIMIT', 'SL', 'SL-M'],
        supportedProducts: const <String>['CNC', 'MIS', 'NRML'],
        availableMargin: first.availableMargin,
        isSimulated: false,
      );
    }
    return const BrokerAccountSummary(
      accountId: '',
      brokerCode: 'NONE',
      brokerName: 'No Broker Connected',
      accountAlias: 'Connect a supported broker account',
      connectionState: BrokerConnectionState.disconnected,
      supportedExchanges: <String>['NSE', 'BSE', 'NFO'],
      supportedOrderTypes: <String>['MARKET', 'LIMIT', 'SL', 'SL-M'],
      supportedProducts: <String>['CNC', 'MIS', 'NRML'],
      isSimulated: false,
    );
  }
}

/// Fallback production repository used when no live API client is injected.
class EmptyBrokerConnectionRepository extends BrokerConnectionRepository {
  EmptyBrokerConnectionRepository();

  static const List<BrokerProviderInfo> _catalog = <BrokerProviderInfo>[
    BrokerProviderInfo(
      brokerCode: 'ZERODHA',
      brokerName: 'Zerodha Kite Connect',
      tagline: 'Equity, F&O, and holdings sync via WiseInvestor Backend OAuth',
      isActive: false,
      isBackendAdapterReady: false,
      supportsOrders: true,
      supportsQuotes: true,
      supportsWebsocket: true,
      supportsEquity: true,
      supportsDerivatives: true,
      availabilityNote: 'Backend client required to check broker status',
    ),
  ];

  String? _errorMessage;

  @override
  List<BrokerProviderInfo> get availableBrokers =>
      List<BrokerProviderInfo>.unmodifiable(_catalog);

  @override
  List<ConnectedBrokerAccount> get accounts => const <ConnectedBrokerAccount>[];

  @override
  List<ConnectedBrokerAccount> get usableAccounts =>
      const <ConnectedBrokerAccount>[];

  @override
  bool get isLoading => false;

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
  Future<void> refresh() async {}

  @override
  Future<ConnectedBrokerAccount> connectAccount({
    required String brokerCode,
    required String accountAlias,
    required String brokerClientId,
  }) async {
    _errorMessage =
        'Authenticated API client is required to connect a broker account.';
    notifyListeners();
    throw StateError(_errorMessage!);
  }

  @override
  Future<ConnectedBrokerAccount> reconnectAccount(String accountId) async {
    _errorMessage =
        'Authenticated API client is required to reconnect a broker account.';
    notifyListeners();
    throw StateError(_errorMessage!);
  }

  @override
  Future<void> disconnectAccount(String accountId) async {
    _errorMessage =
        'Authenticated API client is required to disconnect a broker account.';
    notifyListeners();
    throw StateError(_errorMessage!);
  }
}

/// Local demonstration broker gateway for preview and test validation.
/// Never initiates external network calls or stores broker credentials.
class SimulatedBrokerGateway implements BrokerGateway {
  const SimulatedBrokerGateway();

  @override
  bool get isSimulatedMode => true;

  @override
  BrokerAccountSummary getActiveAccount() {
    return const BrokerAccountSummary(
      accountId: 'DEMO-SIM-001',
      brokerCode: 'SIMULATED',
      brokerName: 'Simulated account',
      accountAlias: 'Local simulated account',
      connectionState: BrokerConnectionState.simulatedDemo,
      supportedExchanges: <String>['NSE', 'BSE', 'NFO'],
      supportedOrderTypes: <String>['MARKET', 'LIMIT', 'SL', 'SL-M'],
      supportedProducts: <String>['CNC', 'MIS', 'NRML'],
      availableMargin: 500000.00,
      availableDemoMargin: 500000.00,
      isSimulated: true,
    );
  }
}
