import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../shared/api_parsing.dart';
import '../../shared/broker_auth_launcher.dart';
import '../../shared/broker_boundary.dart';
import '../data/broker_repository.dart';

/// Shared Broker Connections management widget used inside the Account
/// workspace, Broker Onboarding, and the standalone [BrokerConnectionsScreen].
class BrokerConnectionsSection extends StatefulWidget {
  const BrokerConnectionsSection({
    super.key,
    required this.brokerRepository,
    this.authLauncher,
    this.onAccountConnected,
  });

  final BrokerConnectionRepository brokerRepository;
  final BrokerAuthLauncher? authLauncher;
  final ValueChanged<ConnectedBrokerAccount>? onAccountConnected;

  @override
  State<BrokerConnectionsSection> createState() =>
      _BrokerConnectionsSectionState();
}

class _BrokerConnectionsSectionState extends State<BrokerConnectionsSection> {
  String? _successMessage;
  String? _localErrorMessage;
  BrokerProviderInfo? _lastFailedProvider;
  BrokerAuthLauncher? _ownedLauncher;

  BrokerAuthLauncher get _effectiveLauncher {
    if (widget.authLauncher != null) return widget.authLauncher!;
    return _ownedLauncher ??= MethodChannelBrokerAuthLauncher();
  }

  @override
  void dispose() {
    _ownedLauncher?.dispose();
    super.dispose();
  }

  String _formatDateTime(DateTime dt) {
    final hour = dt.hour.toString().padLeft(2, '0');
    final min = dt.minute.toString().padLeft(2, '0');
    return '${InrFormatter.formatDate(dt)}, $hour:$min';
  }

  String _suggestedAlias() {
    final repo = widget.brokerRepository;
    if (repo is MockBrokerRepository) {
      return repo.nextSuggestedAlias();
    }
    final count = repo.accounts.length + 1;
    return count == 1 ? 'Primary Account' : 'Trading Account #$count';
  }

  String _suggestedClientId(String brokerCode) {
    final repo = widget.brokerRepository;
    if (repo is MockBrokerRepository) {
      return repo.nextSuggestedClientId(brokerCode);
    }
    return '';
  }

  Future<void> _openConnectFlow(
    BrokerProviderInfo provider, {
    String? initialAlias,
    String? initialClientId,
    bool isReconnect = false,
  }) async {
    if (widget.brokerRepository.isSimulatedMode) {
      await _openSimulatedConnectDialog(provider);
      return;
    }

    if (!provider.isAvailableForConnection) {
      setState(() {
        _successMessage = null;
        _lastFailedProvider = null;
        _localErrorMessage =
            '${provider.brokerName} is listed in the backend catalog as inactive (${provider.availabilityNote}). Enable its backend adapter before authorizing.';
      });
      return;
    }

    final connected = await showDialog<ConnectedBrokerAccount>(
      context: context,
      barrierDismissible: false,
      builder: (dialogContext) => _BackendOAuthDialog(
        provider: provider,
        brokerRepository: widget.brokerRepository,
        authLauncher: _effectiveLauncher,
        initialAlias: initialAlias ?? _suggestedAlias(),
        initialClientId: initialClientId ?? '',
        isReconnect: isReconnect,
        onConnectionFailed: () => _lastFailedProvider = provider,
      ),
    );

    if (connected != null && mounted) {
      setState(() {
        _localErrorMessage = null;
        _lastFailedProvider = null;
        _successMessage = isReconnect
            ? '${connected.displayLabel} reconnected via backend authorization.'
            : '${connected.displayLabel} connected via backend authorization.';
      });
      widget.onAccountConnected?.call(connected);
    }
  }

  Future<void> _openSimulatedConnectDialog(BrokerProviderInfo provider) async {
    final connected = await showDialog<ConnectedBrokerAccount>(
      context: context,
      builder: (dialogContext) => _ConnectBrokerDialog(
        provider: provider,
        brokerRepository: widget.brokerRepository,
        initialAlias: _suggestedAlias(),
        initialClientId: _suggestedClientId(provider.brokerCode),
        onConnectionFailed: () => _lastFailedProvider = provider,
      ),
    );

    if (connected != null && mounted) {
      setState(() {
        _localErrorMessage = null;
        _successMessage =
            '${connected.displayLabel} connected in demo mode. No orders will be submitted automatically.';
      });
      widget.onAccountConnected?.call(connected);
    }
  }

