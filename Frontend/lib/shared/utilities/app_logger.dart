import 'package:flutter/foundation.dart';

abstract final class AppLogger {
  static void info(String message, {bool enabled = kDebugMode}) {
    if (!enabled) {
      return;
    }
    debugPrint('[WiseInvestor] $message');
  }
}
