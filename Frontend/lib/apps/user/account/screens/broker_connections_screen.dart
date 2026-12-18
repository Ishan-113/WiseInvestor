import 'package:material_ui/material_ui.dart';

import '../../../../shared/components/components.dart';
import '../../../../shared/themes/app_spacing.dart';
import '../../shared/broker_auth_launcher.dart';
import '../../shared/broker_boundary.dart';
import '../widgets/broker_connections_section.dart';

/// Dedicated Broker Connections screen pushed from Trade / Recommendation flows
/// or opened directly when managing broker links.
class BrokerConnectionsScreen extends StatelessWidget {
  const BrokerConnectionsScreen({
    super.key,
    required this.brokerRepository,
    this.authLauncher,
    this.returnToOrderReview = false,
  });

  final BrokerConnectionRepository brokerRepository;
  final BrokerAuthLauncher? authLauncher;
  final bool returnToOrderReview;

  @override
  Widget build(BuildContext context) {
    final isSimulated = brokerRepository.isSimulatedMode;

    return Scaffold(
      appBar: AppBar(title: const Text('Broker Connections')),
      body: LayoutBuilder(
        builder: (context, constraints) {
          final screenType = AppBreakpoints.getScreenType(
            MediaQuery.sizeOf(context).width,
          );
          final hPad = screenType == AppScreenType.mobile
              ? AppSpacing.s16
              : AppSpacing.s24;

          return SingleChildScrollView(
            padding: EdgeInsets.symmetric(
              horizontal: hPad,
              vertical: AppSpacing.s24,
            ),
            child: Align(
              alignment: Alignment.topCenter,
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 1000),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (returnToOrderReview)
                      ListenableBuilder(
                        listenable: brokerRepository,
                        builder: (context, _) {
                          final hasUsable =
                              brokerRepository.usableAccounts.isNotEmpty;
                          final hasConnectedReadOnly = brokerRepository.accounts
                              .any(
                                (account) =>
                                    account.status ==
                                        BrokerAccountStatus.connected &&
                                    !account.supportsOrders,
                              );
                          return Padding(
                            padding: const EdgeInsets.only(
                              bottom: AppSpacing.s16,
                            ),
                            child: AppFeedbackBanner(
                              title: hasUsable
                                  ? 'Ready to Return to Order Review'
                                  : (hasConnectedReadOnly
                                        ? 'Broker Connected, Trading Unavailable'
                                        : 'Connect a Broker Account to Continue'),
                              message: hasUsable
                                  ? 'You can return to review your order now. Connecting an account never submits an order automatically.'
                                  : hasConnectedReadOnly
                                  ? 'Your account is connected but not enabled for orders. Check its trading setup below.'
                                  : (isSimulated
                                        ? 'Connect a simulated Zerodha account below, then return to review your order. No order will be submitted automatically.'
                                        : 'Authorize a supported broker account below, then return to review your order. No order will be submitted automatically.'),
                              variant: hasUsable
                                  ? AppFeedbackVariant.success
                                  : AppFeedbackVariant.warning,
                              action: hasUsable
                                  ? AppButton(
                                      text: 'Return to Order Review',
                                      size: AppButtonSize.small,
                                      onPressed: () =>
                                          Navigator.of(context).pop(true),
                                    )
                                  : null,
                            ),
                          );
                        },
                      ),
                    BrokerConnectionsSection(
                      brokerRepository: brokerRepository,
                      authLauncher: authLauncher,
                    ),
                  ],
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}
