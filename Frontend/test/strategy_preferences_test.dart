import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/recommendations/screens/strategy_preferences.dart';

void main() {
  testWidgets('server questions lead to one match and confirmation', (
    tester,
  ) async {
    final submissions = <Map<String, dynamic>>[];
    final state = <String, dynamic>{
      'questions': [
        {
          'id': 'experience',
          'title': 'Trading experience?',
          'options': [
            {'id': 'cash', 'label': 'Cash equity'},
            {'id': 'new', 'label': 'Beginner'},
          ],
        },
        {
          'id': 'risk',
          'title': 'Risk preference?',
          'options': [
            {'id': 'risk', 'label': 'Understand losses'},
            {'id': 'avoid', 'label': 'Avoid losses'},
          ],
        },
      ],
      'questionnaire_version': 1,
      'completed': false,
      'max_selections': 1,
    };
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: StrategyPreferencesPicker(
              load: () async => state,
              save: (request) async {
                submissions.add(request);
                if (request['action'] == 'preview')
                  return {
                    ...state,
                    'match': {
                      'code': 'v55-long',
                      'name': 'V55 Long',
                      'reasons': ['Cash equity experience'],
                    },
                  };
                return {
                  ...state,
                  'completed': true,
                  'selected_name': 'V55 Long',
                };
              },
              onSaved: () {},
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Trading experience?'), findsOneWidget);
    await tester.ensureVisible(find.text('Cash equity'));
    await tester.tap(find.text('Cash equity'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Next'));
    await tester.tap(find.text('Next'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Understand losses'));
    await tester.tap(find.text('Understand losses'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Find my match'));
    await tester.tap(find.text('Find my match'));
    await tester.pumpAndSettle();
    expect(submissions.single['action'], 'preview');
    expect(find.text('V55 Long'), findsOneWidget);
    await tester.ensureVisible(find.text('Confirm my match'));
    await tester.tap(find.text('Confirm my match'));
    await tester.pumpAndSettle();
    expect(submissions.last['action'], 'confirm');
    expect(submissions.last['match_code'], 'v55-long');
    expect(find.text('Your strategy'), findsOneWidget);
    expect(find.text('Retake questionnaire'), findsOneWidget);
  });
  testWidgets(
    'mobile onboarding opens full screen, preserves navigation and closes without saving',
    (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(360, 720);
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final submissions = <Map<String, dynamic>>[];
      final data = <String, dynamic>{
        'questions': [
          {
            'id': 'risk',
            'title': 'How do you feel about trading losses?',
            'options': [
              {
                'id': 'avoid',
                'label': 'I cannot afford to lose trading capital',
              },
              {
                'id': 'uncertain',
                'label': 'I am not sure how much I can afford to lose',
              },
              {
                'id': 'risk',
                'label': 'I understand losses can exceed planned risk; I can afford to lose the capital allocated',
              },
            ],
          },
        ],
        'questionnaire_version': 1,
        'completed': false,
        'max_selections': 1,
      };
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: StrategyPreferencesPicker(
                immersive: false,
                load: () async => data,
                save: (r) async {
                  submissions.add(r);
                  return {
                    ...data,
                    'match': {
                      'code': null,
                      'name': 'No available match',
                      'reasons': ['Risk screen'],
                    },
                  };
                },
                onSaved: () {},
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Start onboarding'));
      await tester.pumpAndSettle();
      expect(
        find.text('How do you feel about trading losses?'),
        findsOneWidget,
      );
      await tester.ensureVisible(
        find.text('I cannot afford to lose trading capital'),
      );
      await tester.tap(find.text('I cannot afford to lose trading capital'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Find my match'));
      await tester.pumpAndSettle();
      expect(find.text('No available match'), findsOneWidget);
      expect(find.text('Continue without a strategy'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.tap(find.text('Close'));
      await tester.pumpAndSettle();
      expect(find.text('Start onboarding'), findsOneWidget);
      expect(submissions.single['action'], 'preview');
    },
  );
  testWidgets(
    'market answers can be selected together but uncertainty is exclusive',
    (tester) async {
      final posts = <Map<String, dynamic>>[];
      final data = <String, dynamic>{
        'questions': [
          {
            'id': 'market',
            'title': 'Markets?',
            'selection': 'multiple',
            'exclusive': ['unsure'],
            'options': [
              {'id': 'equity', 'label': 'Cash equity'},
              {'id': 'options', 'label': 'Options'},
              {'id': 'unsure', 'label': 'Unsure'},
            ],
          },
        ],
        'questionnaire_version': 2,
        'completed': false,
      };
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: StrategyPreferencesPicker(
              load: () async => data,
              save: (request) async {
                posts.add(request);
                return {
                  ...data,
                  'match': {
                    'code': null,
                    'name': 'No match',
                    'reasons': ['Fixture'],
                  },
                };
              },
              onSaved: () {},
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      for (final label in [
        'Cash equity',
        'Options',
        'Unsure',
        'Cash equity',
        'Options',
      ]) {
        await tester.ensureVisible(find.text(label));
        await tester.tap(find.text(label));
        await tester.pumpAndSettle();
      }
      await tester.tap(find.text('Find my match'));
      await tester.pumpAndSettle();
      expect(posts.single['answers'], {
        'market': ['equity', 'options'],
      });
      expect(posts.single['action'], 'preview');
    },
  );

  testWidgets('two backend-ranked strategies can be confirmed individually', (
    tester,
  ) async {
    final requests = <Map<String, dynamic>>[];
    final options = [
      {
        'code': 'first',
        'name': 'First verified strategy',
        'reasons': ['Matches profile'],
      },
      {
        'code': 'second',
        'name': 'Second verified strategy',
        'reasons': ['Matches profile'],
      },
    ];
    final data = <String, dynamic>{
      'questions': [
        {
          'id': 'market',
          'title': 'Market?',
          'options': [
            {'id': 'equity', 'label': 'Cash equity'},
          ],
        },
      ],
      'questionnaire_version': 3,
      'completed': false,
      'max_selections': 2,
    };
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: StrategyPreferencesPicker(
            load: () async => data,
            save: (request) async {
              requests.add(request);
              if (request['action'] == 'preview')
                return {
                  ...data,
                  'match': {
                    'code': 'first',
                    'name': 'First verified strategy',
                    'matches': options,
                  },
                };
              return {
                ...data,
                'completed': true,
                'selected_name': 'First verified strategy',
              };
            },
            onSaved: () {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cash equity'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Find my match'));
    await tester.pumpAndSettle();
    expect(find.text('Confirm my matches'), findsOneWidget);
    await tester.ensureVisible(find.text('Second verified strategy'));
    await tester.tap(find.text('Second verified strategy'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Confirm my match'));
    await tester.pumpAndSettle();
    expect(requests.last['selected_codes'], ['first']);
    expect(find.text('Your strategy'), findsOneWidget);
  });
}
