import 'dart:async';

import 'package:flutter/services.dart';
import 'package:url_launcher/url_launcher.dart';

typedef ExternalUrlLauncher = Future<bool> Function(Uri uri);

Future<bool> _defaultExternalUrlLauncher(Uri uri) =>
    launchUrl(uri, mode: LaunchMode.externalApplication);

/// Parsed outcome of a broker OAuth callback redirect or manual token paste.
class BrokerCallbackParseResult {
  const BrokerCallbackParseResult._({
    required this.isSuccess,
    this.isCancelled = false,
    this.requestToken,
    this.state,
    this.brokerCode,
    this.brokerClientId,
    this.errorMessage,
  });

  factory BrokerCallbackParseResult.success({
    required String requestToken,
    required String state,
    String? brokerCode,
    String? brokerClientId,
  }) {
    return BrokerCallbackParseResult._(
      isSuccess: true,
      requestToken: requestToken,
      state: state,
      brokerCode: brokerCode,
      brokerClientId: brokerClientId,
    );
  }

  factory BrokerCallbackParseResult.cancelled([String? message]) {
    return BrokerCallbackParseResult._(
      isSuccess: false,
      isCancelled: true,
      errorMessage:
          message ?? 'Broker authorization was cancelled before completion.',
    );
  }

  factory BrokerCallbackParseResult.failure(String message) {
    return BrokerCallbackParseResult._(isSuccess: false, errorMessage: message);
  }

  final bool isSuccess;
  final bool isCancelled;
  final String? requestToken;
  final String? state;
  final String? brokerCode;
  final String? brokerClientId;
  final String? errorMessage;
}

/// Platform boundary for opening backend-generated broker authorization URLs
/// and capturing `wiseinvestor://broker-callback` deep-link callbacks.
abstract class BrokerAuthLauncher {
  Stream<Uri> get callbackUriStream;

  Future<bool> launchAuthUrl(String url);

  Future<Uri?> consumePendingCallbackUri();

  void dispose();

  /// Parses either a full callback URL, query string, or raw `request_token`.
  static BrokerCallbackParseResult parseCallbackInput(
    String rawInput, {
    required String expectedBrokerCode,
    required String expectedState,
  }) {
    final trimmed = rawInput.trim();
    if (trimmed.isEmpty) {
      return BrokerCallbackParseResult.failure(
        'Paste the redirect URL or request token from your broker login.',
      );
    }

    Map<String, String> params = const <String, String>{};
    if (trimmed.contains('://') ||
        trimmed.startsWith('?') ||
        trimmed.contains('=')) {
      final Uri? uri = trimmed.contains('://')
          ? Uri.tryParse(trimmed)
          : Uri.tryParse(
              trimmed.startsWith('?')
                  ? 'wiseinvestor://broker-callback$trimmed'
                  : 'wiseinvestor://broker-callback?$trimmed',
            );
      if (uri != null) {
        params = uri.queryParameters;
      }
    }

    if (params.isEmpty) {
      // Treat plain non-URL input as a manually copied request_token.
      if (trimmed.contains(' ')) {
        return BrokerCallbackParseResult.failure(
          'Enter a valid redirect URL or request token without spaces.',
        );
      }
      return BrokerCallbackParseResult.success(
        requestToken: trimmed,
        state: expectedState,
        brokerCode: expectedBrokerCode,
      );
    }

    final status = (params['status'] ?? '').trim().toLowerCase();
    final action = (params['action'] ?? '').trim().toLowerCase();
    final error = (params['error'] ?? '').trim();
    final errorDescription =
        (params['error_description'] ?? params['message'] ?? '').trim();

    if (status == 'cancelled' ||
        status == 'canceled' ||
        action == 'cancel' ||
        error.toLowerCase() == 'access_denied' ||
        error.toLowerCase() == 'cancelled' ||
        error.toLowerCase() == 'canceled') {
      return BrokerCallbackParseResult.cancelled(
        errorDescription.isNotEmpty
            ? errorDescription
            : 'Broker authorization was cancelled.',
      );
    }

    if (status == 'error' ||
        status == 'failed' ||
        status == 'failure' ||
        error.isNotEmpty) {
      return BrokerCallbackParseResult.failure(
        errorDescription.isNotEmpty
            ? errorDescription
            : (error.isNotEmpty
                  ? 'Broker authorization failed ($error).'
                  : 'Broker authorization failed.'),
      );
    }

    final state = (params['state'] ?? '').trim();
    if (state.isNotEmpty &&
        expectedState.isNotEmpty &&
        state != expectedState) {
      return BrokerCallbackParseResult.failure(
        'Authorization state mismatch. Please restart broker connection.',
      );
    }

    final brokerCode = (params['broker_code'] ?? '').trim();
    if (brokerCode.isNotEmpty &&
        expectedBrokerCode.trim().isNotEmpty &&
        brokerCode.toUpperCase() != expectedBrokerCode.trim().toUpperCase()) {
      return BrokerCallbackParseResult.failure(
        'Callback broker does not match selected provider.',
      );
    }

    final requestToken = (params['request_token'] ?? params['token'] ?? '')
        .trim();
    if (requestToken.isEmpty) {
      return BrokerCallbackParseResult.failure(
        'Callback did not include a request_token. Complete broker login and try again.',
      );
    }

    final clientId = (params['client_id'] ?? params['user_id'] ?? '').trim();

    return BrokerCallbackParseResult.success(
      requestToken: requestToken,
      state: state.isNotEmpty ? state : expectedState,
      brokerCode: brokerCode.isNotEmpty ? brokerCode : expectedBrokerCode,
      brokerClientId: clientId.isNotEmpty ? clientId : null,
    );
  }
}

