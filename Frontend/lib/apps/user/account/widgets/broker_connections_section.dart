import 'dart:async';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../shared/api_parsing.dart';
import '../../shared/broker_auth_launcher.dart';
import '../../shared/broker_boundary.dart';
import '../data/broker_repository.dart';
import '../screens/zerodha_setup_screen.dart';

/// Shared Broker Connections management widget used inside the Account
/// workspace, Broker Onboarding, and the standalone [BrokerConnectionsScreen].
class BrokerConnectionsSection extends StatefulWidget {
  const BrokerConnectionsSection({
    super.key,
    required this.brokerRepository,
    this.authLauncher,
    this.onAccountConnected,
    this.onDashboard,
    this.onOpenPortfolio,
    this.localWebOrigin,
  });

  final BrokerConnectionRepository brokerRepository;
  final BrokerAuthLauncher? authLauncher;
  final ValueChanged<ConnectedBrokerAccount>? onAccountConnected;
  final VoidCallback? onDashboard;
  final VoidCallback? onOpenPortfolio;
  final Uri? localWebOrigin;

  @override
  State<BrokerConnectionsSection> createState() =>
      _BrokerConnectionsSectionState();
}

bool _showsHostedBrokerSetup(BrokerProviderInfo provider) =>
    !provider.isSimulated &&
    !provider.isAvailableForConnection &&
    const {'ANGELONE', 'SHOONYA'}.contains(provider.brokerCode);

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
  void initState() {
    super.initState();
    final repository = widget.brokerRepository;
    if (!repository.hasLoaded && !repository.isLoading) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) repository.refresh();
      });
    }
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

  Future<void> _openZerodhaSetup({
    String? accountId,
    String? initialAlias,
    bool startNewAccount = false,
    bool isReconnect = false,
  }) async {
    ConnectedBrokerAccount? connectedInFlow;
    await Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        builder: (_) => ZerodhaSetupScreen(
          brokerRepository: widget.brokerRepository,
          authLauncher: _effectiveLauncher,
          initialAccountId: accountId,
          initialAlias: initialAlias,
          startNewAccount: startNewAccount,
          onAccountConnected: (account) {
            connectedInFlow = account;
            widget.onAccountConnected?.call(account);
          },
          onDashboard: widget.onDashboard,
          onOpenPortfolio: widget.onOpenPortfolio,
        ),
      ),
    );
    if (!mounted) return;
    if (connectedInFlow != null) {
      setState(() {
        _localErrorMessage = null;
        _lastFailedProvider = null;
        _successMessage = isReconnect
            ? '${connectedInFlow!.displayLabel} reconnected via backend authorization.'
            : '${connectedInFlow!.displayLabel} connected via backend authorization.';
      });
    }
  }

  Future<void> _openUpstoxSetup(
    BrokerProviderInfo provider, {
    required bool canConnect,
  }) async {
    final proceed = await showDialog<bool>(
      context: context,
      builder: (_) => _UpstoxSetupDialog(
        executionIp: provider.executionIp,
        redirectUrl: provider.setupRedirectUrl,
        canConnect: canConnect,
        brokerAvailable: provider.isAvailableForConnection,
      ),
    );
    if (proceed == true && mounted && canConnect) {
      await _openConnectFlow(provider);
    }
  }

  Future<void> _checkUpstoxIp(ConnectedBrokerAccount account) async {
    String result;
    final repo = widget.brokerRepository;
    try {
      result = await repo.checkUpstoxRegisteredIp(account.id);
    } catch (_) {
      result = 'unavailable';
    }
    if (!mounted || repo.findById(account.id) == null) return;
    final message = switch (result) {
      'match' => 'The assigned IP matches a registration at Upstox. This does not verify live order routing.',
      'mismatch' => 'The assigned IP is not registered at Upstox. Update it in My Apps, then reconnect.',
      'not_assigned' =>
        'No execution IP is assigned. Ask your organization administrator.',
      'reconnect' => 'Reconnect to Upstox before checking the registered IP.',
      _ =>
        'Upstox could not confirm the registration. Check the IP in My Apps.',
    };
    await showDialog<void>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Upstox registered IP'),
        content: Text(message),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(),
            child: const Text('Close'),
          ),
        ],
      ),
    );
  }

  Future<void> _openHostedBrokerSetup(BrokerProviderInfo provider) async {
    final requirements = provider.brokerCode == 'ANGELONE'
        ? 'Ask your organization administrator to configure the Angel One '
              'Publisher app and register its HTTPS callback.'
        : 'Ask your organization administrator to configure Shoonya’s '
              'vendor OAuth app and register its callback.';
    await showDialog<void>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text('Connect ${provider.brokerName}'),
        content: Text(
          '$requirements Once sign-in is enabled, connect here using the '
          'broker’s own login page. Do not enter broker passwords, PINs, '
          'or OTPs in WiseInvestor.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(),
            child: const Text('Close'),
          ),
        ],
      ),
    );
  }

  Future<void> _openConnectFlow(
    BrokerProviderInfo provider, {
    String? initialAlias,
    String? initialClientId,
    String? reconnectAccountId,
    bool isReconnect = false,
    bool startNewAccount = false,
  }) async {
    if (widget.brokerRepository.isSimulatedMode) {
      await _openSimulatedConnectDialog(provider);
      return;
    }

    if (_showsHostedBrokerSetup(provider)) {
      await _openHostedBrokerSetup(provider);
      return;
    }

    if (!provider.isAvailableForConnection) {
      setState(() {
        _successMessage = null;
        _lastFailedProvider = null;
        _localErrorMessage =
            provider.isActive &&
                provider.isBackendAdapterReady &&
                !provider.isConfigured
            ? '${provider.brokerName} requires server-side configuration (${provider.availabilityNote}). Configure the backend environment before connecting.'
            : '${provider.brokerName} is listed in the backend catalog as inactive (${provider.availabilityNote}). Enable its backend adapter before authorizing.';
      });
      return;
    }

    if (provider.brokerCode.trim().toUpperCase() == 'ZERODHA') {
      await _openZerodhaSetup(
        accountId: reconnectAccountId,
        initialAlias: initialAlias ?? _suggestedAlias(),
        startNewAccount:
            startNewAccount ||
            (reconnectAccountId == null &&
                widget.brokerRepository.accounts.any((a) => a.isZerodha)),
        isReconnect: isReconnect,
      );
      return;
    }

    if (provider.isCredentialsMode) {
      final connected = await showDialog<ConnectedBrokerAccount>(
        context: context,
        barrierDismissible: false,
        builder: (dialogContext) => _BackendCredentialsDialog(
          localWebOrigin: widget.localWebOrigin,
          provider: provider,
          brokerRepository: widget.brokerRepository,
          initialAlias: initialAlias ?? _suggestedAlias(),
          initialClientId: initialClientId ?? '',
          reconnectAccountId: reconnectAccountId,
          isReconnect: isReconnect,
          onConnectionFailed: () => _lastFailedProvider = provider,
        ),
      );

      if (connected != null && mounted) {
        setState(() {
          _localErrorMessage = null;
          _lastFailedProvider = null;
          _successMessage = isReconnect
              ? '${connected.displayLabel} reconnected via backend verification.'
              : '${connected.displayLabel} connected via backend verification.';
        });
        widget.onAccountConnected?.call(connected);
      }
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
        reconnectAccountId: reconnectAccountId,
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
            '${connected.displayLabel} connected in simulation mode. No orders will be submitted automatically.';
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
      final upperCode = account.brokerCode.toUpperCase();
      final provider = widget.brokerRepository.availableBrokers.firstWhere(
        (b) => b.brokerCode.toUpperCase() == upperCode,
        orElse: () => BrokerProviderInfo(
          brokerCode: account.brokerCode,
          brokerName: account.brokerName,
          tagline: upperCode == 'DHAN'
              ? 'Portfolio holdings, positions & margins via DhanHQ v2 (Read-only)'
              : 'Backend OAuth authorization',
          connectionMode: upperCode == 'DHAN' ? 'CREDENTIALS' : 'OAUTH',
          isActive: true,
          isBackendAdapterReady: true,
        ),
      );
      await _openConnectFlow(
        provider,
        initialAlias: account.accountAlias,
        initialClientId: account.brokerClientId,
        reconnectAccountId: account.id,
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
            '${updated.displayLabel} reconnected (simulation session refreshed).';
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
                    'You can continue exploring Dashboard and Recommendations without a broker. Submitting orders will remain unavailable until another broker account is connected.',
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

  Future<void> _syncAccount(ConnectedBrokerAccount account) async {
    setState(() {
      _localErrorMessage = null;
      _successMessage = null;
    });

    try {
      final result = await widget.brokerRepository.syncAccount(account.id);
      if (!mounted) return;
      final balance = result.totalBalance ?? result.availableCash;
      setState(() {
        _successMessage =
            '${account.displayLabel} synced: '
            '${result.holdingsCount} holding(s), '
            '${result.positionsCount} position(s)'
            '${balance == null ? '' : ' • Balance ${InrFormatter.format(balance)}'}.';
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _localErrorMessage = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to sync broker account.',
        );
      });
    }
  }

  Future<void> _updateAccountSettings(
    ConnectedBrokerAccount account, {
    String? accountAlias,
    bool? syncEnabled,
    bool? isPrimary,
  }) async {
    setState(() {
      _localErrorMessage = null;
      _successMessage = null;
    });

    try {
      final updated = await widget.brokerRepository.updateAccountSettings(
        account.id,
        accountAlias: accountAlias,
        syncEnabled: syncEnabled,
        isPrimary: isPrimary,
      );
      if (!mounted) return;
      String change;
      if (accountAlias != null) {
        change = 'renamed';
      } else if (isPrimary == true) {
        change = 'is now the primary account';
      } else if (syncEnabled != null) {
        change = syncEnabled ? 'auto-sync enabled' : 'auto-sync disabled';
      } else {
        change = 'settings updated';
      }
      setState(() {
        _successMessage = '${updated.displayLabel} $change.';
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _localErrorMessage = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to update broker account settings.',
        );
      });
    }
  }

  Future<void> _openRenameDialog(ConnectedBrokerAccount account) async {
    final newAlias = await showDialog<String>(
      context: context,
      builder: (_) => _RenameAccountDialog(initialAlias: account.accountAlias),
    );
    if (newAlias != null && mounted && newAlias != account.accountAlias) {
      await _updateAccountSettings(account, accountAlias: newAlias);
    }
  }

  Future<void> _openActivity(ConnectedBrokerAccount account) async {
    await showDialog<void>(
      context: context,
      builder: (_) => _BrokerActivityDialog(
        account: account,
        brokerRepository: widget.brokerRepository,
      ),
    );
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
        final limits = repo.accountLimits;
        final canConnectMore = limits?.canConnect ?? true;
        final limitSummary = limits == null
            ? null
            : '${limits.usageLabel} • ${limits.planLabel}';
        final connectButtonLabel = isSimulated
            ? (accounts.isEmpty
                  ? 'Connect Zerodha (Simulated)'
                  : 'Add Another Account')
            : (accounts.isEmpty
                  ? 'Connect ${primaryProvider.brokerName}'
                  : 'Add Broker Account');

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (repo.isLoading) ...[
              const SizedBox(height: AppSpacing.s16),
              const AppCardSkeleton(
                height: 64,
                message: 'Updating broker connection state...',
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
            if (!canConnectMore && limits != null) ...[
              const SizedBox(height: AppSpacing.s16),
              AppFeedbackBanner(
                title: 'Broker Account Limit Reached',
                message:
                    '${limits.usageLabel} on ${limits.planLabel}. Disconnect an account or upgrade your plan to connect another broker.',
                variant: AppFeedbackVariant.warning,
              ),
            ],
            const SizedBox(height: AppSpacing.s24),
            AppCard(
              header: AppSectionHeader(
                title: 'Connected Broker Accounts (${accounts.length})',
                subtitle: limitSummary,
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
                      enabled: !repo.isLoading && canConnectMore,
                      onPressed: canConnectMore
                          ? () => _openConnectFlow(primaryProvider)
                          : null,
                    ),
                  ],
                ),
              ),
              child: accounts.isEmpty
                  ? AppEmptyState(
                      icon: const Icon(Icons.link_off_rounded),
                      title: 'No Broker Accounts Connected',
                      description: isSimulated
                          ? 'Connecting a broker is optional. You can browse your Dashboard and Recommendations freely without linking an account. Connect a simulated Zerodha account when you want to place equity or multi-leg strategy orders.'
                          : 'Connecting a broker is optional. You can browse your Dashboard and Recommendations freely without linking an account. Connect a supported broker via backend OAuth when ready to sync holdings or execute recommendations.',
                      action: AppButton(
                        text: isSimulated
                            ? 'Connect Zerodha (Simulated)'
                            : 'Connect ${primaryProvider.brokerName}',
                        icon: const Icon(Icons.link_rounded),
                        enabled: !repo.isLoading && canConnectMore,
                        onPressed: canConnectMore
                            ? () => _openConnectFlow(primaryProvider)
                            : null,
                      ),
                    )
                  : ListView.separated(
                      shrinkWrap: true,
                      physics: const NeverScrollableScrollPhysics(),
                      itemCount: accounts.length,
                      separatorBuilder: (_, _) =>
                          const SizedBox(height: AppDensity.rowGap),
                      itemBuilder: (context, index) {
                        final account = accounts[index];
                        return _ConnectedAccountCard(
                          account: account,
                          palette: palette,
                          formattedAuthTime: _formatDateTime(
                            account.lastAuthenticatedAt,
                          ),
                          formattedSyncTime: _formatDateTime(
                            account.lastSyncAt,
                          ),
                          formattedExpiryTime: account.tokenExpiry == null
                              ? null
                              : _formatDateTime(account.tokenExpiry!),
                          isExpiringSoon:
                              account.tokenExpiry != null &&
                              account.status == BrokerAccountStatus.connected &&
                              account.tokenExpiry!.isAfter(DateTime.now()) &&
                              account.tokenExpiry!.difference(DateTime.now()) <=
                                  const Duration(hours: 2),
                          isBusy: repo.isLoading,
                          onCompleteSetup: !isSimulated && account.isZerodha
                              ? () => _openZerodhaSetup(
                                  accountId: account.id,
                                  initialAlias: account.accountAlias,
                                  isReconnect: account.needsReconnect,
                                )
                              : null,
                          onCheckUpstoxIp:
                              !isSimulated &&
                                  account.brokerCode == 'UPSTOX' &&
                                  account.status ==
                                      BrokerAccountStatus.connected
                              ? () => _checkUpstoxIp(account)
                              : null,
                          onSync: account.canSync
                              ? () => _syncAccount(account)
                              : null,
                          onReconnect:
                              account.needsReconnect ||
                                  (!isSimulated &&
                                      account.brokerCode == 'UPSTOX' &&
                                      account.status ==
                                          BrokerAccountStatus.connected)
                              ? () => _reconnectAccount(account)
                              : null,
                          onRename: () => _openRenameDialog(account),
                          onSetPrimary:
                              account.status !=
                                      BrokerAccountStatus.disconnected &&
                                  !account.isPrimary
                              ? () => _updateAccountSettings(
                                  account,
                                  isPrimary: true,
                                )
                              : null,
                          onToggleSync:
                              account.status != BrokerAccountStatus.disconnected
                              ? () => _updateAccountSettings(
                                  account,
                                  syncEnabled: !account.syncEnabled,
                                )
                              : null,
                          onViewActivity: () => _openActivity(account),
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
            if (brokers.any((broker) => broker.executionIp.isNotEmpty)) ...[
              _AssignedExecutionIpCard(
                ip: brokers
                    .firstWhere((broker) => broker.executionIp.isNotEmpty)
                    .executionIp,
              ),
              const SizedBox(height: AppSpacing.s16),
            ] else if (brokers.any((broker) => !broker.isSimulated)) ...[
              const _AssignedExecutionIpCard(ip: ''),
              const SizedBox(height: AppSpacing.s16),
            ],
            AppCard(
              header: const AppSectionHeader(
                title: 'Available Brokers',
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
                          isAccountLimitReached: !canConnectMore,
                          onConnect:
                              broker.brokerCode == 'UPSTOX' &&
                                  !broker.isSimulated
                              ? () => _openUpstoxSetup(
                                  broker,
                                  canConnect:
                                      broker.isAvailableForConnection &&
                                      canConnectMore,
                                )
                              : _showsHostedBrokerSetup(broker) ||
                                    broker.isAvailableForConnection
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

class _UpstoxSetupDialog extends StatelessWidget {
  const _UpstoxSetupDialog({
    required this.executionIp,
    required this.redirectUrl,
    required this.canConnect,
    required this.brokerAvailable,
  });

  final String executionIp;
  final String redirectUrl;
  final bool canConnect;
  final bool brokerAvailable;

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Set up Upstox'),
      content: SizedBox(
        width: 420,
        child: SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            mainAxisSize: MainAxisSize.min,
            children: [
              if (!brokerAvailable)
                const AppFeedbackBanner(
                  title: 'Setup preview',
                  message: 'Real account linking is not enabled. An approved Upstox Business API app and verified callback are required. Do not enter or send a personal app key or secret.',
                  variant: AppFeedbackVariant.info,
                )
              else if (!canConnect)
                const Text('Your broker account limit has been reached.'),
              const SizedBox(height: AppSpacing.s12),
              const Text('1. Configure the approved Upstox app'),
              const Text(
                'Open My Apps on Upstox to configure the approved Business API app. Your administrator keeps its key and secret on the server. Enter your PIN or OTP only on Upstox.',
              ),
              if (redirectUrl.isNotEmpty) ...[
                SelectableText(redirectUrl),
                TextButton.icon(
                  onPressed: () =>
                      Clipboard.setData(ClipboardData(text: redirectUrl)),
                  icon: const Icon(Icons.copy),
                  label: const Text('Copy Upstox Redirect URL'),
                ),
              ] else
                const Text(
                  'Ask your administrator to configure the redirect URL.',
                ),
              const Text(
                'Postback is optional and separate from login. Leave it blank unless your administrator supplies an approved order-update URL.',
              ),
              TextButton(
                onPressed: () async {
                  try {
                    if (await launchUrl(
                      Uri.https('account.upstox.com', '/developer/apps'),
                      mode: LaunchMode.externalApplication,
                    ))
                      return;
                  } catch (_) {
                    // Present a local failure rather than closing setup.
                  }
                  if (context.mounted) {
                    ScaffoldMessenger.maybeOf(context)?.showSnackBar(
                      const SnackBar(
                        content: Text('Could not open Upstox My Apps.'),
                      ),
                    );
                  }
                },
                child: const Text('Open Upstox My Apps'),
              ),
              const SizedBox(height: AppSpacing.s12),
              const Text('2. Register the assigned static IP'),
              if (executionIp.isNotEmpty) ...[
                SelectableText(executionIp),
                TextButton.icon(
                  onPressed: () async {
                    await Clipboard.setData(ClipboardData(text: executionIp));
                  },
                  icon: const Icon(Icons.copy),
                  label: const Text('Copy Upstox IP'),
                ),
              ] else
                const Text(
                  'No IP assigned yet. Contact your organization admin.',
                ),
              const SizedBox(height: AppSpacing.s12),
              const Text('3. Sign in at Upstox'),
              const Text(
                'Sign in on Upstox and return to WiseInvestor to sync your portfolio. Reconnect the next day when the session expires, or after changing the registered IP.',
              ),
              const SizedBox(height: AppSpacing.s12),
              const Text('4. Verify the execution route before trading'),
              const Text(
                'Once connected, use Check registered IP on your Upstox account. A registration match is not proof of order routing and does not enable live orders.',
              ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(false),
          child: const Text('Close'),
        ),
        if (canConnect)
          AppButton(
            text: 'Continue to Upstox sign-in',
            onPressed: () => Navigator.of(context).pop(true),
          ),
      ],
    );
  }
}

class _AssignedExecutionIpCard extends StatelessWidget {
  const _AssignedExecutionIpCard({required this.ip});

  final String ip;

  @override
  Widget build(BuildContext context) {
    return AppCard(
      header: const AppSectionHeader(title: 'Assigned Execution IP'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (ip.isEmpty)
            const Text(
              'No IP assigned yet. Ask your organization admin to assign one before trading.',
            )
          else ...[
            SelectableText(ip),
            TextButton.icon(
              onPressed: () async {
                await Clipboard.setData(ClipboardData(text: ip));
                if (context.mounted) {
                  ScaffoldMessenger.maybeOf(context)?.showSnackBar(
                    const SnackBar(content: Text('Execution IP copied')),
                  );
                }
              },
              icon: const Icon(Icons.copy),
              label: const Text('Copy IP'),
            ),
            const Text(
              'Allowlist this IP in your broker portal. An assigned IP is not a verified trading route.',
            ),
          ],
        ],
      ),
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
    required this.formattedSyncTime,
    this.formattedExpiryTime,
    this.isExpiringSoon = false,
    required this.isBusy,
    this.onCompleteSetup,
    this.onCheckUpstoxIp,
    this.onDisconnect,
    this.onReconnect,
    this.onRename,
    this.onSync,
    this.onSetPrimary,
    this.onToggleSync,
    this.onViewActivity,
    this.onSimulateExpiry,
  });

  final ConnectedBrokerAccount account;
  final AppColorPalette palette;
  final String formattedAuthTime;
  final String formattedSyncTime;
  final String? formattedExpiryTime;
  final bool isExpiringSoon;
  final bool isBusy;
  final VoidCallback? onCompleteSetup;
  final VoidCallback? onCheckUpstoxIp;
  final VoidCallback? onReconnect;
  final VoidCallback? onRename;
  final VoidCallback? onSync;
  final VoidCallback? onSetPrimary;
  final VoidCallback? onToggleSync;
  final VoidCallback? onViewActivity;
  final VoidCallback? onSimulateExpiry;
  final VoidCallback? onDisconnect;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isConnected = account.status == BrokerAccountStatus.connected;
    final isSimulated = account.isSimulated;
    final margin = account.marginIfKnown;
    final effectiveClientId = account.displayClientId;
    final clientLabel = effectiveClientId.isEmpty
        ? 'ID pending'
        : 'Client ID: $effectiveClientId';
    final maskedKeyPart = account.maskedApiKey.trim().isNotEmpty
        ? ' • Key: ${account.maskedApiKey.trim()}'
        : '';
    final summaryLine = margin != null
        ? (isSimulated
              ? '$clientLabel • Simulated margin: ${InrFormatter.format(margin)}'
              : '$clientLabel$maskedKeyPart • Available Margin: ${InrFormatter.format(margin)}')
        : '$clientLabel$maskedKeyPart';
    final statusLine = isConnected
        ? (isSimulated
              ? 'Simulated session active • Authenticated $formattedAuthTime'
              : (formattedExpiryTime == null
                    ? 'Authenticated $formattedAuthTime'
                    : 'Authenticated $formattedAuthTime • Expires $formattedExpiryTime'))
        : account.isConfiguredPendingLogin
        ? 'Credentials saved — complete Zerodha login to finish connecting'
        : account.status.descriptionFor(isSimulated: isSimulated);
    final statusVariant = switch (account.status) {
      BrokerAccountStatus.connected => AppStatusVariant.success,
      BrokerAccountStatus.pending => AppStatusVariant.warning,
      BrokerAccountStatus.reconnectRequired => AppStatusVariant.warning,
      BrokerAccountStatus.disconnected => AppStatusVariant.neutral,
      BrokerAccountStatus.error => AppStatusVariant.danger,
    };
    final syncLine = account.hasSyncError
        ? 'Last sync failed: ${account.lastSyncError ?? 'unknown error'}'
        : (account.lastError?.trim().isNotEmpty ?? false)
        ? 'Last error: ${account.lastError}'
        : account.lastSyncStatus == BrokerSyncStatus.never
        ? 'Not synced yet • Auto-sync ${account.syncEnabled ? 'on' : 'off'}'
        : 'Last sync $formattedSyncTime • Auto-sync ${account.syncEnabled ? 'on' : 'off'}';
    final syncColor = account.hasSyncError
        ? theme.colorScheme.error
        : palette.textMuted;
    final menuItems = <PopupMenuEntry<String>>[
      if (onCompleteSetup != null)
        const PopupMenuItem<String>(
          value: 'setup',
          child: Text('Manage /Zerodha Setup'),
        ),
      if (onRename != null)
        const PopupMenuItem<String>(
          value: 'rename',
          child: Text('Rename Account'),
        ),
      if (onSetPrimary != null)
        const PopupMenuItem<String>(
          value: 'primary',
          child: Text('Set as Primary Account'),
        ),
      if (onToggleSync != null)
        PopupMenuItem<String>(
          value: 'sync',
          child: Text(
            account.syncEnabled ? 'Disable Auto-Sync' : 'Enable Auto-Sync',
          ),
        ),
      if (onViewActivity != null)
        const PopupMenuItem<String>(
          value: 'activity',
          child: Text('View Activity'),
        ),
      if (onSimulateExpiry != null)
        const PopupMenuItem<String>(
          value: 'expire',
          child: Text('Simulate Session Expiry'),
        ),
    ];

    return Container(
      padding: AppSpacing.cardPadding,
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
                          variant: statusVariant,
                        ),
                        if (account.isPrimary)
                          const AppStatusBadge(
                            label: 'Primary',
                            variant: AppStatusVariant.info,
                          ),
                        if (!account.supportsOrders && !isSimulated)
                          const AppStatusBadge(
                            label: 'Read-Only',
                            variant: AppStatusVariant.neutral,
                          ),
                        if (isExpiringSoon)
                          const AppStatusBadge(
                            label: 'Expiring Soon',
                            variant: AppStatusVariant.warning,
                          ),
                        if (account.hasSyncError)
                          const AppStatusBadge(
                            label: 'Sync Failed',
                            variant: AppStatusVariant.danger,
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
                    if (account.executionIp.isNotEmpty) ...[
                      const SizedBox(height: 2),
                      SelectableText(
                        'Assigned Execution IP: ${account.executionIp}',
                      ),
                    ],
                    const SizedBox(height: 2),
                    Text(
                      statusLine,
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: isConnected
                            ? palette.textMuted
                            : palette.textPrimary,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      syncLine,
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: syncColor,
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
              if (onCompleteSetup != null &&
                  account.status == BrokerAccountStatus.pending)
                AppButton(
                  text: account.hasCredentials
                      ? 'Complete Login'
                      : 'Configure Credentials',
                  size: AppButtonSize.small,
                  icon: const Icon(Icons.vpn_key_outlined),
                  enabled: !isBusy,
                  onPressed: onCompleteSetup,
                ),
              if (onCheckUpstoxIp != null)
                AppButton(
                  text: 'Check registered IP',
                  variant: AppButtonVariant.outlined,
                  size: AppButtonSize.small,
                  enabled: !isBusy,
                  onPressed: onCheckUpstoxIp,
                ),
              if (onSync != null)
                AppButton(
                  text: 'Sync Now',
                  variant: AppButtonVariant.outlined,
                  size: AppButtonSize.small,
                  icon: const Icon(Icons.sync_rounded),
                  enabled: !isBusy,
                  onPressed: onSync,
                ),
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
              if (menuItems.isNotEmpty)
                PopupMenuButton<String>(
                  tooltip: 'Account options',
                  enabled: !isBusy,
                  onSelected: (value) {
                    switch (value) {
                      case 'setup':
                        onCompleteSetup?.call();
                      case 'rename':
                        onRename?.call();
                      case 'primary':
                        onSetPrimary?.call();
                      case 'sync':
                        onToggleSync?.call();
                      case 'activity':
                        onViewActivity?.call();
                      case 'expire':
                        onSimulateExpiry?.call();
                    }
                  },
                  itemBuilder: (context) => menuItems,
                  icon: Icon(
                    Icons.more_vert_rounded,
                    color: palette.textSecondary,
                    size: 20,
                  ),
                ),
            ],
          );

          if (isCompact || onCheckUpstoxIp != null) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                details,
                const SizedBox(height: AppDensity.rowGap),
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
    required this.isAccountLimitReached,
    this.onConnect,
  });

  final BrokerProviderInfo provider;
  final int connectedCount;
  final AppColorPalette palette;
  final bool isBusy;
  final bool isAccountLimitReached;
  final VoidCallback? onConnect;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final adapterAvailable = provider.isAvailableForConnection;
    final canConnect = adapterAvailable && !isAccountLimitReached;
    final hasUpstoxGuide =
        provider.brokerCode == 'UPSTOX' && !provider.isSimulated;
    final hasHostedSetup = _showsHostedBrokerSetup(provider);
    final hasSetupGuide = hasUpstoxGuide || hasHostedSetup;
    final capabilities = <String>[
      if (provider.supportsOrders)
        'Orders'
      else if (provider.isBackendAdapterReady &&
          (provider.supportsFunds ||
              provider.supportsHoldings ||
              provider.supportsPositions))
        'Read-Only',
      if (provider.supportsQuotes) 'Quotes',
      if (provider.supportsFunds) 'Funds',
      if (provider.supportsHoldings) 'Holdings',
      if (provider.supportsPositions) 'Positions',
      if (provider.supportsWebsocket) 'Streaming',
    ];
    final exchangeSummary = provider.supportedExchanges.isEmpty
        ? null
        : provider.supportedExchanges.join(' • ');

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.s8),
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
                          label: hasHostedSetup
                              ? 'Setup Required'
                              : provider.availabilityNote,
                          variant: adapterAvailable
                              ? AppStatusVariant.success
                              : AppStatusVariant.neutral,
                        ),
                        if (provider.connectionModeLabel.trim().isNotEmpty)
                          AppStatusBadge(
                            label:
                                provider.brokerCode.trim().toUpperCase() ==
                                    'GROWW'
                                ? 'Daily approval'
                                : provider.connectionModeLabel,
                            variant: AppStatusVariant.neutral,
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
                      provider.brokerCode.trim().toUpperCase() == 'GROWW'
                          ? 'Connect with Groww API details'
                          : provider.tagline,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: palette.textSecondary,
                      ),
                    ),
                    if (provider.description.trim().isNotEmpty) ...[
                      const SizedBox(height: 2),
                      Text(
                        provider.description,
                        style: theme.textTheme.labelSmall?.copyWith(
                          color: palette.textMuted,
                        ),
                      ),
                    ],
                    if (capabilities.isNotEmpty || exchangeSummary != null) ...[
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
                          if (exchangeSummary != null)
                            AppStatusBadge(
                              label: exchangeSummary,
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
            text: hasUpstoxGuide
                ? 'Upstox Setup'
                : hasHostedSetup
                ? 'Connect'
                : adapterAvailable
                ? (isAccountLimitReached
                      ? 'Limit Reached'
                      : (connectedCount > 0 ? 'Add Account' : 'Connect'))
                : (provider.isSimulated
                      ? 'Planned'
                      : (provider.isActive &&
                                provider.isBackendAdapterReady &&
                                !provider.isConfigured
                            ? 'Setup Pending'
                            : 'Inactive')),
            variant: canConnect
                ? AppButtonVariant.primary
                : AppButtonVariant.outlined,
            size: AppButtonSize.small,
            enabled: (hasSetupGuide || canConnect) && !isBusy,
            onPressed: hasSetupGuide || canConnect ? onConnect : null,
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

class _BackendCredentialsDialog extends StatefulWidget {
  const _BackendCredentialsDialog({
    required this.provider,
    required this.brokerRepository,
    required this.initialAlias,
    required this.initialClientId,
    this.reconnectAccountId,
    required this.isReconnect,
    required this.onConnectionFailed,
    this.localWebOrigin,
  });

  final BrokerProviderInfo provider;
  final BrokerConnectionRepository brokerRepository;
  final String initialAlias;
  final String initialClientId;
  final String? reconnectAccountId;
  final bool isReconnect;
  final VoidCallback onConnectionFailed;
  final Uri? localWebOrigin;

  @override
  State<_BackendCredentialsDialog> createState() =>
      _BackendCredentialsDialogState();
}

class _BackendCredentialsDialogState extends State<_BackendCredentialsDialog> {
  late final List<BrokerSetupField> _setupFields;
  late final Map<String, TextEditingController> _fieldControllers;
  final Map<String, String?> _fieldErrors = <String, String?>{};
  bool _isWorking = false;
  String? _dialogError;

  bool get _isShoonya =>
      widget.provider.brokerCode.trim().toUpperCase() == 'SHOONYA';

  Future<void> _openShoonyaSignIn() async {
    final appId = _fieldControllers['api_key']?.text.trim() ?? '';
    if (appId.isEmpty) {
      setState(
        () =>
            _fieldErrors['api_key'] = 'Enter your Shoonya API client ID first.',
      );
      return;
    }
    final url = Uri.https('api.shoonya.com', '/OAuthlogin/authorize/oauth', {
      'client_id': appId,
    });
    try {
      if (await launchUrl(url, mode: LaunchMode.externalApplication)) return;
    } catch (_) {
      // Do not include the broker URL or credential values in an error.
    }
    if (mounted) {
      setState(
        () => _dialogError = 'Could not open Shoonya. Use the authorization link from your Shoonya API setup.',
      );
    }
  }

  bool get _isAngelOne =>
      widget.provider.brokerCode.trim().toUpperCase() == 'ANGELONE';

  bool get _isDhan => widget.provider.brokerCode.trim().toUpperCase() == 'DHAN';
  String? _dhanAttempt;
  Uri? _dhanLoginUrl;

  Map<String, dynamic> get _dhanDetails => {
    for (final key in [
      'broker_client_id',
      'api_key',
      'api_secret',
      'account_alias',
    ])
      key: _fieldControllers[key]?.text.trim() ?? '',
    if (widget.reconnectAccountId != null)
      'account_id': int.parse(widget.reconnectAccountId!),
  };

  Future<void> _startDhanSignIn() async {
    if (_isWorking) return;
    final details = _dhanDetails;
    if ([
      'broker_client_id',
      'api_key',
      'api_secret',
    ].any((key) => details[key] == '')) {
      setState(
        () => _dialogError =
            'Enter your Dhan Client ID, API Key and API Secret first.',
      );
      return;
    }
    setState(() {
      _isWorking = true;
      _dialogError = null;
      _dhanAttempt = null;
      _dhanLoginUrl = null;
      _fieldControllers['request_token']?.clear();
    });
    try {
      final response = await widget.brokerRepository.startDhanConsent(details);
      final attempt = response['attempt_id'];
      final url = Uri.tryParse(response['login_url']?.toString() ?? '');
      if (attempt is! String ||
          !RegExp(r'^[A-Za-z0-9_-]{43}$').hasMatch(attempt) ||
          url == null ||
          url.scheme != 'https' ||
          url.host != 'auth.dhan.co' ||
          url.port != 443 ||
          url.userInfo.isNotEmpty ||
          url.path != '/login/consentApp-login') {
        throw const FormatException('Dhan sign-in could not be prepared.');
      }
      if (mounted)
        setState(() {
          _dhanAttempt = attempt;
          _dhanLoginUrl = url;
        });
    } catch (error) {
      if (mounted)
        setState(
          () => _dialogError = ApiParsing.friendlyError(
            error,
            fallback: 'Dhan sign-in could not be prepared.',
          ),
        );
    } finally {
      if (mounted) setState(() => _isWorking = false);
    }
  }

  Future<void> _openDhanSignIn() async {
    final url = _dhanLoginUrl;
    if (url == null || _isWorking) return;
    try {
      if (await launchUrl(url, mode: LaunchMode.externalApplication)) return;
    } catch (_) {
      // Do not put broker identifiers in error messages.
    }
    if (mounted)
      setState(
        () => _dialogError = 'Could not open Dhan. Check your browser pop-up settings, then retry.',
      );
  }

  static const _dhanFields = <BrokerSetupField>[
    BrokerSetupField(
      key: 'account_alias',
      label: 'Account Alias',
      required: false,
    ),
    BrokerSetupField(
      key: 'broker_client_id',
      label: 'Dhan Client ID',
      required: true,
    ),
    BrokerSetupField(
      key: 'api_key',
      label: 'Dhan API Key',
      isSensitive: true,
      required: true,
    ),
    BrokerSetupField(
      key: 'api_secret',
      label: 'Dhan API Secret',
      isSensitive: true,
      required: true,
    ),
    BrokerSetupField(
      key: 'request_token',
      label: 'One-time Token ID',
      isSensitive: true,
      required: true,
    ),
  ];

  bool get _isGroww =>
      widget.provider.brokerCode.trim().toUpperCase() == 'GROWW';
  bool get _hasSavedGroww =>
      _isGroww &&
      widget.reconnectAccountId != null &&
      widget.brokerRepository.accounts.any(
        (a) => a.id == widget.reconnectAccountId && a.hasCredentials,
      );
  bool _growwManual = false;
  bool _useSavedGroww = false;
  bool _checkingGrowwIp = false;
  String? _growwIpResult;

  static const _growwFields = <BrokerSetupField>[
    BrokerSetupField(
      key: 'account_alias',
      label: 'Account alias',
      required: false,
    ),
    BrokerSetupField(
      key: 'broker_client_id',
      label: 'Groww Client ID (UCC)',
      required: true,
    ),
    BrokerSetupField(
      key: 'api_key',
      label: 'Groww API Key',
      isSensitive: true,
      required: true,
    ),
    BrokerSetupField(
      key: 'api_secret',
      label: 'Groww API Secret',
      isSensitive: true,
      required: true,
    ),
    BrokerSetupField(
      key: 'access_token',
      label: 'Groww access token',
      isSensitive: true,
      required: true,
    ),
  ];

  bool _showSetupField(BrokerSetupField field) {
    if (_isDhan && field.key == 'request_token') return _dhanAttempt != null;
    if (!_isGroww) return true;
    if (field.key == 'access_token') return _growwManual;
    if (field.key == 'api_key' || field.key == 'api_secret') {
      return !_growwManual && !_useSavedGroww;
    }
    return true;
  }

  void _setGrowwManual(bool selected) {
    setState(() {
      _growwManual = selected;
      _useSavedGroww = !selected && _hasSavedGroww;
      _dialogError = null;
      _fieldErrors.clear();
      for (final key in ['api_key', 'api_secret', 'access_token']) {
        _fieldControllers[key]?.clear();
      }
    });
  }

  Future<void> _openGrowwApiPage() async {
    final url = Uri.https('groww.in', '/trade-api/api-keys');
    try {
      if (await launchUrl(url, mode: LaunchMode.externalApplication)) return;
    } catch (_) {
      // Keep errors independent of broker credentials.
    }
    if (mounted)
      setState(() => _dialogError = 'Could not open Groww API Keys.');
  }

  Future<void> _verifyGrowwIp() async {
    if (_checkingGrowwIp) return;
    setState(() {
      _checkingGrowwIp = true;
      _growwIpResult = null;
    });
    try {
      final result = await widget.brokerRepository.checkGrowwApiIp();
      if (!mounted) return;
      setState(
        () => _growwIpResult = switch (result['state']) {
          'match' => 'The API server’s public IP matches the assignment. Groww allowlisting and order routing are not verified.',
          'mismatch' => 'The API server’s public IP does not match the assigned IP. No trading route was enabled.',
          'unassigned' =>
            'No execution IP is assigned to your account in this organization.',
          _ => 'Could not check the API server’s public IP. The assignment is not verified.',
        },
      );
    } catch (_) {
      if (mounted)
        setState(
          () => _growwIpResult = 'Could not check the API server’s public IP.',
        );
    } finally {
      if (mounted) setState(() => _checkingGrowwIp = false);
    }
  }

  static const List<BrokerSetupField> _defaultCredentialFields =
      <BrokerSetupField>[
        BrokerSetupField(
          key: 'account_alias',
          label: 'Account Alias',
          required: false,
          hintText: 'e.g. Dhan Primary',
          helpText: 'Friendly label shown in your WiseInvestor account list.',
        ),
        BrokerSetupField(
          key: 'broker_client_id',
          label: 'Broker Client ID',
          required: true,
          hintText: 'e.g. 1000000001',
        ),
        BrokerSetupField(
          key: 'access_token',
          label: 'Access Token (24h)',
          fieldType: 'password',
          isSensitive: true,
          required: true,
          hintText: 'Paste JWT access token',
        ),
      ];

  @override
  void initState() {
    super.initState();
    _useSavedGroww = _hasSavedGroww;
    _setupFields = _isGroww
        ? _growwFields
        : _isDhan
        ? _dhanFields
        : widget.provider.setupFields.isNotEmpty
        ? widget.provider.setupFields
        : _defaultCredentialFields;
    _fieldControllers = <String, TextEditingController>{};
    for (final field in _setupFields) {
      final initial = switch (field.key) {
        'account_alias' =>
          widget.initialAlias.isNotEmpty
              ? widget.initialAlias
              : field.defaultValue,
        'broker_client_id' =>
          widget.initialClientId.isNotEmpty
              ? widget.initialClientId
              : field.defaultValue,
        _ => field.isSensitive ? '' : field.defaultValue,
      };
      _fieldControllers[field.key] = TextEditingController(text: initial);
    }
  }

  @override
  void dispose() {
    for (final field in _setupFields) {
      if (field.isSensitive) {
        _fieldControllers[field.key]?.clear();
      }
      _fieldControllers[field.key]?.dispose();
    }
    super.dispose();
  }

  String _fieldLabel(BrokerSetupField field) =>
      _isAngelOne && field.key == 'otp_code'
      ? 'TOTP code (6 digits)'
      : field.label;

  Future<void> _submit() async {
    if (_isWorking) return;
    final errors = <String, String?>{};
    for (final field in _setupFields.where(_showSetupField)) {
      final val = (_fieldControllers[field.key]?.text ?? '').trim();
      if (field.required && val.isEmpty) {
        errors[field.key] = '${_fieldLabel(field)} is required.';
      } else if (field.key == 'access_token' &&
          val.isNotEmpty &&
          RegExp(r'\s').hasMatch(val)) {
        errors[field.key] = '${field.label} must not contain whitespace.';
      } else if (field.key == 'broker_client_id' &&
          val.isNotEmpty &&
          RegExp(r'\s').hasMatch(val)) {
        errors[field.key] = '${field.label} must not contain whitespace.';
      }
    }
    if (errors.isNotEmpty) {
      setState(() {
        _fieldErrors
          ..clear()
          ..addAll(errors);
        _dialogError = null;
      });
      return;
    }

    setState(() {
      _isWorking = true;
      _dialogError = null;
      _fieldErrors.clear();
    });

    final aliasText = (_fieldControllers['account_alias']?.text ?? '').trim();
    final clientIdText = (_fieldControllers['broker_client_id']?.text ?? '')
        .trim();
    final tokenText = (_fieldControllers['access_token']?.text ?? '').trim();

    try {
      final attempt = _dhanAttempt;
      if (_isDhan && attempt == null)
        throw StateError('Start Dhan sign-in first.');
      final account = _isGroww && !_growwManual
          ? await widget.brokerRepository.connectGrowwApproval({
              'broker_client_id': clientIdText,
              'account_alias': aliasText,
              if (widget.reconnectAccountId != null)
                'account_id': int.parse(widget.reconnectAccountId!),
              if (!_useSavedGroww) ...{
                'api_key': _fieldControllers['api_key']?.text.trim(),
                'api_secret': _fieldControllers['api_secret']?.text.trim(),
              },
            })
          : _isDhan
          ? await widget.brokerRepository.finishDhanConsent({
              ..._dhanDetails,
              'attempt_id': attempt,
              'token_id': _fieldControllers['request_token']?.text.trim(),
            })
          : await widget.brokerRepository.connectWithCredentials(
              brokerCode: widget.provider.brokerCode,
              accessToken: tokenText,
              accountId: widget.reconnectAccountId,
              accountAlias: aliasText,
              brokerClientId: clientIdText,
              apiKey: (_isShoonya || _isAngelOne)
                  ? _fieldControllers['api_key']?.text
                  : null,
              brokerPin: _isAngelOne
                  ? _fieldControllers['broker_pin']?.text
                  : null,
              otpCode: _isAngelOne ? _fieldControllers['otp_code']?.text : null,
              apiSecret: _isShoonya
                  ? _fieldControllers['api_secret']?.text
                  : null,
              requestToken: _isShoonya
                  ? _fieldControllers['request_token']?.text
                  : null,
            );
      if (!mounted) return;
      for (final field in _setupFields.where((field) => field.isSensitive)) {
        _fieldControllers[field.key]?.clear();
      }
      if (mounted) {
        Navigator.of(context).pop(account);
      }
    } catch (error) {
      if (!mounted) return;
      if (_isDhan) {
        _dhanAttempt = null;
        _dhanLoginUrl = null;
        _fieldControllers['request_token']?.clear();
      }
      if (_isAngelOne) {
        _fieldControllers['broker_pin']?.clear();
        _fieldControllers['otp_code']?.clear();
      }
      widget.onConnectionFailed();
      setState(() {
        _isWorking = false;
        _dialogError = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to verify broker credentials.',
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
    final origin = Uri.base;
    final shoonyaCallback =
        _isShoonya &&
            kIsWeb &&
            {'http', 'https'}.contains(origin.scheme) &&
            {'localhost', '127.0.0.1', '::1'}.contains(origin.host)
        ? origin.resolve('/shoonya-callback.html').toString()
        : null;
    final isDhan = _isDhan;
    final browserOrigin = widget.localWebOrigin ?? (kIsWeb ? origin : null);
    final growwLocal =
        browserOrigin != null &&
        {'http', 'https'}.contains(browserOrigin.scheme) &&
        {'localhost', '127.0.0.1', '::1'}.contains(browserOrigin.host);
    final dhanCallback =
        isDhan &&
            browserOrigin != null &&
            {'http', 'https'}.contains(browserOrigin.scheme) &&
            {'localhost', '127.0.0.1', '::1'}.contains(browserOrigin.host)
        ? browserOrigin.resolve('/dhan-callback.html').toString()
        : null;
    final title = widget.isReconnect
        ? 'Reconnect ${widget.provider.brokerName}'
        : 'Connect ${widget.provider.brokerName}';
    final instructions = isDhan
        ? 'In Dhan Web, open My Profile → Get Trading & Data APIs and choose API Key. '
              'Register the Redirect URL below. Postback is optional for sign-in. '
              'Enter the app details here, then sign in on Dhan and copy the returned Token ID.'
        : _isShoonya
        ? 'Step 2: Enter the Client ID and Secret Code from the Shoonya app. Step 3: Sign in on Shoonya, then paste only the one-time code shown by the return page. Shoonya also requires the actual API server egress IP to be whitelisted.'
        : _isAngelOne
        ? 'Use your own SmartAPI app key, Angel One client ID, PIN and the current TOTP code (six digits) from your authenticator app. Do not enter the reusable setup key or QR code. WiseInvestor stores the app key and session encrypted, not the PIN or code. This pilot syncs portfolio only.'
        : _isGroww
        ? (_growwManual
              ? 'Paste a Groww access token if you generated one on Groww. This pilot syncs your portfolio only.'
              : 'Generate an API key on Groww, approve access there for today, then return and save the Groww details. No callback or postback is needed.')
        : 'Credentials are verified live by the WiseInvestor backend and encrypted at rest. Tokens never remain in plain text on the client.';

    return AlertDialog(
      title: Text(title),
      content: SizedBox(
        width: dialogWidth,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (_isShoonya) ...[
                Text(
                  'Step 1: Register the callback URL',
                  style: Theme.of(context).textTheme.titleSmall,
                ),
                const SizedBox(height: AppSpacing.s8),
                if (shoonyaCallback != null) ...[
                  SelectableText(shoonyaCallback),
                  AppButton(
                    text: 'Copy callback URL',
                    variant: AppButtonVariant.outlined,
                    onPressed: () async {
                      await Clipboard.setData(
                        ClipboardData(text: shoonyaCallback),
                      );
                      if (!context.mounted) return;
                      ScaffoldMessenger.maybeOf(context)?.showSnackBar(
                        const SnackBar(content: Text('Callback URL copied.')),
                      );
                    },
                  ),
                  const Text(
                    'Paste this exact URL into your Shoonya personal API app. '
                    'Use it only on this computer. If Shoonya rejects the '
                    'local URL, stop before creating the app.',
                  ),
                ] else
                  const Text(
                    'Open this pilot in WiseInvestor on localhost or '
                    '127.0.0.1 to get its callback URL.',
                  ),
                const SizedBox(height: AppSpacing.s12),
              ],
              AppFeedbackBanner(
                title: isDhan
                    ? 'How to connect DhanHQ'
                    : 'Direct Credential Verification',
                message: instructions,
                variant: AppFeedbackVariant.info,
              ),
              if (isDhan && dhanCallback != null) ...[
                const SizedBox(height: AppSpacing.s12),
                const Text('Step 1: Register the Dhan Redirect URL'),
                SelectableText(dhanCallback),
                AppButton(
                  text: 'Copy Redirect URL',
                  variant: AppButtonVariant.outlined,
                  onPressed: () =>
                      Clipboard.setData(ClipboardData(text: dhanCallback)),
                ),
              ] else if (isDhan)
                const Text(
                  'Open WiseInvestor on localhost for this local Dhan pilot.',
                ),
              if (_isAngelOne && growwLocal) ...[
                const SizedBox(height: AppSpacing.s8),
                const Text(
                  'If SmartAPI asks for a Redirect URL when you create the local '
                  'app, use the value below. PIN + TOTP sign-in does not use a callback.',
                ),
                const SelectableText('http://127.0.0.1'),
                AppButton(
                  text: 'Copy SmartAPI registration URL',
                  variant: AppButtonVariant.outlined,
                  onPressed: () => Clipboard.setData(
                    const ClipboardData(text: 'http://127.0.0.1'),
                  ),
                ),
              ],
              if (_isGroww) ...[
                if (growwLocal && browserOrigin != null) ...[
                  const SizedBox(height: AppSpacing.s8),
                  ExpansionTile(
                    title: const Text('Redirect URL (optional)'),
                    children: [
                      const Text(
                        'Groww daily approval does not use a redirect. '
                        'Use this local URL only if the API setup form asks for one.',
                      ),
                      SelectableText(
                        browserOrigin
                            .resolve('/groww-callback.html')
                            .toString(),
                      ),
                      AppButton(
                        text: 'Copy Groww Redirect URL',
                        variant: AppButtonVariant.outlined,
                        onPressed: () => Clipboard.setData(
                          ClipboardData(
                            text: browserOrigin
                                .resolve('/groww-callback.html')
                                .toString(),
                          ),
                        ),
                      ),
                    ],
                  ),
                ],
                const SizedBox(height: AppSpacing.s8),
                AppButton(
                  text: 'Open Groww API page',
                  variant: AppButtonVariant.outlined,
                  onPressed: _openGrowwApiPage,
                ),
                if (!growwLocal)
                  const Text(
                    'Open WiseInvestor on localhost for this local Groww pilot.',
                  ),
                TextButton(
                  onPressed: _isWorking
                      ? null
                      : () => _setGrowwManual(!_growwManual),
                  child: Text(
                    _growwManual
                        ? 'Use API Key and Secret'
                        : 'Use a manually generated token instead',
                  ),
                ),
                if (!_growwManual && _hasSavedGroww)
                  TextButton(
                    onPressed: _isWorking
                        ? null
                        : () => setState(() {
                            _useSavedGroww = !_useSavedGroww;
                            _dialogError = null;
                          }),
                    child: Text(
                      _useSavedGroww
                          ? 'Replace saved API key and secret'
                          : 'Use saved API key and secret',
                    ),
                  ),
                const SizedBox(height: AppSpacing.s8),
                const Text('Execution IP'),
                if (widget.provider.executionIp.isNotEmpty) ...[
                  SelectableText(widget.provider.executionIp),
                  AppButton(
                    text: 'Copy assigned IP',
                    variant: AppButtonVariant.outlined,
                    onPressed: () => Clipboard.setData(
                      ClipboardData(text: widget.provider.executionIp),
                    ),
                  ),
                  AppButton(
                    text: 'Check API server IP',
                    variant: AppButtonVariant.outlined,
                    isLoading: _checkingGrowwIp,
                    onPressed: _checkingGrowwIp || !growwLocal
                        ? null
                        : _verifyGrowwIp,
                  ),
                ] else
                  const Text('No execution IP is assigned for your account.'),
                if (_growwIpResult != null) Text(_growwIpResult!),
              ],
              if (_dialogError != null) ...[
                const SizedBox(height: AppSpacing.s12),
                AppFeedbackBanner(
                  title: 'Verification Failed',
                  message: _dialogError!,
                  variant: AppFeedbackVariant.error,
                ),
              ],
              for (final field in _setupFields)
                if (_showSetupField(field)) ...[
                  const SizedBox(height: AppSpacing.s12),
                  if (isDhan && field.key == 'request_token') ...[
                    AppButton(
                      text: 'Open Dhan sign-in',
                      variant: AppButtonVariant.outlined,
                      onPressed: _isWorking ? null : _openDhanSignIn,
                    ),
                    const SizedBox(height: AppSpacing.s8),
                  ],
                  if (_isShoonya && field.key == 'request_token') ...[
                    AppButton(
                      text: 'Open Shoonya sign-in',
                      variant: AppButtonVariant.outlined,
                      onPressed: _isWorking ? null : _openShoonyaSignIn,
                    ),
                    const SizedBox(height: AppSpacing.s8),
                  ],
                  if (field.isSensitive ||
                      field.fieldType.trim().toLowerCase() == 'password')
                    AppPasswordTextField(
                      controller: _fieldControllers[field.key],
                      label: _fieldLabel(field),
                      isRequired: field.required,
                      isOptional: !field.required,
                      hintText: field.hintText.isNotEmpty
                          ? field.hintText
                          : 'Enter ${field.label}',
                      helperText: field.helpText.isNotEmpty
                          ? field.helpText
                          : null,
                      errorText: _fieldErrors[field.key],
                      enabled: !_isWorking,
                      onChanged: (_) {
                        if (_fieldErrors[field.key] != null ||
                            _dialogError != null) {
                          setState(() {
                            _fieldErrors[field.key] = null;
                            _dialogError = null;
                          });
                        }
                      },
                    )
                  else
                    AppTextField(
                      controller: _fieldControllers[field.key],
                      label: _fieldLabel(field),
                      isRequired: field.required,
                      isOptional: !field.required,
                      hintText: field.hintText.isNotEmpty
                          ? field.hintText
                          : null,
                      helperText: field.helpText.isNotEmpty
                          ? field.helpText
                          : null,
                      errorText: _fieldErrors[field.key],
                      enabled:
                          !_isWorking &&
                          !(widget.isReconnect &&
                              field.key == 'broker_client_id' &&
                              widget.initialClientId.trim().isNotEmpty),
                      onChanged: (_) {
                        if (_fieldErrors[field.key] != null ||
                            _dialogError != null) {
                          setState(() {
                            _fieldErrors[field.key] = null;
                            _dialogError = null;
                          });
                        }
                      },
                    ),
                ],
              if (widget.provider.docsUrl.trim().isNotEmpty) ...[
                const SizedBox(height: AppSpacing.s8),
                Text(
                  'Docs: ${widget.provider.docsUrl}',
                  style: Theme.of(context).textTheme.bodySmall,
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
        AppButton(
          text: _isGroww && !_growwManual
              ? (_useSavedGroww
                    ? 'Connect after daily approval'
                    : 'Save Groww details & connect')
              : isDhan
              ? (_dhanAttempt == null
                    ? 'Prepare Dhan sign-in'
                    : 'Verify & Connect')
              : (widget.isReconnect
                    ? 'Verify & Reconnect'
                    : 'Verify & Connect'),
          isLoading: _isWorking,
          enabled:
              !_isWorking &&
              (!isDhan || dhanCallback != null) &&
              (!_isGroww || growwLocal),
          onPressed: isDhan && _dhanAttempt == null
              ? _startDhanSignIn
              : _submit,
        ),
      ],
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
    this.reconnectAccountId,
    required this.isReconnect,
    required this.onConnectionFailed,
  });

  final BrokerProviderInfo provider;
  final BrokerConnectionRepository brokerRepository;
  final BrokerAuthLauncher authLauncher;
  final String initialAlias;
  final String initialClientId;
  final String? reconnectAccountId;
  final bool isReconnect;
  final VoidCallback onConnectionFailed;

  @override
  State<_BackendOAuthDialog> createState() => _BackendOAuthDialogState();
}

class _BackendOAuthDialogState extends State<_BackendOAuthDialog>
    with WidgetsBindingObserver {
  late final List<BrokerSetupField> _setupFields;
  late final Map<String, TextEditingController> _fieldControllers;
  final Map<String, String?> _fieldErrors = <String, String?>{};
  late final TextEditingController _callbackInputController;

  StreamSubscription<Uri>? _callbackSubscription;
  BrokerAuthInitiation? _initiation;
  bool _isWorking = false;
  bool _browserLaunchAttempted = false;
  bool _browserLaunched = false;
  String? _dialogError;
  String? _infoNotice;

  TextEditingController? get _aliasController =>
      _fieldControllers['account_alias'];
  TextEditingController? get _clientIdController =>
      _fieldControllers['broker_client_id'];

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _setupFields = widget.provider.effectiveSetupFields;
    _fieldControllers = <String, TextEditingController>{};
    for (final field in _setupFields) {
      final initial = switch (field.key) {
        'account_alias' =>
          widget.initialAlias.isNotEmpty
              ? widget.initialAlias
              : field.defaultValue,
        'broker_client_id' =>
          widget.initialClientId.isNotEmpty
              ? widget.initialClientId
              : field.defaultValue,
        _ => field.defaultValue,
      };
      _fieldControllers[field.key] = TextEditingController(text: initial);
    }
    _callbackInputController = TextEditingController();
    _callbackSubscription = widget.authLauncher.callbackUriStream.listen(
      _handleIncomingCallbackUri,
    );
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _callbackSubscription?.cancel();
    for (final controller in _fieldControllers.values) {
      controller.dispose();
    }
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
    final errors = <String, String?>{};
    for (final field in _setupFields) {
      final val = (_fieldControllers[field.key]?.text ?? '').trim();
      if (field.required && val.isEmpty) {
        errors[field.key] = '${field.label} is required.';
      }
    }
    if (errors.isNotEmpty) {
      setState(() {
        _fieldErrors
          ..clear()
          ..addAll(errors);
        _dialogError = null;
      });
      return;
    }

    setState(() {
      _isWorking = true;
      _dialogError = null;
      _infoNotice = null;
      _fieldErrors.clear();
    });

    try {
      final init = widget.reconnectAccountId != null
          ? await widget.brokerRepository.initiateReconnect(
              widget.reconnectAccountId!,
            )
          : await widget.brokerRepository.initiateConnection(
              brokerCode: widget.provider.brokerCode,
              accountAlias: (_aliasController?.text ?? '').trim(),
              brokerClientId: (_clientIdController?.text ?? '').trim(),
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

    final clientIdText = (_clientIdController?.text ?? '').trim();
    final aliasText = (_aliasController?.text ?? '').trim();

    try {
      final account = await widget.brokerRepository.completeConnectionCallback(
        brokerCode: parsed.brokerCode ?? init.brokerCode,
        state: parsed.state ?? init.state,
        requestToken: parsed.requestToken!,
        brokerClientId:
            parsed.brokerClientId ??
            (clientIdText.isEmpty ? null : clientIdText),
        accountAlias: aliasText.isEmpty ? null : aliasText,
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
    final subtitleText = widget.provider.connectionModeLabel.trim().isNotEmpty
        ? '${widget.provider.connectionModeLabel}: ${widget.provider.tagline}'
        : widget.provider.tagline;

    return AlertDialog(
      title: Text(title),
      content: SizedBox(
        width: dialogWidth,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              AppFeedbackBanner(
                title: 'Backend-Mediated Broker Authorization',
                message:
                    'Authorization URLs and token exchange are handled strictly by the WiseInvestor backend ($subtitleText). API secrets never touch the Flutter app.',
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
              for (final field in _setupFields) ...[
                const SizedBox(height: AppSpacing.s12),
                AppTextField(
                  controller: _fieldControllers[field.key],
                  label: field.label,
                  isRequired: field.required,
                  isOptional: !field.required,
                  obscureText:
                      field.isSensitive ||
                      field.fieldType.trim().toLowerCase() == 'password',
                  hintText: field.hintText.isNotEmpty ? field.hintText : null,
                  helperText: field.helpText.isNotEmpty ? field.helpText : null,
                  errorText: _fieldErrors[field.key],
                  enabled: !_isWorking && init == null,
                  onChanged: (_) {
                    if (_fieldErrors[field.key] != null ||
                        _dialogError != null) {
                      setState(() {
                        _fieldErrors[field.key] = null;
                        _dialogError = null;
                      });
                    }
                  },
                ),
              ],
              if (widget.provider.docsUrl.trim().isNotEmpty) ...[
                const SizedBox(height: AppSpacing.s8),
                Text(
                  'Docs: ${widget.provider.docsUrl}',
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              ],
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
        _clientIdError = clientId.isEmpty ? 'Enter a client ID.' : null;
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
      title: Text('Connect ${widget.provider.brokerName} (Simulated)'),
      content: SizedBox(
        width: dialogWidth,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const AppFeedbackBanner(
                title: 'Simulated connection',
                message: 'This creates a local sample account only. No broker credentials, authentication, or orders are sent.',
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
                label: '${widget.provider.brokerName} Client ID',
                isRequired: true,
                hintText: 'Enter the client ID',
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
          text: 'Connect simulated account',
          isLoading: _submitting,
          enabled: !_submitting,
          onPressed: _submit,
        ),
      ],
    );
  }
}

class _BrokerActivityDialog extends StatefulWidget {
  const _BrokerActivityDialog({
    required this.account,
    required this.brokerRepository,
  });

  final ConnectedBrokerAccount account;
  final BrokerConnectionRepository brokerRepository;

  @override
  State<_BrokerActivityDialog> createState() => _BrokerActivityDialogState();
}

class _BrokerActivityDialogState extends State<_BrokerActivityDialog> {
  late Future<List<BrokerConnectionEvent>> _eventsFuture;

  @override
  void initState() {
    super.initState();
    _eventsFuture = _loadEvents();
  }

  Future<List<BrokerConnectionEvent>> _loadEvents() {
    return widget.brokerRepository.fetchAccountEvents(widget.account.id);
  }

  void _retry() {
    setState(() {
      _eventsFuture = _loadEvents();
    });
  }

  String _formatTime(DateTime value) {
    final hour = value.hour.toString().padLeft(2, '0');
    final minute = value.minute.toString().padLeft(2, '0');
    return '${InrFormatter.formatDate(value)}, $hour:$minute';
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final dialogWidth = (MediaQuery.sizeOf(context).width - 80).clamp(
      260.0,
      520.0,
    );

    return AlertDialog(
      title: Text('${widget.account.brokerName} Activity'),
      content: SizedBox(
        width: dialogWidth,
        height: 360,
        child: FutureBuilder<List<BrokerConnectionEvent>>(
          future: _eventsFuture,
          builder: (context, snapshot) {
            if (snapshot.connectionState == ConnectionState.waiting) {
              return const AppTableSkeleton(
                rows: 4,
                showHeader: false,
                message: 'Loading broker account activity...',
              );
            }
            if (snapshot.hasError) {
              return Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  AppFeedbackBanner(
                    title: 'Activity Unavailable',
                    message: ApiParsing.friendlyError(
                      snapshot.error!,
                      fallback: 'Unable to load broker account activity.',
                    ),
                    variant: AppFeedbackVariant.error,
                  ),
                  const SizedBox(height: AppSpacing.s12),
                  AppButton(
                    text: 'Retry',
                    variant: AppButtonVariant.outlined,
                    size: AppButtonSize.small,
                    onPressed: _retry,
                  ),
                ],
              );
            }

            final events = snapshot.data ?? const <BrokerConnectionEvent>[];
            if (events.isEmpty) {
              return const AppEmptyState(
                icon: Icon(Icons.history_rounded),
                title: 'No Account Activity Yet',
                description: 'Connection, sync, and settings changes will appear here after the backend records them.',
              );
            }

            return ListView.separated(
              shrinkWrap: true,
              itemCount: events.length,
              separatorBuilder: (_, _) => const SizedBox(height: AppSpacing.s8),
              itemBuilder: (context, index) {
                final event = events[index];
                final detailText = event.detail.entries
                    .where((entry) => entry.key != 'account_id')
                    .map((entry) => '${entry.key}: ${entry.value}')
                    .join(' • ');
                return Container(
                  padding: const EdgeInsets.all(AppSpacing.s12),
                  decoration: BoxDecoration(
                    borderRadius: AppRadius.mediumAll,
                    border: Border.all(color: theme.colorScheme.outlineVariant),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Wrap(
                        spacing: AppSpacing.s8,
                        runSpacing: AppSpacing.s4,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          Text(
                            event.eventTypeLabel,
                            style: theme.textTheme.titleSmall?.copyWith(
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          AppStatusBadge(
                            label: _formatTime(event.createdAt),
                            variant: AppStatusVariant.neutral,
                          ),
                        ],
                      ),
                      if (event.actorEmail != null &&
                          event.actorEmail!.trim().isNotEmpty) ...[
                        const SizedBox(height: AppSpacing.s4),
                        Text(
                          'By ${event.actorEmail}',
                          style: theme.textTheme.bodySmall,
                        ),
                      ],
                      if (detailText.isNotEmpty) ...[
                        const SizedBox(height: AppSpacing.s4),
                        Text(detailText, style: theme.textTheme.bodySmall),
                      ],
                    ],
                  ),
                );
              },
            );
          },
        ),
      ),
      actions: [
        AppButton(
          text: 'Close',
          variant: AppButtonVariant.text,
          onPressed: () => Navigator.of(context).pop(),
        ),
      ],
    );
  }
}

class _RenameAccountDialog extends StatefulWidget {
  const _RenameAccountDialog({required this.initialAlias});

  final String initialAlias;

  @override
  State<_RenameAccountDialog> createState() => _RenameAccountDialogState();
}

class _RenameAccountDialogState extends State<_RenameAccountDialog> {
  late final TextEditingController _controller;
  String? _aliasError;

  @override
  void initState() {
    super.initState();
    _controller = TextEditingController(text: widget.initialAlias);
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _save() {
    final cleaned = _controller.text.trim();
    if (cleaned.isEmpty) {
      setState(() => _aliasError = 'Account alias cannot be empty.');
      return;
    }
    Navigator.of(context).pop(cleaned);
  }

  @override
  Widget build(BuildContext context) {
    final dialogWidth = (MediaQuery.sizeOf(context).width - 80).clamp(
      240.0,
      420.0,
    );

    return AlertDialog(
      title: const Text('Rename Broker Account'),
      content: SizedBox(
        width: dialogWidth,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              AppTextField(
                controller: _controller,
                label: 'Account Alias',
                isRequired: true,
                hintText: 'e.g. Primary Equity, Swing Trading',
                errorText: _aliasError,
                onChanged: (_) {
                  if (_aliasError != null) {
                    setState(() => _aliasError = null);
                  }
                },
              ),
            ],
          ),
        ),
      ),
      actions: [
        AppButton(
          text: 'Cancel',
          variant: AppButtonVariant.text,
          onPressed: () => Navigator.of(context).pop(),
        ),
        AppButton(text: 'Save', onPressed: _save),
      ],
    );
  }
}
