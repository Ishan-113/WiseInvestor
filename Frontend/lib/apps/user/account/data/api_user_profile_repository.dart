import '../../../../core/authentication/auth_service.dart';
import '../../../../core/network/api_client.dart';
import '../../dashboard/widgets/dashboard_header.dart';
import '../../shared/api_parsing.dart';

/// Profile persistence boundary for the User App Account workspace.
abstract class UserProfileRepository {
  Future<UserDisplayProfile> fetchProfile();

  Future<UserDisplayProfile> updateProfile({
    required String firstName,
    required String lastName,
    required String mobile,
  });
}

/// Django-backed profile repository wired to `GET users/profile/` and
/// `PATCH users/profile/`.
class ApiUserProfileRepository implements UserProfileRepository {
  ApiUserProfileRepository({required this._apiClient, this.authService});

  final ApiClient _apiClient;
  final AuthService? authService;

  @override
  Future<UserDisplayProfile> fetchProfile() async {
    final raw = await _apiClient.get('users/profile/');
    final userMap = _profileUser(raw);
    _syncAuthSession(userMap);
    return _toProfile(userMap);
  }

  @override
  Future<UserDisplayProfile> updateProfile({
    required String firstName,
    required String lastName,
    required String mobile,
  }) async {
    final payload = <String, dynamic>{
      'first_name': firstName.trim(),
      'last_name': lastName.trim(),
      'mobile': mobile.trim(),
    };
    final raw = await _apiClient.patch('users/profile/', body: payload);
    final userMap = _profileUser(raw);
    _syncAuthSession(userMap);
    return _toProfile(userMap);
  }

  static Map<String, dynamic> _profileUser(dynamic raw) {
    final body = ApiParsing.asMap(raw);
    final account = body.containsKey('user')
        ? ApiParsing.asMap(body['user'])
        : body;
    if (account['id'] == null ||
        ApiParsing.nonEmptyString(account['email']).isEmpty) {
      throw const FormatException(
        'The server did not return a valid account profile.',
      );
    }
    return account;
  }

  void _syncAuthSession(Map<String, dynamic> userMap) {
    final auth = authService;
    if (auth == null || userMap.isEmpty || !auth.isAuthenticated) return;
    auth.updateSession(auth.session.copyWith(user: userMap));
  }

  static UserDisplayProfile _toProfile(Map<String, dynamic> userMap) {
    final firstName = ApiParsing.nonEmptyString(userMap['first_name']);
    final lastName = ApiParsing.nonEmptyString(userMap['last_name']);
    final email = ApiParsing.nonEmptyString(userMap['email']);
    final mobile = ApiParsing.nonEmptyString(userMap['mobile']);
    final roles = userMap['roles'] is List
        ? (userMap['roles'] as List)
              .map((r) => r.toString().trim())
              .where((r) => r.isNotEmpty)
              .toList(growable: false)
        : const <String>[];
    final displayName = [
      if (firstName.isNotEmpty) firstName,
      if (lastName.isNotEmpty) lastName,
    ].join(' ');

    return UserDisplayProfile(
      displayName: displayName.isEmpty ? null : displayName,
      email: email.isEmpty ? null : email,
      initials: UserDisplayProfile.computeInitials(
        displayName: displayName.isEmpty ? null : displayName,
        firstName: firstName.isEmpty ? null : firstName,
        lastName: lastName.isEmpty ? null : lastName,
        email: email.isEmpty ? null : email,
      ),
      firstName: firstName.isEmpty ? null : firstName,
      lastName: lastName.isEmpty ? null : lastName,
      mobile: mobile.isEmpty ? null : mobile,
      isVerified: userMap['is_verified'] is bool
          ? userMap['is_verified'] as bool
          : null,
      isActive: userMap['is_active'] is bool
          ? userMap['is_active'] as bool
          : null,
      roles: List<String>.unmodifiable(roles),
    );
  }
}
