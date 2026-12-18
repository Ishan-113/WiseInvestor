import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../shared/broker_boundary.dart';

/// Immutable state produced by [BrokerAccountSelectionHelper.reconcile].
@immutable
class BrokerSelectionState {
  const BrokerSelectionState({
    required this.usableAccounts,
    required this.allAccounts,
    required this.selectedAccountId,
    required this.selectedAccount,
    required this.hasExplicitSelection,
    required this.selectionClearedNotice,
  });

  final List<ConnectedBrokerAccount> usableAccounts;
  final List<ConnectedBrokerAccount> allAccounts;
  final String? selectedAccountId;
  final ConnectedBrokerAccount? selectedAccount;
  final bool hasExplicitSelection;
  final bool selectionClearedNotice;

  bool get hasNoUsableAccounts => usableAccounts.isEmpty;
  bool get hasSingleAccount => usableAccounts.length == 1;
  bool get hasMultipleAccounts => usableAccounts.length > 1;
  bool get hasConnectedReadOnlyAccounts => allAccounts.any(
    (a) => a.status == BrokerAccountStatus.connected && !a.supportsOrders,
  );
  bool get hasReconnectPendingAccounts =>
      usableAccounts.isEmpty &&
      allAccounts.any((a) => a.status == BrokerAccountStatus.reconnectRequired);
}

/// Pure reconciliation rules for broker account selection across Trade tickets:
/// - 0 usable accounts -> no selection, submission blocked.
/// - 1 usable account -> preselected automatically.
/// - 2+ usable accounts -> explicit selection required; once selected, never
///   silently switched when other accounts are added or disconnected.
class BrokerAccountSelectionHelper {
  const BrokerAccountSelectionHelper._();

  static BrokerSelectionState reconcile({
    required List<ConnectedBrokerAccount> allAccounts,
    required String? currentSelectedId,
    required bool hasExplicitSelection,
  }) {
    final usable = allAccounts
        .where((a) => a.isUsableForOrders)
        .toList(growable: false);

    if (usable.isEmpty) {
      return BrokerSelectionState(
        usableAccounts: usable,
        allAccounts: allAccounts,
        selectedAccountId: null,
        selectedAccount: null,
        hasExplicitSelection: false,
        selectionClearedNotice: false,
      );
    }

    if (usable.length == 1) {
      final only = usable.first;
      return BrokerSelectionState(
        usableAccounts: usable,
        allAccounts: allAccounts,
        selectedAccountId: only.id,
        selectedAccount: only,
        hasExplicitSelection: currentSelectedId == only.id
            ? hasExplicitSelection
            : false,
        selectionClearedNotice: false,
      );
    }

    // Multiple usable accounts (>= 2): require explicit selection.
    if (currentSelectedId != null) {
      ConnectedBrokerAccount? existing;
      for (final acc in usable) {
        if (acc.id == currentSelectedId) {
          existing = acc;
          break;
        }
      }
      if (existing != null && hasExplicitSelection) {
        return BrokerSelectionState(
          usableAccounts: usable,
          allAccounts: allAccounts,
          selectedAccountId: existing.id,
          selectedAccount: existing,
          hasExplicitSelection: true,
          selectionClearedNotice: false,
        );
      }
      // Either the previous selection was disconnected/expired, or it was
      // only auto-preselected when a single account existed. Clear cleanly so
      // the user chooses explicitly instead of silently switching accounts.
      return BrokerSelectionState(
        usableAccounts: usable,
        allAccounts: allAccounts,
        selectedAccountId: null,
        selectedAccount: null,
        hasExplicitSelection: false,
        selectionClearedNotice: true,
      );
    }

    return BrokerSelectionState(
      usableAccounts: usable,
      allAccounts: allAccounts,
      selectedAccountId: null,
      selectedAccount: null,
      hasExplicitSelection: false,
      selectionClearedNotice: false,
    );
  }
}

/// Shared Broker Account selector card used by Trade tickets and
/// Broker Portfolio views.
class BrokerAccountSelectorCard extends StatelessWidget {
  const BrokerAccountSelectorCard({
    super.key,
    required this.selectionState,
    required this.onAccountSelected,
    required this.onConnectOrManageBroker,
    this.errorText,
    this.showClearedNotice = false,
    this.headerLabel = 'Execution Broker Account',
    this.noAccountsMessage = 'Broker connection is optional for browsing WiseInvestor, but an active connected account is required to submit equity or strategy orders.',
    this.reconnectMessage = 'Your connected broker session has expired. Reconnect your broker account before reviewing or submitting orders.',
    this.multipleBannerMessage = 'Multiple connected accounts are active. Choose which account should execute this order.',
    this.dropdownHintText = 'Choose an execution broker account',
    this.dropdownHelperText = 'Explicit account selection is required when multiple accounts are connected',
  });