  Future<void> _reconnectAccount(ConnectedBrokerAccount account) async {
    setState(() {
      _localErrorMessage = null;
      _successMessage = null;
    });

    if (!widget.brokerRepository.isSimulatedMode) {
      final provider = widget.brokerRepository.availableBrokers.firstWhere(
        (b) => b.brokerCode.toUpperCase() == account.brokerCode.toUpperCase(),
        orElse: () => BrokerProviderInfo(
          brokerCode: account.brokerCode,
          brokerName: account.brokerName,
          tagline: 'Backend OAuth authorization',
          isActive: true,
          isBackendAdapterReady: true,
        ),
      );
      await _openConnectFlow(
        provider,
        initialAlias: account.accountAlias,
        initialClientId: account.brokerClientId,
        isReconnect: true,
      );
      return;
    }

    try {
      final updated = await widget.brokerRepository.reconnectAccount(
        account.id,
      );
      if (!mounted) return;
      setState(() {
        _successMessage =
            '${updated.displayLabel} reconnected (Demo session refreshed).';
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _localErrorMessage = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to reconnect broker account.',
        );
      });
    }
  }

  Future<void> _confirmDisconnect(ConnectedBrokerAccount account) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) {
        final dialogWidth = (MediaQuery.sizeOf(context).width - 80).clamp(
          240.0,
          420.0,
        );
        return AlertDialog(
          title: const Text('Disconnect Broker Account'),
          content: SizedBox(
            width: dialogWidth,
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    'Disconnect ${account.displayLabel}?',
                    style: Theme.of(context).textTheme.titleSmall
                        ?.copyWith(fontWeight: FontWeight.w600),
                  ),
                  const SizedBox(height: AppSpacing.s8),
                  const Text(
                    'You can continue exploring Dashboard, Markets, Watchlist, and Recommendations without a broker. Submitting orders will remain unavailable until another broker account is connected.',
                  ),
                ],
              ),
            ),
          ),
          actions: [
            AppButton(
              text: 'Keep Connected',
              variant: AppButtonVariant.outlined,
              onPressed: () => Navigator.of(dialogContext).pop(false),
            ),
            AppButton(
              text: 'Disconnect Account',
              onPressed: () => Navigator.of(dialogContext).pop(true),
            ),
          ],
        );
      },
    );

    if (confirmed == true && mounted) {
      try {
        await widget.brokerRepository.disconnectAccount(account.id);
        if (!mounted) return;
        setState(() {
          _localErrorMessage = null;
          _successMessage = '${account.displayLabel} disconnected.';
        });
      } catch (error) {
        if (!mounted) return;
        setState(() {
          _localErrorMessage = ApiParsing.friendlyError(
            error,
            fallback: 'Unable to disconnect broker account.',
          );
        });
      }
    }
  }

  BrokerProviderInfo _resolvePrimaryProvider(List<BrokerProviderInfo> brokers) {
    if (brokers.isEmpty) {
      return const BrokerProviderInfo(
        brokerCode: 'ZERODHA',
        brokerName: 'Zerodha Kite Connect',
        tagline: 'Equity, F&O, Holdings & Orders via Backend OAuth',
        isActive: false,
        isBackendAdapterReady: false,
        availabilityNote: 'Backend Adapter Inactive',
      );
    }
    if (widget.brokerRepository.isSimulatedMode) {
      return brokers.firstWhere(
        (b) => b.isEnabledForDemo,
        orElse: () => brokers.first,
      );
    }
    return brokers.firstWhere(
      (b) =>
          b.brokerCode.toUpperCase() == 'ZERODHA' && b.isAvailableForConnection,
      orElse: () => brokers.firstWhere(
        (b) => b.isAvailableForConnection,
        orElse: () => brokers.firstWhere(
          (b) => b.brokerCode.toUpperCase() == 'ZERODHA',
          orElse: () => brokers.first,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return ListenableBuilder(
      listenable: widget.brokerRepository,
      builder: (context, _) {
        final repo = widget.brokerRepository;
        final isSimulated = repo.isSimulatedMode;
        final brokers = repo.availableBrokers;
        final accounts = repo.accounts;
        final primaryProvider = _resolvePrimaryProvider(brokers);
        final activeError = _localErrorMessage ?? repo.errorMessage;
        final connectButtonLabel = isSimulated
            ? (accounts.isEmpty
                  ? 'Connect Zerodha (Demo)'
                  : 'Add Another Account')
            : (accounts.isEmpty
                  ? 'Connect ${primaryProvider.brokerName}'
                  : 'Add Broker Account');

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (repo.isLoading) ...[
              const SizedBox(height: AppSpacing.s16),
              const AppCard(
                child: AppLoadingIndicator(
                  message: 'Updating broker connection state...',
                ),
              ),
            ],
            if (activeError != null && activeError.isNotEmpty) ...[
              const SizedBox(height: AppSpacing.s16),
              AppFeedbackBanner(
                title: 'Broker Connection Issue',
                message: activeError,
                variant: AppFeedbackVariant.error,
                action: _lastFailedProvider != null
                    ? AppButton(
                        text: 'Retry',
                        variant: AppButtonVariant.outlined,
                        size: AppButtonSize.small,
                        onPressed: () {
                          final provider = _lastFailedProvider!;
                          setState(() => _localErrorMessage = null);
                          repo.clearError();
                          _openConnectFlow(provider);
                        },
                      )
                    : null,
                onDismiss: () {
                  setState(() => _localErrorMessage = null);
                  repo.clearError();
                },
              ),
            ],
            if (_successMessage != null) ...[
              const SizedBox(height: AppSpacing.s16),
              AppFeedbackBanner(
                title: 'Broker Connection Updated',
                message: _successMessage!,
                variant: AppFeedbackVariant.success,
                onDismiss: () => setState(() => _successMessage = null),
              ),
            ],
            const SizedBox(height: AppSpacing.s24),
            AppCard(
              header: AppSectionHeader(
                title: 'Connected Broker Accounts (${accounts.length})',
                subtitle: 'Select and manage multiple linked trading accounts independently',
                trailing: Wrap(
                  spacing: AppSpacing.s8,
                  runSpacing: AppSpacing.s8,
                  children: [
                    AppStatusBadge(
                      label: isSimulated ? 'Simulated Only' : 'Backend OAuth',
                      variant: isSimulated
                          ? AppStatusVariant.neutral
                          : AppStatusVariant.info,
                    ),
                    if (!isSimulated)
                      AppIconButton(
                        icon: const Icon(Icons.refresh_rounded),
                        variant: AppIconButtonVariant.outlined,
                        size: AppButtonSize.small,
                        tooltip: 'Refresh broker accounts',
                        semanticsLabel: 'Refresh broker accounts',
                        enabled: !repo.isLoading,
                        onPressed: repo.refresh,
                      ),
                    AppButton(
                      text: connectButtonLabel,
                      size: AppButtonSize.small,
                      icon: const Icon(Icons.add_link_rounded),
                      enabled: !repo.isLoading,
                      onPressed: () => _openConnectFlow(primaryProvider),
                    ),
                  ],
                ),
              ),
              child: accounts.isEmpty
                  ? AppEmptyState(
                      icon: const Icon(Icons.link_off_rounded),
                      title: 'No Broker Accounts Connected',
                      description: isSimulated
                          ? 'Connecting a broker is optional. You can browse your Dashboard, Markets, Watchlist, and Recommendations freely without linking an account. Connect a simulated Zerodha account when you want to place equity or multi-leg strategy orders.'
                          : 'Connecting a broker is optional. You can browse your Dashboard, Markets, Watchlist, and Recommendations freely without linking an account. Connect a supported broker via backend OAuth when ready to sync holdings or execute recommendations.',
                      action: AppButton(
                        text: isSimulated
                            ? 'Connect Zerodha (Demo)'
                            : 'Connect ${primaryProvider.brokerName}',
                        icon: const Icon(Icons.link_rounded),
                        enabled: !repo.isLoading,
                        onPressed: () => _openConnectFlow(primaryProvider),
                      ),
                    )
                  : ListView.separated(
                      shrinkWrap: true,
                      physics: const NeverScrollableScrollPhysics(),
                      itemCount: accounts.length,
                      separatorBuilder: (_, _) =>
                          const SizedBox(height: AppSpacing.s12),
                      itemBuilder: (context, index) {
                        final account = accounts[index];
                        return _ConnectedAccountCard(
                          account: account,
                          palette: palette,
                          formattedAuthTime: _formatDateTime(
                            account.lastAuthenticatedAt,
                          ),
                          isBusy: repo.isLoading,
                          onReconnect:
                              account.status ==
                                      BrokerAccountStatus.reconnectRequired ||
                                  account.status ==
                                      BrokerAccountStatus.disconnected
                              ? () => _reconnectAccount(account)
                              : null,
                          onSimulateExpiry:
                              repo is MockBrokerRepository &&
                                  account.status ==
                                      BrokerAccountStatus.connected
                              ? () {
                                  repo.markReconnectRequired(account.id);
                                  setState(() {
                                    _successMessage = null;
                                    _localErrorMessage = null;
                                  });
                                }
                              : null,
                          onDisconnect:
                              account.status != BrokerAccountStatus.disconnected
                              ? () => _confirmDisconnect(account)
                              : null,
                        );
                      },
                    ),
            ),
            const SizedBox(height: AppSpacing.s24),
            AppCard(
              header: const AppSectionHeader(
                title: 'Available Brokers',
                subtitle: 'Zerodha Kite Connect is the primary target broker; additional brokers plug into the same backend adapter boundary',
                trailing: AppStatusBadge(
                  label: 'Multi-Broker Ready',
                  variant: AppStatusVariant.info,
                ),
              ),
              child: brokers.isEmpty
                  ? const AppEmptyState(
                      icon: Icon(Icons.account_balance_outlined),
                      title: 'No Broker Providers Loaded',
                      description: 'Broker capabilities and availability will appear once retrieved from the backend.',
                    )
                  : ListView.separated(
                      shrinkWrap: true,
                      physics: const NeverScrollableScrollPhysics(),
                      itemCount: brokers.length,
                      separatorBuilder: (_, _) => const AppDivider(),
                      itemBuilder: (context, index) {
                        final broker = brokers[index];
                        final connectedCount = accounts
                            .where(
                              (a) =>
                                  a.brokerCode == broker.brokerCode &&
                                  a.status != BrokerAccountStatus.disconnected,
                            )
                            .length;
                        return _BrokerProviderRow(
                          provider: broker,
                          connectedCount: connectedCount,
                          palette: palette,
                          isBusy: repo.isLoading,
                          onConnect: broker.isAvailableForConnection
                              ? () => _openConnectFlow(broker)
                              : null,
                        );
                      },
                    ),
            ),
          ],
        );
      },
    );
  }
}

