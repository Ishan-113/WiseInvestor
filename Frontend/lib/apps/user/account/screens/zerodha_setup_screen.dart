import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_colors.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../dashboard/utils/inr_formatter.dart';
import '../../shared/api_parsing.dart';
import '../../shared/broker_auth_launcher.dart';
import '../../shared/broker_boundary.dart';

/// Focused 5-step Zerodha Kite Connect setup, OAuth connection, and account
/// management screen using per-user Kite Connect credentials.
class ZerodhaSetupScreen extends StatefulWidget {
  const ZerodhaSetupScreen({
    super.key,
    required this.brokerRepository,
    this.authLauncher,
    this.initialAccountId,
    this.initialAlias,
    this.startNewAccount = false,
    this.onAccountConnected,
    this.onDashboard,
    this.onOpenPortfolio,
  });

  final BrokerConnectionRepository brokerRepository;
  final BrokerAuthLauncher? authLauncher;
  final String? initialAccountId;
  final String? initialAlias;
  final bool startNewAccount;
  final ValueChanged<ConnectedBrokerAccount>? onAccountConnected;
  final VoidCallback? onDashboard;
  final VoidCallback? onOpenPortfolio;

  @override
  State<ZerodhaSetupScreen> createState() => _ZerodhaSetupScreenState();
}

