import 'package:material_ui/material_ui.dart';

import 'privacy_value.dart';

import '../../../../shared/authentication/auth_validators.dart';
import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../dashboard/widgets/dashboard_header.dart';
import '../../shared/api_parsing.dart';
import '../data/api_user_profile_repository.dart';

/// WiseInvestor Investor Profile display and editor.
///
/// When [profileRepository] is provided, fetches and persists profile updates
/// via Django (`GET`/`PATCH users/profile/`). When null (preview / local tests),
/// keeps edits strictly in local draft state with explicit labeling.
class ProfileSection extends StatefulWidget {
  const ProfileSection({
    super.key,
    required this.profile,
    this.profileRepository,
    this.hasLocalDraft = false,
    this.onDraftSaved,
    this.onDraftReset,
    this.onSaveLocalDraft,
  });

  final UserDisplayProfile profile;
  final UserProfileRepository? profileRepository;
  final bool hasLocalDraft;
  final ValueChanged<UserDisplayProfile>? onDraftSaved;
  final VoidCallback? onDraftReset;
  final Future<void> Function(UserDisplayProfile updated)? onSaveLocalDraft;

  @override
  State<ProfileSection> createState() => _ProfileSectionState();
}

class _ProfileSectionState extends State<ProfileSection> {
  final GlobalKey<FormState> _formKey = GlobalKey<FormState>();
  late final TextEditingController _displayNameController;
  late final TextEditingController _firstNameController;
  late final TextEditingController _lastNameController;
  late final TextEditingController _emailController;
  late final TextEditingController _mobileController;
  final FocusNode _displayNameFocus = FocusNode();
  final FocusNode _firstNameFocus = FocusNode();
  final FocusNode _lastNameFocus = FocusNode();
  final FocusNode _mobileFocus = FocusNode();

  UserDisplayProfile? _internalDraft;
  UserDisplayProfile? _backendProfile;
  bool _isEditing = false;
  bool _isSaving = false;
  String? _successMessage;
  String? _errorMessage;

  bool get _hasBackendProfile => widget.profileRepository != null;

  UserDisplayProfile get _effectiveProfile =>
      _backendProfile ?? _internalDraft ?? widget.profile;

  bool get _hasLocalDraft =>
      !_hasBackendProfile && (widget.hasLocalDraft || _internalDraft != null);

  @override
  void initState() {
    super.initState();
    _displayNameController = TextEditingController();
    _firstNameController = TextEditingController();
    _lastNameController = TextEditingController();
    _emailController = TextEditingController();
    _mobileController = TextEditingController();
    _syncControllers(_effectiveProfile);
    _loadBackendProfileIfNeeded();
  }

  Future<void> _loadBackendProfileIfNeeded() async {
    final repo = widget.profileRepository;
    if (repo == null) return;
    try {
      final fetched = await repo.fetchProfile();
      if (!mounted) return;
      setState(() {
        _backendProfile = fetched;
        if (!_isEditing) {
          _syncControllers(fetched);
        }
      });
    } catch (_) {
      // Keep session profile cleanly without crashing on offline startup.
    }
  }

