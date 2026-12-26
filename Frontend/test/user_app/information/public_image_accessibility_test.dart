import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/information/models/information_models.dart';
import 'package:wise_investor/apps/user/information/widgets/information_content_blocks.dart';
import 'package:wise_investor/apps/user/screens/user_landing_screen.dart';
import 'package:wise_investor/core/organizations/organization_model.dart';

void main() {
  testWidgets('CMS images expose authored alternative text', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: InformationContentBlocks(
            blocks: [
              InformationContentBlock(
                type: InformationContentBlockType.image,
                url: 'https://example.invalid/workflow.png',
                alt: 'Workflow diagram',
                caption: 'Broker connection overview',
              ),
            ],
          ),
        ),
      ),
    );
    final image = tester.widget<Image>(find.byType(Image));
    expect(image.semanticLabel, 'Workflow diagram');
    expect(image.excludeFromSemantics, isFalse);
    expect(find.text('Broker connection overview'), findsOneWidget);
  });

  testWidgets('tenant logos do not duplicate adjacent spoken names', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(1280, 1800));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(
      const MaterialApp(
        home: UserLandingScreen(
          organization: OrganizationSummary(
            id: 1,
            name: 'Example Advisory',
            slug: 'example',
            logoUrl: 'https://example.invalid/logo.png',
          ),
        ),
      ),
    );
    final logos = tester.widgetList<Image>(find.byType(Image));
    expect(logos, hasLength(2));
    expect(logos.every((image) => image.excludeFromSemantics), isTrue);
    expect(find.text('Example Advisory'), findsWidgets);
  });
}
