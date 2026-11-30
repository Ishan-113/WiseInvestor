import '../../core/authentication/auth_session.dart';

/// Client-side mirror of the backend `IsAdminRole` permission contract.
///
/// The backend role name is `ADMIN` and admin APIs also require an active,
/// verified user. These checks prevent showing admin UI to a session that the
/// backend would reject; they do not grant any privileges by themselves.
class AdminAuthorization {
  const AdminAuthorization._();

  static const String adminRole = 'ADMIN';

  static bool isAllowed(AuthSession session) {
    if (!session.isAuthenticated) return false;
    if (!(session.roles ?? const <String>[]).contains(adminRole)) return false;

    final user = session.user;
    if (user == null) return false;
    return user['is_verified'] == true && user['is_active'] != false;
  }
}
