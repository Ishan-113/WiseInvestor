enum AuthStatus { unauthenticated, restoring, authenticated }

class AuthSession {
  const AuthSession({
    required this.status,
    this.accessToken,
    this.refreshToken,
    this.role,
    this.roles,
    this.user,
    this.needsOnboarding = false,
  });

  const AuthSession.unauthenticated()
    : status = AuthStatus.unauthenticated,
      accessToken = null,
      refreshToken = null,
      role = null,
      roles = null,
      user = null,
      needsOnboarding = false;

  /// Stored credentials are available but the profile has not been validated.
  const AuthSession.restoring({
    required this.accessToken,
    required this.refreshToken,
  }) : status = AuthStatus.restoring,
       role = null,
       roles = null,
       user = null,
       needsOnboarding = false;

  final AuthStatus status;
  final String? accessToken;
  final String? refreshToken;
  final String? role;
  final List<String>? roles;
  final Map<String, dynamic>? user;
  final bool needsOnboarding;

  bool get isAuthenticated =>
      status == AuthStatus.authenticated &&
      accessToken != null &&
      accessToken!.isNotEmpty;

  /// A signup tier belongs to one organization, not to the whole account.
  String? signupPlanTierFor(String? organizationSlug) {
    final raw = user?['organizations'];
    if (raw is! List) return null;
    final memberships = raw.whereType<Map<String, dynamic>>();
    for (final membership in memberships) {
      final matches = organizationSlug == null
          ? membership['is_default'] == true || memberships.length == 1
          : membership['organization_slug'] == organizationSlug;
      if (matches) {
        final tier = membership['signup_plan_tier'];
        return tier is String ? tier : null;
      }
    }
    return null;
  }

  AuthSession copyWith({
    AuthStatus? status,
    String? accessToken,
    String? refreshToken,
    String? role,
    List<String>? roles,
    Map<String, dynamic>? user,
    bool? needsOnboarding,
  }) {
    return AuthSession(
      status: status ?? this.status,
      accessToken: accessToken ?? this.accessToken,
      refreshToken: refreshToken ?? this.refreshToken,
      role: role ?? this.role,
      roles: roles ?? this.roles,
      user: user ?? this.user,
      needsOnboarding: needsOnboarding ?? this.needsOnboarding,
    );
  }
}
