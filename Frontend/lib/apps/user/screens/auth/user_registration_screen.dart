import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../shared/authentication/authentication.dart';
import '../../navigation/user_routes.dart';

class UserRegistrationScreen extends StatelessWidget {
  const UserRegistrationScreen({
    super.key,
    required this.authService,
    required this.environmentLabel,
  });

  final AuthService authService;
  final String environmentLabel;

  @override
  Widget build(BuildContext context) {
    return AuthScreenScaffold(
      appBarTitle: 'WiseInvestor',
      eyebrow: 'Create your account',
      headline: 'Register for WiseInvestor',
      description: 'Create an account with your email, then verify the six-digit code we send you.',
      environmentLabel: environmentLabel,
      icon: Icons.person_add_outlined,
      showBackButton: true,
      child: AuthRegistrationForm(
        onSubmit:
            ({
              required firstName,
              String lastName = '',
              required email,
              required password,
              String? mobile,
            }) async {
              await authService.register(
                firstName: firstName,
                lastName: lastName,
                email: email,
                password: password,
                mobile: mobile,
              );
              if (context.mounted) {
                await Navigator.of(context)
                    .pushNamed(UserRoutes.registerOtp, arguments: email);
              }
            },
        onSignIn: () => Navigator.of(context).maybePop(),
      ),
    );
  }
}
