import 'dart:js_interop';

@JS('navigator.locks.request')
external JSPromise<JSAny?> _request(JSString name, JSFunction callback);

// Only hold the origin lock for secure-storage I/O, never an HTTP request.
Future<void> withSessionLock(Future<void> Function() action) async {
  await _request(
    'wise-investor-session'.toJS,
    ((JSAny? _) => action().toJS).toJS,
  ).toDart;
}