class MethodChannelBrokerAuthLauncher implements BrokerAuthLauncher {
  MethodChannelBrokerAuthLauncher({
    MethodChannel? channel,
    ExternalUrlLauncher? fallbackLauncher,
  }) : _channel = channel ?? const MethodChannel(_channelName),
       _fallbackLauncher = fallbackLauncher ?? _defaultExternalUrlLauncher {
    _channel.setMethodCallHandler(_handlePlatformCall);
  }

  static const String _channelName = 'wiseinvestor/broker_auth';

  final MethodChannel _channel;
  final ExternalUrlLauncher _fallbackLauncher;
  final StreamController<Uri> _controller = StreamController<Uri>.broadcast();

  Future<bool> _launchFallback(Uri parsed) async {
    try {
      return await _fallbackLauncher(parsed);
    } on MissingPluginException {
      return false;
    } on PlatformException {
      return false;
    }
  }

  @override
  Stream<Uri> get callbackUriStream => _controller.stream;

  Future<dynamic> _handlePlatformCall(MethodCall call) async {
    if (call.method == 'onCallbackUri') {
      final raw = call.arguments?.toString();
      final parsed = raw == null ? null : Uri.tryParse(raw);
      if (parsed != null && !_controller.isClosed) {
        _controller.add(parsed);
      }
    }
    return null;
  }

  @override
  Future<bool> launchAuthUrl(String url) async {
    final parsed = Uri.tryParse(url);
    if (parsed == null ||
        (parsed.scheme != 'https' && parsed.scheme != 'http')) {
      return false;
    }
    try {
      final launched = await _channel.invokeMethod<bool>(
        'launchAuthUrl',
        <String, dynamic>{'url': url},
      );
      return launched ?? false;
    } on MissingPluginException {
      return await _launchFallback(parsed);
    } on PlatformException {
      return false;
    }
  }

  @override
  Future<Uri?> consumePendingCallbackUri() async {
    try {
      final raw = await _channel.invokeMethod<String>(
        'consumePendingCallbackUri',
      );
      if (raw == null || raw.isEmpty) return null;
      return Uri.tryParse(raw);
    } on MissingPluginException {
      return null;
    } on PlatformException {
      return null;
    }
  }

  @override
  void dispose() {
    _channel.setMethodCallHandler(null);
    _controller.close();
  }
}
