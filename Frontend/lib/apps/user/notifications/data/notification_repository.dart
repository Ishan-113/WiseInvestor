import 'package:flutter/foundation.dart';

import '../../../../core/network/api_client.dart';
import '../../../../core/authentication/auth_session.dart';
import '../../shared/api_parsing.dart';
import '../models/notification_models.dart';

/// Repository contract for in-app notifications and delivery preferences.
///
/// Backend Endpoints (`Backend/apps/notifications/urls.py`):
/// - `GET notifications/`
/// - `POST notifications/<id>/read/`
/// - `GET notifications/preferences/`
/// - `PUT notifications/preferences/`
abstract class NotificationRepository extends ChangeNotifier {
  List<AppNotificationItem> get notifications;
  List<NotificationPreferenceItem> get preferences;
  bool get isLoading;
  bool get isLoadingPreferences;
  bool get hasLoaded;
  String? get errorMessage;

  /// Whether native mobile push notification delivery (FCM/APNs) is wired.
  bool get supportsPushDelivery;

  int get unreadCount => notifications.where((item) => item.isUnread).length;

  List<AppNotificationItem> filtered(NotificationCategory category) {
    if (category == NotificationCategory.all) return notifications;
    return notifications
        .where((item) => item.category == category)
        .toList(growable: false);
  }

  bool isPreferenceEnabled(
    NotificationPreferenceChannel channel,
    String eventType, {
    bool defaultValue = true,
  }) {
    final normalized = eventType.trim().toUpperCase();
    for (final pref in preferences) {
      if (pref.channel == channel &&
          pref.eventType.trim().toUpperCase() == normalized) {
        return pref.enabled;
      }
    }
    return defaultValue;
  }

  Future<void> refresh();

  Future<bool> markAsRead(int notificationId);

  Future<void> markAllVisibleAsRead(NotificationCategory category);

  Future<void> loadPreferences();

  Future<bool> updatePreference({
    required NotificationPreferenceChannel channel,
    required String eventType,
    required bool enabled,
  });

  void clearError();
}

/// Production notification repository connected to Django REST endpoints.
class ApiNotificationRepository extends NotificationRepository {
  ApiNotificationRepository({
    required this._apiClient,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now {
    _lastSession = _apiClient.authService.session;
    _lastGeneration = _apiClient.authService.sessionGeneration;
    _apiClient.authService.addListener(_sessionChanged);
  }

  final ApiClient _apiClient;
  final DateTime Function() _clock;

  final List<AppNotificationItem> _notifications = <AppNotificationItem>[];
  final List<NotificationPreferenceItem> _preferences =
      <NotificationPreferenceItem>[];

  bool _isLoading = false;
  bool _isLoadingPreferences = false;
  bool _hasLoaded = false;
  String? _errorMessage;
  bool _disposed = false;
  late AuthSession _lastSession;
  late int _lastGeneration;
  int _listRequest = 0;
  int _preferencesRequest = 0;

  int get _generation => _apiClient.authService.sessionGeneration;
  bool _current(int generation) => !_disposed && generation == _generation;

  void _sessionChanged() {
    if (_disposed || _lastGeneration == _generation) return;
    final sameScope = _apiClient.sameAuthenticatedReadScope(_lastSession);
    _lastSession = _apiClient.authService.session;
    _lastGeneration = _generation;
    _isLoading = false;
    _isLoadingPreferences = false;
    _errorMessage = null;
    if (!sameScope) {
      _notifications.clear();
      _preferences.clear();
      _hasLoaded = false;
    }
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _notifications.clear();
    _preferences.clear();
    _hasLoaded = false;
    _isLoading = false;
    _isLoadingPreferences = false;
    _apiClient.authService.removeListener(_sessionChanged);
    super.dispose();
  }

  @override
  List<AppNotificationItem> get notifications =>
      List<AppNotificationItem>.unmodifiable(_notifications);

  @override
  List<NotificationPreferenceItem> get preferences =>
      List<NotificationPreferenceItem>.unmodifiable(_preferences);

  @override
  bool get isLoading => _isLoading;

  @override
  bool get isLoadingPreferences => _isLoadingPreferences;

  @override
  bool get hasLoaded => _hasLoaded;

  @override
  String? get errorMessage => _errorMessage;

  @override
  bool get supportsPushDelivery => false;

  @override
  void clearError() {
    if (!_disposed && _errorMessage != null) {
      _errorMessage = null;
      notifyListeners();
    }
  }

  @override
  Future<void> refresh() async {
    if (_disposed) return;
    final generation = _generation;
    final request = ++_listRequest;
    bool current() => _current(generation) && request == _listRequest;
    _isLoading = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final raw = await _apiClient.get('notifications/');
      if (!current()) return;
      // Mark-read is monotonic on the backend. A list request may have been
      // captured before a successful concurrent mark-read; keep that confirmed
      // timestamp while still applying new notifications from the result.
      final knownReads = {
        for (final item in _notifications)
          if (item.readAt != null) item.id: item.readAt!,
      };
      final mapped = ApiParsing.extractList(raw)
          .map((row) {
            final item = _mapNotification(row);
            final readAt = knownReads[item.id];
            return item.isUnread && readAt != null
                ? item.copyWith(readAt: readAt)
                : item;
          })
          .toList(growable: false);
      _notifications
        ..clear()
        ..addAll(mapped);
      _hasLoaded = true;
    } catch (error) {
      if (!current()) return;
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to load notifications from backend.',
      );
    } finally {
      if (current()) {
        _isLoading = false;
        notifyListeners();
      }
    }
  }