class _BrokerMonogramBadge extends StatelessWidget {
  const _BrokerMonogramBadge({required this.brokerCode, required this.palette});

  final String brokerCode;
  final AppColorPalette palette;

  @override
  Widget build(BuildContext context) {
    final code = brokerCode.trim().toUpperCase();
    final short = code.isEmpty
        ? 'BR'
        : code.substring(0, code.length >= 2 ? 2 : 1);

    return Container(
      width: 34,
      height: 34,
      alignment: Alignment.center,
      decoration: BoxDecoration(
        color: palette.interactiveContainer,
        borderRadius: AppRadius.smallAll,
        border: Border.all(color: palette.border),
      ),
      child: Text(
        short,
        style: Theme.of(context).textTheme.labelMedium?.copyWith(
          color: palette.onInteractiveContainer,
          fontWeight: FontWeight.w700,
        ),
      ),
    );
  }
}

class _ConnectedAccountCard extends StatelessWidget {
  const _ConnectedAccountCard({
    required this.account,
    required this.palette,
    required this.formattedAuthTime,
    required this.isBusy,
    this.onDisconnect,
    this.onReconnect,
    this.onSimulateExpiry,
  });

  final ConnectedBrokerAccount account;
  final AppColorPalette palette;
  final String formattedAuthTime;
  final bool isBusy;
  final VoidCallback? onReconnect;
  final VoidCallback? onSimulateExpiry;
  final VoidCallback? onDisconnect;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isConnected = account.status == BrokerAccountStatus.connected;
    final isSimulated = account.isSimulated;
    final margin = account.marginIfKnown;
    final clientLabel = account.brokerClientId.trim().isEmpty
        ? 'ID pending'
        : 'Client ID: ${account.brokerClientId}';
    final summaryLine = margin != null
        ? (isSimulated
              ? '$clientLabel • Demo Margin: ${InrFormatter.format(margin)}'
              : '$clientLabel • Available Margin: ${InrFormatter.format(margin)}')
        : clientLabel;
    final statusLine = isConnected
        ? (isSimulated
              ? 'Simulated session active • Authenticated $formattedAuthTime'
              : 'Authenticated $formattedAuthTime')
        : account.status.descriptionFor(isSimulated: isSimulated);

