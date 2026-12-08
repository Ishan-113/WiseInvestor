import 'package:flutter/foundation.dart';

import '../../shared/api_parsing.dart';

/// Filter categories for the User App Notifications screen.
enum NotificationCategory {
  all('All'),
  suggestions('Recommendations'),
  trades('Trades'),
  account('Account');

  const NotificationCategory(this.label);

  final String label;
}

/// Delivery channels supported by Backend `NotificationPreference.Channel`.
enum NotificationPreferenceChannel {
  inApp('IN_APP', 'In-App'),
  email('EMAIL', 'Email'),
  push('PUSH', 'Push');

  const NotificationPreferenceChannel(this.apiValue, this.label);

  final String apiValue;
  final String label;

  static NotificationPreferenceChannel fromApi(String raw) {
    final normalized = raw.trim().toUpperCase();
    return switch (normalized) {
      'EMAIL' => NotificationPreferenceChannel.email,
      'PUSH' => NotificationPreferenceChannel.push,
      _ => NotificationPreferenceChannel.inApp,
    };
  }
}

/// Known user-facing notification event types used for Account preference controls.
@immutable
class NotificationEventDefinition {
  const NotificationEventDefinition({
    required this.eventType,
    required this.title,
    required this.description,
    required this.category,
  });

  final String eventType;
  final String title;
  final String description;
  final NotificationCategory category;
}

abstract final class NotificationEventCatalog {
  static const List<NotificationEventDefinition> defaults =
      <NotificationEventDefinition>[
        NotificationEventDefinition(
          eventType: 'NEW_SUGGESTION',
          title: 'New Recommendations',
          description: 'Notify when researchers publish a new investment or strategy recommendation.',
          category: NotificationCategory.suggestions,
        ),
        NotificationEventDefinition(
          eventType: 'SUGGESTION_UPDATED',
          title: 'Recommendation Updates & Cancellations',
          description: 'Notify when a recommendation you follow is updated, closed, or cancelled.',
          category: NotificationCategory.suggestions,
        ),
        NotificationEventDefinition(
          eventType: 'EXECUTION_STATUS',
          title: 'Trade & Order Executions',
          description: 'Notify on order submission, partial fills, completion, or rejection.',
          category: NotificationCategory.trades,
        ),
        NotificationEventDefinition(
          eventType: 'BROKER_SESSION',
          title: 'Broker Session & Token Expiry',
          description: 'Notify when a connected broker session expires or needs re-authentication.',
          category: NotificationCategory.account,
        ),
        NotificationEventDefinition(
          eventType: 'ACCOUNT_SECURITY',
          title: 'Account & Security Alerts',
          description: 'Notify on sign-ins, profile updates, and account verification changes.',
          category: NotificationCategory.account,
        ),
      ];
}

/// In-app notification item aligned with Backend `NotificationSerializer`.
@immutable
class AppNotificationItem {
  const AppNotificationItem({
    required this.id,
    required this.notificationType,
    required this.title,
    required this.body,
    required this.createdAt,
    this.payload = const <String, dynamic>{},
    this.readAt,
    this.isDemo = false,
  });

  final int id;
  final String notificationType;
  final String title;
  final String body;
  final Map<String, dynamic> payload;
  final DateTime? readAt;
  final DateTime createdAt;
  final bool isDemo;

  bool get isUnread => readAt == null;

  NotificationCategory get category {
    final upper = notificationType.trim().toUpperCase();
    if (upper.contains('RECOMMENDATION') || upper.contains('SUGGESTION')) {
      return NotificationCategory.suggestions;
    }
    if (upper.contains('EXECUTION') ||
        upper.contains('ORDER') ||
        upper.contains('TRADE') ||
        upper.contains('FILL')) {
      return NotificationCategory.trades;
    }
    if (recommendationId != null && executionId == null && orderId == null) {
      return NotificationCategory.suggestions;
    }
    if (executionId != null || orderId != null) {
      return NotificationCategory.trades;
    }
    return NotificationCategory.account;
  }

  int? get recommendationId {
    final raw =
        payload['recommendation_id'] ??
        payload['recommendation'] ??
        payload['suggestion_id'];
    if (raw == null) return null;
    final parsed = ApiParsing.toInt(raw, fallback: -1);
    return parsed > 0 ? parsed : null;
  }

  String? get executionId {
    final raw =
        payload['execution_id'] ??
        payload['trade_execution_id'] ??
        payload['execution_code'];
    final text = ApiParsing.nonEmptyString(raw);
    return text.isEmpty ? null : text;
  }

  String? get orderId {
    final raw = payload['order_id'] ?? payload['broker_order_id'];
    final text = ApiParsing.nonEmptyString(raw);
    return text.isEmpty ? null : text;
  }

  AppNotificationItem copyWith({DateTime? readAt, bool clearReadAt = false}) {
    return AppNotificationItem(
      id: id,
      notificationType: notificationType,
      title: title,
      body: body,
      payload: payload,
      readAt: clearReadAt ? null : (readAt ?? this.readAt),
      createdAt: createdAt,
      isDemo: isDemo,
    );
  }
}

/// Notification delivery preference aligned with Backend
/// `NotificationPreferenceSerializer`.
@immutable
class NotificationPreferenceItem {
  const NotificationPreferenceItem({
    required this.channel,
    required this.eventType,
    required this.enabled,
    this.id,
    this.updatedAt,
  });

  final int? id;
  final NotificationPreferenceChannel channel;
  final String eventType;
  final bool enabled;
  final DateTime? updatedAt;

  NotificationPreferenceItem copyWith({bool? enabled, DateTime? updatedAt}) {
    return NotificationPreferenceItem(
      id: id,
      channel: channel,
      eventType: eventType,
      enabled: enabled ?? this.enabled,
      updatedAt: updatedAt ?? this.updatedAt,
    );
  }
}