  @override
  Future<bool> markAsRead(int notificationId) async {
    if (_disposed) return false;
    final generation = _generation;
    try {
      final raw = await _apiClient.post('notifications/$notificationId/read/');
      if (!_current(generation)) return false;
      final updated = _mapNotification(ApiParsing.asMap(raw));
      final index = _notifications.indexWhere((n) => n.id == notificationId);
      if (index >= 0) {
        _notifications[index] = updated.id > 0
            ? updated
            : _notifications[index].copyWith(readAt: _clock());
      }
      notifyListeners();
      return true;
    } catch (error) {
      if (!_current(generation)) return false;
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to mark notification as read.',
      );
      notifyListeners();
      return false;
    }
  }

  @override
  Future<void> markAllVisibleAsRead(NotificationCategory category) async {
    if (_disposed) return;
    final generation = _generation;
    final unread = filtered(category)
        .where((item) => item.isUnread)
        .toList(growable: false);
    for (final item in unread) {
      if (!_current(generation)) return;
      await markAsRead(item.id);
    }
  }

  @override
  Future<void> loadPreferences() async {
    if (_disposed) return;
    final generation = _generation;
    final request = ++_preferencesRequest;
    bool current() => _current(generation) && request == _preferencesRequest;
    _isLoadingPreferences = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final raw = await _apiClient.get('notifications/preferences/');
      if (!current()) return;
      final mapped = ApiParsing.extractList(raw)
          .map(_mapPreference)
          .toList(growable: false);
      _preferences
        ..clear()
        ..addAll(mapped);
    } catch (error) {
      if (!current()) return;
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to load notification preferences.',
      );
    } finally {
      if (current()) {
        _isLoadingPreferences = false;
        notifyListeners();
      }
    }
  }

  @override
  Future<bool> updatePreference({
    required NotificationPreferenceChannel channel,
    required String eventType,
    required bool enabled,
  }) async {
    if (_disposed) return false;
    final generation = _generation;
    final request = ++_preferencesRequest;
    bool current() => _current(generation) && request == _preferencesRequest;
    _isLoadingPreferences = true;
    _errorMessage = null;
    notifyListeners();

    try {
      final raw = await _apiClient.put(
        'notifications/preferences/',
        body: <String, dynamic>{
          'channel': channel.apiValue,
          'event_type': eventType,
          'enabled': enabled,
        },
      );
      if (!current()) return false;
      final saved = _mapPreference(ApiParsing.asMap(raw));
      final index = _preferences.indexWhere(
        (item) =>
            item.channel == channel &&
            item.eventType.toUpperCase() == eventType.toUpperCase(),
      );
      if (index >= 0) {
        _preferences[index] = saved;
      } else {
        _preferences.add(saved);
      }
      return true;
    } catch (error) {
      if (!current()) return false;
      _errorMessage = ApiParsing.friendlyError(
        error,
        fallback: 'Unable to save notification preference.',
      );
      return false;
    } finally {
      if (current()) {
        _isLoadingPreferences = false;
        notifyListeners();
      }
    }
  }

  AppNotificationItem _mapNotification(Map<String, dynamic> row) {
    final payload = ApiParsing.asMap(row['payload']);
    return AppNotificationItem(
      id: ApiParsing.toInt(row['id']),
      notificationType: ApiParsing.nonEmptyString(
        row['notification_type'],
        fallback: 'ACCOUNT_NOTICE',
      ),
      title: ApiParsing.nonEmptyString(row['title'], fallback: 'Notification'),
      body: ApiParsing.nonEmptyString(row['body']),
      payload: payload,
      readAt: ApiParsing.toDateTime(row['read_at']),
      createdAt: ApiParsing.toDateTime(row['created_at']) ?? _clock(),
      isDemo: false,
    );
  }

  NotificationPreferenceItem _mapPreference(Map<String, dynamic> row) {
    return NotificationPreferenceItem(
      id: row['id'] == null ? null : ApiParsing.toInt(row['id']),
      channel: NotificationPreferenceChannel.fromApi(
        ApiParsing.nonEmptyString(row['channel'], fallback: 'IN_APP'),
      ),
      eventType: ApiParsing.nonEmptyString(row['event_type']),
      enabled: row['enabled'] != false,
      updatedAt: ApiParsing.toDateTime(row['updated_at']),
    );
  }
}

