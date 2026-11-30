import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../shared/authentication/authentication.dart';
import '../../navigation/admin_routes.dart';

class AdminLoginScreen extends StatelessWidget {
  const AdminLoginScreen({
    super.key,
    required this.authService,
    required this.environmentLabel,
    this.initialEmail = '',
  });

  final AuthService authService;
  final String environmentLabel;
  final String initialEmail;

  @override
  Widget build(BuildContext context) {
    return AuthScreenScaffold(
      appBarTitle: 'WiseInvestor Admin',
      eyebrow: 'Administrative access',
      headline: 'Sign in to Admin',
      description: 'Administrative sign-in is restricted to verified accounts with backend ADMIN permissions.',
      environmentLabel: environmentLabel,
      icon: Icons.admin_panel_settings_outlined,
      child: AuthLoginForm(
        initialEmail: initialEmail,
        submitSemanticsLabel: 'Sign in to Admin',
        onSubmit: (email, password) =>
            authService.login(email: email, password: password),
        onForgotPassword: () => Navigator.of(context)
            .pushNamed(AdminRoutes.passwordRecovery, arguments: initialEmail),
        onOtpLogin: () =>
            Navigator.of(context)
                .pushNamed(AdminRoutes.loginOtp, arguments: initialEmail),
      ),
    );
  }
}
