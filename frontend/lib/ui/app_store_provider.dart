import 'package:flutter/widgets.dart';

import '../core/app_store.dart';

/// 在整个widget树中提供AppStore访问的InheritedWidget
class AppStoreProvider extends InheritedWidget {
  const AppStoreProvider({
    super.key,
    required this.store,
    required super.child,
  });

  final AppStore store;

  static AppStore of(BuildContext context) {
    final provider = context.dependOnInheritedWidgetOfExactType<AppStoreProvider>();
    assert(provider != null, 'No AppStoreProvider found in context');
    return provider!.store;
  }

  @override
  bool updateShouldNotify(AppStoreProvider oldWidget) => oldWidget.store != store;
}