/// Empty repository used when no authenticated API client is supplied.
class EmptyNotificationRepository extends NotificationRepository {
  EmptyNotificationRepository();

  @override
  List<AppNotificationItem> get notifications => const <AppNotificationItem>[];

  @override
  List<NotificationPreferenceItem> get preferences =>
      const <NotificationPreferenceItem>[];

  @override
  bool get isLoading => false;

  @override
  bool get isLoadingPreferences => false;

  @override
  bool get hasLoaded => true;

  @override
  String? get errorMessage => null;

  @override
  bool get supportsPushDelivery => false;

  @override
  void clearError() {}

  @override
  Future<void> refresh() async {}

  @override
  Future<bool> markAsRead(int notificationId) async => false;

  @override
  Future<void> markAllVisibleAsRead(NotificationCategory category) async {}

  @override
  Future<void> loadPreferences() async {}

  @override
  Future<bool> updatePreference({
    required NotificationPreferenceChannel channel,
    required String eventType,
    required bool enabled,
  }) async => false;
}

/// Isolated demonstration repository for preview and widget tests.
class MockNotificationRepository extends NotificationRepository {
  MockNotificationRepository({
    DateTime Function()? clock,
    List<AppNotificationItem>? initialNotifications,
  }) : _clock = clock ?? DateTime.now,
       _notifications = List<AppNotificationItem>.of(
         initialNotifications ?? _defaultNotifications(),
       );

  final DateTime Function() _clock;
  final List<AppNotificationItem> _notifications;
  final List<NotificationPreferenceItem> _preferences =
      <NotificationPreferenceItem>[
        const NotificationPreferenceItem(
          id: 1,
          channel: NotificationPreferenceChannel.inApp,
          eventType: 'NEW_SUGGESTION',
          enabled: true,
        ),
        const NotificationPreferenceItem(
          id: 2,
          channel: NotificationPreferenceChannel.inApp,
          eventType: 'EXECUTION_STATUS',
          enabled: true,
        ),
        const NotificationPreferenceItem(
          id: 3,
          channel: NotificationPreferenceChannel.email,
          eventType: 'BROKER_SESSION',
          enabled: true,
        ),
      ];

