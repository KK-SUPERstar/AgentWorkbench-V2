# WB-B5：CI 等价复跑（R3）

- 日期：2026-12-01
- 复跑基点：主树 `feature/flutter-migration` HEAD `cc2f7f3`
- 证据：`artifacts/audit/admission-cc2f7f3-1796136319.json`（checks=5 failed=0 skipped=0）
- 结论：本地可复现 `.github/workflows/ci.yml` 的全部检查项且通过；**远端 GitHub Actions 从未触发，任何"CI 已通过"表述不成立**。

## 一、CI 定义（`.github/workflows/ci.yml`）

| job | 步骤 |
|---|---|
| backend（windows-latest） | checkout → setup-python 3.12 → `pip install -r requirements.lock` → `check_boundaries.py` → `check_feature_parity.py` → `pytest -q`（`AGENT_WORKBENCH_DATA_DIR=${{ runner.temp }}\aw-ci`） |
| frontend（windows-latest） | checkout → `subosito/flutter-action@v2`（channel: stable）→ `flutter pub get` → `flutter analyze` → `flutter test` |

## 二、本地等价复跑结果

| CI 步骤 | 本地对应 | 结果 |
|---|---|---|
| `check_boundaries.py` | 原样执行 | PASS：routes 156 / missing 0 / known gaps 0 / exemptions 5 / cycles 0 |
| `check_feature_parity.py` | 原样执行 | PASS（脚本存在、参数有效，不是空跑） |
| `pytest -q` | 独立数据目录 | 443 passed / 1 skipped / 257s |
| `flutter pub get` | 临时树 `aw-fe-cc2f7f3a` `--offline` | OK |
| `flutter analyze` | 同上 | 0 issues |
| `flutter test` | 同上 | 84 passed |

两条 gate 脚本都真实存在且可独立运行——这点先验掉，避免 CI 引用不存在的脚本到远端才红。

## 三、三处无法等价的部分（如实记录）

1. **全新 `pip install -r requirements.lock`**：本地是既有 `.venv`，没有从零装一遍。若 lock 与 `pyproject.toml` 漂移，本地复跑发现不了，只有远端首次运行会暴露。
2. **Flutter 版本**：CI 用 `channel: stable`（浮动，解析到当日最新 stable），本地是固定 `3.50.1`。`material_ui ^1.1.0` 在更新的 stable 上是否仍编译，本地无法证明。
3. **运行环境**：CI 是干净 windows-latest，本地是既有开发机（PATH、字体、已装 SDK）。字体相关断言在干净机上可能不同。

## 四、发现的口径缺口（留待 B6 决策）

1. CI 的 `check_boundaries.py` **不带 `--strict-size`**，而本地验收一律用 `--strict-size`。也就是说 CI 绿不代表规模门禁绿——这条要么改 CI，要么在 AGENTS.md 写明"CI 只作下限，strict-size 由准入脚本保证"。
2. CI 不跑 Release 构建，也不跑探针截图。真实运行验收只在本地准入脚本 + B 线人工截图里，CI 覆盖率到不了这一层。
3. CI 的 `on.push.branches` 含 `main` 与 `feature/flutter-migration`，与"禁推远端"纪律并存时，说明这条 workflow 目前只对本地/未来推送有意义。

## 五、结论

- 本地按 CI 顺序把每个检查项真跑了一遍，全部通过，且额外跑了 CI 没有的 `--strict-size` 与前端临时树验收。
- 但"CI 通过"这句话现在不能写。远端一次没跑，lock 可装性、stable 版本漂移、干净机差异三项都未被证明。
- 冻结前（B6）在合并 A7 之后的 HEAD 上再复跑一次，并把上面三项标注为"未证明"，写进 `R3-ACCEPTANCE.md` 的已知边界。
