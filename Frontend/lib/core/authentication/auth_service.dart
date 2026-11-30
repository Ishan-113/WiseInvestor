import 'package:flutter/foundation.dart';

import 'auth_session.dart';

class AuthService extends ChangeNotifier {
  AuthSession _session = const AuthSession.unauthenticated();

  AuthSession get session => _session;

  bool get isAuthenticated => _session.isAuthenticated;

  String? get accessToken => _session.accessToken;

  void updateSession(AuthSession nextSession) {
    _session = nextSession;
    notifyListeners();
  }

  void clearSession() {
    if (_session.status == AuthStatus.unauthenticated) {
      return;
    }
    _session = const AuthSession.unauthenticated();
    notifyListeners();
  }
}