class _ZerodhaSetupScreenState extends State<ZerodhaSetupScreen>
    with WidgetsBindingObserver {
  final TextEditingController _aliasController = TextEditingController();
  final TextEditingController _apiKeyController = TextEditingController();
  final TextEditingController _apiSecretController = TextEditingController();
  final TextEditingController _callbackInputController =
      TextEditingController();

  BrokerAuthLauncher? _ownedLauncher;
  StreamSubscription<Uri>? _callbackSubscription;

  ZerodhaSetupInfo? _setupInfo;
  String? _selectedAccountId;
  bool _aliasInitialized = false;

  bool _isLoadingSetup = true;
  bool _isSavingCredentials = false;
  bool _isInitiatingAuth = false;
  bool _isCompletingCallback = false;
  bool _isSyncing = false;
  bool _isDisconnecting = false;

  BrokerAuthInitiation? _initiation;
  bool _browserLaunchAttempted = false;
  bool _browserLaunched = false;

  String? _apiKeyError;
  String? _apiSecretError;
  String? _errorMessage;
  String? _successMessage;

  BrokerAuthLauncher get _effectiveLauncher {
    if (widget.authLauncher != null) return widget.authLauncher!;
    return _ownedLauncher ??= MethodChannelBrokerAuthLauncher();
  }

  bool get _isBusy =>
      _isSavingCredentials ||
      _isInitiatingAuth ||
      _isCompletingCallback ||
      _isSyncing ||
      _isDisconnecting;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _selectedAccountId = widget.startNewAccount
        ? null
        : widget.initialAccountId;
    if ((widget.initialAlias ?? '').trim().isNotEmpty) {
      _aliasController.text = widget.initialAlias!.trim();
      _aliasInitialized = true;
    }
    _callbackSubscription = _effectiveLauncher.callbackUriStream.listen(
      _handleIncomingCallbackUri,
    );
    _loadSetup();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _callbackSubscription?.cancel();
    _ownedLauncher?.dispose();
    _aliasController.dispose();
    _apiKeyController.dispose();
    _apiSecretController.clear();
    _apiSecretController.dispose();
    _callbackInputController.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && _initiation != null) {
      _checkPendingCallbackUri();
    }
  }

  ConnectedBrokerAccount? get _activeAccount {
    final selectedId = _selectedAccountId;
    if (selectedId != null && selectedId.isNotEmpty) {
      final fromRepo = widget.brokerRepository.findById(selectedId);
      if (fromRepo != null) return fromRepo;
      final fromSetup = _setupInfo?.selectedAccount;
      if (fromSetup != null && fromSetup.id == selectedId) {
        return fromSetup;
      }
      for (final account
          in _setupInfo?.accounts ?? const <ConnectedBrokerAccount>[]) {
        if (account.id == selectedId) return account;
      }
    }
    if (widget.startNewAccount) return null;
    if (_setupInfo?.selectedAccount != null) {
      return _setupInfo!.selectedAccount;
    }
    for (final account in widget.brokerRepository.accounts) {
      if (account.isZerodha) return account;
    }
    return null;
  }

  Future<void> _loadSetup() async {
    setState(() {
      _isLoadingSetup = true;
      _errorMessage = null;
    });
    try {
      final setup = await widget.brokerRepository.fetchZerodhaSetup(
        accountId: _selectedAccountId,
      );
      if (!mounted) return;
      final resolvedSelectedId = widget.startNewAccount
          ? _selectedAccountId
          : (_selectedAccountId ?? setup.selectedAccount?.id);
      setState(() {
        _setupInfo = setup;
        _selectedAccountId = resolvedSelectedId;
        _isLoadingSetup = false;
      });
      _syncAliasFromAccount(_activeAccount);
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _isLoadingSetup = false;
        _errorMessage = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to load Zerodha setup configuration.',
        );
      });
    }
  }

  void _syncAliasFromAccount(ConnectedBrokerAccount? account) {
    if (_aliasInitialized || account == null) return;
    final alias = account.accountAlias.trim();
    if (alias.isNotEmpty) {
      _aliasController.text = alias;
      _aliasInitialized = true;
    }
  }

  Future<void> _copyToClipboard(String value, String label) async {
    if (value.trim().isEmpty) return;
    await Clipboard.setData(ClipboardData(text: value));
    if (!mounted) return;
    setState(() {
      _errorMessage = null;
      _successMessage = '$label copied to clipboard.';
    });
  }

  Future<void> _openDeveloperPortal(String url) async {
    final launched = await _effectiveLauncher.launchAuthUrl(url);
    if (!mounted) return;
    if (!launched) {
      setState(() {
        _errorMessage =
            'Unable to open $url automatically. Copy the URL and open it in your browser.';
      });
    }
  }

  Future<void> _saveCredentials() async {
    if (_isBusy) return;
    final apiKey = _apiKeyController.text.trim();
    final apiSecret = _apiSecretController.text.trim();
    final alias = _aliasController.text.trim();

    String? keyErr;
    String? secretErr;
    if (apiKey.isEmpty) {
      keyErr = 'API Key is required.';
    } else if (RegExp(r'\s').hasMatch(apiKey)) {
      keyErr = 'API Key cannot contain whitespace.';
    }
    if (apiSecret.isEmpty) {
      secretErr = 'API Secret is required.';
    } else if (RegExp(r'\s').hasMatch(apiSecret)) {
      secretErr = 'API Secret cannot contain whitespace.';
    }

    if (keyErr != null || secretErr != null) {
      setState(() {
        _apiKeyError = keyErr;
        _apiSecretError = secretErr;
        _errorMessage = null;
        _successMessage = null;
      });
      return;
    }

    setState(() {
      _isSavingCredentials = true;
      _apiKeyError = null;
      _apiSecretError = null;
      _errorMessage = null;
      _successMessage = null;
    });

    try {
      final result = await widget.brokerRepository.saveZerodhaCredentials(
        accountId: _activeAccount?.id,
        accountAlias: alias,
        apiKey: apiKey,
        apiSecret: apiSecret,
      );
      if (!mounted) return;
      _apiKeyController.clear();
      _apiSecretController.clear();
      _callbackInputController.clear();
      final updatedSetup = _setupInfo == null
          ? null
          : ZerodhaSetupInfo(
              broker: _setupInfo!.broker,
              callbackUrl: result.callbackUrl.isNotEmpty
                  ? result.callbackUrl
                  : _setupInfo!.callbackUrl,
              callbackUrlConfigured:
                  result.callbackUrl.isNotEmpty ||
                  _setupInfo!.callbackUrlConfigured,
              callbackUrlError: _setupInfo!.callbackUrlError,
              developerPortalUrl: _setupInfo!.developerPortalUrl,
              docsUrl: _setupInfo!.docsUrl,
              accounts: _setupInfo!.accounts,
              selectedAccount: result.account,
            );
      setState(() {
        _selectedAccountId = result.account.id;
        _setupInfo = updatedSetup ?? _setupInfo;
        _initiation = null;
        _browserLaunchAttempted = false;
        _browserLaunched = false;
        _isSavingCredentials = false;
        _successMessage =
            'Credentials saved securely for ${result.account.displayLabel}. Continue to Step 4 to authenticate with Zerodha.';
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _isSavingCredentials = false;
        _errorMessage = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to save Zerodha credentials.',
        );
      });
    }
  }

  Future<void> _checkPendingCallbackUri() async {
    final pending = await _effectiveLauncher.consumePendingCallbackUri();
    if (pending != null && mounted) {
      await _handleIncomingCallbackUri(pending);
    }
  }

  Future<void> _startAuthorization() async {
    final account = _activeAccount;
    if (account == null ||
        !account.hasCredentials ||
        _isBusy ||
        _initiation != null) {
      return;
    }

    setState(() {
      _isInitiatingAuth = true;
      _errorMessage = null;
      _successMessage = null;
    });

    try {
      final initiation = account.needsReconnect
          ? await widget.brokerRepository.initiateReconnect(account.id)
          : await widget.brokerRepository.initiateConnection(
              brokerCode: 'ZERODHA',
              accountId: account.id,
              accountAlias: _aliasController.text.trim(),
            );
      final launched = await _effectiveLauncher.launchAuthUrl(
        initiation.authorizationUrl,
      );
      if (!mounted) return;
      setState(() {
        _initiation = initiation;
        _isInitiatingAuth = false;
        _browserLaunchAttempted = true;
        _browserLaunched = launched;
      });
      await _checkPendingCallbackUri();
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _isInitiatingAuth = false;
        _errorMessage = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to initiate Zerodha login.',
        );
      });
    }
  }

  Future<void> _handleIncomingCallbackUri(Uri uri) async {
    if (!mounted || _initiation == null || _isCompletingCallback) return;
    _callbackInputController.text = uri.toString();
    await _verifyCallbackInput(uri.toString());
  }

  Future<void> _verifyCallbackInput(String rawInput) async {
    final init = _initiation;
    if (init == null || _isCompletingCallback || _isInitiatingAuth) return;

    final parsed = BrokerAuthLauncher.parseCallbackInput(
      rawInput,
      expectedBrokerCode: init.brokerCode,
      expectedState: init.state,
    );

    if (parsed.isCancelled) {
      setState(() {
        _errorMessage = parsed.errorMessage;
        _successMessage = null;
      });
      return;
    }

    if (!parsed.isSuccess || parsed.requestToken == null) {
      setState(() {
        _errorMessage = parsed.errorMessage ?? 'Invalid callback details.';
        _successMessage = null;
      });
      return;
    }

    setState(() {
      _isCompletingCallback = true;
      _errorMessage = null;
      _successMessage = null;
    });

    final aliasText = _aliasController.text.trim();

    try {
      final account = await widget.brokerRepository.completeConnectionCallback(
        brokerCode: parsed.brokerCode ?? init.brokerCode,
        state: parsed.state ?? init.state,
        requestToken: parsed.requestToken!,
        brokerClientId: parsed.brokerClientId,
        accountAlias: aliasText.isEmpty ? null : aliasText,
      );
      if (!mounted) return;
      _callbackInputController.clear();
      setState(() {
        _selectedAccountId = account.id;
        _initiation = null;
        _browserLaunchAttempted = false;
        _browserLaunched = false;
        _isCompletingCallback = false;
        _successMessage =
            '${account.displayLabel} connected via Zerodha Kite Connect.';
      });
      widget.onAccountConnected?.call(account);
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _isCompletingCallback = false;
        _errorMessage = ApiParsing.friendlyError(
          error,
          fallback: 'Zerodha callback verification failed.',
        );
      });
    }
  }

  Future<void> _syncAccount(ConnectedBrokerAccount account) async {
    if (_isBusy) return;
    setState(() {
      _isSyncing = true;
      _errorMessage = null;
      _successMessage = null;
    });
    try {
      final result = await widget.brokerRepository.syncAccount(account.id);
      if (!mounted) return;
      final balance = result.totalBalance ?? result.availableCash;
      setState(() {
        _isSyncing = false;
        _successMessage =
            '${account.displayLabel} synced: '
            '${result.holdingsCount} holding(s), '
            '${result.positionsCount} position(s)'
            '${balance == null ? '' : ' • Balance ${InrFormatter.format(balance)}'}.';
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _isSyncing = false;
        _errorMessage = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to synchronize Zerodha portfolio.',
        );
      });
    }
  }

  Future<void> _confirmDisconnect(ConnectedBrokerAccount account) async {
    if (_isBusy) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) {
        final dialogWidth = (MediaQuery.sizeOf(context).width - 80).clamp(
          240.0,
          420.0,
        );
        return AlertDialog(
          title: const Text('Disconnect Zerodha Account'),
          content: SizedBox(
            width: dialogWidth,
            child: Text(
              'Disconnect ${account.displayLabel}? Your portfolio sync will stop until you re-authenticate.',
            ),
          ),
          actions: [
            AppButton(
              text: 'Keep Connected',
              variant: AppButtonVariant.outlined,
              onPressed: () => Navigator.of(dialogContext).pop(false),
            ),
            AppButton(
              text: 'Disconnect Account',
              onPressed: () => Navigator.of(dialogContext).pop(true),
            ),
          ],
        );
      },
    );

    if (confirmed != true || !mounted) return;
    setState(() {
      _isDisconnecting = true;
      _errorMessage = null;
      _successMessage = null;
    });
    try {
      await widget.brokerRepository.disconnectAccount(account.id);
      if (!mounted) return;
      setState(() {
        _isDisconnecting = false;
        _initiation = null;
        _successMessage = '${account.displayLabel} disconnected.';
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _isDisconnecting = false;
        _errorMessage = ApiParsing.friendlyError(
          error,
          fallback: 'Unable to disconnect Zerodha account.',
        );
      });
    }
  }

  String _formatDateTime(DateTime dt) {
    final hour = dt.hour.toString().padLeft(2, '0');
    final min = dt.minute.toString().padLeft(2, '0');
    return '${InrFormatter.formatDate(dt)}, $hour:$min';
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final palette = isDark ? AppColors.dark : AppColors.light;

    return ListenableBuilder(
      listenable: widget.brokerRepository,
      builder: (context, _) {
        final account = _activeAccount;
        final setup = _setupInfo;
        final developerPortalUrl =
            setup?.developerPortalUrl ?? 'https://developers.kite.trade/';
        final docsUrl =
            setup?.docsUrl ?? 'https://kite.trade/docs/connect/v3/';
        final callbackUrl = setup?.callbackUrl ?? '';
        final callbackUrlConfigured = setup?.callbackUrlConfigured ?? false;
        final hasCredentials = account?.hasCredentials ?? false;
        final canConnect =
            hasCredentials &&
            callbackUrlConfigured &&
            !_isBusy &&
            !widget.brokerRepository.isLoading &&
            _initiation == null;

        return Scaffold(
          appBar: AppBar(
            title: const Text('Zerodha Kite Connect Setup'),
            actions: [
              IconButton(
                tooltip: 'Refresh setup status',
                onPressed: _isLoadingSetup || _isBusy ? null : _loadSetup,
                icon: const Icon(Icons.refresh_rounded),
              ),
            ],
          ),
          body: SafeArea(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(AppSpacing.s24),
              child: Align(
                alignment: Alignment.topCenter,
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 880),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      if (_isLoadingSetup) ...[
                        const AppCard(
                          child: AppLoadingIndicator(
                            message: 'Loading Zerodha setup configuration...',
                          ),
                        ),
                        const SizedBox(height: AppSpacing.s16),
                      ],
                      if (_errorMessage != null) ...[
                        AppFeedbackBanner(
                          title: 'Zerodha Setup Notice',
                          message: _errorMessage!,
                          variant: AppFeedbackVariant.error,
                          action: setup == null && !_isLoadingSetup
                              ? AppButton(
                                  text: 'Retry',
                                  variant: AppButtonVariant.outlined,
                                  size: AppButtonSize.small,
                                  onPressed: _loadSetup,
                                )
                              : null,
                          onDismiss: () =>
                              setState(() => _errorMessage = null),
                        ),
                        const SizedBox(height: AppSpacing.s16),
                      ],
                      if (_successMessage != null) ...[
                        AppFeedbackBanner(
                          title: 'Zerodha Setup Updated',
                          message: _successMessage!,
                          variant: AppFeedbackVariant.success,
                          onDismiss: () =>
                              setState(() => _successMessage = null),
                        ),
                        const SizedBox(height: AppSpacing.s16),
                      ],

                      // Step 1 — Create Kite Connect App
                      AppCard(
                        header: const AppSectionHeader(
                          title: 'Step 1 — Create Kite Connect App',
                          subtitle:
                              'Use your personal Zerodha Kite Connect developer application credentials',
                          trailing: AppStatusBadge(
                            label: 'Step 1',
                            variant: AppStatusVariant.info,
                          ),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Each WiseInvestor user connects with their own Kite Connect API Key and API Secret. WiseInvestor encrypts your credentials on the backend and connects in read-only portfolio sync mode.',
                              style: theme.textTheme.bodyMedium?.copyWith(
                                color: palette.textSecondary,
                              ),
                            ),
                            const SizedBox(height: AppSpacing.s12),
                            Text(
                              '1. Open the Zerodha developer portal and sign in.\n'
                              '2. Create a Kite Connect app for your personal portfolio.\n'
                              '3. Copy your API Key and API Secret for Step 3 below.',
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: palette.textPrimary,
                                height: 1.5,
                              ),
                            ),
                            const SizedBox(height: AppSpacing.s12),
                            Container(
                              padding: const EdgeInsets.all(AppSpacing.s12),
                              decoration: BoxDecoration(
                                color: palette.surfaceSubtle,
                                borderRadius: AppRadius.mediumAll,
                                border: Border.all(color: palette.border),
                              ),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  SelectableText(
                                    developerPortalUrl,
                                    style: theme.textTheme.bodyMedium?.copyWith(
                                      fontWeight: FontWeight.w600,
                                      color: palette.interactiveLink,
                                    ),
                                  ),
                                  const SizedBox(height: AppSpacing.s4),
                                  Text(
                                    'API Reference: $docsUrl',
                                    style: theme.textTheme.labelSmall?.copyWith(
                                      color: palette.textMuted,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                            const SizedBox(height: AppSpacing.s12),
                            Wrap(
                              spacing: AppSpacing.s8,
                              runSpacing: AppSpacing.s8,
                              children: [
                                AppButton(
                                  text: 'Open Developer Portal',
                                  variant: AppButtonVariant.outlined,
                                  size: AppButtonSize.small,
                                  icon: const Icon(Icons.open_in_new_rounded),
                                  onPressed: () => _openDeveloperPortal(
                                    developerPortalUrl,
                                  ),
                                ),
                                AppButton(
                                  text: 'Copy Portal Link',
                                  variant: AppButtonVariant.text,
                                  size: AppButtonSize.small,
                                  icon: const Icon(Icons.copy_rounded),
                                  onPressed: () => _copyToClipboard(
                                    developerPortalUrl,
                                    'Developer portal URL',
                                  ),
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s16),

                      // Step 2 — Configure Callback URL
                      AppCard(
                        header: AppSectionHeader(
                          title: 'Step 2 — Configure Callback URL',
                          subtitle:
                              'Register this exact Redirect URL in your Kite Connect app settings',
                          trailing: AppStatusBadge(
                            label: callbackUrlConfigured
                                ? 'Ready'
                                : 'Attention Needed',
                            variant: callbackUrlConfigured
                                ? AppStatusVariant.success
                                : AppStatusVariant.warning,
                          ),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            if (setup != null && !callbackUrlConfigured) ...[
                              AppFeedbackBanner(
                                title: 'Callback URL Not Configured',
                                message: setup.callbackUrlError.isNotEmpty
                                    ? setup.callbackUrlError
                                    : 'The WiseInvestor backend has not configured a trusted Zerodha callback URL yet.',
                                variant: AppFeedbackVariant.warning,
                              ),
                              const SizedBox(height: AppSpacing.s12),
                            ],
                            Container(
                              width: double.infinity,
                              padding: const EdgeInsets.all(AppSpacing.s12),
                              decoration: BoxDecoration(
                                color: palette.surfaceSubtle,
                                borderRadius: AppRadius.mediumAll,
                                border: Border.all(color: palette.border),
                              ),
                              child: SelectableText(
                                callbackUrl.isEmpty
                                    ? 'Callback URL unavailable'
                                    : callbackUrl,
                                style: theme.textTheme.bodyMedium?.copyWith(
                                  fontFamily: 'monospace',
                                  color: palette.textPrimary,
                                ),
                              ),
                            ),
                            const SizedBox(height: AppSpacing.s8),
                            Text(
                              'This URL must match the Redirect URL registered in your Kite Connect developer app verbatim. Never place your API Secret in the callback URL.',
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: palette.textSecondary,
                              ),
                            ),
                            const SizedBox(height: AppSpacing.s12),
                            AppButton(
                              text: 'Copy Callback URL',
                              variant: AppButtonVariant.outlined,
                              size: AppButtonSize.small,
                              icon: const Icon(Icons.copy_rounded),
                              enabled: callbackUrl.isNotEmpty,
                              onPressed: callbackUrl.isEmpty
                                  ? null
                                  : () => _copyToClipboard(
                                      callbackUrl,
                                      'Callback URL',
                                    ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s16),

                      // Step 3 — Enter Credentials
                      AppCard(
                        header: AppSectionHeader(
                          title: 'Step 3 — Enter Credentials',
                          subtitle:
                              'Saved per account and encrypted at rest on the WiseInvestor backend',
                          trailing: AppStatusBadge(
                            label: hasCredentials
                                ? 'Credentials Configured'
                                : 'Required',
                            variant: hasCredentials
                                ? AppStatusVariant.success
                                : AppStatusVariant.warning,
                          ),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            if (hasCredentials && account != null) ...[
                              AppFeedbackBanner(
                                title: 'Saved Kite Connect Credentials',
                                message:
                                    'Configured API Key: ${account.maskedApiKey.isEmpty ? 'Saved' : account.maskedApiKey} '
                                    '(v${account.credentialVersion})'
                                    '${account.credentialsConfiguredAt != null ? ' • Saved ${_formatDateTime(account.credentialsConfiguredAt!)}' : ''}. '
                                    'Your API Secret is encrypted on the server and is never prefilled or displayed. Enter new values below only to replace saved credentials.',
                                variant: AppFeedbackVariant.info,
                              ),
                              const SizedBox(height: AppSpacing.s12),
                            ],
                            AppTextField(
                              controller: _aliasController,
                              label: 'Account Alias',
                              isOptional: true,
                              hintText: 'e.g. Primary Equity, Family Account',
                              helperText:
                                  'Friendly label used across WiseInvestor.',
                              enabled: !_isBusy,
                            ),
                            const SizedBox(height: AppSpacing.s12),
                            AppTextField(
                              controller: _apiKeyController,
                              label: 'API Key',
                              isRequired: true,
                              hintText: hasCredentials
                                  ? 'Enter new API Key to replace ${account?.maskedApiKey ?? 'saved key'}'
                                  : 'Enter your Kite Connect API Key',
                              errorText: _apiKeyError,
                              enabled: !_isBusy,
                              onChanged: (_) {
                                if (_apiKeyError != null) {
                                  setState(() => _apiKeyError = null);
                                }
                              },
                            ),
                            const SizedBox(height: AppSpacing.s12),
                            AppPasswordTextField(
                              controller: _apiSecretController,
                              label: 'API Secret',
                              isRequired: true,
                              hintText: hasCredentials
                                  ? 'Enter new API Secret to replace saved secret'
                                  : 'Enter your Kite Connect API Secret',
                              helperText:
                                  'Never shared with third parties or returned in API responses.',
                              errorText: _apiSecretError,
                              enabled: !_isBusy,
                              onChanged: (_) {
                                if (_apiSecretError != null) {
                                  setState(() => _apiSecretError = null);
                                }
                              },
                            ),
                            const SizedBox(height: AppSpacing.s16),
                            Align(
                              alignment: Alignment.centerLeft,
                              child: AppButton(
                                text: hasCredentials
                                    ? 'Update Credentials'
                                    : 'Save Credentials',
                                icon: const Icon(Icons.lock_outline_rounded),
                                isLoading: _isSavingCredentials,
                                enabled: !_isBusy,
                                onPressed: _saveCredentials,
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s16),

                      // Step 4 — Connect
                      AppCard(
                        header: AppSectionHeader(
                          title: 'Step 4 — Connect Zerodha',
                          subtitle:
                              'Authenticate with Zerodha Kite Login using a single-use OAuth state',
                          trailing: AppStatusBadge(
                            label: _initiation != null
                                ? 'Handshake Active'
                                : (hasCredentials
                                      ? 'Ready to Connect'
                                      : 'Save Credentials First'),
                            variant: _initiation != null
                                ? AppStatusVariant.info
                                : (hasCredentials
                                      ? AppStatusVariant.success
                                      : AppStatusVariant.neutral),
                          ),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Text(
                              !hasCredentials
                                  ? 'Save your Kite Connect API Key and API Secret in Step 3 to enable Zerodha login.'
                                  : !callbackUrlConfigured
                                  ? 'Backend callback URL configuration is required before starting Zerodha login.'
                                  : 'Tap Connect Zerodha to open Kite login in your browser. Kite access tokens expire daily and can be reconnected anytime.',
                              style: theme.textTheme.bodyMedium?.copyWith(
                                color: palette.textSecondary,
                              ),
                            ),
                            const SizedBox(height: AppSpacing.s12),
                            Wrap(
                              spacing: AppSpacing.s8,
                              runSpacing: AppSpacing.s8,
                              children: [
                                AppButton(
                                  text: _initiation != null
                                      ? 'Authorization in Progress'
                                      : (account?.needsReconnect == true
                                            ? 'Reconnect Zerodha'
                                            : (account?.status ==
                                                      BrokerAccountStatus
                                                          .connected
                                                  ? 'Re-authorize Zerodha'
                                                  : 'Connect Zerodha')),
                                  icon: const Icon(Icons.login_rounded),
                                  isLoading: _isInitiatingAuth,
                                  enabled: canConnect,
                                  onPressed:
                                      canConnect ? _startAuthorization : null,
                                ),
                                if (_initiation != null)
                                  AppButton(
                                    text: 'Restart Login',
                                    variant: AppButtonVariant.text,
                                    enabled: !_isCompletingCallback,
                                    onPressed: () {
                                      setState(() {
                                        _initiation = null;
                                        _browserLaunchAttempted = false;
                                        _browserLaunched = false;
                                        _callbackInputController.clear();
                                        _errorMessage = null;
                                      });
                                    },
                                  ),
                              ],
                            ),
                            if (_initiation != null) ...[
                              const SizedBox(height: AppSpacing.s16),
                              AppFeedbackBanner(
                                title: _browserLaunched
                                    ? 'Waiting for Zerodha Callback'
                                    : 'Complete Zerodha Login',
                                message: _browserLaunched
                                    ? 'Finish signing in via Zerodha. WiseInvestor will capture the callback automatically, or you can paste the callback URL / request_token below.'
                                    : 'Open the authorization URL below in your browser, then paste the redirected callback URL or request_token to complete verification.',
                                variant: AppFeedbackVariant.info,
                              ),
                              const SizedBox(height: AppSpacing.s12),
                              SelectableText(
                                _initiation!.authorizationUrl,
                                style: theme.textTheme.bodySmall?.copyWith(
                                  color: palette.textSecondary,
                                ),
                              ),
                              if (_browserLaunchAttempted) ...[
                                const SizedBox(height: AppSpacing.s8),
                                Align(
                                  alignment: Alignment.centerLeft,
                                  child: AppButton(
                                    text: 'Re-open Zerodha Login',
                                    variant: AppButtonVariant.outlined,
                                    size: AppButtonSize.small,
                                    enabled: !_isCompletingCallback,
                                    onPressed: () async {
                                      final ok = await _effectiveLauncher
                                          .launchAuthUrl(
                                            _initiation!.authorizationUrl,
                                          );
                                      if (!mounted) return;
                                      setState(() => _browserLaunched = ok);
                                    },
                                  ),
                                ),
                              ],
                              const SizedBox(height: AppSpacing.s12),
                              AppTextField(
                                controller: _callbackInputController,
                                label: 'Callback URL or Request Token',
                                hintText:
                                    'wiseinvestor://broker-callback?request_token=...&state=...',
                                enabled: !_isCompletingCallback,
                                onChanged: (_) {
                                  if (_errorMessage != null) {
                                    setState(() => _errorMessage = null);
                                  }
                                },
                              ),
                              const SizedBox(height: AppSpacing.s12),
                              Align(
                                alignment: Alignment.centerLeft,
                                child: AppButton(
                                  text: 'Verify Callback',
                                  isLoading: _isCompletingCallback,
                                  enabled: !_isCompletingCallback,
                                  onPressed: () => _verifyCallbackInput(
                                    _callbackInputController.text,
                                  ),
                                ),
                              ),
                            ],
                          ],
                        ),
                      ),
                      const SizedBox(height: AppSpacing.s16),

                      // Step 5 — Connected Account
                      _ConnectedAccountSection(
                        account: account,
                        palette: palette,
                        isBusy: _isBusy || widget.brokerRepository.isLoading,
                        isSyncing: _isSyncing,
                        isDisconnecting: _isDisconnecting,
                        formatDateTime: _formatDateTime,
                        onSync: account != null && account.canSync
                            ? () => _syncAccount(account)
                            : null,
                        onDashboard: widget.onDashboard,
                        onOpenPortfolio:
                            account != null &&
                                account.canSync &&
                                widget.onOpenPortfolio != null
                            ? () {
                                Navigator.of(context).pop();
                                widget.onOpenPortfolio!();
                              }
                            : null,
                        onReconnect:
                            account != null &&
                                account.needsReconnect &&
                                account.hasCredentials &&
                                callbackUrlConfigured &&
                                _initiation == null
                            ? _startAuthorization
                            : null,
                        onDisconnect:
                            account != null &&
                                account.status !=
                                    BrokerAccountStatus.disconnected
                            ? () => _confirmDisconnect(account)
                            : null,
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}

class _ConnectedAccountSection extends StatelessWidget {
  const _ConnectedAccountSection({
    required this.account,
    required this.palette,
    required this.isBusy,
    required this.isSyncing,
    required this.isDisconnecting,
    required this.formatDateTime,
    this.onDashboard,
    this.onSync,
    this.onOpenPortfolio,
    this.onReconnect,
    this.onDisconnect,
  });

  final ConnectedBrokerAccount? account;
  final AppColorPalette palette;
  final bool isBusy;
  final bool isSyncing;
  final bool isDisconnecting;
  final String Function(DateTime) formatDateTime;
  final VoidCallback? onDashboard;
  final VoidCallback? onSync;
  final VoidCallback? onOpenPortfolio;
  final VoidCallback? onReconnect;
  final VoidCallback? onDisconnect;

  @override
  Widget build(BuildContext context) {
    final acc = account;
    final statusVariant = switch (acc?.status) {
      BrokerAccountStatus.connected => AppStatusVariant.success,
      BrokerAccountStatus.pending => AppStatusVariant.warning,
      BrokerAccountStatus.reconnectRequired => AppStatusVariant.warning,
      BrokerAccountStatus.error => AppStatusVariant.danger,
      _ => AppStatusVariant.neutral,
    };

    final statusLabel = acc == null
        ? 'Not Configured'
        : (acc.isConfiguredPendingLogin
              ? 'Credentials Saved'
              : acc.status.label);

    return AppCard(
      header: AppSectionHeader(
        title: 'Step 5 — Connected Account',
        subtitle:
            'Account identity, synchronization state, and lifecycle controls',
        trailing: AppStatusBadge(label: statusLabel, variant: statusVariant),
      ),
      child: acc == null
          ? const AppEmptyState(
              icon: Icon(Icons.link_off_rounded),
              title: 'No Zerodha Account Linked Yet',
              description:
                  'Complete Steps 1–4 above to link your personal Zerodha Kite Connect account.',
            )
          : Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                AppInfoRow(label: 'Broker', value: acc.brokerName),
                if (acc.accountAlias.trim().isNotEmpty)
                  AppInfoRow(label: 'Account Alias', value: acc.accountAlias),
                if (acc.maskedApiKey.trim().isNotEmpty)
                  AppInfoRow(label: 'API Key', value: acc.maskedApiKey),
                if (acc.displayClientId.isNotEmpty)
                  AppInfoRow(
                    label: 'Zerodha Client ID',
                    value: acc.displayClientId,
                  ),
                if (acc.profile != null && acc.profile!.userName.isNotEmpty)
                  AppInfoRow(
                    label: 'Account Holder',
                    value: acc.profile!.userName,
                  ),
                if (acc.profile != null && acc.profile!.email.isNotEmpty)
                  AppInfoRow(label: 'Profile Email', value: acc.profile!.email),
                if (acc.profile != null && acc.profile!.exchanges.isNotEmpty)
                  AppInfoRow(
                    label: 'Exchanges',
                    value: acc.profile!.exchanges.join(', '),
                  ),
                AppInfoRow(
                  label: 'Sync Status',
                  value: acc.lastSyncStatus.label,
                ),
                AppInfoRow(
                  label: 'Last Successful Sync',
                  value: acc.lastSyncStatus == BrokerSyncStatus.ok
                      ? formatDateTime(acc.lastSyncAt)
                      : 'Not synced yet',
                ),
                if (acc.status == BrokerAccountStatus.connected)
                  AppInfoRow(
                    label: 'Last Authenticated',
                    value: formatDateTime(acc.lastAuthenticatedAt),
                  ),
                if (acc.tokenExpiry != null)
                  AppInfoRow(
                    label: 'Session Expiry',
                    value: formatDateTime(acc.tokenExpiry!),
                  ),
                if (acc.hasSyncError &&
                    (acc.lastSyncError ?? '').trim().isNotEmpty) ...[
                  const SizedBox(height: AppSpacing.s8),
                  AppFeedbackBanner(
                    title: 'Last Sync Issue',
                    message: acc.lastSyncError!,
                    variant: AppFeedbackVariant.error,
                  ),
                ],
                if (acc.needsReconnect &&
                    (acc.lastError ?? '').trim().isNotEmpty) ...[
                  const SizedBox(height: AppSpacing.s8),
                  AppFeedbackBanner(
                    title: 'Session Requires Reconnection',
                    message: acc.lastError!,
                    variant: AppFeedbackVariant.warning,
                  ),
                ],
                const SizedBox(height: AppSpacing.s16),
                Wrap(
                  spacing: AppSpacing.s8,
                  runSpacing: AppSpacing.s8,
                  children: [
                    if (acc.status == BrokerAccountStatus.connected)
                      AppButton(
                        text: onDashboard == null
                            ? 'Back to broker connections'
                            : 'Continue to Dashboard',
                        icon: const Icon(Icons.arrow_forward_rounded),
                        enabled: !isBusy,
                        onPressed: () {
                          Navigator.of(context).pop();
                          onDashboard?.call();
                        },
                      ),
                    if (onSync != null)
                      AppButton(
                        text: 'Sync Now',
                        variant: AppButtonVariant.outlined,
                        icon: const Icon(Icons.sync_rounded),
                        isLoading: isSyncing,
                        enabled: !isBusy,
                        onPressed: onSync,
                      ),
                    if (onOpenPortfolio != null)
                      AppButton(
                        text: 'View Portfolio',
                        variant: AppButtonVariant.outlined,
                        icon: const Icon(Icons.pie_chart_outline_rounded),
                        enabled: !isBusy,
                        onPressed: onOpenPortfolio,
                      ),
                    if (onReconnect != null)
                      AppButton(
                        text: 'Reconnect',
                        icon: const Icon(Icons.refresh_rounded),
                        enabled: !isBusy,
                        onPressed: onReconnect,
                      ),
                    if (onDisconnect != null)
                      AppButton(
                        text: 'Disconnect',
                        variant: AppButtonVariant.outlined,
                        isLoading: isDisconnecting,
                        enabled: !isBusy,
                        onPressed: onDisconnect,
                      ),
                  ],
                ),
              ],
            ),
    );
  }
}
