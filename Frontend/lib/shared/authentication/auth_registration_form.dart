import 'package:material_ui/material_ui.dart';

import '../components/components.dart';
import '../themes/app_spacing.dart';
import 'auth_error_message.dart';
import 'auth_validators.dart';

/// Shared registration form matching the backend `RegisterSerializer` fields.
class AuthRegistrationForm extends StatefulWidget {
  const AuthRegistrationForm({
    super.key,
    required this.onSubmit,
    this.onSignIn,
    this.headerContent,
    this.policyContent,
  });

  final Future<void> Function({
    required String firstName,
    String lastName,
    required String email,
    required String password,
    String? mobile,
  })
  onSubmit;
  final VoidCallback? onSignIn;
  final Widget? headerContent;
  final Widget? policyContent;

  @override
  State<AuthRegistrationForm> createState() => _AuthRegistrationFormState();
}

class _AuthRegistrationFormState extends State<AuthRegistrationForm> {
  final GlobalKey<FormState> _formKey = GlobalKey<FormState>();
  final TextEditingController _firstName = TextEditingController();
  final TextEditingController _lastName = TextEditingController();
  final TextEditingController _email = TextEditingController();
  final TextEditingController _mobile = TextEditingController();
  final TextEditingController _password = TextEditingController();
  final TextEditingController _confirmPassword = TextEditingController();
  final List<FocusNode> _focusNodes = List<FocusNode>.generate(
    6,
    (_) => FocusNode(),
  );

  bool _isSubmitting = false;
  String? _error;

  @override
  void dispose() {
    for (final controller in <TextEditingController>[
      _firstName,
      _lastName,
      _email,
      _mobile,
      _password,
      _confirmPassword,
    ]) {
      controller.dispose();
    }
    for (final node in _focusNodes) {
      node.dispose();
    }
    super.dispose();
  }

  void _nextFocus(int index) {
    if (index + 1 < _focusNodes.length) _focusNodes[index + 1].requestFocus();
  }

  @override
  Widget build(BuildContext context) {
    return Form(
      key: _formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          if (_error != null)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.s16),
              child: AppFeedbackBanner(
                message: _error!,
                variant: AppFeedbackVariant.error,
                onDismiss: () => setState(() => _error = null),
              ),
            ),
          if (widget.headerContent != null) ...<Widget>[
            widget.headerContent!,
            const SizedBox(height: AppSpacing.s16),
          ],
          AppTextField(
            controller: _firstName,
            focusNode: _focusNodes[0],
            label: 'First name',
            hintText: 'Your first name',
            isRequired: true,
            textInputAction: TextInputAction.next,
            validator: AuthValidators.firstName,
            semanticsLabel: 'First name',
            onSubmitted: (_) => _nextFocus(0),
          ),
          const SizedBox(height: AppSpacing.s12),
          AppTextField(
            controller: _lastName,
            focusNode: _focusNodes[1],
            label: 'Last name',
            hintText: 'Optional',
            isOptional: true,
            textInputAction: TextInputAction.next,
            validator: AuthValidators.lastName,
            semanticsLabel: 'Last name, optional',
            onSubmitted: (_) => _nextFocus(1),
          ),
          const SizedBox(height: AppSpacing.s12),
          AppTextField(
            controller: _email,
            focusNode: _focusNodes[2],
            label: 'Email Address',
            hintText: 'you@example.com',
            isRequired: true,
            keyboardType: TextInputType.emailAddress,
            textInputAction: TextInputAction.next,
            validator: AuthValidators.email,
            semanticsLabel: 'Email Address',
            onSubmitted: (_) => _nextFocus(2),
          ),
          const SizedBox(height: AppSpacing.s12),
          AppTextField(
            controller: _mobile,
            focusNode: _focusNodes[3],
            label: 'Mobile number',
            hintText: 'Optional, e.g. +919876543210',
            isOptional: true,
            keyboardType: TextInputType.phone,
            textInputAction: TextInputAction.next,
            validator: AuthValidators.mobile,
            semanticsLabel: 'Mobile number, optional',
            onSubmitted: (_) => _nextFocus(3),
          ),
          const SizedBox(height: AppSpacing.s12),
          AppPasswordTextField(
            controller: _password,
            focusNode: _focusNodes[4],
            isRequired: true,
            helperText: 'At least 8 characters. Additional strength rules apply on the server.',
            textInputAction: TextInputAction.next,
            validator: (value) =>
                AuthValidators.password(value, label: 'Password'),
            semanticsLabel: 'Password',
            onSubmitted: (_) => _nextFocus(4),
          ),
          const SizedBox(height: AppSpacing.s12),
          AppPasswordTextField(
            controller: _confirmPassword,
            focusNode: _focusNodes[5],
            label: 'Confirm password',
            hintText: 'Re-enter password',
            isRequired: true,
            textInputAction: TextInputAction.done,
            validator: (value) =>
                AuthValidators.confirmPassword(value, _password.text),
            semanticsLabel: 'Confirm password',
            onSubmitted: (_) => _submit(),
          ),
          const SizedBox(height: AppSpacing.s24),
          if (widget.policyContent != null) widget.policyContent!,
          AppButton(
            text: 'Create account',
            semanticsLabel: 'Submit registration',
            isFullWidth: true,
            size: AppButtonSize.large,
            isLoading: _isSubmitting,
            onPressed: _submit,
          ),
          if (widget.onSignIn != null)
            Padding(
              padding: const EdgeInsets.only(top: AppSpacing.s12),
              child: AppButton(
                text: 'Already have an account? Sign in',
                semanticsLabel: 'Sign in instead',
                variant: AppButtonVariant.text,
                size: AppButtonSize.small,
                onPressed: widget.onSignIn,
              ),
            ),
        ],
      ),
    );
  }

  Future<void> _submit() async {
    if (_isSubmitting) return;
    FocusManager.instance.primaryFocus?.unfocus();
    if (!_formKey.currentState!.validate()) return;

    setState(() {
      _isSubmitting = true;
      _error = null;
    });

    try {
      await widget.onSubmit(
        firstName: _firstName.text.trim(),
        lastName: _lastName.text.trim(),
        email: _email.text.trim(),
        password: _password.text,
        mobile: _mobile.text.trim().isEmpty ? null : _mobile.text.trim(),
      );
    } catch (error) {
      if (mounted) setState(() => _error = AuthErrorMessage.from(error));
    } finally {
      if (mounted) setState(() => _isSubmitting = false);
    }
  }
}
