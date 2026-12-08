import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../data/notification_repository.dart';
import '../models/notification_models.dart';

/// Dedicated Notifications Center accessible from the top-right header bell.
///
/// Supports `All`, `Suggestions`, `Trades`, and `Account` filters, unread state
/// tracking, mark-as-read actions, and deep navigation to the linked suggestion,
/// My Trades workspace, or Account screen.
///
/// Notifications never automatically trigger or place trades.
class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({
    super.key,
    required this.notificationRepository,
    this.onOpenSuggestion,
    this.onOpenTrades,
    this.onOpenAccount,
    this.onOpenPreferences,
  });

  final NotificationRepository notificationRepository;
  final ValueChanged<int>? onOpenSuggestion;
  final VoidCallback? onOpenTrades;
  final VoidCallback? onOpenAccount;
  final VoidCallback? onOpenPreferences;

  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  NotificationCategory _selectedCategory = NotificationCategory.all;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        widget.notificationRepository.refresh();
      }
    });
  }

  Future<void> _handleNotificationTap(AppNotificationItem item) async {
    if (item.isUnread) {
      await widget.notificationRepository.markAsRead(item.id);
    }
    if (!mounted) return;

    final recId = item.recommendationId;
    if (recId != null && widget.onOpenSuggestion != null) {
      Navigator.of(context).pop();
      widget.onOpenSuggestion!(recId);
      return;
    }
    if (item.category == NotificationCategory.trades &&
        widget.onOpenTrades != null) {
      Navigator.of(context).pop();
      widget.onOpenTrades!();
      return;
    }
    if (item.category == NotificationCategory.account &&
        widget.onOpenAccount != null) {
      Navigator.of(context).pop();
      widget.onOpenAccount!();
      return;
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Notifications'),
        actions: [
          if (widget.onOpenPreferences != null)
            IconButton(
              tooltip: 'Notification settings',
              icon: const Icon(Icons.tune_rounded),
              onPressed: () {
                Navigator.of(context).pop();
                widget.onOpenPreferences!();
              },
            ),
        ],
      ),
      body: ListenableBuilder(
        listenable: widget.notificationRepository,
        builder: (context, _) {
          final repo = widget.notificationRepository;
          final items = repo.filtered(_selectedCategory);
          final unreadInView = items.where((item) => item.isUnread).length;

          return RefreshIndicator(
            onRefresh: repo.refresh,
            child: SingleChildScrollView(
              physics: const AlwaysScrollableScrollPhysics(),
              child: Align(
                alignment: Alignment.topCenter,
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 960),
                  child: Padding(
                    padding: const EdgeInsets.all(AppSpacing.s16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        if (repo.errorMessage != null) ...[
                          AppFeedbackBanner(
                            title: 'Sync Error',
                            message: repo.errorMessage!,
                            variant: AppFeedbackVariant.warning,
                            onDismiss: repo.clearError,
                            action: AppButton(
                              text: 'Retry',
                              variant: AppButtonVariant.outlined,
                              size: AppButtonSize.small,
                              onPressed: repo.refresh,
                            ),
                          ),
                          const SizedBox(height: AppSpacing.s16),
                        ],
                        AppCard(
                          padding: const EdgeInsets.all(AppSpacing.s16),
                          child: Wrap(
                            spacing: AppSpacing.s8,
                            runSpacing: AppSpacing.s8,
                            alignment: WrapAlignment.spaceBetween,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            children: [
                              Wrap(
                                spacing: AppSpacing.s8,
                                runSpacing: AppSpacing.s8,
                                children: NotificationCategory.values
                                    .map((category) {
                                      final count = repo
                                          .filtered(category)
                                          .where((n) => n.isUnread)
                                          .length;
                                      return ChoiceChip(
                                        label: Text(
                                          count > 0
                                              ? '${category.label} ($count)'
                                              : category.label,
                                        ),
                                        selected: _selectedCategory == category,
                                        onSelected: (_) {
                                          setState(
                                            () => _selectedCategory = category,
                                          );
                                        },
                                      );
                                    })
                                    .toList(growable: false),
                              ),
                              if (unreadInView > 0)
                                AppButton(
                                  text: 'Mark All Read',
                                  variant: AppButtonVariant.outlined,
                                  size: AppButtonSize.small,
                                  icon: const Icon(Icons.done_all_rounded),
                                  onPressed: () => repo.markAllVisibleAsRead(
                                    _selectedCategory,
                                  ),
                                ),
                            ],
                          ),
                        ),
                        const SizedBox(height: AppSpacing.s16),
                        if (repo.isLoading && !repo.hasLoaded)
                          const Padding(
                            padding: EdgeInsets.all(AppSpacing.s24),
                            child: Center(
                              child: AppLoadingIndicator(
                                message: 'Loading notifications...',
                              ),
                            ),
                          )
                        else if (items.isEmpty)
                          AppCard(
                            child: AppEmptyState(
                              icon: const Icon(
                                Icons.notifications_none_rounded,
                              ),
                              title: 'No Notifications',
                              description:
                                  _selectedCategory == NotificationCategory.all
                                  ? 'Alerts for new researcher recommendations, execution updates, and broker status will appear here.'
                                  : 'No ${_selectedCategory.label.toLowerCase()} notifications right now.',
                            ),
                          )
                        else
                          Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: items
                                .map((item) {
                                  final badgeVariant = switch (item.category) {
                                    NotificationCategory.suggestions =>
                                      AppStatusVariant.info,
                                    NotificationCategory.trades =>
                                      AppStatusVariant.success,
                                    _ => AppStatusVariant.neutral,
                                  };
                                  final targetHint =
                                      item.recommendationId != null
                                      ? 'Open Recommendation'
                                      : item.category ==
                                            NotificationCategory.trades
                                      ? 'Open My Trades'
                                      : item.category ==
                                            NotificationCategory.account
                                      ? 'Open Account'
                                      : null;

                                  return Padding(
                                    padding: const EdgeInsets.only(
                                      bottom: AppSpacing.s12,
                                    ),
                                    child: AppCard(
                                      onTap: () => _handleNotificationTap(item),
                                      backgroundColor: item.isUnread
                                          ? palette.interactiveContainer
                                                .withValues(alpha: 0.16)
                                          : null,
                                      child: Column(
                                        crossAxisAlignment:
                                            CrossAxisAlignment.start,
                                        children: [
                                          Row(
                                            crossAxisAlignment:
                                                CrossAxisAlignment.start,
                                            children: [
                                              Icon(
                                                item.isUnread
                                                    ? Icons
                                                          .mark_email_unread_outlined
                                                    : Icons
                                                          .notifications_outlined,
                                                size: 20,
                                                color: item.isUnread
                                                    ? palette.interactiveLink
                                                    : palette.textSecondary,
                                              ),
                                              const SizedBox(
                                                width: AppSpacing.s8,
                                              ),
                                              Expanded(
                                                child: Text(
                                                  item.title,
                                                  style: theme
                                                      .textTheme
                                                      .titleSmall
                                                      ?.copyWith(
                                                        color:
                                                            palette.textPrimary,
                                                        fontWeight:
                                                            item.isUnread
                                                            ? FontWeight.w700
                                                            : FontWeight.w600,
                                                      ),
                                                ),
                                              ),
                                              const SizedBox(
                                                width: AppSpacing.s8,
                                              ),
                                              AppStatusBadge(
                                                label: item.isUnread
                                                    ? 'Unread'
                                                    : item.category.label,
                                                variant: item.isUnread
                                                    ? AppStatusVariant.warning
                                                    : badgeVariant,
                                              ),
                                            ],
                                          ),
                                          const SizedBox(height: AppSpacing.s8),
                                          Text(
                                            item.body,
                                            style: theme.textTheme.bodyMedium
                                                ?.copyWith(
                                                  color: palette.textSecondary,
                                                ),
                                          ),
                                          const SizedBox(
                                            height: AppSpacing.s12,
                                          ),
                                          Row(
                                            mainAxisAlignment:
                                                MainAxisAlignment.spaceBetween,
                                            children: [
                                              Text(
                                                InrFormatter.formatTimestamp(
                                                  item.createdAt,
                                                ),
                                                style: theme
                                                    .textTheme
                                                    .labelSmall
                                                    ?.copyWith(
                                                      color: palette.textMuted,
                                                    ),
                                              ),
                                              Wrap(
                                                spacing: AppSpacing.s8,
                                                children: [
                                                  if (item.isUnread)
                                                    AppButton(
                                                      text: 'Mark Read',
                                                      variant:
                                                          AppButtonVariant.text,
                                                      size: AppButtonSize.small,
                                                      onPressed: () => repo
                                                          .markAsRead(item.id),
                                                    ),
                                                  if (targetHint != null)
                                                    AppButton(
                                                      text: targetHint,
                                                      variant: AppButtonVariant
                                                          .outlined,
                                                      size: AppButtonSize.small,
                                                      onPressed: () =>
                                                          _handleNotificationTap(
                                                            item,
                                                          ),
                                                    ),
                                                ],
                                              ),
                                            ],
                                          ),
                                        ],
                                      ),
                                    ),
                                  );
                                })
                                .toList(growable: false),
                          ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}
