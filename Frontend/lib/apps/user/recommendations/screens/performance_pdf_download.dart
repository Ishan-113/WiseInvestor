import 'dart:io';
import 'dart:typed_data';

Future<String?> downloadPerformancePdf(Uint8List bytes, String name) async {
  final dir = await Directory.systemTemp.createTemp('wise-performance-');
  final file = await File('${dir.path}${Platform.pathSeparator}$name')
      .writeAsBytes(bytes);
  return file.path;
}
