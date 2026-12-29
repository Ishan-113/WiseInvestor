import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/recommendations/data/api_recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/screens/paper_calls.dart';

void main() => runApp(const SignalsPreview());

class PreviewSignalsRepository extends ChangeNotifier
    implements ApiRecommendationRepository {
  @override
  Object get strategyReadScope => 'isolated-preview';

  @override
  Future<Map<String, dynamic>> assignedStrategySignals() async => {
    'catalog': [
      {'code': 'v55-long', 'name': 'V55 Long', 'available': true},
    ],
    'strategies': [],
    'signals': [],
  };

  @override
  Future<List<Map<String, dynamic>>> paperCalls() async => [
    {
      'id': 1,
      'live_review_id': 1,
      'symbol': 'AMAGI',
      'organization': 'Local test',
      'entry_min': '100',
      'entry_max': '101',
      'stop': '98',
      'target': '110',
      'active': true,
      'window_open': true,
    },
  ];

  @override
  Future<Map<String, dynamic>> v55ExitAlerts() async => {
    'positions': [],
    'unavailable': false,
  };

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class SignalsPreview extends StatelessWidget {
  const SignalsPreview({super.key});

  static final _repo = PreviewSignalsRepository();

  @override
  Widget build(BuildContext context) => MaterialApp(
    home: Builder(
      builder: (context) => Scaffold(
        appBar: AppBar(title: const Text('Investor Signals · LOCAL TEST')),
        body: Column(
          children: [
            const Padding(
              padding: EdgeInsets.all(12),
              child: Text('Test fixture prices. No connection to accounts or brokers.'),
            ),
            Expanded(
              child: PaperCalls(
                repo: _repo,
                signalsOnly: true,
                onReviewOrder: (_) => showDialog<void>(
                  context: context,
                  builder: (context) => AlertDialog(
                    title: const Text('Test order review'),
                    content: const Text('AMAGI · Test fixture only. No order will be submitted.'),
                    actions: [
                      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Close')),
                    ],
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    ),
  );
}