  @override
  void didUpdateWidget(covariant ProfileSection oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.profileRepository != oldWidget.profileRepository) {
      _backendProfile = null;
      _loadBackendProfileIfNeeded();
    }
    if (widget.profile != oldWidget.profile) {
      if (widget.onDraftSaved == null) {
        _internalDraft = null;
      }
      if (!_isEditing) {
        _syncControllers(_effectiveProfile);
      } else {
        _emailController.text = _effectiveProfile.email ?? 'Not available';
      }
    }
  }

  @override
  void dispose() {
    _displayNameController.dispose();
    _firstNameController.dispose();
    _lastNameController.dispose();
    _emailController.dispose();
    _mobileController.dispose();
    _displayNameFocus.dispose();
    _firstNameFocus.dispose();
    _lastNameFocus.dispose();
    _mobileFocus.dispose();
    super.dispose();
  }

  (String, String) _splitName(UserDisplayProfile source) {
    final first = source.firstName?.trim() ?? '';
    final last = source.lastName?.trim() ?? '';
    if (first.isNotEmpty || last.isNotEmpty) {
      return (first, last);
    }
    final display = source.displayName?.trim() ?? '';
    if (display.isEmpty) return ('', '');
    final parts = display.split(RegExp(r'\s+'));
    if (parts.length == 1) return (parts.first, '');
    return (parts.first, parts.sublist(1).join(' '));
  }

  void _syncControllers(UserDisplayProfile source) {
    final (first, last) = _splitName(source);
    _displayNameController.text = source.displayName ?? '';
    _firstNameController.text = first;
    _lastNameController.text = last;
    _emailController.text = source.email ?? 'Not available';
    _mobileController.text = source.mobile ?? '';
  }

  void _startEditing() {
    _syncControllers(_effectiveProfile);
    setState(() {
      _isEditing = true;
      _errorMessage = null;
      _successMessage = null;
    });
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      if (_hasBackendProfile) {
        _firstNameFocus.requestFocus();
      } else {
        _displayNameFocus.requestFocus();
      }
    });
  }

  void _cancelEditing() {
    FocusManager.instance.primaryFocus?.unfocus();
    _syncControllers(_effectiveProfile);
    setState(() {
      _isEditing = false;
      _errorMessage = null;
    });
  }

  Future<void> _saveProfile() async {
    if (_isSaving) return;
    FocusManager.instance.primaryFocus?.unfocus();
    if (!(_formKey.currentState?.validate() ?? false)) {
      setState(() {
        _errorMessage = _hasBackendProfile
            ? 'Please fix the highlighted fields before saving your profile.'
            : 'Please fix the highlighted fields before saving your local draft.';
      });
      return;
    }

    if (_hasBackendProfile) {
      await _saveToBackend();
      return;
    }
    await _saveLocalDraft();
  }

  Future<void> _saveToBackend() async {
    final repo = widget.profileRepository!;
    final firstName = _firstNameController.text.trim();
    final lastName = _lastNameController.text.trim();
    final mobile = _mobileController.text.trim();

    setState(() {
      _isSaving = true;
      _errorMessage = null;
      _successMessage = null;
    });

    try {
      final updated = await repo.updateProfile(
        firstName: firstName,
        lastName: lastName,
        mobile: mobile,
      );
      if (!mounted) return;
      setState(() {
        _backendProfile = updated;
        _isSaving = false;
        _isEditing = false;
        _successMessage = 'Your profile has been updated.';
      });
      _syncControllers(updated);
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _isSaving = false;
        _errorMessage = ApiParsing.friendlyError(
          error,
          fallback: 'Could not save profile changes. Please try again.',
        );
      });
    }
  }

  Future<void> _saveLocalDraft() async {
    final cleanName = _displayNameController.text.trim();
    final cleanMobile = _mobileController.text.trim();
    final updated = _effectiveProfile.copyWith(
      displayName: cleanName,
      mobile: cleanMobile.isEmpty ? null : cleanMobile,
      clearMobile: cleanMobile.isEmpty,
    );

    setState(() {
      _isSaving = true;
      _errorMessage = null;
      _successMessage = null;
    });

    try {
      if (widget.onSaveLocalDraft != null) {
        await widget.onSaveLocalDraft!(updated);
      }
      if (!mounted) return;
      setState(() {
        if (widget.onDraftSaved != null) {
          widget.onDraftSaved!(updated);
        } else {
          _internalDraft = updated;
        }
        _isSaving = false;
        _isEditing = false;
        _successMessage = 'Display profile updated in local draft only. Changes have not been saved to your account.';
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _isSaving = false;
        _errorMessage = error is StateError
            ? error.message
            : 'Could not update the local profile draft. Please try again.';
      });
    }
  }

  void _resetLocalDraft() {
    setState(() {
      _internalDraft = null;
      _errorMessage = null;
      _successMessage = 'Reverted to your current session profile.';
    });
    widget.onDraftReset?.call();
    _syncControllers(widget.profile);
  }

  String? _validateDisplayName(String? value) {
    final text = value?.trim() ?? '';
    if (text.isEmpty) {
      return 'Display name is required.';
    }
    if (text.length > AuthValidators.nameMaxLength) {
      return 'Display name must be no more than ${AuthValidators.nameMaxLength} characters.';
    }
    return null;
  }

  String? _validateFirstName(String? value) {
    final text = value?.trim() ?? '';
    if (text.isEmpty) {
      return 'First name is required.';
    }
    if (text.length > AuthValidators.nameMaxLength) {
      return 'First name must be no more than ${AuthValidators.nameMaxLength} characters.';
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;
    final profile = _effectiveProfile;

    final verificationBadge = switch (profile.isVerified) {
      true => const AppStatusBadge(
        label: 'Verified',
        variant: AppStatusVariant.success,
        icon: Icon(Icons.verified_outlined),
      ),
      false => const AppStatusBadge(
        label: 'Unverified',
        variant: AppStatusVariant.warning,
        icon: Icon(Icons.pending_outlined),
      ),
      null => const AppStatusBadge(
        label: 'Verification Unavailable',
        variant: AppStatusVariant.neutral,
      ),
    };

    return AppCard(
      header: AppSectionHeader(
        title: 'Investor Profile',
        subtitle: _hasBackendProfile
            ? 'WiseInvestor account profile and verification status'
            : 'WiseInvestor identity and local draft details',
        trailing: Wrap(
          spacing: AppSpacing.s8,
          runSpacing: AppSpacing.s8,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            verificationBadge,
            if (_hasLocalDraft)
              const AppStatusBadge(
                label: 'Unsaved draft',
                variant: AppStatusVariant.info,
              ),
            if (!_isEditing)
              AppButton(
                text: 'Edit Profile',
                semanticsLabel: 'Edit investor profile',
                variant: AppButtonVariant.outlined,
                size: AppButtonSize.small,
                icon: const Icon(Icons.edit_outlined),
                onPressed: _startEditing,
              ),
          ],
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              CircleAvatar(
                radius: 22,
                backgroundColor: palette.interactiveContainer,
                foregroundColor: palette.onInteractiveContainer,
                child: profile.initials != null
                    ? Text(
                        profile.initials!,
                        style: theme.textTheme.labelLarge?.copyWith(
                          color: palette.onInteractiveContainer,
                          fontWeight: FontWeight.w700,
                        ),
                      )
                    : const Icon(Icons.person_outline_rounded),
              ),
              const SizedBox(width: AppSpacing.s12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      profile.displayName ??
                          (profile.email == null
                              ? 'Investor Account'
                              : maskPrivateValue(
                                  profile.email!,
                                  PrivacyKind.email,
                                )),
                      style: theme.textTheme.titleSmall?.copyWith(
                        color: palette.textPrimary,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    if (profile.email != null) ...[
                      const SizedBox(height: 2),
                      PrivacyValue(
                        value: profile.email!,
                        kind: PrivacyKind.email,
                        label: 'profile header email',
                        style: theme.textTheme.bodySmall?.copyWith(
                          color: palette.textSecondary,
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ],
          ),
          if (_successMessage != null) ...[
            const SizedBox(height: AppSpacing.s16),
            AppFeedbackBanner(
              title: _hasBackendProfile
                  ? 'Profile Updated'
                  : 'Local Draft Updated',
              message: _successMessage!,
              variant: AppFeedbackVariant.success,
              onDismiss: () => setState(() => _successMessage = null),
            ),
          ],
          if (_errorMessage != null) ...[
            const SizedBox(height: AppSpacing.s16),
            AppFeedbackBanner(
              title: 'Profile Edit Issue',
              message: _errorMessage!,
              variant: AppFeedbackVariant.error,
              onDismiss: () => setState(() => _errorMessage = null),
            ),
          ],
          if (_hasLocalDraft && !_isEditing) ...[
            const SizedBox(height: AppSpacing.s16),
            AppFeedbackBanner(
              title: 'Local-Only Draft Active',
              message: 'Your display name or mobile changes are stored in local UI state only until backend profile updates are connected.',
              variant: AppFeedbackVariant.info,
              action: AppButton(
                text: 'Reset Local Draft',
                variant: AppButtonVariant.outlined,
                size: AppButtonSize.small,
                onPressed: _resetLocalDraft,
              ),
            ),
          ],
          const SizedBox(height: AppSpacing.s16),
          if (_isEditing) _buildEditForm() else _buildProfileDetails(profile),
        ],
      ),
    );
  }

  Widget _buildProfileDetails(UserDisplayProfile profile) {
    final verificationText = switch (profile.isVerified) {
      true => 'Verified',
      false => 'Pending Verification',
      null => 'Unavailable in current session',
    };

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const AppDivider(),
        AppInfoRow(
          label: 'Display Name',
          value: profile.displayName ?? 'Not provided',
        ),
        const AppDivider(),
        AppInfoRow(
          label: 'Email Address',
          value: 'Not available',
          valueWidget: profile.email == null
              ? null
              : PrivacyValue(
                  value: profile.email!,
                  kind: PrivacyKind.email,
                  label: 'profile email',
                  alignment: TextAlign.end,
                ),
        ),
        const AppDivider(),
        AppInfoRow(
          label: 'Mobile Number',
          value: 'Not provided',
          valueWidget: profile.mobile == null
              ? null
              : PrivacyValue(
                  value: profile.mobile!,
                  kind: PrivacyKind.phone,
                  label: 'profile phone',
                  alignment: TextAlign.end,
                ),
        ),
        const AppDivider(),
        AppInfoRow(label: 'Account Verification', value: verificationText),
        const AppDivider(),
      ],
    );
  }

  Widget _buildEditForm() {
    return Form(
      key: _formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (!_hasBackendProfile) ...[
            const AppFeedbackBanner(
              title: 'Local profile draft',
              message: 'Changes stay in this browser session and are not saved to your account.',
              variant: AppFeedbackVariant.info,
            ),
            const SizedBox(height: AppSpacing.s16),
            AppTextField(
              controller: _displayNameController,
              focusNode: _displayNameFocus,
              label: 'Display Name',
              hintText: 'Enter your display name',
              isRequired: true,
              enabled: !_isSaving,
              textInputAction: TextInputAction.next,
              validator: _validateDisplayName,
              semanticsLabel: 'Display name',
              onSubmitted: (_) => _mobileFocus.requestFocus(),
            ),
          ] else ...[
            AppTextField(
              controller: _firstNameController,
              focusNode: _firstNameFocus,
              label: 'First Name',
              hintText: 'Enter your first name',
              isRequired: true,
              enabled: !_isSaving,
              textInputAction: TextInputAction.next,
              validator: _validateFirstName,
              semanticsLabel: 'First name',
              onSubmitted: (_) => _lastNameFocus.requestFocus(),
            ),
            const SizedBox(height: AppSpacing.s12),
            AppTextField(
              controller: _lastNameController,
              focusNode: _lastNameFocus,
              label: 'Last Name',
              hintText: 'Optional last name',
              isOptional: true,
              enabled: !_isSaving,
              textInputAction: TextInputAction.next,
              semanticsLabel: 'Last name, optional',
              onSubmitted: (_) => _mobileFocus.requestFocus(),
            ),
          ],
          const SizedBox(height: AppSpacing.s12),
          AppTextField(
            controller: _emailController,
            label: 'Email Address',
            enabled: false,
            readOnly: true,
            helperText:
                'Sign-in email cannot be edited without backend verification.',
            semanticsLabel: 'Email address (read only)',
          ),
          const SizedBox(height: AppSpacing.s12),
          AppTextField(
            controller: _mobileController,
            focusNode: _mobileFocus,
            label: 'Mobile Number',
            hintText: 'Optional, e.g. +919876543210',
            helperText: 'Optional. 7–15 digits with optional leading +.',
            isOptional: true,
            enabled: !_isSaving,
            keyboardType: TextInputType.phone,
            textInputAction: TextInputAction.done,
            validator: AuthValidators.mobile,
            semanticsLabel: 'Mobile number, optional',
            onSubmitted: (_) => _saveProfile(),
          ),
          const SizedBox(height: AppSpacing.s16),
          Wrap(
            alignment: WrapAlignment.end,
            spacing: AppSpacing.s8,
            runSpacing: AppSpacing.s8,
            children: [
              AppButton(
                text: 'Cancel',
                semanticsLabel: 'Cancel profile edits',
                variant: AppButtonVariant.outlined,
                size: AppButtonSize.small,
                enabled: !_isSaving,
                onPressed: _cancelEditing,
              ),
              AppButton(
                text: _hasBackendProfile ? 'Save Profile' : 'Save Local Draft',
                semanticsLabel: _hasBackendProfile
                    ? 'Save profile changes'
                    : 'Save profile changes locally',
                size: AppButtonSize.small,
                isLoading: _isSaving,
                enabled: !_isSaving,
                onPressed: _saveProfile,
              ),
            ],
          ),
        ],
      ),
    );
  }
}
