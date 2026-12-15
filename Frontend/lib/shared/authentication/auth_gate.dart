import 'package:material_ui/material_ui.dart';

import '../../core/authentication/auth_service.dart';
import '../../core/authentication/auth_session.dart';
import 'auth_unauthorized_screen.dart';
import 'restoring_session_screen.dart';

/// Rebuilds a route from the current [AuthService] session state.
///
/// Building the appropriate screen instead of pushing replacements avoids
/// redirect loops and keeps User/Admin routing independent.
class AuthGate extends StatelessWidget {
  const AuthGate({
    super.key,
    required this.authService,
    required this.builder,
    this.authorize,
    this.restoringBuilder,
    this.unauthenticatedBuilder,
    this.unauthorizedBuilder,
  });

  final AuthService authService;
  final WidgetBuilder builder;
  final bool Function(AuthSession session)? authorize;
  final WidgetBuilder? restoringBuilder;
  final WidgetBuilder? unauthenticatedBuilder;
  final WidgetBuilder? unauthorizedBuilder;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: authService,
      builder: (context, _) {
        final session = authService.session;

        if (session.status == AuthStatus.restoring) {
          return restoringBuilder?.call(context) ??
              RestoringSessionScreen(
                isRetrying: authService.isRestoringSession,
                errorMessage: authService.restoreErrorMessage,
                onRetry: authService.restoreSession,
                onSignOut: _defaultSignOut,
              );
        }

        if (session.status != AuthStatus.authenticated ||
            !authService.isAuthenticated) {
          return unauthenticatedBuilder?.call(context) ??
              const SizedBox.shrink();
        }

        if (authorize != null && !authorize!(session)) {
          return unauthorizedBuilder?.call(context) ??
              AuthUnauthorizedScreen(onSignOut: _defaultSignOut);
        }

        return builder(context);
      },
    );
  }

  Future<void> _defaultSignOut() => authService.clearSession();
}
