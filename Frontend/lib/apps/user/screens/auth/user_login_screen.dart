import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../shared/authentication/authentication.dart';
import '../../navigation/user_routes.dart';

class UserLoginScreen extends StatelessWidget {
  const UserLoginScreen({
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
      appBarTitle: 'WiseInvestor',
      eyebrow: 'User secure access',
      headline: 'Sign in to your account',
      description: 'Access your portfolio, research and recommendations with your WiseInvestor account.',
      environmentLabel: environmentLabel,
      icon: Icons.trending_up_outlined,
      footer: Align(
        alignment: Alignment.center,
        child: TextButton.icon(
          onPressed: () =>
              Navigator.of(context).pushNamed(UserRoutes.informationHub),
          icon: const Icon(Icons.info_outline_rounded),
          label: const Text('Browse public information'),
        ),
      ),
      child: AuthLoginForm(
        initialEmail: initialEmail,
        onSubmit: (email, password) =>
            authService.login(email: email, password: password),
        onForgotPassword: () => Navigator.of(context)
            .pushNamed(UserRoutes.passwordRecovery, arguments: initialEmail),
        onOtpLogin: () =>
            Navigator.of(context)
                .pushNamed(UserRoutes.loginOtp, arguments: initialEmail),
        onRegister: () => Navigator.of(context).pushNamed(UserRoutes.register),
      ),
    );
  }
}