    return Container(
      padding: const EdgeInsets.all(AppSpacing.s16),
      decoration: BoxDecoration(
        color: palette.surfaceSubtle,
        borderRadius: AppRadius.mediumAll,
        border: Border.all(
          color: isConnected ? palette.border : palette.interactivePrimary,
        ),
      ),
      child: LayoutBuilder(
        builder: (context, constraints) {
          final isCompact = constraints.maxWidth < 560;

          final details = Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _BrokerMonogramBadge(
                brokerCode: account.brokerCode,
                palette: palette,
              ),
              const SizedBox(width: AppSpacing.s12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Wrap(
                      spacing: AppSpacing.s8,
                      runSpacing: AppSpacing.s4,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        AppStatusBadge(
                          label: account.brokerName,
                          variant: AppStatusVariant.info,
                        ),
                        if (account.accountAlias.trim().isNotEmpty)
                          Text(
                            account.accountAlias,
                            style: theme.textTheme.titleSmall?.copyWith(
                              color: palette.textPrimary,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        AppStatusBadge(
                          label: account.status.labelFor(
                            isSimulated: isSimulated,
                          ),
                          variant: isConnected
                              ? AppStatusVariant.success
                              : (account.status ==
                                        BrokerAccountStatus.reconnectRequired
                                    ? AppStatusVariant.warning
                                    : AppStatusVariant.neutral),
                        ),
                      ],
                    ),
                    const SizedBox(height: AppSpacing.s4),
                    Text(
                      summaryLine,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: palette.textSecondary,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      statusLine,
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: isConnected
                            ? palette.textMuted
                            : palette.textPrimary,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          );

          final actions = Wrap(
            spacing: AppSpacing.s8,
            runSpacing: AppSpacing.s8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              if (onReconnect != null)
                AppButton(
                  text: 'Reconnect',
                  size: AppButtonSize.small,
                  icon: const Icon(Icons.refresh_rounded),
                  enabled: !isBusy,
                  onPressed: onReconnect,
                ),
              if (onDisconnect != null)
                AppButton(
                  text: 'Disconnect',
                  variant: AppButtonVariant.outlined,
                  size: AppButtonSize.small,
                  enabled: !isBusy,
                  onPressed: onDisconnect,
                ),
              if (onSimulateExpiry != null)
                PopupMenuButton<String>(
                  tooltip: 'Account simulation options',
                  enabled: !isBusy,
                  onSelected: (value) {
                    if (value == 'expire') {
                      onSimulateExpiry?.call();
                    }
                  },
                  itemBuilder: (context) => const <PopupMenuEntry<String>>[
                    PopupMenuItem<String>(
                      value: 'expire',
                      child: Text('Simulate Session Expiry'),
                    ),
                  ],
                  icon: Icon(
                    Icons.more_vert_rounded,
                    color: palette.textSecondary,
                    size: 20,
                  ),
                ),
            ],
          );

          if (isCompact) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                details,
                const SizedBox(height: AppSpacing.s12),
                actions,
              ],
            );
          }

          return Row(
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              Expanded(child: details),
              const SizedBox(width: AppSpacing.s16),
              actions,
            ],
          );
        },
      ),
    );
  }
}