  static List<AppNotificationItem> _defaultNotifications() =>
      <AppNotificationItem>[
        AppNotificationItem(
          id: 1,
          notificationType: 'NEW_SUGGESTION',
          title: 'New Bull Call Spread Published',
          body: 'Research desk published REC-DEMO-102 (NIFTY Bull Call Spread Strategy). Review strategy details before deciding.',
          payload: const <String, dynamic>{'recommendation_id': 102},
          createdAt: DateTime(2026, 11, 30, 10, 16),
          isDemo: true,
        ),
        AppNotificationItem(
          id: 2,
          notificationType: 'EXECUTION_STATUS',
          title: 'Order Fill Update',
          body: 'Execution update recorded for your connected broker account. Review fill details in My Trades.',
          payload: const <String, dynamic>{'execution_id': 'EXE-DEMO-1'},
          createdAt: DateTime(2026, 11, 29, 14, 10),
          isDemo: true,
        ),
        AppNotificationItem(
          id: 3,
          notificationType: 'BROKER_SESSION',
          title: 'Broker Account Status',
          body: 'Ensure your Zerodha Kite Connect session is active before confirming an accepted recommendation.',
          payload: const <String, dynamic>{},
          readAt: DateTime(2026, 11, 28, 12, 0),
          createdAt: DateTime(2026, 11, 28, 9, 0),
          isDemo: true,
        ),
      ];

  @override
  List<AppNotificationItem> get notifications =>
      List<AppNotificationItem>.unmodifiable(_notifications);

  @override
  List<NotificationPreferenceItem> get preferences =>
      List<NotificationPreferenceItem>.unmodifiable(_preferences);

  @override
  bool get isLoading => false;

  @override
  bool get isLoadingPreferences => false;

  @override
  bool get hasLoaded => true;

  @override
  String? get errorMessage => null;

  @override
  bool get supportsPushDelivery => false;

  @override
  void clearError() {}

  @override
  Future<void> refresh() async {
    notifyListeners();
  }

  @override
  Future<bool> markAsRead(int notificationId) async {
    final index = _notifications.indexWhere((n) => n.id == notificationId);
    if (index < 0) return false;
    if (_notifications[index].isUnread) {
      _notifications[index] = _notifications[index].copyWith(readAt: _clock());
      notifyListeners();
    }
    return true;
  }

  @override
  Future<void> markAllVisibleAsRead(NotificationCategory category) async {
    final now = _clock();
    var changed = false;
    for (var i = 0; i < _notifications.length; i++) {
      final item = _notifications[i];
      if ((category == NotificationCategory.all || item.category == category) &&
          item.isUnread) {
        _notifications[i] = item.copyWith(readAt: now);
        changed = true;
      }
    }
    if (changed) notifyListeners();
  }

  @override
  Future<void> loadPreferences() async {
    notifyListeners();
  }

  @override
  Future<bool> updatePreference({
    required NotificationPreferenceChannel channel,
    required String eventType,
    required bool enabled,
  }) async {
    final index = _preferences.indexWhere(
      (item) =>
          item.channel == channel &&
          item.eventType.toUpperCase() == eventType.toUpperCase(),
    );
    final updated = NotificationPreferenceItem(
      id: index >= 0 ? _preferences[index].id : _preferences.length + 1,
      channel: channel,
      eventType: eventType,
      enabled: enabled,
      updatedAt: _clock(),
    );
    if (index >= 0) {
      _preferences[index] = updated;
    } else {
      _preferences.add(updated);
    }
    notifyListeners();
    return true;
  }
}
