import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../account/screens/zerodha_setup_screen.dart';
import '../../shared/api_parsing.dart';
import '../../shared/broker_auth_launcher.dart';
import '../../shared/broker_boundary.dart';
import '../utils/inr_formatter.dart';

/// Dashboard card summarizing Zerodha / primary broker connection readiness,
/// last synchronization status, and direct setup/sync/reconnect actions.
class BrokerStatusCard extends StatefulWidget {
  const BrokerStatusCard({
    super.key,
    required this.brokerRepository,
    this.authLauncher,
    this.onOpenBrokers,
    this.onPortfolioChanged,
    this.onOpenPortfolio,
    this.compactWhenConnected = false,
  });

  final BrokerConnectionRepository brokerRepository;
  final BrokerAuthLauncher? authLauncher;
  final VoidCallback? onOpenBrokers;
  final VoidCallback? onPortfolioChanged;
  final VoidCallback? onOpenPortfolio;
  final bool compactWhenConnected;

  @override
  State<BrokerStatusCard> createState() => _BrokerStatusCardState();
}

class _BrokerStatusCardState extends State<BrokerStatusCard> {
  bool _isSyncing = false;
  bool _showDetails = false;
  String? _syncNotice;
  String? _syncError;

  ConnectedBrokerAccount? _resolvePrimaryAccount(
    List<ConnectedBrokerAccount> accounts,
  ) {
    if (accounts.isEmpty) return null;
    for (final account in accounts) {
      if (account.isZerodha &&
          account.isPrimary &&
          account.status != BrokerAccountStatus.disconnected) {
        return account;
      }
    }
    for (final account in accounts) {
      if (account.isZerodha &&
          account.status != BrokerAccountStatus.disconnected) {
        return account;
      }
    }
    for (final account in accounts) {
      if (account.isPrimary &&
          account.status != BrokerAccountStatus.disconnected) {
        return account;
      }
    }
    for (final account in accounts) {
      if (account.status != BrokerAccountStatus.disconnected) {
        return account;
      }
    }
    return accounts.first;
  }

  BrokerProviderInfo? _resolveZerodhaProvider(
    List<BrokerProviderInfo> brokers,
  ) {
    for (final broker in brokers) {
      if (broker.brokerCode.trim().toUpperCase() == 'ZERODHA') {
        return broker;
      }
    }
    return null;
  }

  String _formatDateTime(DateTime dt) {
    final hour = dt.hour.toString().padLeft(2, '0');
    final min = dt.minute.toString().padLeft(2, '0');
    return '${InrFormatter.formatDate(dt)}, $hour:$min';
  }