class _BrokerProviderRow extends StatelessWidget {
  const _BrokerProviderRow({
    required this.provider,
    required this.connectedCount,
    required this.palette,
    required this.isBusy,
    this.onConnect,
  });

  final BrokerProviderInfo provider;
  final int connectedCount;
  final AppColorPalette palette;
  final bool isBusy;
  final VoidCallback? onConnect;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final canConnect = provider.isAvailableForConnection;
    final capabilities = <String>[
      if (provider.supportsOrders) 'Orders',
      if (provider.supportsQuotes) 'Quotes',
      if (provider.supportsWebsocket) 'Streaming',
    ];

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.s12),
      child: LayoutBuilder(
        builder: (context, constraints) {
          final isCompact = constraints.maxWidth < 560;
          final info = Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _BrokerMonogramBadge(
                brokerCode: provider.brokerCode,
                palette: palette,
              ),
              const SizedBox(width: AppSpacing.s12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Wrap(
                      spacing: AppSpacing.s8,
                      runSpacing: AppSpacing.s4,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        Text(
                          provider.brokerName,
                          style: theme.textTheme.titleSmall?.copyWith(
                            color: palette.textPrimary,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        AppStatusBadge(
                          label: provider.availabilityNote,
                          variant: canConnect
                              ? AppStatusVariant.success
                              : AppStatusVariant.neutral,
                        ),
                        if (connectedCount > 0)
                          AppStatusBadge(
                            label: '$connectedCount Connected',
                            variant: AppStatusVariant.info,
                          ),
                      ],
                    ),
                    const SizedBox(height: 4),
                    Text(
                      provider.tagline,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: palette.textSecondary,
                      ),
                    ),
                    if (capabilities.isNotEmpty) ...[
                      const SizedBox(height: AppSpacing.s4),
                      Wrap(
                        spacing: AppSpacing.s4,
                        runSpacing: AppSpacing.s4,
                        children: [
                          for (final cap in capabilities)
                            AppStatusBadge(
                              label: cap,
                              variant: AppStatusVariant.neutral,
                            ),
                        ],
                      ),
                    ],
                  ],
                ),
              ),
            ],
          );

          final trailing = AppButton(
            text: canConnect
                ? (connectedCount > 0 ? 'Add Account' : 'Connect')
                : (provider.isSimulated ? 'Planned' : 'Inactive'),
            variant: canConnect
                ? AppButtonVariant.primary
                : AppButtonVariant.outlined,
            size: AppButtonSize.small,
            enabled: canConnect && !isBusy,
            onPressed: onConnect,
          );

          if (isCompact) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                info,
                const SizedBox(height: AppSpacing.s8),
                trailing,
              ],
            );
          }

          return Row(
            children: [
              Expanded(child: info),
              const SizedBox(width: AppSpacing.s16),
              trailing,
            ],
          );
        },
      ),
    );
  }
}

