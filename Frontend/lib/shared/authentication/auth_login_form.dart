import 'package:material_ui/material_ui.dart';

import '../components/components.dart';
import '../themes/app_spacing.dart';
import 'auth_error_message.dart';
import 'auth_validators.dart';

/// Shared email/password presentation form used by both applications.
///
/// It owns only form state and feedback. Authentication is delegated to the
/// injected callback, which app screens connect to [AuthService].
class AuthLoginForm extends StatefulWidget {
  const AuthLoginForm({
    super.key,
    required this.onSubmit,
    this.onForgotPassword,
    this.onRegister,
    this.onOtpLogin,
    this.headerContent,
    this.initialEmail = '',
    this.submitLabel = 'Sign in',
    this.submittingLabel,
    this.submitSemanticsLabel = 'Sign in',
  });

  final Future<void> Function(String email, String password) onSubmit;
  final VoidCallback? onForgotPassword;
  final VoidCallback? onRegister;
  final VoidCallback? onOtpLogin;
  final Widget? headerContent;
  final String initialEmail;
  final String submitLabel;
  final String? submittingLabel;
  final String submitSemanticsLabel;

  @override
  State<AuthLoginForm> createState() => _AuthLoginFormState();
}

class _AuthLoginFormState extends State<AuthLoginForm> {
  final GlobalKey<FormState> _formKey = GlobalKey<FormState>();
  final TextEditingController _emailController = TextEditingController();
  final TextEditingController _passwordController = TextEditingController();
  final FocusNode _emailFocus = FocusNode();
  final FocusNode _passwordFocus = FocusNode();

  bool _isSubmitting = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _emailController.text = widget.initialEmail;
  }

  @override
  void dispose() {
    _emailController.dispose();
    _passwordController.dispose();
    _emailFocus.dispose();
    _passwordFocus.dispose();
    super.dispose();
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
            controller: _emailController,
            focusNode: _emailFocus,
            label: 'Email Address',
            hintText: 'you@example.com',
            isRequired: true,
            keyboardType: TextInputType.emailAddress,
            textInputAction: TextInputAction.next,
            validator: AuthValidators.email,
            semanticsLabel: 'Email Address',
            onSubmitted: (_) => _passwordFocus.requestFocus(),
          ),
          const SizedBox(height: AppSpacing.s16),
          AppPasswordTextField(
            controller: _passwordController,
            focusNode: _passwordFocus,
            isRequired: true,
            textInputAction: TextInputAction.done,
            validator: (value) =>
                AuthValidators.loginPassword(value, label: 'Password'),
            semanticsLabel: 'Password',
            onSubmitted: (_) => _submit(),
          ),
          const SizedBox(height: AppSpacing.s24),
          AppButton(
            text: _isSubmitting
                ? widget.submittingLabel ?? widget.submitLabel
                : widget.submitLabel,
            semanticsLabel: widget.submitSemanticsLabel,
            isFullWidth: true,
            size: AppButtonSize.large,
            isLoading: _isSubmitting,
            onPressed: _submit,
          ),
          if (widget.onForgotPassword != null ||
              widget.onRegister != null ||
              widget.onOtpLogin != null)
            Padding(
              padding: const EdgeInsets.only(top: AppSpacing.s12),
              child: Wrap(
                alignment: WrapAlignment.spaceBetween,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: <Widget>[
                  if (widget.onForgotPassword != null)
                    AppButton(
                      text: 'Forgot password?',
                      semanticsLabel: 'Forgot password',
                      variant: AppButtonVariant.text,
                      size: AppButtonSize.small,
                      onPressed: widget.onForgotPassword,
                    ),
                  if (widget.onOtpLogin != null)
                    AppButton(
                      text: 'Sign in with OTP',
                      semanticsLabel: 'Sign in with a one-time code',
                      variant: AppButtonVariant.text,
                      size: AppButtonSize.small,
                      onPressed: widget.onOtpLogin,
                    ),
                  if (widget.onRegister != null)
                    AppButton(
                      text: 'Create an account',
                      semanticsLabel: 'Create an account',
                      variant: AppButtonVariant.text,
                      size: AppButtonSize.small,
                      onPressed: widget.onRegister,
                    ),
                ],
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
        _emailController.text.trim(),
        _passwordController.text,
      );
    } catch (error) {
      if (mounted) setState(() => _error = AuthErrorMessage.from(error));
    } finally {
      if (mounted) setState(() => _isSubmitting = false);
    }
  }
}
