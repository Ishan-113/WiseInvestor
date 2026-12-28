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
import '../../shared/manual_broker_portal.dart';
import '../data/broker_repository.dart';
import '../screens/zerodha_setup_screen.dart';
import '../screens/upstox_personal_setup_screen.dart';
import 'broker_setup_layout.dart';
import 'privacy_value.dart';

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
    this.requiredOnboarding = false,
  });

  final BrokerConnectionRepository brokerRepository;
  final BrokerAuthLauncher? authLauncher;
  final ValueChanged<ConnectedBrokerAccount>? onAccountConnected;
  final VoidCallback? onDashboard;
  final VoidCallback? onOpenPortfolio;
  final Uri? localWebOrigin;
  final bool requiredOnboarding;

  @override
  State<BrokerConnectionsSection> createState() =>
      _BrokerConnectionsSectionState();
}

bool _showsHostedBrokerSetup(BrokerProviderInfo provider) =>
    !provider.isSimulated &&
    !provider.isAvailableForConnection &&
    const {'ANGELONE', 'SHOONYA', 'ALICEBLUE'}.contains(provider.brokerCode);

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

  Future<T?> _pushSetup<T>(WidgetBuilder builder) {
    return Navigator.of(context)
        .push<T>(MaterialPageRoute<T>(builder: builder));
  }

  Future<void> _openUpstoxSetup(
    BrokerProviderInfo provider, {
    required bool canConnect,
  }) async {
    if (provider.personalUpstoxAvailable && canConnect) {
      await _openPersonalUpstox(provider);
      return;
    }
    final proceed = await _pushSetup<bool>(
      (_) => _UpstoxSetupPage(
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

  Future<void> _openPersonalUpstox(
    BrokerProviderInfo provider, {
    String? accountId,
    String? initialAlias,
    String? initialClientId,
  }) async {
    if (!provider.personalUpstoxAvailable) {
      setState(
        () => _localErrorMessage =
            'Personal Upstox is not enabled for this local membership.',
      );
      return;
    }
    final connected = await _pushSetup<ConnectedBrokerAccount>(
      (_) => UpstoxPersonalSetupScreen(
        repository: widget.brokerRepository,
        redirectUrl: provider.setupRedirectUrl,
        accountId: accountId,
        initialAlias: initialAlias,
        initialClientId: initialClientId,
      ),
    );
    if (!mounted || connected == null) return;
    widget.onAccountConnected?.call(connected);
    if (mounted)
      setState(() {
        _localErrorMessage = null;
        _successMessage =
            'Personal Upstox portfolio connected. Orders are disabled.';
      });
  }

  bool _manualBrokerAccountAllowed(ConnectedBrokerAccount account) =>
      !widget.brokerRepository.isSimulatedMode &&
      !widget.brokerRepository.isLoading &&
      widget.brokerRepository.errorMessage == null &&
      !account.isSimulated &&
      account.status == BrokerAccountStatus.connected &&
      account.manualOrderReviewAllowed &&
      !account.isUsableForOrders &&
      manualBrokerPortalUri(account.brokerCode) != null;

  Future<void> _openManualBrokerPortalReview(
    ConnectedBrokerAccount account,
  ) async {
    final repo = widget.brokerRepository;
    final original = repo.findById(account.id);
    if (original == null || !_manualBrokerAccountAllowed(original)) return;

    // Revalidate the tenant-scoped permission before displaying order review.
    // The actual website launch remains a separate deliberate user gesture.
    try {
      await repo.refresh();
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Could not verify manual review access. Refresh and try again.',
          ),
        ),
      );
      return;
    }
    if (!mounted) return;

    bool sameAccount(ConnectedBrokerAccount latest) =>
        latest.id == original.id &&
        latest.organizationId == original.organizationId &&
        latest.brokerCode == original.brokerCode &&
        latest.brokerClientId == original.brokerClientId;

    final current = repo.findById(account.id);
    if (current == null ||
        !sameAccount(current) ||
        !_manualBrokerAccountAllowed(current)) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Manual review access could not be verified. Refresh and try again.',
          ),
        ),
      );
      return;
    }
    final uri = manualBrokerPortalUri(current.brokerCode)!;

    bool stillAllowed() {
      final latest = repo.findById(account.id);
      return latest != null &&
          sameAccount(latest) &&
          _manualBrokerAccountAllowed(latest);
    }

    final clientId = current.displayClientId;
    final maskedId = clientId.length > 4
        ? '****${clientId.substring(clientId.length - 4)}'
        : '****';
    var launchFailed = false;
    var accessChanged = false;
    await showDialog<void>(
      context: context,
      builder: (dialogContext) => StatefulBuilder(
        builder: (dialogContext, setDialogState) => AlertDialog(
          title: const Text('Trade on your broker website'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('${current.brokerName} • ${current.accountAlias}'),
                const SizedBox(height: AppSpacing.s8),
                if (clientId.isNotEmpty) Text('Linked client ID: $maskedId'),
                const SizedBox(height: AppSpacing.s12),
                const Text(
                  'Integrated order placement is not available for this connection. '
                  'Sign in to the correct trading account and independently review '
                  'and submit any order on your broker website.',
                ),
                const SizedBox(height: AppSpacing.s8),
                const Text(
                  'No order details or credentials are sent to the broker. '
                  'Opening the website does not submit an order or create an execution in WiseInvestor.',
                ),
                const SizedBox(height: AppSpacing.s12),
                SelectableText(uri.toString()),
                if (accessChanged) ...[
                  const SizedBox(height: AppSpacing.s8),
                  const Text(
                    'Manual review is no longer available for this account. Close and refresh.',
                  ),
                ],
                if (launchFailed) ...[
                  const SizedBox(height: AppSpacing.s8),
                  const Text(
                    'Could not open the website. Copy the official link to open it yourself.',
                  ),
                ],
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(dialogContext).pop(),
              child: const Text('Close'),
            ),
            TextButton(
              onPressed: () async {
                if (!stillAllowed()) {
                  setDialogState(() => accessChanged = true);
                  return;
                }
                await Clipboard.setData(ClipboardData(text: uri.toString()));
              },
              child: const Text('Copy Link'),
            ),
            AppButton(
              text: 'Open Broker Website',
              icon: const Icon(Icons.open_in_new_rounded),
              onPressed: () async {
                if (!stillAllowed()) {
                  setDialogState(() => accessChanged = true);
                  return;
                }
                final opened = await openManualBrokerPortal(current.brokerCode);
                if (!dialogContext.mounted) return;
                if (!opened) setDialogState(() => launchFailed = true);
              },
            ),
          ],
        ),
      ),
    );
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
        : provider.brokerCode == 'ALICEBLUE'
        ? 'AliceBlue personal sign-in is a local read-only pilot. Hosted vendor access requires broker approval.'
        : "Ask your organization administrator to configure Shoonya's "
              'vendor OAuth app and register its callback.';
    await _pushSetup<void>(
      (pageContext) => BrokerSetupPage(
        title: 'Connect ${provider.brokerName}',
        content: BrokerSetupStack(
          children: [
            BrokerSetupStepCard(
              number: 1,
              title: 'Configure the Approved Broker App',
              statusLabel: 'Setup required',
              statusVariant: AppStatusVariant.warning,
              children: [Text(requirements)],
            ),
            const BrokerSetupStepCard(
              number: 2,
              title: 'Sign In at Your Broker',
              statusLabel: 'Not enabled',
              statusVariant: AppStatusVariant.neutral,
              children: [
                Text(
                  "Once sign-in is enabled, return here and use the broker's own "
                  'login page. Do not enter broker passwords, PINs, or OTPs in WiseInvestor.',
                ),
              ],
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(pageContext).pop(),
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
      await _openSimulationSetup(provider);
      return;
    }

    if (provider.brokerCode == 'UPSTOX' && provider.personalUpstoxAvailable) {
      await _openPersonalUpstox(
        provider,
        accountId: reconnectAccountId,
        initialAlias: initialAlias,
        initialClientId: initialClientId,
      );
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

    if (provider.brokerCode.trim().toUpperCase() == 'MOCK') {
      await _openSimulationSetup(
        provider,
        initialAlias: initialAlias,
        initialClientId: initialClientId,
        reconnectAccountId: reconnectAccountId,
      );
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
      final connected = await _pushSetup<ConnectedBrokerAccount>(
        (_) => _BackendCredentialsPage(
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

    final connected = await _pushSetup<ConnectedBrokerAccount>(
      (_) => _BackendOAuthPage(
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

  Future<void> _openSimulationSetup(
    BrokerProviderInfo provider, {
    String? initialAlias,
    String? initialClientId,
    String? reconnectAccountId,
  }) async {
    final connected = await _pushSetup<ConnectedBrokerAccount>(
      (_) => _ConnectBrokerPage(
        provider: provider,
        brokerRepository: widget.brokerRepository,
        initialAlias: initialAlias ?? _suggestedAlias(),
        initialClientId:
            initialClientId ??
            (widget.brokerRepository.isSimulatedMode
                ? _suggestedClientId(provider.brokerCode)
                : 'MOCK'),
        reconnectAccountId: reconnectAccountId,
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
      if (account.personalUpstox) {
        await _openPersonalUpstox(
          provider,
          accountId: account.id,
          initialAlias: account.accountAlias,
          initialClientId: account.brokerClientId,
        );
        return;
      }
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

  Future<void> _confirmRemove(ConnectedBrokerAccount account) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Remove Broker Account'),
        content: Text(
          'Remove ${account.displayLabel} from this workspace? Saved connection '
          'credentials will be cleared and trade history kept. This does not '
          'cancel broker orders or close positions.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('Cancel'),
          ),
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('Remove Account'),
          ),
        ],
      ),
    );
    if (!mounted || confirmed != true) return;
    try {
      await widget.brokerRepository.removeDisconnectedAccount(account.id);
      if (!mounted) return;
      setState(() {
        _localErrorMessage = null;
        _successMessage = '${account.displayLabel} removed.';
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _successMessage = null;
        _localErrorMessage = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to remove this broker account.',
        );
      });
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

  final _availableBrokersKey = GlobalKey();

  void _showAvailableBrokers() {
    final target = _availableBrokersKey.currentContext;
    if (target == null) return;
    final reduceMotion = MediaQuery.disableAnimationsOf(context);
    Scrollable.ensureVisible(
      target,
      duration: reduceMotion
          ? Duration.zero
          : const Duration(milliseconds: 320),
      curve: Curves.easeOutCubic,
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
        final activeError = _localErrorMessage ?? repo.errorMessage;
        final limits = repo.accountLimits;
        final canConnectMore = limits?.canConnect ?? true;
        final limitSummary = limits == null
            ? null
            : '${limits.usageLabel} • ${limits.planLabel}';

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
                    if (accounts.isNotEmpty)
                      AppButton(
                        text: 'Connect Broker',
                        size: AppButtonSize.small,
                        icon: const Icon(Icons.add_link_rounded),
                        onPressed: _showAvailableBrokers,
                      ),
                  ],
                ),
              ),
              child: accounts.isEmpty
                  ? AppEmptyState(
                      icon: const Icon(Icons.link_off_rounded),
                      title: 'No Broker Accounts Connected',
                      description: widget.requiredOnboarding
                          ? 'Connect and authorize a supported broker before completing strategy onboarding.'
                          : 'Connecting a broker is optional. Browse Dashboard and Recommendations, or choose a broker from the list below.',
                      action: AppButton(
                        text: 'Connect Broker',
                        icon: const Icon(Icons.link_rounded),
                        onPressed: _showAvailableBrokers,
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
                          onManualBrokerPortal:
                              _manualBrokerAccountAllowed(account)
                              ? () => _openManualBrokerPortalReview(account)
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
                          onRemove:
                              !isSimulated &&
                                  account.status ==
                                      BrokerAccountStatus.disconnected
                              ? () => _confirmRemove(account)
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
              header: AppSectionHeader(
                key: _availableBrokersKey,
                title: 'Available Brokers',
                trailing: const AppStatusBadge(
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
                                      (broker.isAvailableForConnection ||
                                          broker.personalUpstoxAvailable) &&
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

class _UpstoxSetupPage extends StatelessWidget {
  const _UpstoxSetupPage({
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
    return BrokerSetupPage(
      title: 'Set up Upstox',
      content: BrokerSetupStack(
        children: [
          if (!brokerAvailable)
            const AppFeedbackBanner(
              title: 'Setup preview',
              message: 'Real account linking is not enabled. An approved Upstox Business API app and verified callback are required. Upstox has paused new Business API onboarding. Do not enter or send a personal app key or secret.',
              variant: AppFeedbackVariant.info,
            )
          else if (!canConnect)
            const Text('Your broker account limit has been reached.'),
          BrokerSetupStepCard(
            number: 1,
            title: 'Configure the Upstox App',
            subtitle: 'Organization administrator',
            children: [
              const Text(
                'Open My Apps on Upstox to configure the approved Business API app. '
                'Your administrator keeps the key and secret on the server. '
                'Enter your PIN or OTP only on Upstox.',
              ),
              if (redirectUrl.isNotEmpty)
                BrokerCopyBox(
                  label: 'Upstox redirect URL',
                  value: redirectUrl,
                  copyLabel: 'Copy Upstox Redirect URL',
                  copiedMessage: 'Redirect URL copied.',
                )
              else
                const Text(
                  'Ask your administrator to configure the redirect URL.',
                ),
              const Text(
                'An order postback is optional and separate from login. Leave it blank '
                'unless your administrator supplies an approved order-update URL.',
              ),
              Align(
                alignment: Alignment.centerLeft,
                child: AppButton(
                  text: 'Open Upstox My Apps',
                  variant: AppButtonVariant.outlined,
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
                ),
              ),
            ],
          ),
          BrokerSetupStepCard(
            number: 2,
            title: 'Register Your Static IP',
            subtitle: 'Use the assigned IP in your broker account.',
            children: [
              if (executionIp.isNotEmpty)
                BrokerCopyBox(
                  label: 'Assigned static IP',
                  value: executionIp,
                  maskIp: true,
                  copyLabel: 'Copy Upstox IP',
                  copiedMessage: 'Execution IP copied',
                )
              else
                const Text(
                  'No IP assigned yet. Contact your organization admin.',
                ),
              const Text(
                'Matching an IP registration does not verify order routing.',
              ),
            ],
          ),
          BrokerSetupStepCard(
            number: 3,
            title: 'Sign In and Link the Account',
            statusLabel: !brokerAvailable ? 'Not enabled' : null,
            statusVariant: !brokerAvailable
                ? AppStatusVariant.neutral
                : AppStatusVariant.info,
            children: [
              if (canConnect) ...[
                const Text(
                  'Sign in on Upstox and return to WiseInvestor to sync your portfolio. '
                  'Reconnect when your broker session expires or after changing the registered IP.',
                ),
                Align(
                  alignment: Alignment.centerLeft,
                  child: AppButton(
                    text: 'Continue to Upstox sign-in',
                    onPressed: () => Navigator.of(context).pop(true),
                  ),
                ),
              ] else
                Text(
                  brokerAvailable ? 'Free an account slot to continue.' : 'Sign-in becomes available when the platform has an approved, configured Upstox connection.',
                ),
            ],
          ),
          const BrokerSetupStepCard(
            number: 4,
            title: 'Check Your IP Registration',
            subtitle: 'Available after the account is connected.',
            children: [
              Text(
                'Use Check registered IP on your connected Upstox account. '
                'A registration match does not verify order routing or enable live orders.',
              ),
            ],
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(false),
          child: const Text('Close'),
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
            BrokerCopyBox(
              label: 'Assigned static IP',
              value: ip,
              maskIp: true,
              copyLabel: 'Copy IP',
              copiedMessage: 'Execution IP copied',
            ),
            const SizedBox(height: AppSpacing.s8),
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
    this.onManualBrokerPortal,
    this.onDisconnect,
    this.onRemove,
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
  final VoidCallback? onManualBrokerPortal;
  final VoidCallback? onReconnect;
  final VoidCallback? onRename;
  final VoidCallback? onSync;
  final VoidCallback? onSetPrimary;
  final VoidCallback? onToggleSync;
  final VoidCallback? onViewActivity;
  final VoidCallback? onSimulateExpiry;
  final VoidCallback? onDisconnect;
  final VoidCallback? onRemove;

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
      if (onRemove != null)
        const PopupMenuItem<String>(
          value: 'remove',
          child: Text('Remove Broker Account'),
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
                        if (!isSimulated)
                          AppStatusBadge(
                            label: account.orderReadinessLabel,
                            variant: account.isUsableForOrders
                                ? AppStatusVariant.success
                                : AppStatusVariant.neutral,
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
                    if (!isSimulated && !account.isUsableForOrders) ...[
                      const SizedBox(height: 2),
                      Text(
                        account.orderReadinessMessage,
                        style: theme.textTheme.labelSmall?.copyWith(
                          color: palette.textMuted,
                        ),
                      ),
                    ],
                    if (account.executionIp.isNotEmpty) ...[
                      const SizedBox(height: 2),
                      PrivacyValue(
                        key: ValueKey(account.id),
                        value: account.executionIp,
                        kind: PrivacyKind.ip,
                        label: 'broker execution IP',
                        prefix: 'Assigned Execution IP: ',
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
              if (onManualBrokerPortal != null)
                AppButton(
                  text: 'Review & Open Broker',
                  variant: AppButtonVariant.outlined,
                  size: AppButtonSize.small,
                  icon: const Icon(Icons.open_in_new_rounded),
                  enabled: !isBusy,
                  onPressed: onManualBrokerPortal,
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
                      case 'remove':
                        onRemove?.call();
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

          if (isCompact ||
              onCheckUpstoxIp != null ||
              onManualBrokerPortal != null) {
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
    final adapterAvailable =
        provider.isAvailableForConnection || provider.personalUpstoxAvailable;
    final canConnect = adapterAvailable && !isAccountLimitReached;
    final hasUpstoxGuide =
        provider.brokerCode == 'UPSTOX' && !provider.isSimulated;
    final hasHostedSetup = _showsHostedBrokerSetup(provider);
    final hasSetupGuide = hasUpstoxGuide || hasHostedSetup;
    final capabilities = <String>[
      if (provider.isBackendAdapterReady || provider.isSimulated)
        provider.orderReadinessLabel,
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
                          label: provider.personalUpstoxAvailable
                              ? 'Personal pilot ready'
                              : hasUpstoxGuide && !adapterAvailable
                              ? 'Configuration required'
                              : hasHostedSetup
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
                ? (adapterAvailable ? 'Connect Upstox' : 'Upstox Setup')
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

class _BackendCredentialsPage extends StatefulWidget {
  const _BackendCredentialsPage({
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
  State<_BackendCredentialsPage> createState() =>
      _BackendCredentialsPageState();
}

class _BackendCredentialsPageState extends State<_BackendCredentialsPage> {
  late final List<BrokerSetupField> _setupFields;
  late final Map<String, TextEditingController> _fieldControllers;
  final Map<String, String?> _fieldErrors = <String, String?>{};
  bool _isWorking = false;
  String? _dialogError;
  final _appStep = GlobalKey();
  final _credentialsStep = GlobalKey();
  final _verifyStep = GlobalKey();

  bool _isVerificationField(BrokerSetupField field) =>
      (_isDhan || _isShoonya || _isAliceBlue) && field.key == 'request_token' ||
      _isAngelOne && {'broker_pin', 'otp_code'}.contains(field.key) ||
      _isGroww && field.key == 'access_token';

  bool get _isShoonya =>
      widget.provider.brokerCode.trim().toUpperCase() == 'SHOONYA';

  bool get _isAliceBlue =>
      widget.provider.brokerCode.trim().toUpperCase() == 'ALICEBLUE';

  Future<void> _openAliceBlueSignIn() async {
    final appCode = _fieldControllers['api_key']?.text.trim() ?? '';
    if (appCode.isEmpty) {
      setState(
        () => _fieldErrors['api_key'] = 'Enter your AliceBlue app code first.',
      );
      revealBrokerSetupStep(_credentialsStep);
      return;
    }
    try {
      final uri = Uri.https('ant.aliceblueonline.com', '/', {
        'appcode': appCode,
      });
      if (await launchUrl(uri, mode: LaunchMode.externalApplication)) return;
    } catch (_) {}
    if (mounted) {
      setState(() => _dialogError = 'Could not open AliceBlue sign-in.');
    }
  }

  Future<void> _openShoonyaSignIn() async {
    if (widget.provider.authenticationRouteReady == false) {
      setState(
        () => _dialogError = 'Ask your organization operator to enroll your assigned authentication route, then refresh broker setup before requesting a new authorization code.',
      );
      return;
    }
    final appId = _fieldControllers['api_key']?.text.trim() ?? '';
    if (appId.isEmpty) {
      setState(
        () =>
            _fieldErrors['api_key'] = 'Enter your Shoonya API client ID first.',
      );
      revealBrokerSetupStep(_credentialsStep);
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
      if (mounted) revealBrokerSetupStep(_verifyStep);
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
      final firstError = _setupFields.firstWhere(
        (field) => errors.containsKey(field.key),
      );
      revealBrokerSetupStep(
        _isVerificationField(firstError) ? _verifyStep : _credentialsStep,
      );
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
              apiKey: (_isShoonya || _isAngelOne || _isAliceBlue)
                  ? _fieldControllers['api_key']?.text
                  : null,
              brokerPin: _isAngelOne
                  ? _fieldControllers['broker_pin']?.text
                  : null,
              otpCode: _isAngelOne ? _fieldControllers['otp_code']?.text : null,
              apiSecret: (_isShoonya || _isAliceBlue)
                  ? _fieldControllers['api_secret']?.text
                  : null,
              requestToken: (_isShoonya || _isAliceBlue)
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
      if (_isAliceBlue || _isShoonya)
        _fieldControllers['request_token']?.clear();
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
      if (_isDhan) revealBrokerSetupStep(_credentialsStep);
    }
  }

  Widget _buildField(BrokerSetupField field) {
    void clearErrors(String _) {
      if (_fieldErrors[field.key] != null || _dialogError != null) {
        setState(() {
          _fieldErrors[field.key] = null;
          _dialogError = null;
        });
      }
    }

    final controller = _fieldControllers[field.key];
    final label = _fieldLabel(field);
    final helper = field.helpText.isNotEmpty ? field.helpText : null;
    final hint = field.hintText.isNotEmpty ? field.hintText : null;
    if (field.isSensitive ||
        field.fieldType.trim().toLowerCase() == 'password') {
      return AppPasswordTextField(
        controller: controller,
        label: label,
        isRequired: field.required,
        isOptional: !field.required,
        hintText: hint ?? 'Enter ${field.label}',
        helperText: helper,
        errorText: _fieldErrors[field.key],
        enabled: !_isWorking,
        onChanged: clearErrors,
      );
    }
    return AppTextField(
      controller: controller,
      label: label,
      isRequired: field.required,
      isOptional: !field.required,
      hintText: hint,
      helperText: helper,
      errorText: _fieldErrors[field.key],
      enabled:
          !_isWorking &&
          !(widget.isReconnect &&
              field.key == 'broker_client_id' &&
              widget.initialClientId.trim().isNotEmpty),
      onChanged: clearErrors,
    );
  }

  @override
  Widget build(BuildContext context) {
    final origin = widget.localWebOrigin ?? (kIsWeb ? Uri.base : null);
    final isLocal =
        origin != null &&
        {'http', 'https'}.contains(origin.scheme) &&
        {'localhost', '127.0.0.1', '::1'}.contains(origin.host);
    final dhanCallback = _isDhan && isLocal
        ? origin.resolve('/dhan-callback.html').toString()
        : null;
    final shoonyaCallback = _isShoonya && isLocal
        ? origin.resolve('/shoonya-callback.html').toString()
        : null;
    final aliceBlueCallback = _isAliceBlue && isLocal
        ? origin.resolve('/aliceblue-callback.html').toString()
        : null;
    final growwCallback = _isGroww && isLocal
        ? origin.resolve('/groww-callback.html').toString()
        : null;
    final name = widget.provider.brokerName;
    final title = widget.isReconnect ? 'Reconnect $name' : 'Connect $name';
    final fields = _setupFields.where(_showSetupField);
    final isDhanPrepared = _dhanAttempt != null;
    final hasAppStep =
        _isDhan || _isShoonya || _isGroww || _isAngelOne || _isAliceBlue;
    final credentialsNumber = hasAppStep ? 2 : 1;
    final error = _dialogError == null
        ? null
        : AppFeedbackBanner(
            title: 'Verification Failed',
            message: _dialogError!,
            variant: AppFeedbackVariant.error,
          );

    return BrokerSetupPage(
      title: title,
      busy: _isWorking,
      content: BrokerSetupStack(
        children: [
          if (hasAppStep)
            BrokerSetupStepCard(
              key: _appStep,
              number: 1,
              title: _isDhan
                  ? 'How to connect DhanHQ'
                  : _isShoonya
                  ? 'Create your Shoonya API app'
                  : _isAliceBlue
                  ? 'Create your AliceBlue API app'
                  : _isAngelOne
                  ? 'Create your SmartAPI app'
                  : 'Create and approve your Groww API access',
              subtitle: _isDhan || _isShoonya || _isAliceBlue
                  ? 'Create the app and register its redirect URL.'
                  : 'Complete this step on the broker’s website.',
              children: [
                if (_isDhan) ...[
                  const Text(
                    'In Dhan Web, go to My Profile > Get Trading & Data APIs and choose API Key. '
                    'Register the redirect URL. An order postback is optional for sign-in.',
                  ),
                  if (dhanCallback != null)
                    BrokerCopyBox(
                      label: 'Dhan redirect URL',
                      value: dhanCallback,
                      copyLabel: 'Copy Redirect URL',
                      copiedMessage: 'Redirect URL copied.',
                    )
                  else
                    const Text(
                      'Open WiseInvestor on localhost for this local Dhan pilot.',
                    ),
                ],
                if (_isShoonya) ...[
                  const Text(
                    'In your Shoonya personal API app, register this exact callback URL. '
                    'Use it only on this computer. If Shoonya rejects it, stop before creating the app.',
                  ),
                  if (shoonyaCallback != null)
                    BrokerCopyBox(
                      label: 'Shoonya callback URL',
                      value: shoonyaCallback,
                      copyLabel: 'Copy callback URL',
                      copiedMessage: 'Callback URL copied.',
                    )
                  else
                    const Text(
                      'Open WiseInvestor on localhost to get the callback URL.',
                    ),
                  const Text(
                    'Register your assigned static IPv4 in the API app; WiseInvestor verifies the backend HTTPS route before exchanging the code. The hosted sign-in itself stays on Shoonya and uses your browser network. If that page rejects your browser IP before issuing a code, contact Shoonya or sign in using a broker-approved connection; WiseInvestor cannot change the browser IP.',
                  ),
                  if (widget.provider.authenticationRouteReady == false)
                    const Text(
                      'Assigned authentication route is not ready. Ask your organization operator to enroll it, then refresh setup before opening Shoonya.',
                    ),
                  if (widget.provider.executionIp.isNotEmpty)
                    BrokerCopyBox(
                      label: 'Assigned static IP for Shoonya authentication',
                      value: widget.provider.executionIp,
                      copyLabel: 'Copy assigned IP',
                      copiedMessage: 'Assigned IP copied.',
                      maskIp: true,
                    )
                  else
                    const Text(
                      'Ask the organization admin to assign a verified static IP before connecting.',
                    ),
                ],
                if (_isAliceBlue) ...[
                  const Text(
                    'Open the AliceBlue A3 developer portal, choose My Apps and create an individual app. Register its redirect URL and the actual server egress static IP wherever required. Do not assume the assigned order IP routes this pilot.',
                  ),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: AppButton(
                      text: 'Open AliceBlue developer portal',
                      variant: AppButtonVariant.outlined,
                      onPressed: _isWorking
                          ? null
                          : () async {
                              await launchUrl(
                                Uri.https('a3.aliceblueonline.com', '/'),
                                mode: LaunchMode.externalApplication,
                              );
                            },
                    ),
                  ),
                  if (aliceBlueCallback != null)
                    BrokerCopyBox(
                      label: 'AliceBlue redirect URL',
                      value: aliceBlueCallback,
                      copyLabel: 'Copy callback URL',
                      copiedMessage: 'Callback URL copied.',
                    )
                  else
                    const Text(
                      'Open WiseInvestor on localhost for this personal pilot.',
                    ),
                  const Text(
                    'Orders are disabled. Do not register an invented postback or IP.',
                  ),
                ],
                if (_isAngelOne) ...[
                  const Text(
                    'Create your own Angel One SmartAPI app. Keep its API key handy. '
                    'Sign-in uses your PIN and a fresh TOTP code, not a callback.',
                  ),
                  if (isLocal)
                    const BrokerCopyBox(
                      label: 'Optional local registration URL',
                      value: 'http://127.0.0.1',
                      copyLabel: 'Copy SmartAPI registration URL',
                      copiedMessage: 'Registration URL copied.',
                    ),
                ],
                if (_isGroww) ...[
                  const Text(
                    'Open Groww API Keys, create an app key, and approve access on Groww for today. '
                    'Daily approval does not need a redirect or postback.',
                  ),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: AppButton(
                      text: 'Open Groww API page',
                      variant: AppButtonVariant.outlined,
                      onPressed: _isWorking ? null : _openGrowwApiPage,
                    ),
                  ),
                  if (growwCallback != null)
                    ExpansionTile(
                      title: const Text('Redirect URL (optional)'),
                      children: [
                        const Text(
                          'Only use this local URL if the API setup form asks for one.',
                        ),
                        BrokerCopyBox(
                          label: 'Optional Groww redirect URL',
                          value: growwCallback,
                          copyLabel: 'Copy Groww Redirect URL',
                          copiedMessage: 'Redirect URL copied.',
                        ),
                      ],
                    )
                  else
                    const Text(
                      'Open WiseInvestor on localhost for this local Groww pilot.',
                    ),
                ],
                if (widget.provider.docsUrl.trim().isNotEmpty)
                  SelectableText('Docs: ${widget.provider.docsUrl}'),
              ],
            ),
          BrokerSetupStepCard(
            key: _credentialsStep,
            number: credentialsNumber,
            title: 'Enter Account Details',
            subtitle: _isDhan || _isShoonya || _isAliceBlue
                ? 'Use the information from the app you created above.'
                : 'Give the account a recognizable name and enter the required details.',
            children: [
              if (_isDhan && !isDhanPrepared && error != null) error,
              for (final field in fields)
                if (!_isVerificationField(field)) _buildField(field),
              if (_isGroww)
                Align(
                  alignment: Alignment.centerLeft,
                  child: Wrap(
                    spacing: AppSpacing.s8,
                    children: [
                      TextButton(
                        onPressed: _isWorking
                            ? null
                            : () {
                                _setGrowwManual(!_growwManual);
                                if (_growwManual)
                                  revealBrokerSetupStep(_verifyStep);
                              },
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
                    ],
                  ),
                ),
              if (_isDhan)
                Align(
                  alignment: Alignment.centerLeft,
                  child: AppButton(
                    text: 'Prepare Dhan sign-in',
                    enabled: !_isWorking && dhanCallback != null,
                    isLoading: _isWorking && !isDhanPrepared,
                    onPressed: _startDhanSignIn,
                  ),
                ),
            ],
          ),
          BrokerSetupStepCard(
            key: _verifyStep,
            number: credentialsNumber + 1,
            title: _isDhan || _isShoonya || _isAliceBlue
                ? 'Sign In and Verify'
                : 'Verify and Connect',
            subtitle: _isDhan
                ? 'Sign in on Dhan and enter the one-time Token ID from the redirect.'
                : _isShoonya
                ? 'Sign in on Shoonya and paste only a fresh one-time return code. A used or failed code must not be retried.'
                : _isAliceBlue
                ? 'Sign in on AliceBlue and paste the fresh authCode; the returned userId must match your account.'
                : _isAngelOne
                ? 'Use the six-digit code from your authenticator, never its setup key or QR code.'
                : _isGroww
                ? 'Confirm today’s approval or verify a token generated on Groww.'
                : 'Verify the account with your broker.',
            statusLabel: _isDhan && !isDhanPrepared
                ? 'Waiting for Step 2'
                : null,
            statusVariant: _isDhan && !isDhanPrepared
                ? AppStatusVariant.neutral
                : AppStatusVariant.info,
            children: [
              if ((!_isDhan || isDhanPrepared) && error != null) error,
              if (_isAngelOne)
                const Text(
                  'Your PIN and TOTP code are not saved. This pilot syncs your portfolio only.',
                ),
              if (_isGroww) const Text('This pilot syncs your portfolio only.'),
              if ((_isDhan && isDhanPrepared) || _isShoonya || _isAliceBlue)
                Align(
                  alignment: Alignment.centerLeft,
                  child: AppButton(
                    text: _isDhan
                        ? 'Open Dhan sign-in'
                        : _isAliceBlue
                        ? 'Open AliceBlue sign-in'
                        : 'Open Shoonya sign-in',
                    variant: AppButtonVariant.outlined,
                    onPressed: _isWorking
                        ? null
                        : (_isDhan
                              ? _openDhanSignIn
                              : _isAliceBlue
                              ? _openAliceBlueSignIn
                              : _openShoonyaSignIn),
                  ),
                ),
              for (final field in fields)
                if (_isVerificationField(field)) _buildField(field),
              if (_isDhan && !isDhanPrepared)
                const Text(
                  'Prepare Dhan sign-in in Step 2 to unlock this step.',
                )
              else
                Align(
                  alignment: Alignment.centerLeft,
                  child: AppButton(
                    text: _isGroww && !_growwManual
                        ? (_useSavedGroww
                              ? 'Connect after daily approval'
                              : 'Save Groww details & connect')
                        : widget.isReconnect && !_isDhan
                        ? 'Verify & Reconnect'
                        : 'Verify & Connect',
                    isLoading: _isWorking,
                    enabled: !_isWorking && (!_isGroww || isLocal),
                    onPressed: _submit,
                  ),
                ),
            ],
          ),
          if (_isGroww)
            AppCard(
              header: const AppSectionHeader(
                title: 'Execution IP',
                subtitle: 'Optional check, separate from portfolio sign-in.',
              ),
              child: BrokerSetupStack(
                children: [
                  if (widget.provider.executionIp.isNotEmpty) ...[
                    BrokerCopyBox(
                      label: 'Assigned static IP',
                      value: widget.provider.executionIp,
                      maskIp: true,
                      copyLabel: 'Copy assigned IP',
                      copiedMessage: 'Execution IP copied',
                    ),
                    Align(
                      alignment: Alignment.centerLeft,
                      child: AppButton(
                        text: 'Check API server IP',
                        variant: AppButtonVariant.outlined,
                        isLoading: _checkingGrowwIp,
                        onPressed: _checkingGrowwIp || !isLocal
                            ? null
                            : _verifyGrowwIp,
                      ),
                    ),
                  ] else
                    const Text('No execution IP is assigned for your account.'),
                  if (_growwIpResult != null) Text(_growwIpResult!),
                ],
              ),
            ),
        ],
      ),
      actions: [
        AppButton(
          text: 'Cancel',
          variant: AppButtonVariant.text,
          enabled: !_isWorking,
          onPressed: () => Navigator.of(context).pop(),
        ),
      ],
    );
  }
}

class _BackendOAuthPage extends StatefulWidget {
  const _BackendOAuthPage({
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
  State<_BackendOAuthPage> createState() => _BackendOAuthPageState();
}

class _BackendOAuthPageState extends State<_BackendOAuthPage>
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
  final _oauthDetailsStep = GlobalKey();
  final _oauthCallbackStep = GlobalKey();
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
    final init = _initiation;
    final name = widget.provider.brokerName;
    final title = widget.isReconnect ? 'Reconnect $name' : 'Connect $name';
    final error = _dialogError == null
        ? null
        : AppFeedbackBanner(
            title: 'Authorization Error',
            message: _dialogError!,
            variant: AppFeedbackVariant.error,
          );

    return BrokerSetupPage(
      title: title,
      busy: _isWorking,
      content: BrokerSetupStack(
        children: [
          BrokerSetupStepCard(
            key: _oauthDetailsStep,
            number: 1,
            title: 'Enter Account Details',
            subtitle: 'These details identify the account in WiseInvestor.',
            children: [
              if (_setupFields.isEmpty)
                const Text(
                  'No account details are needed before broker sign-in.',
                ),
              for (final field in _setupFields)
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
          ),
          BrokerSetupStepCard(
            number: 2,
            title: 'Sign In at $name',
            subtitle:
                'Log in on the broker’s website, then return to WiseInvestor.',
            children: [
              if (init == null && error != null) error,
              if (widget.provider.docsUrl.trim().isNotEmpty)
                SelectableText('Docs: ${widget.provider.docsUrl}'),
              if (init == null)
                Align(
                  alignment: Alignment.centerLeft,
                  child: AppButton(
                    text: widget.isReconnect
                        ? 'Start Reconnect'
                        : 'Continue to Broker Login',
                    isLoading: _isWorking,
                    enabled: !_isWorking,
                    onPressed: () async {
                      await _startAuthorization();
                      if (!mounted) return;
                      if (_fieldErrors.values.any((value) => value != null)) {
                        revealBrokerSetupStep(_oauthDetailsStep);
                      } else if (_initiation != null) {
                        revealBrokerSetupStep(_oauthCallbackStep);
                      }
                    },
                  ),
                )
              else ...[
                SelectableText(init.authorizationUrl),
                if (_browserLaunchAttempted)
                  Align(
                    alignment: Alignment.centerLeft,
                    child: AppButton(
                      text: 'Re-open Authorization URL',
                      variant: AppButtonVariant.outlined,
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
            ],
          ),
          BrokerSetupStepCard(
            key: _oauthCallbackStep,
            number: 3,
            title: 'Verify the Callback',
            subtitle:
                'WiseInvestor verifies the result before linking the account.',
            statusLabel: init == null ? 'Waiting for Step 2' : null,
            statusVariant: init == null
                ? AppStatusVariant.neutral
                : AppStatusVariant.info,
            children: [
              if (init == null)
                const Text(
                  'Start the broker sign-in in Step 2 to unlock verification.',
                )
              else ...[
                if (error != null) error,
                if (_infoNotice != null)
                  AppFeedbackBanner(
                    title: _browserLaunched
                        ? 'Waiting for Callback'
                        : 'Complete Authorization',
                    message: _infoNotice!,
                    variant: AppFeedbackVariant.info,
                  ),
                AppTextField(
                  controller: _callbackInputController,
                  label: 'Callback URL or Request Token',
                  hintText: 'Paste the callback URL or one-time token',
                  enabled: !_isWorking,
                  onChanged: (_) => setState(() => _dialogError = null),
                ),
                Align(
                  alignment: Alignment.centerLeft,
                  child: AppButton(
                    text: 'Verify Callback',
                    isLoading: _isWorking,
                    enabled: !_isWorking,
                    onPressed: () =>
                        _verifyCallbackInput(_callbackInputController.text),
                  ),
                ),
              ],
            ],
          ),
        ],
      ),
      actions: [
        AppButton(
          text: 'Cancel',
          variant: AppButtonVariant.text,
          enabled: !_isWorking,
          onPressed: () => Navigator.of(context).pop(),
        ),
      ],
    );
  }
}

class _ConnectBrokerPage extends StatefulWidget {
  const _ConnectBrokerPage({
    required this.provider,
    required this.brokerRepository,
    required this.initialAlias,
    required this.initialClientId,
    required this.onConnectionFailed,
    this.reconnectAccountId,
  });

  final BrokerProviderInfo provider;
  final BrokerConnectionRepository brokerRepository;
  final String initialAlias;
  final String initialClientId;
  final String? reconnectAccountId;
  final VoidCallback onConnectionFailed;

  @override
  State<_ConnectBrokerPage> createState() => _ConnectBrokerPageState();
}

class _ConnectBrokerPageState extends State<_ConnectBrokerPage> {
  late final TextEditingController _aliasController;
  late final TextEditingController _clientIdController;
  String? _aliasError;
  String? _clientIdError;
  String? _dialogError;
  bool _submitting = false;
  final _sampleDetailsStep = GlobalKey();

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
      revealBrokerSetupStep(_sampleDetailsStep);
      return;
    }

    setState(() {
      _submitting = true;
      _dialogError = null;
    });

    try {
      final repository = widget.brokerRepository;
      final ConnectedBrokerAccount account;
      if (repository.isSimulatedMode) {
        account = await repository.connectAccount(
          brokerCode: widget.provider.brokerCode,
          accountAlias: alias,
          brokerClientId: clientId,
        );
      } else {
        final reconnectId = widget.reconnectAccountId;
        final initiation = reconnectId == null
            ? await repository.initiateConnection(
                brokerCode: 'MOCK',
                accountAlias: alias,
                brokerClientId: clientId,
              )
            : await repository.initiateReconnect(reconnectId);
        // MOCK never authorizes in a separate browser or uses a real token.
        account = await repository.completeConnectionCallback(
          brokerCode: 'MOCK',
          state: initiation.state,
          requestToken: 'mock_token',
          accountAlias: alias,
          brokerClientId: clientId,
        );
      }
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
    return BrokerSetupPage(
      title: 'Connect ${widget.provider.brokerName} (Simulated)',
      busy: _submitting,
      content: BrokerSetupStack(
        children: [
          const AppFeedbackBanner(
            title: 'Simulated connection',
            message: 'This creates a sample account for testing. No real broker is contacted and no live orders are placed.',
            variant: AppFeedbackVariant.info,
          ),
          BrokerSetupStepCard(
            key: _sampleDetailsStep,
            number: 1,
            title: 'Name Your Sample Account',
            children: [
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
              AppTextField(
                controller: _clientIdController,
                label: '${widget.provider.brokerName} Client ID',
                isRequired: true,
                hintText: 'Enter a sample client ID',
                errorText: _clientIdError,
                enabled: !_submitting,
                onChanged: (_) => setState(() {
                  _clientIdError = null;
                  _dialogError = null;
                }),
              ),
            ],
          ),
          BrokerSetupStepCard(
            number: 2,
            title: 'Connect the Sample Account',
            subtitle: 'No broker credentials or browser sign-in required.',
            children: [
              if (_dialogError != null)
                AppFeedbackBanner(
                  title: 'Connection Failed',
                  message: _dialogError!,
                  variant: AppFeedbackVariant.error,
                ),
              Align(
                alignment: Alignment.centerLeft,
                child: AppButton(
                  text: 'Connect simulated account',
                  isLoading: _submitting,
                  enabled: !_submitting,
                  onPressed: _submit,
                ),
              ),
            ],
          ),
        ],
      ),
      actions: [
        AppButton(
          text: 'Cancel',
          variant: AppButtonVariant.text,
          enabled: !_submitting,
          onPressed: () => Navigator.of(context).pop(),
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