class _BackendOAuthDialog extends StatefulWidget {
  const _BackendOAuthDialog({
    required this.provider,
    required this.brokerRepository,
    required this.authLauncher,
    required this.initialAlias,
    required this.initialClientId,
    required this.isReconnect,
    required this.onConnectionFailed,
  });

  final BrokerProviderInfo provider;
  final BrokerConnectionRepository brokerRepository;
  final BrokerAuthLauncher authLauncher;
  final String initialAlias;
  final String initialClientId;
  final bool isReconnect;
  final VoidCallback onConnectionFailed;

  @override
  State<_BackendOAuthDialog> createState() => _BackendOAuthDialogState();
}

class _BackendOAuthDialogState extends State<_BackendOAuthDialog>
    with WidgetsBindingObserver {
  late final TextEditingController _aliasController;
  late final TextEditingController _clientIdController;
  late final TextEditingController _callbackInputController;

  StreamSubscription<Uri>? _callbackSubscription;
  BrokerAuthInitiation? _initiation;
  bool _isWorking = false;
  bool _browserLaunchAttempted = false;
  bool _browserLaunched = false;
  String? _dialogError;
  String? _infoNotice;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _aliasController = TextEditingController(text: widget.initialAlias);
    _clientIdController = TextEditingController(text: widget.initialClientId);
    _callbackInputController = TextEditingController();
    _callbackSubscription = widget.authLauncher.callbackUriStream.listen(
      _handleIncomingCallbackUri,
    );
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _callbackSubscription?.cancel();
    _aliasController.dispose();
    _clientIdController.dispose();
    _callbackInputController.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && _initiation != null) {
      _checkPendingCallbackUri();
    }
  }

  Future<void> _checkPendingCallbackUri() async {
    final pending = await widget.authLauncher.consumePendingCallbackUri();
    if (pending != null && mounted) {
      await _handleIncomingCallbackUri(pending);
    }
  }

  Future<void> _startAuthorization() async {
    if (_isWorking) return;
    setState(() {
      _isWorking = true;
      _dialogError = null;
      _infoNotice = null;
    });

    try {
      final init = await widget.brokerRepository.initiateConnection(
        brokerCode: widget.provider.brokerCode,
        accountAlias: _aliasController.text.trim(),
        brokerClientId: _clientIdController.text.trim(),
      );
      final launched = await widget.authLauncher.launchAuthUrl(
        init.authorizationUrl,
      );
      if (!mounted) return;
      setState(() {
        _initiation = init;
        _isWorking = false;
        _browserLaunchAttempted = true;
        _browserLaunched = launched;
        _infoNotice = launched
            ? 'Complete sign-in in the browser. WiseInvestor will capture the redirect callback automatically, or you can paste the callback URL / request_token below.'
            : 'Copy and open the backend authorization URL below in your browser, then paste the redirect callback URL or request_token to verify.';
      });
      await _checkPendingCallbackUri();
    } catch (error) {
      if (!mounted) return;
      widget.onConnectionFailed();
      setState(() {
        _isWorking = false;
        _dialogError = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to initiate broker authorization.',
        );
      });
    }
  }

  Future<void> _handleIncomingCallbackUri(Uri uri) async {
    if (!mounted || _initiation == null || _isWorking) return;
    _callbackInputController.text = uri.toString();
    await _verifyCallbackInput(uri.toString());
  }

  Future<void> _verifyCallbackInput(String rawInput) async {
    final init = _initiation;
    if (init == null || _isWorking) return;

    final parsed = BrokerAuthLauncher.parseCallbackInput(
      rawInput,
      expectedBrokerCode: init.brokerCode,
      expectedState: init.state,
    );

    if (parsed.isCancelled) {
      setState(() {
        _dialogError = parsed.errorMessage;
        _infoNotice = null;
      });
      return;
    }

    if (!parsed.isSuccess || parsed.requestToken == null) {
      setState(() {
        _dialogError = parsed.errorMessage ?? 'Invalid callback details.';
      });
      return;
    }

    setState(() {
      _isWorking = true;
      _dialogError = null;
    });

    try {
      final account = await widget.brokerRepository.completeConnectionCallback(
        brokerCode: parsed.brokerCode ?? init.brokerCode,
        state: parsed.state ?? init.state,
        requestToken: parsed.requestToken!,
        brokerClientId:
            parsed.brokerClientId ??
            (_clientIdController.text.trim().isEmpty
                ? null
                : _clientIdController.text.trim()),
        accountAlias: _aliasController.text.trim().isEmpty
            ? null
            : _aliasController.text.trim(),
      );
      if (mounted) {
        Navigator.of(context).pop(account);
      }
    } catch (error) {
      if (!mounted) return;
      widget.onConnectionFailed();
      setState(() {
        _isWorking = false;
        _dialogError = ApiParsing.friendlyError(
          error,
          fallback: 'Broker callback verification failed.',
        );
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final dialogWidth = (MediaQuery.sizeOf(context).width - 80).clamp(
      260.0,
      480.0,
    );
    final init = _initiation;
    final title = widget.isReconnect
        ? 'Reconnect ${widget.provider.brokerName}'
        : 'Connect ${widget.provider.brokerName}';

    return AlertDialog(
      title: Text(title),
      content: SizedBox(
        width: dialogWidth,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const AppFeedbackBanner(
                title: 'Backend-Mediated Broker OAuth',
                message: 'Authorization URLs and token exchange are handled strictly by the WiseInvestor backend. API secrets never touch the Flutter app.',
                variant: AppFeedbackVariant.info,
              ),
              if (_dialogError != null) ...[
                const SizedBox(height: AppSpacing.s12),
                AppFeedbackBanner(
                  title: 'Authorization Error',
                  message: _dialogError!,
                  variant: AppFeedbackVariant.error,
                ),
              ],
              if (_infoNotice != null) ...[
                const SizedBox(height: AppSpacing.s12),
                AppFeedbackBanner(
                  title: _browserLaunched
                      ? 'Waiting for Callback'
                      : 'Complete Authorization',
                  message: _infoNotice!,
                  variant: AppFeedbackVariant.info,
                ),
              ],
              const SizedBox(height: AppSpacing.s12),
              AppTextField(
                controller: _aliasController,
                label: 'Account Alias',
                isOptional: true,
                hintText: 'e.g. Primary Equity, Family Account',
                enabled: !_isWorking && init == null,
              ),
              const SizedBox(height: AppSpacing.s12),
              AppTextField(
                controller: _clientIdController,
                label: '${widget.provider.brokerName} Client ID',
                isOptional: true,
                hintText: 'Optional client ID / UCC',
                enabled: !_isWorking && init == null,
              ),
              if (init != null) ...[
                const SizedBox(height: AppSpacing.s16),
                const AppDivider(),
                const SizedBox(height: AppSpacing.s12),
                Text(
                  'Authorization URL',
                  style: Theme.of(context).textTheme.labelMedium,
                ),
                const SizedBox(height: AppSpacing.s4),
                SelectableText(
                  init.authorizationUrl,
                  style: Theme.of(context).textTheme.bodySmall,
                ),
                if (_browserLaunchAttempted) ...[
                  const SizedBox(height: AppSpacing.s8),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: AppButton(
                      text: 'Re-open Authorization URL',
                      variant: AppButtonVariant.outlined,
                      size: AppButtonSize.small,
                      enabled: !_isWorking,
                      onPressed: () async {
                        final ok = await widget.authLauncher.launchAuthUrl(
                          init.authorizationUrl,
                        );
                        if (!mounted) return;
                        setState(() => _browserLaunched = ok);
                      },
                    ),
                  ),
                ],
                const SizedBox(height: AppSpacing.s12),
                AppTextField(
                  controller: _callbackInputController,
                  label: 'Callback URL or Request Token',
                  hintText: 'wiseinvestor://broker-callback?request_token=...&state=...',
                  enabled: !_isWorking,
                  onChanged: (_) => setState(() => _dialogError = null),
                ),
              ],
            ],
          ),
        ),
      ),
      actions: [
        AppButton(
          text: 'Cancel',
          variant: AppButtonVariant.text,
          enabled: !_isWorking,
          onPressed: () => Navigator.of(context).pop(),
        ),
        if (init == null)
          AppButton(
            text: widget.isReconnect
                ? 'Start Reconnect'
                : 'Continue to Broker Login',
            isLoading: _isWorking,
            enabled: !_isWorking,
            onPressed: _startAuthorization,
          )
        else
          AppButton(
            text: 'Verify Callback',
            isLoading: _isWorking,
            enabled: !_isWorking,
            onPressed: () =>
                _verifyCallbackInput(_callbackInputController.text),
          ),
      ],
    );
  }
}

