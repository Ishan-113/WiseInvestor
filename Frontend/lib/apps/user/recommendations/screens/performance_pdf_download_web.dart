// ignore_for_file: deprecated_member_use, avoid_web_libraries_in_flutter
import 'dart:html' as html;
import 'dart:typed_data';

Future<String?> downloadPerformancePdf(Uint8List bytes, String name) async {
  final url = html.Url.createObjectUrlFromBlob(
    html.Blob([bytes], 'application/pdf'),
  );
  try {
    final anchor = html.AnchorElement(href: url)..download = name;
    html.document.body?.append(anchor);
    anchor.click();
    anchor.remove();
    await Future<void>.delayed(const Duration(seconds: 1));
  } finally {
    html.Url.revokeObjectUrl(url);
  }
  return null;
}