  final BrokerSelectionState selectionState;
  final ValueChanged<String?> onAccountSelected;
  final VoidCallback onConnectOrManageBroker;
  final String? errorText;
  final bool showClearedNotice;
  final String headerLabel;
  final String noAccountsMessage;
  final String reconnectMessage;
  final String multipleBannerMessage;
  final String dropdownHintText;
  final String dropdownHelperText;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    if (selectionState.hasNoUsableAccounts) {
      final reconnectNeeded = selectionState.hasReconnectPendingAccounts;
      final connectedReadOnly = selectionState.hasConnectedReadOnlyAccounts;
      final title = connectedReadOnly
          ? 'Broker Connected, Trading Unavailable'
          : (reconnectNeeded
                ? 'Broker Reconnection Required'
                : 'No Broker Account Connected');
      final message = connectedReadOnly
          ? 'Your account is connected, but it is not enabled for orders. '
                'Check its trading setup or choose another broker. Reconnecting this account won’t enable trading.'
          : (reconnectNeeded ? reconnectMessage : noAccountsMessage);
      return AppFeedbackBanner(
        title: title,
        message: message,
        variant: AppFeedbackVariant.warning,
        action: AppButton(
          text: connectedReadOnly
              ? 'Manage Brokers'
              : (reconnectNeeded ? 'Reconnect Broker' : 'Connect Broker'),
          size: AppButtonSize.small,
          icon: const Icon(Icons.link_rounded),
          onPressed: onConnectOrManageBroker,
        ),
      );
    }

    if (selectionState.hasSingleAccount) {
      final account = selectionState.selectedAccount!;
      return Container(
        padding: const EdgeInsets.all(AppSpacing.s12),
        decoration: BoxDecoration(
          color: palette.surfaceSubtle,
          borderRadius: AppRadius.mediumAll,
          border: Border.all(color: palette.border),
        ),
        child: LayoutBuilder(
          builder: (context, constraints) {
            final isCompact = constraints.maxWidth < 480;
            final info = Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: AppSpacing.s8,
                  runSpacing: AppSpacing.s4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      headerLabel,
                      style: theme.textTheme.labelSmall?.copyWith(
                        color: palette.textSecondary,
                      ),
                    ),
                    AppStatusBadge(
                      label: account.isSimulated
                          ? 'Preselected'
                          : 'Preselected',
                      variant: AppStatusVariant.success,
                    ),
                  ],
                ),
                const SizedBox(height: 4),
                Text(
                  account.displayLabel,
                  style: theme.textTheme.titleSmall?.copyWith(
                    color: palette.textPrimary,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  account.isSimulated
                      ? 'Simulated margin: ${InrFormatter.format(account.availableDemoMargin)}'
                      : (account.marginIfKnown != null
                            ? 'Available Margin: ${InrFormatter.format(account.marginIfKnown!)}'
                            : 'Client ID: ${account.brokerClientId} • Ready for execution'),
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: palette.textSecondary,
                  ),
                ),
              ],
            );

            final manageBtn = AppButton(
              text: 'Manage Brokers',
              variant: AppButtonVariant.outlined,
              size: AppButtonSize.small,
              onPressed: onConnectOrManageBroker,
            );

            if (isCompact) {
              return Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  info,
                  const SizedBox(height: AppSpacing.s8),
                  manageBtn,
                ],
              );
            }

            return Row(
              children: [
                Expanded(child: info),
                const SizedBox(width: AppSpacing.s12),
                manageBtn,
              ],
            );
          },
        ),
      );
    }

    // Multiple usable accounts -> explicit dropdown selection required
    return Container(
      padding: const EdgeInsets.all(AppSpacing.s12),
      decoration: BoxDecoration(
        color: palette.surfaceSubtle,
        borderRadius: AppRadius.mediumAll,
        border: Border.all(
          color: errorText != null ? palette.textPrimary : palette.border,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            spacing: AppSpacing.s8,
            runSpacing: AppSpacing.s8,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Wrap(
                spacing: AppSpacing.s8,
                runSpacing: AppSpacing.s4,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  Text(
                    headerLabel,
                    style: theme.textTheme.labelMedium?.copyWith(
                      color: palette.textPrimary,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  AppStatusBadge(
                    label: '${selectionState.usableAccounts.length} Accounts',
                    variant: AppStatusVariant.info,
                  ),
                ],
              ),
              AppButton(
                text: 'Manage Brokers',
                variant: AppButtonVariant.text,
                size: AppButtonSize.small,
                onPressed: onConnectOrManageBroker,
              ),
            ],
          ),
          if (showClearedNotice) ...[
            const SizedBox(height: AppSpacing.s8),
            AppFeedbackBanner(
              title: 'Select Broker Account',
              message: multipleBannerMessage,
              variant: AppFeedbackVariant.info,
            ),
          ],
          const SizedBox(height: AppSpacing.s8),
          AppDropdown<String?>(
            label: 'Select Account',
            isRequired: true,
            hintText: dropdownHintText,
            helperText: dropdownHelperText,
            errorText: errorText,
            value: selectionState.selectedAccountId,
            items: [
              for (final acc in selectionState.usableAccounts)
                DropdownMenuItem<String?>(
                  value: acc.id,
                  child: Text(acc.displayLabel),
                ),
            ],
            onChanged: onAccountSelected,
          ),
        ],
      ),
    );
  }
}