class _ConnectBrokerDialog extends StatefulWidget {
  const _ConnectBrokerDialog({
    required this.provider,
    required this.brokerRepository,
    required this.initialAlias,
    required this.initialClientId,
    required this.onConnectionFailed,
  });

  final BrokerProviderInfo provider;
  final BrokerConnectionRepository brokerRepository;
  final String initialAlias;
  final String initialClientId;
  final VoidCallback onConnectionFailed;

  @override
  State<_ConnectBrokerDialog> createState() => _ConnectBrokerDialogState();
}

class _ConnectBrokerDialogState extends State<_ConnectBrokerDialog> {
  late final TextEditingController _aliasController;
  late final TextEditingController _clientIdController;
  String? _aliasError;
  String? _clientIdError;
  String? _dialogError;
  bool _submitting = false;

  @override
  void initState() {
    super.initState();
    _aliasController = TextEditingController(text: widget.initialAlias);
    _clientIdController = TextEditingController(text: widget.initialClientId);
  }

  @override
  void dispose() {
    _aliasController.dispose();
    _clientIdController.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final alias = _aliasController.text.trim();
    final clientId = _clientIdController.text.trim();
    if (alias.isEmpty || clientId.isEmpty) {
      setState(() {
        _aliasError = alias.isEmpty ? 'Enter an account alias.' : null;
        _clientIdError = clientId.isEmpty ? 'Enter a demo client ID.' : null;
      });
      return;
    }

    setState(() {
      _submitting = true;
      _dialogError = null;
    });

    try {
      final account = await widget.brokerRepository.connectAccount(
        brokerCode: widget.provider.brokerCode,
        accountAlias: alias,
        brokerClientId: clientId,
      );
      if (mounted) {
        Navigator.of(context).pop(account);
      }
    } catch (error) {
      if (!mounted) return;
      widget.onConnectionFailed();
      setState(() {
        _submitting = false;
        _dialogError = error.toString().replaceFirst('Bad state: ', '');
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final dialogWidth = (MediaQuery.sizeOf(context).width - 80).clamp(
      240.0,
      440.0,
    );

    return AlertDialog(
      title: Text('Connect ${widget.provider.brokerName} (Demo)'),
      content: SizedBox(
        width: dialogWidth,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const AppFeedbackBanner(
                title: 'Simulated Connection — No Live Credentials',
                message: 'In production, WiseInvestor opens broker authentication through the Django Backend so API secrets and tokens never touch the app. Enter demo details below to test multi-account workflows.',
                variant: AppFeedbackVariant.info,
              ),
              const SizedBox(height: AppSpacing.s12),
              if (_dialogError != null) ...[
                AppFeedbackBanner(
                  title: 'Connection Failed',
                  message: _dialogError!,
                  variant: AppFeedbackVariant.error,
                ),
                const SizedBox(height: AppSpacing.s12),
              ],
              AppTextField(
                controller: _aliasController,
                label: 'Account Alias',
                isRequired: true,
                hintText: 'e.g. Personal Trading, HUF Account',
                errorText: _aliasError,
                enabled: !_submitting,
                onChanged: (_) => setState(() {
                  _aliasError = null;
                  _dialogError = null;
                }),
              ),
              const SizedBox(height: AppSpacing.s12),
              AppTextField(
                controller: _clientIdController,
                label: '${widget.provider.brokerName} Client ID (Demo)',
                isRequired: true,
                hintText: 'e.g. ZD-DEMO-101',
                errorText: _clientIdError,
                enabled: !_submitting,
                onChanged: (_) => setState(() {
                  _clientIdError = null;
                  _dialogError = null;
                }),
              ),
            ],
          ),
        ),
      ),
      actions: [
        AppButton(
          text: 'Cancel',
          variant: AppButtonVariant.text,
          enabled: !_submitting,
          onPressed: () => Navigator.of(context).pop(),
        ),
        AppButton(
          text: 'Connect Demo Account',
          isLoading: _submitting,
          enabled: !_submitting,
          onPressed: _submit,
        ),
      ],
    );
  }
}
