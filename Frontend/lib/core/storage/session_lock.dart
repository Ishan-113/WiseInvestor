// Native clients and fixture services share one queue in this isolate.
Future<void> _pending = Future.value();

Future<void> withSessionLock(Future<void> Function() action) {
  final result = _pending.then((_) => action());
  _pending = result.then<void>((_) {}, onError: (Object _, StackTrace __) {});
  return result;
}