  Future<void> _openZerodhaSetup({String? accountId}) async {
    await Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        builder: (_) => ZerodhaSetupScreen(
          brokerRepository: widget.brokerRepository,
          authLauncher: widget.authLauncher,
          initialAccountId: accountId,
          onDashboard: () {},
          onOpenPortfolio: widget.onOpenPortfolio,
        ),
      ),
    );
    if (mounted) widget.onPortfolioChanged?.call();
  }

  Future<void> _syncAccount(ConnectedBrokerAccount account) async {
    if (_isSyncing) return;
    setState(() {
      _isSyncing = true;
      _syncNotice = null;
      _syncError = null;
    });
    try {
      final result = await widget.brokerRepository.syncAccount(account.id);
      if (!mounted) return;
      widget.onPortfolioChanged?.call();
      final balance = result.totalBalance ?? result.availableCash;
      setState(() {
        _isSyncing = false;
        _syncNotice =
            'Synced ${result.holdingsCount} holding(s), '
            '${result.positionsCount} position(s)'
            '${balance == null ? '' : ' • Balance ${InrFormatter.format(balance)}'}.';
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _isSyncing = false;
        _syncError = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to synchronize broker portfolio.',
        );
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
        final isSimulated = repo.isSimulatedMode;
        final account = _resolvePrimaryAccount(repo.accounts);
        final zerodhaProvider = _resolveZerodhaProvider(repo.availableBrokers);
        final zerodhaReady = zerodhaProvider?.isAvailableForConnection ?? false;
        final hasActiveAccount =
            account != null &&
            account.status != BrokerAccountStatus.disconnected;

        final String badgeLabel;
        final AppStatusVariant badgeVariant;
        if (!hasActiveAccount) {
          badgeLabel = isSimulated ? 'Simulated Mode' : 'Not Connected';
          badgeVariant = AppStatusVariant.neutral;
        } else if (account.isConfiguredPendingLogin) {
          badgeLabel = 'Credentials Saved';
          badgeVariant = AppStatusVariant.warning;
        } else if (account.status == BrokerAccountStatus.pending) {
          badgeLabel = 'Setup Pending';
          badgeVariant = AppStatusVariant.warning;
        } else {
          badgeLabel = account.status.labelFor(isSimulated: isSimulated);
          badgeVariant = switch (account.status) {
            BrokerAccountStatus.connected => AppStatusVariant.success,
            BrokerAccountStatus.reconnectRequired => AppStatusVariant.warning,
            BrokerAccountStatus.error => AppStatusVariant.danger,
            _ => AppStatusVariant.neutral,
          };
        }

        final identityParts = <String>[];
        if (hasActiveAccount) {
          if (account.profile != null &&
              account.profile!.userName.trim().isNotEmpty) {
            identityParts.add(account.profile!.userName.trim());
          }
          if (account.displayClientId.isNotEmpty) {
            identityParts.add('Client ID: ${account.displayClientId}');
          }
          if (account.maskedApiKey.trim().isNotEmpty) {
            identityParts.add('Key: ${account.maskedApiKey.trim()}');
          }
        }

        final String detailLine;
        if (!hasActiveAccount) {
          detailLine = isSimulated
              ? 'Optional: link a simulated Zerodha account in Broker Connections to test order and portfolio workflows.'
              : 'Connect Zerodha Kite or DhanHQ in Broker Connections to sync holdings, positions, and funds.';
        } else if (account.isConfiguredPendingLogin) {
          detailLine =
              'API Key ${account.maskedApiKey.isEmpty ? 'saved' : account.maskedApiKey} saved. Complete Zerodha login to finish connecting.';
        } else if (account.needsReconnect) {
          detailLine = (account.lastError ?? '').trim().isNotEmpty
              ? account.lastError!.trim()
              : account.status.descriptionFor(isSimulated: isSimulated);
        } else if (account.hasSyncError) {
          detailLine =
              'Last sync failed: ${account.lastSyncError ?? 'unknown error'}';
        } else if (account.lastSyncStatus == BrokerSyncStatus.ok) {
          detailLine = 'Last synced ${_formatDateTime(account.lastSyncAt)}';
        } else {
          detailLine = 'Connected • Ready for portfolio synchronization';
        }

        final subtitleText = hasActiveAccount
            ? account.displayLabel
            : (isSimulated ? 'Simulated workspace' : 'Not connected');

        final badges = <Widget>[
          if (hasActiveAccount && !account.supportsOrders && !isSimulated)
            const AppStatusBadge(
              label: 'Read-Only',
              variant: AppStatusVariant.neutral,
            ),
          AppStatusBadge(label: badgeLabel, variant: badgeVariant),
        ];

        final actions = <Widget>[
          if (!isSimulated && !hasActiveAccount) ...[
            if (zerodhaReady)
              AppButton(
                text: 'Connect Zerodha',
                size: AppButtonSize.small,
                icon: const Icon(Icons.add_link_rounded),
                onPressed: () => _openZerodhaSetup(),
              ),
            if (widget.onOpenBrokers != null)
              AppButton(
                text: 'Broker Connections',
                variant: zerodhaReady
                    ? AppButtonVariant.outlined
                    : AppButtonVariant.primary,
                size: AppButtonSize.small,
                onPressed: widget.onOpenBrokers,
              ),
          ] else if (!isSimulated &&
              hasActiveAccount &&
              account.status == BrokerAccountStatus.pending) ...[
            if (account.isZerodha)
              AppButton(
                text: account.hasCredentials
                    ? 'Complete Login'
                    : 'Configure Zerodha',
                size: AppButtonSize.small,
                icon: const Icon(Icons.vpn_key_outlined),
                onPressed: () => _openZerodhaSetup(accountId: account.id),
              ),
            if (widget.onOpenBrokers != null)
              AppButton(
                text: 'Broker Connections',
                variant: AppButtonVariant.outlined,
                size: AppButtonSize.small,
                onPressed: widget.onOpenBrokers,
              ),
          ] else if (!isSimulated &&
              hasActiveAccount &&
              account.needsReconnect) ...[
            AppButton(
              text: account.isZerodha
                  ? 'Reconnect Zerodha'
                  : 'Reconnect ${account.brokerName}',
              size: AppButtonSize.small,
              icon: const Icon(Icons.refresh_rounded),
              onPressed: account.isZerodha
                  ? () => _openZerodhaSetup(accountId: account.id)
                  : widget.onOpenBrokers,
            ),
            if (widget.onOpenBrokers != null)
              AppButton(
                text: 'Broker Connections',
                variant: AppButtonVariant.outlined,
                size: AppButtonSize.small,
                onPressed: widget.onOpenBrokers,
              ),
          ] else if (hasActiveAccount) ...[
            if (account.canSync)
              AppButton(
                text: 'Sync Portfolio',
                size: AppButtonSize.small,
                icon: const Icon(Icons.sync_rounded),
                isLoading: _isSyncing,
                enabled: !repo.isLoading,
                onPressed: () => _syncAccount(account),
              ),
            if (widget.onOpenPortfolio != null && account.canSync)
              AppButton(
                text: 'Open Portfolio',
                variant: AppButtonVariant.outlined,
                size: AppButtonSize.small,
                onPressed: widget.onOpenPortfolio,
              ),
            if (!isSimulated && account.isZerodha)
              AppButton(
                text: 'Manage Setup',
                variant: AppButtonVariant.text,
                size: AppButtonSize.small,
                onPressed: () => _openZerodhaSetup(accountId: account.id),
              )
            else if (widget.onOpenBrokers != null)
              AppButton(
                text: 'Broker Connections',
                variant: AppButtonVariant.text,
                size: AppButtonSize.small,
                onPressed: widget.onOpenBrokers,
              ),
          ] else ...[
            if (widget.onOpenBrokers != null)
              AppButton(
                text: 'Add Broker',
                variant: AppButtonVariant.outlined,
                size: AppButtonSize.small,
                onPressed: widget.onOpenBrokers,
              ),
          ],
        ];

        final notices = <Widget>[
          if (_syncError != null) ...[
            AppFeedbackBanner(
              title: 'Sync Failed',
              message: _syncError!,
              variant: AppFeedbackVariant.error,
              onDismiss: () => setState(() => _syncError = null),
            ),
            const SizedBox(height: AppSpacing.s12),
          ],
          if (_syncNotice != null) ...[
            AppFeedbackBanner(
              title: 'Portfolio Synced',
              message: _syncNotice!,
              variant: AppFeedbackVariant.success,
              onDismiss: () => setState(() => _syncNotice = null),
            ),
            const SizedBox(height: AppSpacing.s12),
          ],
        ];

        final descriptionStyle = theme.textTheme.bodySmall?.copyWith(
          color: (hasActiveAccount && account.hasSyncError)
              ? theme.colorScheme.error
              : palette.textSecondary,
        );

        final detail = LayoutBuilder(
          builder: (context, constraints) {
            // Wide layouts read as a single connection status strip instead of
            // a stacked card, saving a full row of vertical space.
            final useStrip = constraints.maxWidth >= 900;

            if (!useStrip) {
              return AppCard(
                header: AppSectionHeader(
                  title: 'Broker Connection',
                  subtitle: subtitleText,
                  trailing: Wrap(
                    spacing: AppSpacing.s8,
                    runSpacing: AppSpacing.s4,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: badges,
                  ),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    ...notices,
                    if (identityParts.isNotEmpty) ...[
                      Text(
                        identityParts.join(' • '),
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: palette.textPrimary,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s4),
                    ],
                    Text(detailLine, style: descriptionStyle),
                    const SizedBox(height: AppSpacing.s12),
                    Wrap(
                      spacing: AppSpacing.s8,
                      runSpacing: AppSpacing.s8,
                      children: actions,
                    ),
                  ],
                ),
              );
            }

            return AppCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  ...notices,
                  Row(
                    children: [
                      Container(
                        width: 36,
                        height: 36,
                        decoration: BoxDecoration(
                          color: palette.surfaceSubtle,
                          borderRadius: AppRadius.smallAll,
                          border: Border.all(color: palette.border),
                        ),
                        child: Icon(
                          Icons.account_balance_rounded,
                          size: 18,
                          color: palette.textSecondary,
                        ),
                      ),
                      const SizedBox(width: AppSpacing.s12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Wrap(
                              spacing: AppSpacing.s8,
                              runSpacing: AppSpacing.s2,
                              crossAxisAlignment: WrapCrossAlignment.center,
                              children: [
                                Text(
                                  'Broker Connection',
                                  style: theme.textTheme.titleSmall?.copyWith(
                                    color: palette.textPrimary,
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                                Text(
                                  subtitleText,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: theme.textTheme.bodySmall?.copyWith(
                                    color: palette.textMuted,
                                  ),
                                ),
                                ...badges,
                              ],
                            ),
                            const SizedBox(height: 2),
                            Text(
                              identityParts.isNotEmpty
                                  ? '${identityParts.join(' • ')} • $detailLine'
                                  : detailLine,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: descriptionStyle,
                            ),
                          ],
                        ),
                      ),
                      if (actions.isNotEmpty) ...[
                        const SizedBox(width: AppSpacing.s12),
                        Wrap(
                          spacing: AppSpacing.s8,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: actions,
                        ),
                      ],
                    ],
                  ),
                ],
              ),
            );
          },
        );
        final canCompact =
            widget.compactWhenConnected &&
            account != null &&
            account.status == BrokerAccountStatus.connected &&
            !account.hasSyncError &&
            _syncError == null;
        if (!canCompact) return detail;
        final brokerLabel = account.isSimulated || isSimulated
            ? 'Simulated broker connected'
            : account.supportsOrders
            ? 'Broker connected'
            : 'Broker connected · Read-only';
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Align(
              alignment: AlignmentDirectional.centerEnd,
              child: ActionChip(
                key: const ValueKey('broker-status-chip'),
                avatar: const Icon(Icons.link_rounded, size: 18),
                label: Text(brokerLabel),
                tooltip: _showDetails
                    ? 'Hide broker details'
                    : 'Show broker details',
                onPressed: () => setState(() => _showDetails = !_showDetails),
              ),
            ),
            if (_showDetails || _isSyncing || _syncNotice != null) ...[
              const SizedBox(height: AppSpacing.s4),
              detail,
            ],
          ],
        );
      },
    );
  }
}
