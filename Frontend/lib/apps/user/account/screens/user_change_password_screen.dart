import 'package:material_ui/material_ui.dart';

import '../../../../core/authentication/auth_service.dart';
import '../../../../core/network/api_exception.dart';
import '../../../../shared/authentication/auth_error_message.dart';
import '../../../../shared/authentication/auth_screen_scaffold.dart';
import '../../../../shared/authentication/auth_validators.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';

/// Authenticated Change Password screen wired to [AuthService.changePassword].
///
/// Displays an honest unavailable/deferred state whenever no backend auth
/// service is configured or the backend endpoint cannot be reached.
class UserChangePasswordScreen extends StatefulWidget {
  const UserChangePasswordScreen({
    super.key,
    required this.authService,
    required this.environmentLabel,
  });

  final AuthService? authService;
  final String environmentLabel;

  @override
  State<UserChangePasswordScreen> createState() =>
      _UserChangePasswordScreenState();
}

class _UserChangePasswordScreenState extends State<UserChangePasswordScreen> {
  final GlobalKey<FormState> _formKey = GlobalKey<FormState>();
  final TextEditingController _currentPassword = TextEditingController();
  final TextEditingController _newPassword = TextEditingController();
  final TextEditingController _confirmPassword = TextEditingController();
  final FocusNode _currentFocus = FocusNode();
  final FocusNode _newFocus = FocusNode();
  final FocusNode _confirmFocus = FocusNode();

  bool _isSubmitting = false;
  String? _errorMessage;

  @override
  void dispose() {
    _currentPassword.dispose();
    _newPassword.dispose();
    _confirmPassword.dispose();
    _currentFocus.dispose();
    _newFocus.dispose();
    _confirmFocus.dispose();
    super.dispose();
  }

  bool get _canSubmitToBackend {
    final auth = widget.authService;
    return auth != null && auth.isAuthenticated && auth.hasAuthApi;
  }

  String _mapChangePasswordError(Object error) {
    if (error is StateError) {
      return 'Password change is unavailable because the authentication backend is not connected in this session. Your password was not changed.';
    }
    if (error is ApiException) {
      final code = error.code.toUpperCase();
      final status = error.statusCode;
      if (code == 'NETWORK_ERROR' ||
          code == 'TIMEOUT_ERROR' ||
          code == 'REQUEST_FAILED' ||
          status == 404 ||
          status == 501 ||
          (status != null && status >= 500)) {
        return 'Password change could not be completed because the authentication backend is currently unavailable. Your password was not changed.';
      }
      return AuthErrorMessage.from(error);
    }
    return 'Password change could not be completed right now. Your password was not changed.';
  }

  Future<void> _submit() async {
    if (_isSubmitting || !_canSubmitToBackend) return;
    FocusManager.instance.primaryFocus?.unfocus();
    if (!(_formKey.currentState?.validate() ?? false)) return;

    setState(() {
      _isSubmitting = true;
      _errorMessage = null;
    });

    try {
      await widget.authService!.changePassword(
        currentPassword: _currentPassword.text,
        newPassword: _newPassword.text,
      );
      if (!mounted) return;
      Navigator.of(context).maybePop();
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _errorMessage = _mapChangePasswordError(error);
      });
    } finally {
      if (mounted) {
        setState(() => _isSubmitting = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return AuthScreenScaffold(
      appBarTitle: 'WiseInvestor',
      eyebrow: 'Account security',
      headline: 'Change password',
      description: 'Update your WiseInvestor password. When confirmed by the backend, you will sign in again with your new password.',
      environmentLabel: widget.environmentLabel,
      icon: Icons.lock_outline_rounded,
      showBackButton: true,
      child: _canSubmitToBackend
          ? _buildForm(context)
          : _buildUnavailableState(context),
    );
  }

  Widget _buildUnavailableState(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        const AppFeedbackBanner(
          title: 'Backend Authentication Unavailable',
          message: 'Changing your password requires an active authenticated connection to the WiseInvestor backend. No backend auth service is connected in this session, so password changes are deferred.',
          variant: AppFeedbackVariant.warning,
        ),
        const SizedBox(height: AppSpacing.s24),
        AppButton(
          text: 'Return to Account',
          variant: AppButtonVariant.outlined,
          isFullWidth: true,
          onPressed: () => Navigator.of(context).maybePop(),
        ),
      ],
    );
  }

  Widget _buildForm(BuildContext context) {
    return Form(
      key: _formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (_errorMessage != null)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.s16),
              child: AppFeedbackBanner(
                title: 'Unable to Change Password',
                message: _errorMessage!,
                variant: AppFeedbackVariant.error,
                onDismiss: () => setState(() => _errorMessage = null),
              ),
            ),
          const AppFeedbackBanner(
            message: 'For security, changing your password signs out your current session so you can authenticate with your new credentials.',
            variant: AppFeedbackVariant.info,
          ),
          const SizedBox(height: AppSpacing.s16),
          AppPasswordTextField(
            controller: _currentPassword,
            focusNode: _currentFocus,
            label: 'Current password',
            hintText: 'Enter current password',
            isRequired: true,
            enabled: !_isSubmitting,
            textInputAction: TextInputAction.next,
            validator: (value) =>
                AuthValidators.loginPassword(value, label: 'Current password'),
            semanticsLabel: 'Current password',
            onSubmitted: (_) => _newFocus.requestFocus(),
          ),
          const SizedBox(height: AppSpacing.s12),
          AppPasswordTextField(
            controller: _newPassword,
            focusNode: _newFocus,
            label: 'New password',
            hintText: 'Enter new password',
            helperText: 'At least 8 characters. Additional strength rules apply on the server.',
            isRequired: true,
            enabled: !_isSubmitting,
            textInputAction: TextInputAction.next,
            validator: (value) =>
                AuthValidators.password(value, label: 'New password'),
            semanticsLabel: 'New password',
            onSubmitted: (_) => _confirmFocus.requestFocus(),
          ),
          const SizedBox(height: AppSpacing.s12),
          AppPasswordTextField(
            controller: _confirmPassword,
            focusNode: _confirmFocus,
            label: 'Confirm new password',
            hintText: 'Re-enter new password',
            isRequired: true,
            enabled: !_isSubmitting,
            textInputAction: TextInputAction.done,
            validator: (value) =>
                AuthValidators.confirmPassword(value, _newPassword.text),
            semanticsLabel: 'Confirm new password',
            onSubmitted: (_) => _submit(),
          ),
          const SizedBox(height: AppSpacing.s24),
          AppButton(
            text: 'Update Password',
            semanticsLabel: 'Submit password change',
            isFullWidth: true,
            size: AppButtonSize.large,
            isLoading: _isSubmitting,
            enabled: !_isSubmitting,
            onPressed: _submit,
          ),
        ],
      ),
    );
  }
}
