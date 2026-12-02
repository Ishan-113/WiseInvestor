import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../shared/broker_boundary.dart';
import '../data/broker_repository.dart';

/// Shared Broker Connections management widget used inside both the
/// Account workspace and the standalone [BrokerConnectionsScreen].
class BrokerConnectionsSection extends StatefulWidget {
  const BrokerConnectionsSection({
    super.key,
    required this.brokerRepository,
    this.onAccountConnected,
  });

  final BrokerConnectionRepository brokerRepository;
  final ValueChanged<ConnectedBrokerAccount>? onAccountConnected;

  @override
  State<BrokerConnectionsSection> createState() =>
      _BrokerConnectionsSectionState();
}

class _BrokerConnectionsSectionState extends State<BrokerConnectionsSection> {
  String? _successMessage;
  String? _localErrorMessage;
  BrokerProviderInfo? _lastFailedProvider;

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
    return count == 1 ? 'Personal Trading' : 'Trading Account #$count';
  }

  String _suggestedClientId(String brokerCode) {
    final repo = widget.brokerRepository;
    if (repo is MockBrokerRepository) {
      return repo.nextSuggestedClientId(brokerCode);
    }
    final count = repo.accounts.length + 101;
    return '${brokerCode.toUpperCase()}-DEMO-$count';
  }

  Future<void> _openConnectDialog(BrokerProviderInfo provider) async {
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
        _localErrorMessage = error.toString().replaceFirst('Bad state: ', '');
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
      await widget.brokerRepository.disconnectAccount(account.id);
      if (!mounted) return;
      setState(() {
        _localErrorMessage = null;
        _successMessage = '${account.displayLabel} disconnected.';
      });
    }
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
        final brokers = repo.availableBrokers;
        final accounts = repo.accounts;
        final zerodhaProvider = brokers.firstWhere(
          (b) => b.isEnabledForDemo,
          orElse: () => brokers.first,
        );
        final activeError = _localErrorMessage ?? repo.errorMessage;

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const AppFeedbackBanner(
              title: 'Simulated Broker Connections (Demo Mode)',
              message: 'Broker linking is optional. Connect one or multiple simulated accounts to test broker selection in Trade. Real broker OAuth and credentials will stay strictly on the Django Backend.',
              variant: AppFeedbackVariant.info,
            ),
            if (repo.isLoading) ...[
              const SizedBox(height: AppSpacing.s16),
              const AppCard(
                child: AppLoadingIndicator(
                  message: 'Updating simulated broker connection state...',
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
                          _openConnectDialog(provider);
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
                    const AppStatusBadge(
                      label: 'Simulated Only',
                      variant: AppStatusVariant.neutral,
                    ),
                    AppButton(
                      text: accounts.isEmpty
                          ? 'Connect Zerodha (Demo)'
                          : 'Add Another Account',
                      size: AppButtonSize.small,
                      icon: const Icon(Icons.add_link_rounded),
                      enabled: !repo.isLoading,
                      onPressed: () => _openConnectDialog(zerodhaProvider),
                    ),
                  ],
                ),
              ),
              child: accounts.isEmpty
                  ? AppEmptyState(
                      icon: const Icon(Icons.link_off_rounded),
                      title: 'No Broker Accounts Connected',
                      description: 'Connecting a broker is optional. You can browse your Dashboard, Markets, Watchlist, and Recommendations freely without linking an account. Connect a simulated Zerodha account when you want to place equity or multi-leg strategy orders.',
                      action: AppButton(
                        text: 'Connect Zerodha (Demo)',
                        icon: const Icon(Icons.link_rounded),
                        enabled: !repo.isLoading,
                        onPressed: () => _openConnectDialog(zerodhaProvider),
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
                                  BrokerAccountStatus.reconnectRequired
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
                          onDisconnect: () => _confirmDisconnect(account),
                        );
                      },
                    ),
            ),
            const SizedBox(height: AppSpacing.s24),
            AppCard(
              header: const AppSectionHeader(
                title: 'Available Brokers',
                subtitle: 'Zerodha is supported first; additional Indian brokers plug into the same backend adapter boundary',
                trailing: AppStatusBadge(
                  label: 'Multi-Broker Ready',
                  variant: AppStatusVariant.info,
                ),
              ),
              child: ListView.separated(
                shrinkWrap: true,
                physics: const NeverScrollableScrollPhysics(),
                itemCount: brokers.length,
                separatorBuilder: (_, _) => const AppDivider(),
                itemBuilder: (context, index) {
                  final broker = brokers[index];
                  final connectedCount = accounts
                      .where((a) => a.brokerCode == broker.brokerCode)
                      .length;
                  return _BrokerProviderRow(
                    provider: broker,
                    connectedCount: connectedCount,
                    palette: palette,
                    isBusy: repo.isLoading,
                    onConnect: broker.isEnabledForDemo
                        ? () => _openConnectDialog(broker)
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

class _ConnectedAccountCard extends StatelessWidget {
  const _ConnectedAccountCard({
    required this.account,
    required this.palette,
    required this.formattedAuthTime,
    required this.isBusy,
    required this.onDisconnect,
    this.onReconnect,
    this.onSimulateExpiry,
  });

  final ConnectedBrokerAccount account;
  final AppColorPalette palette;
  final String formattedAuthTime;
  final bool isBusy;
  final VoidCallback? onReconnect;
  final VoidCallback? onSimulateExpiry;
  final VoidCallback onDisconnect;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isConnected = account.status == BrokerAccountStatus.connected;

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

          final details = Column(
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
                  Text(
                    account.accountAlias,
                    style: theme.textTheme.titleSmall?.copyWith(
                      color: palette.textPrimary,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  AppStatusBadge(
                    label: account.status.label,
                    variant: isConnected
                        ? AppStatusVariant.success
                        : AppStatusVariant.warning,
                  ),
                ],
              ),
              const SizedBox(height: AppSpacing.s4),
              Text(
                'Client ID: ${account.brokerClientId} • Demo Margin: ${InrFormatter.format(account.availableDemoMargin)}',
                style: theme.textTheme.bodySmall?.copyWith(
                  color: palette.textSecondary,
                ),
              ),
              const SizedBox(height: 2),
              Text(
                isConnected
                    ? 'Simulated session active • Authenticated $formattedAuthTime'
                    : account.status.description,
                style: theme.textTheme.labelSmall?.copyWith(
                  color: isConnected ? palette.textMuted : palette.textPrimary,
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

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.s12),
      child: LayoutBuilder(
        builder: (context, constraints) {
          final isCompact = constraints.maxWidth < 560;
          final info = Column(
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
                    variant: provider.isEnabledForDemo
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
            ],
          );

          final trailing = AppButton(
            text: provider.isEnabledForDemo
                ? (connectedCount > 0 ? 'Add Account' : 'Connect')
                : 'Planned',
            variant: provider.isEnabledForDemo
                ? AppButtonVariant.primary
                : AppButtonVariant.outlined,
            size: AppButtonSize.small,
            enabled: provider.isEnabledForDemo && !isBusy,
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
