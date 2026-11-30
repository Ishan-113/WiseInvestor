enum AuthStatus {
  unauthenticated,
  authenticated,
}

class AuthSession {
  const AuthSession({
    required this.status,
    this.accessToken,
    this.refreshToken,
    this.role,
  });

  const AuthSession.unauthenticated()
      : status = AuthStatus.unauthenticated,
        accessToken = null,
        refreshToken = null,
        role = null;

  final AuthStatus status;
  final String? accessToken;
  final String? refreshToken;
  final String? role;

  bool get isAuthenticated =>
      status == AuthStatus.authenticated &&
      accessToken != null &&
      accessToken!.isNotEmpty;
}
